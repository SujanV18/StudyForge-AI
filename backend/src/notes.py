"""Chunked RAG study-note generation using the Content Analyst role."""

import asyncio
import uuid
from datetime import datetime, timezone

from config import get_settings
from database import get_db, get_chunks_for_document, get_document
from src.agents import ContentAnalystAgent, ContentAnalysisInput, SourceEvidence
from src.ingest import retrieve_chunks

settings = get_settings()
NOTE_BATCH_SIZE = 4
NOTE_RETRIEVAL_SIZE = 4


def _source_evidence(chunk: dict, doc: dict) -> SourceEvidence:
    return SourceEvidence(
        chunk_id=chunk["chunk_id"],
        document_id=doc["id"],
        document_name=doc["filename"],
        page_number=int(chunk.get("page_number") or 1),
        text=chunk["text"],
    )


async def generate_note_content(document_ids: list[str]) -> dict:
    """Analyze every uploaded chunk in bounded batches, with related RAG context."""
    documents: dict[str, dict] = {}
    chunks_by_document: dict[str, list[dict]] = {}
    async with get_db() as db:
        for document_id in document_ids:
            document = await get_document(db, document_id)
            if not document:
                raise ValueError(f"Document {document_id} was not found")
            documents[document_id] = document
            chunks_by_document[document_id] = await get_chunks_for_document(db, document_id)

    if any(not chunks for chunks in chunks_by_document.values()):
        raise ValueError("One or more selected documents have no indexed text chunks")

    all_by_id = {
        (chunk.get("chunk_id") or chunk["id"]): (document_id, chunk)
        for document_id, chunks in chunks_by_document.items()
        for chunk in chunks
    }
    analyst = ContentAnalystAgent()
    analyzed = []

    for document_id in document_ids:
        chunks = chunks_by_document[document_id]
        for offset in range(0, len(chunks), NOTE_BATCH_SIZE):
            source_batch = chunks[offset:offset + NOTE_BATCH_SIZE]
            query = "Create complete course notes covering concepts, definitions, explanations, and relationships. " + " ".join(
                chunk["text"][:320] for chunk in source_batch
            )
            retrieved = await asyncio.to_thread(
                retrieve_chunks,
                [document_id],
                query,
                NOTE_RETRIEVAL_SIZE,
                0.65,
                settings.enable_rrf,
                settings.enable_cross_encoder,
            )

            batch_evidence = []
            seen = set()
            for chunk in [*source_batch, *retrieved]:
                chunk_id = chunk.get("chunk_id") or chunk.get("id")
                if not chunk_id or chunk_id in seen or chunk_id not in all_by_id:
                    continue
                seen.add(chunk_id)
                source_document_id, db_chunk = all_by_id[chunk_id]
                batch_evidence.append(_source_evidence({
                    "chunk_id": chunk_id,
                    "text": chunk.get("text") or db_chunk["text"],
                    "page_number": chunk.get("page_number") or db_chunk.get("page_number"),
                }, documents[source_document_id]))

            analyzed.append(await analyst.analyze(ContentAnalysisInput(evidence=batch_evidence)))

    content = {
        "summary": [item.model_dump() for section in analyzed for item in section.summary],
        "outline": [item.model_dump() for section in analyzed for item in section.outline],
        "key_concepts": [item.model_dump() for section in analyzed for item in section.key_concepts],
        "terms": [item.model_dump() for section in analyzed for item in section.terms],
    }
    cited_ids = {
        source_id
        for group in (content["summary"], content["key_concepts"], content["terms"])
        for item in group
        for source_id in item["source_chunk_ids"]
    }
    cited_ids.update(
        source_id
        for section in content["outline"]
        for point in section["points"]
        for source_id in point["source_chunk_ids"]
    )
    citations = []
    for chunk_id in cited_ids:
        source_document_id, chunk = all_by_id[chunk_id]
        citations.append({
            "chunk_id": chunk_id,
            "document_id": source_document_id,
            "document_name": documents[source_document_id]["filename"],
            "page_number": chunk.get("page_number") or 1,
        })

    return {
        "title": "Study Notes — " + ", ".join(documents[doc_id]["filename"] for doc_id in document_ids),
        "content": content,
        "citations": sorted(citations, key=lambda item: (item["document_name"], item["page_number"], item["chunk_id"])),
        "batch_count": len(analyzed),
    }


async def save_generated_notes(document_ids: list[str]) -> dict:
    """Generate complete notes and save them as one repeatable SQLite artifact."""
    from database import insert_study_note

    result = await generate_note_content(document_ids)
    note_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    async with get_db() as db:
        await insert_study_note(db, note_id, result["title"], document_ids, result, now)
        await db.commit()
    return {"id": note_id, **result, "created_at": now, "updated_at": now, "document_ids": document_ids}
