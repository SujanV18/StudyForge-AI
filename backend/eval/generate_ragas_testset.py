# backend/eval/generate_ragas_testset.py
"""
Generate a RAGAS testset from uploaded PDFs.
Run from backend/: python -m eval.generate_ragas_testset

Reads PDFs from ./data/uploads/, generates synthetic (question, ground_truth) pairs,
saves to ./eval/results/ragas_testset.csv.
"""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Load .env file before any API calls
load_dotenv()

# ── Path setup ─────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))

from ragas.testset import TestsetGenerator
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_community.document_loaders import PyMuPDFLoader

OUT_PATH = Path("./eval/results/ragas_testset.csv")
UPLOADS_DIR = Path(os.getenv("DATA_DIR", "./data")) / "uploads"
TESTSET_SIZE = 40

def main():
    if OUT_PATH.exists():
        print(f"Testset already exists at {OUT_PATH}. Delete it to regenerate.")
        return

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Find all PDFs in uploads dir
    pdfs = list(UPLOADS_DIR.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {UPLOADS_DIR}. Upload documents first.")
        return
    print(f"Found {len(pdfs)} PDF(s). Loading...")

    # Load with PyMuPDF (same parser as your ingest pipeline)
    docs = []
    for pdf_path in pdfs:
        loader = PyMuPDFLoader(str(pdf_path))
        docs.extend(loader.load())
    print(f"Loaded {len(docs)} pages total.")

    # # Use local Qwen3-8B for generation
    # llm = LangchainLLMWrapper(ChatOllama(model="qwen3:8b", base_url="http://localhost:11434"))
    llm = LangchainLLMWrapper(ChatGroq(model="llama-3.3-70b-versatile", api_key=os.getenv("GROQ_API_KEY")))
    embeddings = LangchainEmbeddingsWrapper(OllamaEmbeddings(model="qwen3-embedding", base_url="http://localhost:11434"))

    generator = TestsetGenerator(llm=llm, embedding_model=embeddings)

    print(f"Generating {TESTSET_SIZE} test cases... (this will take a while)")
    testset = generator.generate_with_langchain_docs(docs, testset_size=TESTSET_SIZE)

    df = testset.to_pandas()
    df.to_csv(OUT_PATH, index=False)
    print(f"Testset saved to {OUT_PATH} ({len(df)} rows)")
    print(df[["user_input", "reference"]].head(3).to_string())

if __name__ == "__main__":
    main()