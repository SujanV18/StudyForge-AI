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

    # ── n8n orchestration and teacher review ────────────────────────────────
    n8n_generation_webhook_url: str = ""
    n8n_finalization_webhook_url: str = ""
    n8n_webhook_token: str = ""
    studyforge_service_token: str = ""
    n8n_request_timeout_seconds: float = Field(default=12.0, ge=1, le=60)
    generation_lease_seconds: int = Field(default=3600, ge=60, le=86400)
    teacher_username: str = ""
    teacher_password_hash: str = ""
    teacher_session_secret: str = ""
    teacher_session_hours: int = Field(default=8, ge=1, le=72)
    teacher_cookie_secure: bool = False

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
