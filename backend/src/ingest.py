import re
import uuid
import json
import asyncio
import fitz  # PyMuPDF
from datetime import datetime, timezone
from pathlib import Path
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb
from src.llm_client import embed
from config import get_settings
import os
from rank_bm25 import BM25Okapi

settings = get_settings()

# Persistent ChromaDB client — writes to disk, survives restarts
_CHROMA_PATH = os.getenv("DATA_DIR", "./data") + "/chroma"
_chroma_client = chromadb.PersistentClient(path=_CHROMA_PATH)

# Collection object cache — avoids repeated get_collection() round-trips
# within a single generation request when the same document is queried N times.
_collection_cache: dict = {}


def _get_collection(document_id: str):
    if document_id not in _collection_cache:
        _collection_cache[document_id] = _chroma_client.get_collection(name=document_id)
    return _collection_cache[document_id]


def reset_chroma():
    """Re-create the ChromaDB client after the data directory has been wiped."""
    global _chroma_client, _collection_cache
    _collection_cache = {}
    _chroma_client = chromadb.PersistentClient(path=_CHROMA_PATH)


# ── Text extraction ───────────────────────────────────────────────────────────

def extract_text_from_pdf(file_bytes: bytes) -> tuple[list[tuple[int, str]], bool, fitz.Document]:
    """
    Extract text from a PDF, returning (pages, is_scanned, fitz_doc).
    pages is a list of (page_number, text) tuples where page_number is 1-indexed.
    The fitz_doc stays open for bbox extraction downstream.
    """
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    pages = []
    for i, page in enumerate(doc):
        cleaned = _clean_page(page.get_text())
        if cleaned:
            pages.append((i + 1, cleaned))  # 1-indexed page numbers
    full_text = "\n\n".join(text for _, text in pages)
    is_scanned = len(full_text.strip()) < 100
    return pages, is_scanned, doc


def extract_text_from_txt(file_bytes: bytes) -> str:
    return file_bytes.decode("utf-8")


def _clean_page(text: str) -> str:
    lines = text.splitlines()
    filtered = [line for line in lines if not re.fullmatch(r"\s*\d+\s*", line)]
    cleaned = "\n".join(filtered)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


# ── Chunking ──────────────────────────────────────────────────────────────────

