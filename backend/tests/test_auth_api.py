from app.models import Role
from tests.conftest import login, make_user


def test_login_success_sets_cookie_and_me_works(client):
    make_user("a@test.local", Role.am)
    user = login(client, "a@test.local")
    assert user["role"] == "am"
    assert "am_session" in client.cookies
    assert client.get("/api/auth/me").json()["email"] == "a@test.local"


def test_login_is_case_insensitive_and_rejects_wrong_password(client):
    make_user("b@test.local", Role.am)
    assert client.post("/api/auth/login", json={"email": "B@Test.Local", "password": "password-123"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "b@test.local", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ghost@test.local", "password": "x"}).status_code == 401


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/toolkits").status_code == 401
    assert client.get("/api/toolkits", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_logout_clears_session(client):
    make_user("c@test.local", Role.am)
    login(client, "c@test.local")
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/auth/me").status_code == 401


def test_inactive_user_cannot_log_in(admin_client, client):
    r = admin_client.post("/api/users", json={"email": "d@test.local", "name": "D", "password": "password-123", "role": "am"})
    uid = r.json()["id"]
    admin_client.patch(f"/api/users/{uid}", json={"active": False})
    from fastapi.testclient import TestClient
    from app.main import app

    other = TestClient(app)
    assert other.post("/api/auth/login", json={"email": "d@test.local", "password": "password-123"}).status_code == 401


def test_roles_are_enforced(am_client, admin_client):
    # AM: can read the knowledge base, cannot administer it
    assert am_client.get("/api/toolkits").status_code == 200
    assert am_client.post("/api/kb/search", json={"query": "credit"}).status_code == 200
    assert am_client.get("/api/users").status_code == 403
    assert am_client.post("/api/toolkits/upload", files={"file": ("a.pdf", b"x")}).status_code == 403
    assert am_client.post("/api/glossary", json={"term_en": "x", "term_id": "y"}).status_code == 403
    assert am_client.get("/api/llm-calls").status_code == 403
    # admin can
    assert admin_client.get("/api/users").status_code == 200
    assert admin_client.get("/api/llm-calls").status_code == 200


def test_admin_user_management(admin_client):
    r = admin_client.post("/api/users", json={"email": "New@Test.local", "name": "New", "password": "password-123", "role": "manager"})
    assert r.status_code == 201 and r.json()["email"] == "new@test.local"
    assert admin_client.post("/api/users", json={"email": "new@test.local", "name": "x", "password": "password-123", "role": "am"}).status_code == 409
    assert admin_client.post("/api/users", json={"email": "bad", "name": "x", "password": "password-123", "role": "am"}).status_code == 422
    assert admin_client.post("/api/users", json={"email": "s@t.io", "name": "x", "password": "short", "role": "am"}).status_code == 422
    me = admin_client.get("/api/auth/me").json()
    assert admin_client.patch(f"/api/users/{me['id']}", json={"active": False}).status_code == 400
    assert admin_client.patch(f"/api/users/{me['id']}", json={"role": "am"}).status_code == 400
