"""
Build multi-topic evaluation set: ~20 (query, [chunk_a, chunk_b]) pairs.
Queries span 2 different documents to test cross-document decomposition.

Run from backend/: python -m eval.build_multi_eval_set
"""
import sqlite3
import json
import random
from pathlib import Path

DB_PATH = Path("./data/quiz.db")
OUT_PATH = Path("./eval/results/eval_set_multi.json")
TARGET = 20
MIN_QUESTION_LEN = 30


def main():
    """Build multi-topic eval set from cross-document chunk pairs."""
    if OUT_PATH.exists():
        print(f"eval_set_multi.json already exists ({OUT_PATH}). Delete it to regenerate.")
        return

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))

    # ── Guard: need at least 2 documents ──────────────────────────────────
    docs = conn.execute("SELECT DISTINCT document_id FROM chunks").fetchall()
    doc_ids = [d[0] for d in docs]
    if len(doc_ids) < 2:
        print(f"Error: Need at least 2 documents with chunks. Found {len(doc_ids)}.")
        print("Upload a second PDF first.")
        return

    print(f"Found {len(doc_ids)} documents. Generating cross-document queries...\n")

    # ── Load chunks by document ───────────────────────────────────────────
    chunks_by_doc = {}
    for doc_id in doc_ids:
        rows = conn.execute(
            "SELECT id, text FROM chunks WHERE document_id = ?", (doc_id,)
        ).fetchall()
        chunks_by_doc[doc_id] = rows

    pairs = []
    used_pairs = set()

    # ── Generate multi-topic questions ────────────────────────────────────
    from src.llm_client import chat

    for attempt in range(TARGET * 3):  # Allow 3x attempts to get TARGET valid pairs
        if len(pairs) >= TARGET:
            break

        # Sample 2 distinct documents
        doc_a, doc_b = random.sample(doc_ids, 2)

        # Sample one chunk from each
        chunk_a_id, chunk_a_text = random.choice(chunks_by_doc[doc_a])
        chunk_b_id, chunk_b_text = random.choice(chunks_by_doc[doc_b])

        # Skip if we've already used this pair
        pair_key = tuple(sorted([chunk_a_id, chunk_b_id]))
        if pair_key in used_pairs:
            continue

        # Ask LLM to create a question requiring both
        system = (
            "You are a technical question writer. Given TWO passages from different documents, "
            "write ONE question that requires information from BOTH to answer fully. "
            "The question should be open-ended, specific, and clearly written. "
            "Output only the question, no preamble, no numbering."
        )
        prompt = f"Passage 1 (from document A):\n{chunk_a_text}\n\nPassage 2 (from document B):\n{chunk_b_text}"

        try:
            question = chat(prompt, system=system).strip()

            # Filter quality: non-empty, ends with ?, and not too short
            if (
                question
                and question.endswith("?")
                and len(question) > MIN_QUESTION_LEN
            ):
                pairs.append({
                    "query": question,
                    "relevant_chunk_ids": [chunk_a_id, chunk_b_id],
                    "source": "multi_topic"
                })
                used_pairs.add(pair_key)
                print(f"  [{len(pairs)}] {question[:70]}...")

        except Exception as e:
            print(f"  LLM error: {e}")

    conn.close()

    # ── Save and report ──────────────────────────────────────────────────
    if pairs:
        OUT_PATH.write_text(json.dumps(pairs, indent=2, ensure_ascii=False))
        print(f"\nGenerated {len(pairs)} multi-topic eval pairs")
        if len(pairs) < TARGET:
            print(f"Warning: Fewer than {TARGET} pairs generated.")
        print(f"Saved to {OUT_PATH}")
    else:
        print("Error: No valid questions generated. Check LLM output quality.")


if __name__ == "__main__":
    main()
