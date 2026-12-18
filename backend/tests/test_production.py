"""Go-live hardening: own password change, failed-login throttle, production start-up checks."""
import subprocess
import sys

from tests.conftest import login, make_user
from app.models import Role


def test_user_changes_own_password(client):
    make_user("am@test.local", Role.am)
    login(client, "am@test.local")
    r = client.post("/api/auth/password", json={"current_password": "wrong-pass", "new_password": "new-password-1"})
    assert r.status_code == 400
    assert client.post("/api/auth/password", json={"current_password": "password-123", "new_password": "short"}).status_code == 422
    r = client.post("/api/auth/password", json={"current_password": "password-123", "new_password": "new-password-1"})
    assert r.status_code == 204
    assert client.post("/api/auth/login", json={"email": "am@test.local", "password": "password-123"}).status_code == 401
    login(client, "am@test.local", "new-password-1")


def test_failed_logins_are_throttled(client):
    make_user("am@test.local", Role.am)
    for _ in range(8):
        assert client.post("/api/auth/login", json={"email": "am@test.local", "password": "guess-guess"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "AM@test.local", "password": "password-123"})
    assert r.status_code == 429 and "15 minutes" in r.json()["detail"]


def _start(env: dict) -> subprocess.CompletedProcess:
    import os

    return subprocess.run([sys.executable, "-c", "import app.main"], capture_output=True, text=True,
                          env={**os.environ, **env}, cwd=str(__import__("pathlib").Path(__file__).parents[1]))


def test_production_refuses_unsafe_defaults():
    strong = "x" * 40
    r = _start({"APP_ENV": "production", "JWT_SECRET": "short"})
    assert r.returncode != 0 and "JWT_SECRET" in r.stderr
    r = _start({"APP_ENV": "production", "JWT_SECRET": strong, "BOOTSTRAP_ADMIN_PASSWORD": "admin123"})
    assert r.returncode != 0 and "BOOTSTRAP_ADMIN_PASSWORD" in r.stderr
    code = "import app.main as m; print(m.app.docs_url, m.app.openapi_url)"
    import os
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(__import__("pathlib").Path(__file__).parents[1]),
                       env={**os.environ, "APP_ENV": "production", "JWT_SECRET": strong, "BOOTSTRAP_ADMIN_PASSWORD": "a-strong-one-123"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("None None")


def test_import_glossary_command_adds_no_demo_data(db):
    from sqlalchemy import func, select

    from app.cli import main
    from app.models import GlossaryTerm, Toolkit, User

    main(["import-glossary"])
    main(["import-glossary"])  # idempotent
    assert db.scalar(select(func.count(GlossaryTerm.id))) > 10
    assert db.scalar(select(func.count(User.id))) == 0 and db.scalar(select(func.count(Toolkit.id))) == 0
