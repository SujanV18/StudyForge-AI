from pydantic import Field
from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    # ── LLM ───────────────────────────────────────────────────────────────
    llm_provider: str = "ollama"          # "ollama" | "groq"
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "qwen3:8b"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # ── Embeddings ────────────────────────────────────────────────────────
    embedding_provider: str = "ollama"    # "ollama" | "sentence_transformers"
    embedding_model: str = "qwen3-embedding"
    st_embedding_model: str = "BAAI/bge-small-en-v1.5"

    # ── Chunking ──────────────────────────────────────────────────────────
    chunk_size: int = 1200
    chunk_overlap: int = 480

    # ── Quiz ──────────────────────────────────────────────────────────────
    max_questions: int = 20
    question_revision_limit: int = Field(default=2, ge=0, le=5)

    # ── A2A Accuracy Reviewer ────────────────────────────────────────────
    a2a_reviewer_url: str = "http://127.0.0.1:9999"
    a2a_reviewer_public_url: str = "http://127.0.0.1:9999/"
    a2a_reviewer_host: str = "127.0.0.1"
    a2a_reviewer_port: int = 9999
    a2a_reviewer_api_key: str = ""
    a2a_reviewer_timeout_seconds: float = 45.0

    # ── Feature flags ─────────────────────────────────────────────────────
    enable_hyde: bool = False
    enable_rrf: bool = False
    enable_cross_encoder: bool = False

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

@lru_cache()
def get_settings():
    return Settings()
