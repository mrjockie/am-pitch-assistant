"""Test setup: a separate Postgres database, offline LLM + embeddings, temporary file storage.

Requires a running Postgres with pgvector. TEST_DATABASE_URL defaults to the local dev server
(docker compose exposes it on localhost:5432).
"""
import os
import tempfile
from pathlib import Path

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://am:am@localhost:5432/am_pitch_test")
_STORAGE = tempfile.mkdtemp(prefix="am-test-storage-")
os.environ.update(
    DATABASE_URL=TEST_DB,
    LLM_PROVIDER="fake",
    EMBEDDINGS_PROVIDER="hash",
    STORAGE_DIR=_STORAGE,
    RENDER_SLIDE_THUMBNAILS="false",
    JWT_SECRET="test-secret-test-secret-test-secret-0123",
    BOOTSTRAP_ADMIN_EMAIL="admin@test.local",
    BOOTSTRAP_ADMIN_PASSWORD="admin-pass-123",
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, get_engine, reset_engine  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services.embeddings import set_embedder  # noqa: E402
from app.services.llm.client import set_llm  # noqa: E402
from app.services.ingest.pipeline import create_upload  # noqa: E402
from app.worker.queue import run_pending  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
SEED = BACKEND.parent / "seed" / "toolkits"
TABLES = ["output_feedback", "usage_events", "notifications", "radar_signals", "radar_searches", "pitch_drafts", "client_feedback", "project_snapshots", "solution_mappings", "problem_statements", "research_sources", "pitch_projects", "llm_calls", "jobs", "slide_assets", "chunks", "toolkit_versions", "toolkits", "glossary_terms", "deck_templates", "users"]


@pytest.fixture(scope="session", autouse=True)
def _database():
    get_settings.cache_clear()
    reset_engine()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def _clean():
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    from app.api.auth import reset_throttle

    reset_throttle()
    set_llm(None)
    set_embedder(None)
    yield
    set_llm(None)
    set_embedder(None)


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def make_user(email: str, role: Role, password: str = "password-123") -> User:
    with SessionLocal() as s:
        u = User(email=email, name=email.split("@")[0], role=role, password_hash=hash_password(password))
        s.add(u)
        s.commit()
        return u


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app)


def login(client: TestClient, email: str, password: str = "password-123") -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def admin_client(client):
    make_user("admin@test.local", Role.admin)
    login(client, "admin@test.local")
    return client


@pytest.fixture
def am_client():
    from app.main import app

    make_user("am@test.local", Role.am)
    c = TestClient(app)
    login(c, "am@test.local")
    return c


def seed_file(name: str) -> bytes:
    return (SEED / name).read_bytes()


@pytest.fixture
def kb():
    """Ingest the five seed toolkits."""
    from app.cli import import_seed_glossary

    ids = {}
    with SessionLocal() as db:
        import_seed_glossary(db)
        for name, product in [
            ("TelcoScore_Sales_Toolkit_v2.1.pdf", "TelcoScore"),
            ("TelcoScore_Commercial_Model.xlsx", "TelcoScore Commercial Model"),
            ("LokaSight_Sales_Toolkit_2026.pptx", "LokaSight"),
            ("VeriFi_Identity_Toolkit.docx", "VeriFi Identity"),
            ("SMSBank_Connect_Toolkit_2026.pdf", "SMSBank Connect"),
        ]:
            t, v, _ = create_upload(db, filename=name, data=seed_file(name), uploaded_by=None, product_name=product)
            ids[product] = (t.id, v.id)
    run_pending()
    return ids