def chunk_text(pages: list[tuple[int, str]], document_id: str = "") -> list[dict]:
    """
    Split paged text into chunks, tagging each with its source page_number.
    pages: list of (page_number, text) tuples.
    Returns list of dicts with chunk_id, text, page_number, chunk_index.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ".", " ", ""],
    )
    prefix = f"{document_id}_" if document_id else ""
    all_chunks = []
    chunk_idx = 0
    for page_number, page_text in pages:
        raw_chunks = splitter.split_text(page_text)
        for chunk_text_str in raw_chunks:
            all_chunks.append({
                "chunk_id": f"{prefix}chunk_{chunk_idx:04d}",
                "text": chunk_text_str,
                "page_number": page_number,
                "chunk_index": chunk_idx,
            })
            chunk_idx += 1
    return all_chunks


def chunk_text_flat(text: str, document_id: str = "") -> list[dict]:
    """Chunk flat text (e.g. .txt files) — all chunks get page_number=1."""
    return chunk_text([(1, text)], document_id)


def _extract_chunk_bboxes(chunk: dict, fitz_doc: fitz.Document) -> list[dict]:
    """
    Find bounding boxes for a chunk's text in the PDF using word-level matching.
    Uses get_text("words") for positional data, then matches the chunk's first
    few words as an anchor to locate where the chunk starts on the page.
    Merges per-word rects into line-level highlight rects.
    Returns [{"page": N, "rects": [[x0,y0,x1,y1], ...]}, ...], or [] if no match.
    """
    if fitz_doc is None:
        return []

    chunk_text_str = chunk["text"].strip()
    if not chunk_text_str:
        return []

    # Tokenise chunk using same normalization as page_tokens: remove non-word chars per whitespace-split word.
    # This handles "3.1" → "31" (matches PDF token), not ["3", "1"] (mismatch).
    chunk_words = [re.sub(r"[^\w]", "", w).lower() for w in chunk_text_str.split()]
    chunk_words = [w for w in chunk_words if w]
    if len(chunk_words) < 2:
        return []

    # Build anchor string for native search (first 8 raw words, whitespace-normalized)
    anchor_str = " ".join(chunk_text_str.split()[:8])

    # Try progressively shorter anchors: 6 → 4 → 3 → 2 words
    ANCHOR_LENGTHS = [min(6, len(chunk_words)), min(4, len(chunk_words)), 3, 2]
    # Deduplicate while preserving order
    seen = set()
    anchor_tries = []
    for a in ANCHOR_LENGTHS:
        if a >= 2 and a not in seen:
            seen.add(a)
            anchor_tries.append(a)

    start_page = chunk["page_number"] - 1  # fitz is 0-indexed
    page_range = range(
        max(0, start_page - 1),
        min(len(fitz_doc), start_page + 2),
    )

    rects_by_page: dict[int, list] = {}

    for page_idx in page_range:
        page = fitz_doc[page_idx]
        # Each entry: (x0, y0, x1, y1, "word", block_no, line_no, word_no)
        page_words = page.get_text("words")
        if not page_words:
            continue

        # Normalise page words — filter out punctuation-only entries that
        # produce empty tokens (bullets, dashes, etc.) which misalign the
        # sliding-window anchor comparison against chunk_words.
        paired = [(re.sub(r"[^\w]", "", w[4]).lower(), w) for w in page_words]
        paired = [(tok, w) for tok, w in paired if tok]  # drop empty tokens
        if not paired:
            continue
        page_tokens = [tok for tok, _ in paired]
        page_words_clean = [w for _, w in paired]

        # Strategy 1: PyMuPDF native text search (handles encoding/ligature differences)
        found_start = -1
        hits = page.search_for(anchor_str)
        if hits:
            hit_rect = hits[0]
            # Find the page_words_clean entry closest to the hit's top-left corner
            best_dist = float("inf")
            for i, w in enumerate(page_words_clean):
                dist = abs(w[0] - hit_rect.x0) + abs(w[1] - hit_rect.y0)
                if dist < best_dist:
                    best_dist = dist
                    found_start = i
            if best_dist > 20:  # hit is too far from any word — discard and fall back
                found_start = -1

        # Strategy 2: sliding window fallback (with aligned tokenization)
        if found_start == -1:
            for anchor_len in anchor_tries:
                anchor = chunk_words[:anchor_len]
                for i in range(len(page_tokens) - anchor_len + 1):
                    if page_tokens[i : i + anchor_len] == anchor:
                        found_start = i
                        break
                if found_start != -1:
                    break

        if found_start == -1:
            continue

        # Estimate extent — use chunk word count, but cap at page bounds
        est_end = min(found_start + len(chunk_words), len(page_words_clean))
        matched = page_words_clean[found_start:est_end]

        # Merge per-word rects into line-level rects (group by similar y)
        lines: dict[float, list[float]] = {}  # y_mid → [x0, y0, x1, y1]
        for w in matched:
            y_mid = round((w[1] + w[3]) / 2, 0)
            merged = False
            for ly in lines:
                if abs(ly - y_mid) < 3:
                    lines[ly][0] = min(lines[ly][0], w[0])
                    lines[ly][1] = min(lines[ly][1], w[1])
                    lines[ly][2] = max(lines[ly][2], w[2])
                    lines[ly][3] = max(lines[ly][3], w[3])
                    merged = True
                    break
            if not merged:
                lines[y_mid] = [w[0], w[1], w[2], w[3]]

        page_rects = [rect for _, rect in sorted(lines.items())]
        if page_rects:
            rects_by_page[page_idx + 1] = page_rects

    return [{"page": pg, "rects": rects} for pg, rects in sorted(rects_by_page.items())]


# ── Embedding & ChromaDB ──────────────────────────────────────────────────────

def store_chunks(document_id: str, chunks: list[dict], fitz_doc: fitz.Document | None = None) -> None:
    """
    Embed each chunk and store in ChromaDB under a document-scoped collection.
    Collection name is the document_id.
    Stores page_number and bbox in ChromaDB metadata for retrieval.
    """
    collection = _chroma_client.create_collection(name=document_id)
    texts = [chunk["text"] for chunk in chunks]
    ids = [chunk["chunk_id"] for chunk in chunks]

    metadatas = []
    for chunk in chunks:
        bboxes = _extract_chunk_bboxes(chunk, fitz_doc)
        metadatas.append({
            "page_number": chunk["page_number"],
            "bbox": json.dumps(bboxes),
        })

    embeddings = [embed(text) for text in texts]
    collection.add(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)

    if fitz_doc is not None:
        fitz_doc.close()


def _bm25_rerank(query: str, chunks: list[dict]) -> list[dict]:
    """
    Re-rank chunks by BM25 score against the query text.
    Returns chunks sorted best-first. If rank_bm25 is unavailable,
    returns the original order unchanged.
    """

    tokenise = lambda text: text.lower().split()
    corpus = [tokenise(c["text"]) for c in chunks]
    query_tokens = tokenise(query)

    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(query_tokens)

    ranked = sorted(zip(scores, chunks), key=lambda x: x[0], reverse=True)
    return [chunk for _, chunk in ranked]


def _get_all_chunks(document_ids: list[str]) -> list[dict]:
    """
    Fetch all chunks from ChromaDB for the given document_ids.
    Returns a flat list of chunk dicts with chunk_id, text, page_number, bbox.
    Used to build the BM25 corpus for RRF fusion.
    """
    chunks = []
    for doc_id in document_ids:
        try:
            collection = _get_collection(doc_id)
            result = collection.get(include=["documents", "metadatas"])
            for chunk_id, text, meta in zip(result["ids"], result["documents"], result["metadatas"]):
                page_number = meta.get("page_number", 1) if meta else 1
                bbox_raw = meta.get("bbox", "[]") if meta else "[]"
                try:
                    bbox = json.loads(bbox_raw)
                except (json.JSONDecodeError, TypeError):
                    bbox = []
                chunks.append({"chunk_id": chunk_id, "text": text, "page_number": page_number, "bbox": bbox})
        except Exception:
            continue
    return chunks


def _bm25_retrieve(query: str, all_chunks: list[dict], n_results: int) -> list[dict]:
    """
    Run BM25 over the full chunk corpus (all_chunks) and return the
    top n_results chunks ranked by BM25 score.
    """
    if not all_chunks:
        return []
    tokenise = lambda text: text.lower().split()
    corpus = [tokenise(c["text"]) for c in all_chunks]
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(tokenise(query))
    ranked = sorted(zip(scores, all_chunks), key=lambda x: x[0], reverse=True)
    return [chunk for _, chunk in ranked[:n_results]]


def _rrf_fuse(dense_ranked: list[dict], bm25_ranked: list[dict], k: int = 60) -> list[dict]:
    """
    Reciprocal Rank Fusion of two ranked chunk lists.

    RRF score for a chunk = sum of 1 / (k + rank_i) across all lists
    where rank_i is the 1-indexed position in list i.
    Chunks absent from a list contribute 0 from that list.

    k=60 is the standard default from the original RRF paper (Cormack 2009).

    Returns chunks sorted by RRF score descending. Deduplicates by chunk_id,
    preserving all metadata from the first occurrence.
    """
    scores: dict[str, float] = {}
    chunk_map: dict[str, dict] = {}
    for ranked_list in (dense_ranked, bm25_ranked):
        for rank, chunk in enumerate(ranked_list, start=1):
            cid = chunk["chunk_id"]
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            if cid not in chunk_map:
                chunk_map[cid] = chunk
    return sorted(chunk_map.values(), key=lambda c: scores[c["chunk_id"]], reverse=True)


def retrieve_chunks(
    document_ids: list[str] | str,
    query: str,
    n_results: int = 8,
    distance_threshold: float = 0.65,
    use_rrf: bool = False,
    use_cross_encoder: bool = False,
) -> list[dict]:
    """
    Hybrid retrieval: dense vector search + distance filtering + BM25 re-rank.
    Accepts a single document_id (str) or list of document_ids for multi-doc queries.

    1. Fetch n_results candidates from each ChromaDB collection by cosine similarity.
    2. Discard any chunk whose distance exceeds distance_threshold.
    3. Merge results across collections, sort by distance ascending, take top n_results.
    4. Re-rank survivors by BM25 score against the query.

    Now also returns page_number from ChromaDB metadata.
    """
    if isinstance(document_ids, str):
        document_ids = [document_ids]

    query_embedding = embed(query)
    all_candidates = []
    closest_overall = None

    for doc_id in document_ids:
        try:
            collection = _get_collection(doc_id)
        except Exception:
            continue

        collection_size = collection.count()
        if collection_size == 0:
            continue
        n_fetch = min(n_results, collection_size)

        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_fetch,
            include=["documents", "distances", "metadatas"],
        )

        ids = results["ids"][0]
        documents = results["documents"][0]
        distances = results["distances"][0]
        metadatas = results["metadatas"][0]

        for chunk_id, text, dist, meta in zip(ids, documents, distances, metadatas):
            page_number = meta.get("page_number", 1) if meta else 1
            bbox_raw = meta.get("bbox", "[]") if meta else "[]"
            try:
                bbox = json.loads(bbox_raw)
            except (json.JSONDecodeError, TypeError):
                bbox = []
            chunk = {"chunk_id": chunk_id, "text": text, "page_number": page_number, "bbox": bbox}
            if closest_overall is None or dist < closest_overall[1]:
                closest_overall = (chunk, dist)
            if dist <= distance_threshold:
                all_candidates.append((dist, chunk))

    if not all_candidates:
        if closest_overall:
            return [closest_overall[0]]
        return []

    # Sort by distance ascending
    all_candidates.sort(key=lambda x: x[0])

    if use_rrf:
        dense_ranked = [c for _, c in all_candidates]          # full list, no cap
        all_chunks_flat = _get_all_chunks(document_ids)
        bm25_ranked = _bm25_retrieve(query, all_chunks_flat, n_results=n_results * 2)
        candidates = _rrf_fuse(dense_ranked, bm25_ranked)[:n_results]
    else:
        top = [c for _, c in all_candidates[:n_results]]
        candidates = _bm25_rerank(query, top)

    if use_cross_encoder and candidates:
        from src.reranker import rerank
        return rerank(query, candidates, top_n=n_results)

    return candidates


def collection_exists(document_id: str) -> bool:
    """Check whether a ChromaDB collection exists for this document_id."""
    try:
        _chroma_client.get_collection(name=document_id)
        return True
    except Exception:
        return False


def delete_collection(document_id: str) -> None:
    try:
        _chroma_client.delete_collection(name=document_id)
        _collection_cache.pop(document_id, None)
    except Exception as e:
        print(f"Warning: could not delete ChromaDB collection '{document_id}': {e}")


# ── Public entry point ────────────────────────────────────────────────────────

async def ingest(file_bytes: bytes, filename: str) -> dict:
    """
    Full ingestion pipeline for a single uploaded file.

    If a document with this filename already exists in the DB, skips
    re-embedding and returns the existing document_id immediately.

    Returns a result dict for the /upload API response.
    """
    from database import get_db, get_document, insert_document, insert_chunks, list_documents

    # ── Duplicate check ───────────────────────────────────────────────────────
    async with get_db() as db:
        existing_docs = await list_documents(db)
        for doc in existing_docs:
            if doc["filename"] == filename:
                # Ensure PDF is on disk (may be missing for docs ingested before study mode)
                if filename.lower().endswith(".pdf"):
                    uploads_dir = Path(os.getenv("DATA_DIR", "./data")) / "uploads"
                    uploads_dir.mkdir(parents=True, exist_ok=True)
                    pdf_path = uploads_dir / f"{doc['id']}.pdf"
                    if not pdf_path.exists():
                        pdf_path.write_bytes(file_bytes)
                return {
                    "document_id": doc["id"],
                    "n_chunks": doc["chunk_count"],
                    "doc_preview": doc["doc_preview"],
                    "warning": None,
                    "reused": True,
                }

    # ── Extract text ──────────────────────────────────────────────────────────
    document_id = str(uuid.uuid4())

    if filename.lower().endswith(".pdf"):
        pages, is_scanned, fitz_doc = extract_text_from_pdf(file_bytes)
        if is_scanned:
            fitz_doc.close()
            return {
                "document_id": None,
                "n_chunks": 0,
                "doc_preview": "",
                "warning": "This appears to be a scanned PDF with no text layer. Please upload a text-based PDF.",
                "reused": False,
            }
        full_text = "\n\n".join(text for _, text in pages)
        chunks = chunk_text(pages, document_id)

        # Save raw PDF to disk for the study-mode PDF viewer
        uploads_dir = Path(os.getenv("DATA_DIR", "./data")) / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        (uploads_dir / f"{document_id}.pdf").write_bytes(file_bytes)

    elif filename.lower().endswith(".txt"):
        fitz_doc = None
        text = extract_text_from_txt(file_bytes)
        full_text = text
        chunks = chunk_text_flat(text, document_id)
    else:
        raise ValueError(f"Unsupported file type: {filename}")

    # ── Embed and store in ChromaDB ───────────────────────────────────────────
    # This is the slow step (~5 min). Runs in a thread so it
    # doesn't block the async event loop during embedding.
    # fitz_doc is closed inside store_chunks after bbox extraction.
    await asyncio.get_running_loop().run_in_executor(
        None, store_chunks, document_id, chunks, fitz_doc
    )

    # ── Persist to SQLite ─────────────────────────────────────────────────────
    upload_time = datetime.now(timezone.utc).isoformat()
    async with get_db() as db:
        await insert_document(db, document_id, filename, upload_time, len(chunks), full_text[:500])
        await insert_chunks(db, document_id, chunks)
        await db.commit()

    return {
        "document_id": document_id,
        "n_chunks": len(chunks),
        "doc_preview": full_text[:500],
        "warning": None,
        "reused": False,
    }
