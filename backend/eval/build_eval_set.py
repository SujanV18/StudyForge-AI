"""
Build evaluation set: 30 ground-truth (query, chunk_id) pairs.

Run from backend/: python -m eval.build_eval_set
"""
import sqlite3
import json
import random
from pathlib import Path

DB_PATH = Path("./data/quiz.db")
OUT_PATH = Path("./eval/results/eval_set.json")
TARGET = 30


def main():
    """Build eval set from questions table + synthetic generation."""
    if OUT_PATH.exists():
        print(f"eval_set.json already exists ({OUT_PATH}). Delete it to regenerate.")
        return

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    pairs = []
    seen_chunks = set()

    # ── Source A: Mine from questions table ──────────────────────────────────
    print("Mining existing questions...")
    rows = conn.execute(
        "SELECT question_text, source_chunk_ids FROM questions"
    ).fetchall()

    for question_text, source_chunk_ids_json in rows:
        if len(pairs) >= 20:
            break
        try:
            chunk_ids = json.loads(source_chunk_ids_json)
            chunk_id = chunk_ids[0]
        except (json.JSONDecodeError, IndexError):
            continue

        if chunk_id in seen_chunks:
            continue

        seen_chunks.add(chunk_id)
        pairs.append({
            "query": question_text,
            "relevant_chunk_id": chunk_id,
            "source": "generated_question"
        })

    print(f"Source A: {len(pairs)} pairs from questions table")

    # ── Source B: Synthetic generation if needed ─────────────────────────────
    if len(pairs) < TARGET:
        print(f"Generating {TARGET - len(pairs)} synthetic pairs...")
        from src.llm_client import chat

        all_chunks = conn.execute(
            "SELECT id, text FROM chunks"
        ).fetchall()

        available = [(cid, txt) for cid, txt in all_chunks if cid not in seen_chunks]
        random.shuffle(available)

        synthetic_count = 0
        for chunk_id, chunk_text in available:
            if len(pairs) >= TARGET:
                break

            system = (
                "You are an exam question writer. Given the passage below, write ONE clear, "
                "specific question that this passage directly answers. Output only the question, "
                "no preamble, no numbering."
            )
            try:
                q = chat(f"Passage: {chunk_text}", system=system).strip()
                if q:
                    pairs.append({
                        "query": q,
                        "relevant_chunk_id": chunk_id,
                        "source": "synthetic"
                    })
                    seen_chunks.add(chunk_id)
                    synthetic_count += 1
                    print(f"  Synthetic [{synthetic_count}] generated", end="\r")
            except Exception as e:
                print(f"  LLM error, skipping chunk: {e}")

        print(f"\nSource B: {synthetic_count} synthetic pairs")

    conn.close()

    # ── Save and report ──────────────────────────────────────────────────────
    OUT_PATH.write_text(json.dumps(pairs, indent=2, ensure_ascii=False))
    a = sum(1 for p in pairs if p["source"] == "generated_question")
    b = sum(1 for p in pairs if p["source"] == "synthetic")
    print(f"\nBuilt eval set: {a} from questions, {b} synthetic — {len(pairs)} total")
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
