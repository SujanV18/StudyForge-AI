# backend/eval/run_ragas_eval.py
"""
Run RAGAS end-to-end evaluation on the study chat pipeline.
Run from backend/: python -m eval.run_ragas_eval

Reads: ./eval/results/ragas_testset.csv
Writes: ./eval/results/ragas_report_<timestamp>.md
         ./eval/results/ragas_scores_<timestamp>.csv

Uses Groq as the judge LLM (set GROQ_API_KEY in env).
Uses your actual retrieve + LLM pipeline, so env flags (ENABLE_HYDE etc.) apply.
"""
import sys
import sqlite3
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Load .env file before any API calls
load_dotenv()

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd

from main import get_study_chunks_helper
from src.llm_client import chat
from database import DB_PATH

TESTSET_PATH = Path("./eval/results/ragas_testset.csv")
TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
SCORES_OUT = Path(f"./eval/results/ragas_scores_{TIMESTAMP}.csv")
REPORT_OUT = Path(f"./eval/results/ragas_report_{TIMESTAMP}.md")

# ── Resolve document_ids from SQLite ─────────────────────────────────────────
def get_all_document_ids() -> list[str]:
    conn = sqlite3.connect(str(DB_PATH))
    rows = conn.execute("SELECT id FROM documents").fetchall()
    conn.close()
    return [r[0] for r in rows]

# ── Build LLM response from retrieved context ─────────────────────────────────
_EVAL_SYSTEM = (
    "You are a study assistant. Answer the question using ONLY the source excerpts provided. "
    "Be concise and factual. If the answer is not in the excerpts, say so."
)

def run_pipeline(query: str, doc_ids: list[str]) -> tuple[str, list[str]]:
    """Run retrieve + generate. Returns (response_text, [context_strings])."""
    chunks = get_study_chunks_helper(query, doc_ids)
    context_texts = [c["text"] for c in chunks]
    if not context_texts:
        return "I couldn't find relevant information in the documents.", []

    context_block = "\n\n---\n\n".join(
        f"[c{i}]\n{text}" for i, text in enumerate(context_texts)
    )
    prompt = f"Source excerpts:\n{context_block}\n\nQuestion: {query}"
    response = chat(prompt, system=_EVAL_SYSTEM)
    return response, context_texts

def main():
    if not TESTSET_PATH.exists():
        print(f"Testset not found at {TESTSET_PATH}. Run generate_ragas_testset.py first.")
        return

    df = pd.read_csv(TESTSET_PATH)
    print(f"Loaded {len(df)} test cases.")

    doc_ids = get_all_document_ids()
    if not doc_ids:
        print("No documents in DB. Upload documents first.")
        return
    print(f"Using {len(doc_ids)} document(s) for retrieval.")

    # ── Run pipeline on each test case ────────────────────────────────────
    rows = []
    for i, row in df.iterrows():
        query = row["user_input"]
        reference = row["reference"]
        print(f"[{i+1}/{len(df)}] {query[:60]}...")

        try:
            response, contexts = run_pipeline(query, doc_ids)
        except Exception as e:
            print(f"  ERROR: {e}")
            continue

        rows.append({
            "user_input": query,
            "retrieved_contexts": " ||| ".join(contexts),  # join for CSV readability
            "response": response,
            "reference": reference,
        })

    out = pd.DataFrame(rows)
    out.to_csv("eval/results/ragas_pipeline_outputs.csv", index=False)
    print(f"\nSaved {len(out)} rows to eval/results/ragas_pipeline_outputs.csv")
    print("\n" + out.to_string())

if __name__ == "__main__":
    main()