"""
Retrieval Failure Diagnostic Script

Identifies failing queries from eval set and tests three hypotheses per failure:
1. Vocabulary mismatch (query and chunk use different vocabulary)
2. Chunk boundary problem (neighbouring chunk retrieved instead)
3. Ranked just outside the fetch window

Run from backend/:
  python -m eval.diagnose_failures
  python -m eval.diagnose_failures --eval-set eval_set_multi.json
"""

import json
import sqlite3
import os
import argparse
from pathlib import Path
from datetime import datetime
from statistics import mean, median

import numpy as np
import chromadb

from src.llm_client import embed
from src.ingest import retrieve_chunks

# ── Constants ────────────────────────────────────────────────────────────────
RESULTS_DIR = Path("./eval/results")
DB_PATH = os.getenv("DATA_DIR", "./data") + "/quiz.db"
CHROMA_PATH = os.getenv("DATA_DIR", "./data") + "/chroma"
N_RESULTS_BASELINE = 15   # must match eval_retrieval.py N_RESULTS
DISTANCE_THRESHOLD = 0.65

chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)


# ── Helpers from eval_retrieval.py ───────────────────────────────────────────
def is_multi(pair):
    """Check if eval pair has multi-relevant format."""
    return "relevant_chunk_ids" in pair


def get_relevant_ids(pair):
    """Get relevant chunk IDs (as list) from either format."""
    if is_multi(pair):
        return pair["relevant_chunk_ids"]
    return [pair["relevant_chunk_id"]]


def get_all_document_ids():
    """Load all document IDs from DB."""
    conn = sqlite3.connect(DB_PATH)
    ids = [r[0] for r in conn.execute("SELECT id FROM documents").fetchall()]
    conn.close()
    return ids


