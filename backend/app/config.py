"""Application settings, read from environment variables / .env.

Never hard-code secrets: everything sensitive comes from the environment.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # --- core ---
    app_env: str = "dev"
    database_url: str = "postgresql+psycopg://am:am@localhost:5432/am_pitch"
    storage_dir: Path = REPO_ROOT / "data" / "storage"
    prompts_dir: Path = REPO_ROOT / "prompts"

    # --- auth ---
    jwt_secret: str = "change-me-in-env"
    jwt_expire_minutes: int = 60 * 12
    cookie_secure: bool = False
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "admin123"

    # --- LLM ---
    # provider: "anthropic" (real API) or "fake" (offline, deterministic; used in tests/demo without a key)
    llm_provider: str = "anthropic"
    llm_model_strong: str = "claude-opus-5-5"   # research, solution tailoring, script writing, KB answers
    llm_model_fast: str = "claude-haiku-5-5"    # tagging, classification, summarisation
    llm_effort_strong: str = "high"
    llm_effort_fast: str = "low"
    llm_timeout_seconds: float = 300.0

    # --- embeddings ---
    # provider: "tei" (HuggingFace text-embeddings-inference running bge-m3 locally) or "hash" (offline fallback)
    embeddings_provider: str = "tei"
    embeddings_url: str = "http://localhost:8081"
    embeddings_dim: int = 1024
    embeddings_batch_size: int = 16

    # --- ingestion ---
    chunk_target_chars: int = 1200
    chunk_overlap_chars: int = 200
    max_upload_mb: int = 50
    render_slide_thumbnails: bool = True   # needs LibreOffice (soffice) for PPTX

    # --- worker ---
    worker_poll_seconds: float = 1.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
