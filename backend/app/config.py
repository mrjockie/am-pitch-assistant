"""Application settings, read from environment variables / .env.

Never hard-code secrets: everything sensitive comes from the environment.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


DEFAULT_RADAR_DOMAINS = (
    "go.id,inaproc.id,lkpp.go.id,ojk.go.id,bi.go.id,bps.go.id,idx.co.id,kontan.co.id,bisnis.com,"
    "cnbcindonesia.com,katadata.co.id,antaranews.com,kompas.com,tempo.co,thejakartapost.com,dealstreetasia.com"
)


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
    scheduler_interval_seconds: float = 60.0   # how often the worker checks for due radar searches

    # --- opportunity radar (Phase 4) ---
    # connectors to run for every search, comma separated: web_search (Claude web search, restricted to the
    # domains below) and feeds (RSS/Atom feeds listed in RADAR_FEEDS, e.g. LPSE/procurement or news feeds)
    # An empty value means "use the default" (never "no restriction"), so an empty env var cannot open the search.
    radar_connectors: str = ""
    radar_allowed_domains: str = ""
    radar_feeds: str = ""            # comma separated RSS/Atom URLs; empty = feeds connector does nothing
    radar_max_searches: int = 8      # web-search calls per run
    radar_feed_timeout_seconds: float = 20.0

    @property
    def radar_domains(self) -> list[str]:
        raw = self.radar_allowed_domains.strip() or DEFAULT_RADAR_DOMAINS
        return [d.strip().lower() for d in raw.split(",") if d.strip()]

    @property
    def radar_feed_urls(self) -> list[str]:
        return [u.strip() for u in self.radar_feeds.split(",") if u.strip()]

    @property
    def radar_connector_names(self) -> list[str]:
        raw = self.radar_connectors.strip() or "web_search,feeds"
        return [c.strip() for c in raw.split(",") if c.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