# ── Diagnostic helpers ───────────────────────────────────────────────────────
def cosine_distance(a, b):
    """Compute cosine distance between two embedding vectors."""
    a, b = np.array(a).flatten(), np.array(b).flatten()
    return float(1.0 - np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def get_collection_for_chunk(chunk_id):
    """Parse document_id from chunk_id and return the ChromaDB collection."""
    doc_id = chunk_id.rsplit("_chunk_", 1)[0]
    return chroma_client.get_collection(name=doc_id), doc_id


def normalize_embedding(emb):
    """Ensure embedding is a 1D list/array (flattens if needed)."""
    arr = np.array(emb).flatten()
    return arr.tolist()


# ── Check A: Direct distance ─────────────────────────────────────────────────
def check_direct_distance(query_emb, relevant_chunk_id: str):
    """
    Compute cosine distance between query and ground-truth chunk.

    Args:
        query_emb: Already-normalized query embedding (from normalize_embedding)
        relevant_chunk_id: The ground-truth chunk ID

    Returns:
        {
            "distance": float | None,
            "hypothesis": str,      # "vocabulary_mismatch" | "moderate" | "close_miss" | "error"
            "detail": str
        }
    """
    try:
        collection, _ = get_collection_for_chunk(relevant_chunk_id)
        result = collection.get(ids=[relevant_chunk_id], include=["embeddings"])

        if result["embeddings"] is None or len(result["embeddings"]) == 0:
            return {
                "distance": None,
                "hypothesis": "error",
                "detail": f"No embedding found for chunk {relevant_chunk_id}"
            }

        chunk_emb = normalize_embedding(result["embeddings"][0])
        distance = cosine_distance(query_emb, chunk_emb)

        if distance > 0.65:
            hypothesis = "vocabulary_mismatch"
        elif distance >= 0.45:
            hypothesis = "moderate"
        else:
            hypothesis = "close_miss"

        return {
            "distance": round(distance, 3),
            "hypothesis": hypothesis,
            "detail": f"Direct cosine distance: {distance:.3f}"
        }
    except Exception as e:
        return {
            "distance": None,
            "hypothesis": "error",
            "detail": str(e)
        }


# ── Check B: Full corpus rank ────────────────────────────────────────────────
def check_full_corpus_rank(query_emb, relevant_chunk_id: str, document_ids):
    """
    Find the ground-truth chunk's rank in the full corpus dense retrieval ordering.

    Args:
        query_emb: Already-normalized query embedding (from normalize_embedding)
        relevant_chunk_id: The ground-truth chunk ID
        document_ids: List of all document IDs to search across

    Returns:
        {
            "rank": int | None,
            "corpus_size": int,
            "hypothesis": str,      # "should_have_been_retrieved" | "outside_window" | "deep_miss" | "not_found" | "error"
            "detail": str
        }
    """
    try:
        all_pairs = []  # list of (chunk_id, distance) tuples

        for doc_id in document_ids:
            try:
                collection = chroma_client.get_collection(name=doc_id)
                n_fetch = min(collection.count(), 1000)  # cap to 1000 to avoid memory issues

                if n_fetch == 0:
                    continue

                results = collection.query(
                    query_embeddings=[query_emb],
                    n_results=n_fetch,
                    include=["distances"]
                )

                ids = results["ids"][0]
                distances = results["distances"][0]
                all_pairs.extend(zip(ids, distances))
            except Exception:
                continue  # skip collections that fail

        if not all_pairs:
            return {
                "rank": None,
                "corpus_size": 0,
                "hypothesis": "error",
                "detail": "No chunks found in corpus"
            }

        # Sort by distance ascending
        all_pairs.sort(key=lambda x: x[1])

        # Find rank of relevant chunk
        rank = None
        distance_at_rank = None
        for i, (chunk_id, dist) in enumerate(all_pairs, start=1):
            if chunk_id == relevant_chunk_id:
                rank = i
                distance_at_rank = round(dist, 3)
                break

        corpus_size = len(all_pairs)

        if rank is None:
            return {
                "rank": None,
                "corpus_size": corpus_size,
                "hypothesis": "not_found",
                "detail": f"Chunk not found in corpus of {corpus_size}"
            }

        if rank <= N_RESULTS_BASELINE:
            hypothesis = "should_have_been_retrieved"
        elif rank <= 25:
            hypothesis = "outside_window"
        else:
            hypothesis = "deep_miss"

        return {
            "rank": rank,
            "corpus_size": corpus_size,
            "distance_at_rank": distance_at_rank,
            "hypothesis": hypothesis,
            "detail": f"Rank {rank}/{corpus_size} (threshold window: {N_RESULTS_BASELINE})"
        }
    except Exception as e:
        return {
            "rank": None,
            "corpus_size": 0,
            "hypothesis": "error",
            "detail": str(e)
        }


# ── Check C: Neighbour check ─────────────────────────────────────────────────
def check_neighbours(relevant_chunk_id: str, retrieved_ids):
    """
    Check if neighbouring chunks (index ± 1) appear in retrieved results.

    Returns:
        {
            "chunk_index": int | None,
            "prev_retrieved": bool,
            "next_retrieved": bool,
            "hypothesis": str,      # "boundary_problem" | "no_boundary_issue" | "error"
            "detail": str
        }
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute("SELECT chunk_index, document_id FROM chunks WHERE id = ?", (relevant_chunk_id,)).fetchone()

        if row is None:
            conn.close()
            return {
                "chunk_index": None,
                "prev_retrieved": False,
                "next_retrieved": False,
                "hypothesis": "error",
                "detail": f"Chunk {relevant_chunk_id} not found in SQLite"
            }

        chunk_index, doc_id = row

        # Fetch neighbour IDs
        neighbours = conn.execute(
            "SELECT id FROM chunks WHERE document_id = ? AND chunk_index IN (?, ?)",
            (doc_id, chunk_index - 1, chunk_index + 1)
        ).fetchall()

        conn.close()

        retrieved_set = set(retrieved_ids)
        prev_retrieved = any(r[0] for r in neighbours if r[0] in retrieved_set and int(r[0].rsplit("_chunk_", 1)[1]) == chunk_index - 1)
        next_retrieved = any(r[0] for r in neighbours if r[0] in retrieved_set and int(r[0].rsplit("_chunk_", 1)[1]) == chunk_index + 1)

        hypothesis = "boundary_problem" if (prev_retrieved or next_retrieved) else "no_boundary_issue"

        return {
            "chunk_index": chunk_index,
            "prev_retrieved": prev_retrieved,
            "next_retrieved": next_retrieved,
            "hypothesis": hypothesis,
            "detail": f"Chunk index {chunk_index}" + ("; neighbour(s) retrieved" if (prev_retrieved or next_retrieved) else "; no neighbours retrieved")
        }
    except Exception as e:
        return {
            "chunk_index": None,
            "prev_retrieved": False,
            "next_retrieved": False,
            "hypothesis": "error",
            "detail": str(e)
        }


# ── Failure classification ───────────────────────────────────────────────────
def classify_failure(check_a, check_b, check_c):
    """Classify the primary hypothesis based on three checks."""
    if check_c.get("hypothesis") == "boundary_problem":
        return "chunk_boundary"
    if check_a.get("hypothesis") == "vocabulary_mismatch":
        return "vocabulary_mismatch"
    if check_b.get("hypothesis") == "outside_window":
        return "outside_fetch_window"
    if check_a.get("hypothesis") == "close_miss":
        return "distance_threshold_filtered"
    return "deep_miss"


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    """Run the diagnostic script."""
    parser = argparse.ArgumentParser(description="Diagnose retrieval failures")
    parser.add_argument("--eval-set", default="eval_set.json", help="Eval set filename")
    args = parser.parse_args()

    eval_path = RESULTS_DIR / args.eval_set
    if not eval_path.exists():
        print(f"Error: {eval_path} not found. Run build_eval_set first.")
        return

    pairs = json.loads(eval_path.read_text())
    document_ids = get_all_document_ids()

    # Step 1: Identify failing queries
    print(f"Identifying failures from {args.eval_set}...")
    failing_pairs = []
    passing_count = 0

    for i, pair in enumerate(pairs):
        query = pair["query"]
        relevant_ids = get_relevant_ids(pair)

        retrieved = retrieve_chunks(
            document_ids,
            query,
            n_results=N_RESULTS_BASELINE,
            distance_threshold=DISTANCE_THRESHOLD
        )
        retrieved_ids = [c["chunk_id"] for c in retrieved]

        # Determine if this query fails
        # For single: fails if relevant chunk absent
        # For multi: fails if ALL relevant chunks absent (no partial hit)
        found_count = sum(1 for rid in relevant_ids if rid in retrieved_ids)
        is_fail = (found_count == 0)

        if is_fail:
            failing_pairs.append({
                "pair": pair,
                "relevant_ids": relevant_ids,
                "relevant_id_for_diagnosis": relevant_ids[0],  # diagnose only the first
                "retrieved_ids": retrieved_ids,
                "index": i
            })
        else:
            passing_count += 1

    n_total = len(pairs)
    n_failing = len(failing_pairs)

    if n_failing == 0:
        print(f"✓ No failures found. All {n_total} queries passed.")
        return

    print(f"Found {n_failing} failures out of {n_total} queries.\n")

    # Step 2: Run diagnostic checks on each failure
    print(f"Running diagnostic checks on {n_failing} failures...\n")

    diagnosis_data = []
    hypothesis_counts = {}
    distances = []
    ranks = []

    for fail_idx, failure in enumerate(failing_pairs, start=1):
        query = failure["pair"]["query"]
        relevant_id = failure["relevant_id_for_diagnosis"]
        retrieved_ids = failure["retrieved_ids"]

        print(f"[{fail_idx}/{n_failing}] {query[:70]}...")

        # Compute query embedding once, normalize it
        try:
            query_emb_raw = embed(query)
            query_emb = normalize_embedding(query_emb_raw)
        except Exception as e:
            print(f"  Error embedding query: {e}")
            query_emb = None

        # Check A: Direct distance (pass pre-computed embedding)
        check_a = check_direct_distance(query_emb, relevant_id) if query_emb else {"hypothesis": "error", "detail": "Failed to embed query"}

        # Check B: Full corpus rank (reuse query_emb)
        check_b = check_full_corpus_rank(query_emb, relevant_id, document_ids) if query_emb else {"hypothesis": "error", "detail": "Failed to embed query"}

        # Check C: Neighbours
        check_c = check_neighbours(relevant_id, retrieved_ids)

        # Classify
        primary = classify_failure(check_a, check_b, check_c)
        hypothesis_counts[primary] = hypothesis_counts.get(primary, 0) + 1

        if check_a.get("distance") is not None:
            distances.append(check_a["distance"])
        if check_b.get("rank") is not None:
            ranks.append(check_b["rank"])

        # Record for JSON output
        diagnosis_data.append({
            "query": query,
            "relevant_chunk_id": relevant_id,
            "index_in_eval": failure["index"],
            "status": "fail",
            "check_a": check_a,
            "check_b": check_b,
            "check_c": check_c,
            "primary_hypothesis": primary
        })

        print(f"  Distance: {check_a.get('distance', 'N/A')}  Rank: {check_b.get('rank', 'N/A')}/{check_b.get('corpus_size', 'N/A')}  → {primary}")

    # Add passing queries to diagnosis data
    for pair in pairs:
        if all(pair != f["pair"] for f in failing_pairs):
            diagnosis_data.append({
                "query": pair["query"],
                "relevant_chunk_id": get_relevant_ids(pair)[0],
                "status": "pass"
            })

    # Step 3: Save outputs
    print(f"\nSaving diagnostic outputs...")

    # JSON output
    json_output = {
        "eval_set": args.eval_set,
        "run_at": datetime.now().isoformat(),
        "n_total": n_total,
        "n_failing": n_failing,
        "n_passing": passing_count,
        "hypothesis_distribution": hypothesis_counts,
        "queries": diagnosis_data
    }

    json_file = RESULTS_DIR / "diagnosis_raw.json"
    json_file.write_text(json.dumps(json_output, indent=2, ensure_ascii=False))

    # Markdown output
    md_lines = [
        "## Retrieval Failure Diagnosis",
        f"**Eval set:** {args.eval_set} | **Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"**Queries:** {n_total} total — {passing_count} passing ({100*passing_count/n_total:.1f}%), {n_failing} failing ({100*n_failing/n_total:.1f}%)",
        "",
        "### Failure breakdown",
        "| Primary Hypothesis | Count | % of Failures |",
        "|---|---|---|"
    ]

    for hypothesis, count in sorted(hypothesis_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / n_failing if n_failing > 0 else 0
        md_lines.append(f"| {hypothesis} | {count} | {pct:.1f}% |")

    md_lines.extend(["", "### Distance distribution (failing queries)"])

    if distances:
        md_lines.extend([
            "| Statistic | Value |",
            "|---|---|",
            f"| Mean | {mean(distances):.3f} |",
            f"| Median | {median(distances):.3f} |",
            f"| Min | {min(distances):.3f} |",
            f"| Max | {max(distances):.3f} |",
            f"| % > 0.55 (threshold) | {100 * sum(1 for d in distances if d > 0.55) / len(distances):.1f}% |"
        ])
    else:
        md_lines.append("No distance data available.")

    md_lines.extend(["", "### Full-corpus rank (failing queries)"])

    if ranks:
        md_lines.extend([
            "| Statistic | Value |",
            "|---|---|",
            f"| Mean rank | {mean(ranks):.1f} |",
            f"| Median rank | {median(ranks):.1f} |",
            f"| Mean corpus size | {mean([d['check_b']['corpus_size'] for d in diagnosis_data if d['status'] == 'fail' and 'corpus_size' in d.get('check_b', {})]):.0f} |",
            f"| % in top {N_RESULTS_BASELINE} | {100 * sum(1 for r in ranks if r <= N_RESULTS_BASELINE) / len(ranks):.1f}% |"
        ])
    else:
        md_lines.append("No rank data available.")

    md_lines.extend([
        "",
        "### Interpretation",
        ""
    ])

    # Interpret findings
    if "vocabulary_mismatch" in hypothesis_counts and hypothesis_counts["vocabulary_mismatch"] > 0:
        pct_vocab = 100 * hypothesis_counts["vocabulary_mismatch"] / n_failing
        md_lines.append(
            f"**Dominant failure mode: Vocabulary Mismatch ({pct_vocab:.1f}%)**  \n"
            f"The query and ground-truth chunk use different vocabulary to express the same concept. "
            f"Local embedding models (e.g. Qwen3-Embedding) struggle to bridge this gap. "
            f"Mean direct distance {mean(distances):.3f} is well above the threshold {DISTANCE_THRESHOLD}. "
            f"Addressing this requires either a stronger domain-adapted embedding model (Voyage, BGE-M3) "
            f"or fine-tuning on domain-specific (query, chunk) pairs."
        )

    if "chunk_boundary" in hypothesis_counts and hypothesis_counts["chunk_boundary"] > 0:
        pct_boundary = 100 * hypothesis_counts["chunk_boundary"] / n_failing
        md_lines.append(
            f"\n**Secondary failure mode: Chunk Boundary ({pct_boundary:.1f}%)**  \n"
            f"The ground-truth information straddles a chunk boundary; neighbouring chunks are retrieved instead. "
            f"Addressable through larger chunk sizes or overlapping retrieval, at the cost of noisier context."
        )

    md_file = RESULTS_DIR / "diagnosis_report.md"
    md_file.write_text("\n".join(md_lines))

    print(f"✓ Results saved:")
    print(f"  - {json_file}")
    print(f"  - {md_file}")


if __name__ == "__main__":
    main()
