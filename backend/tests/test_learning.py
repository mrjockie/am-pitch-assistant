"""Phase 5: win/loss tagging, output ratings, lessons fed into later pitches, usage events, dashboard, access."""
import csv
import io

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Role, UsageEvent
from app.services.llm.client import LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.services.llm.prompts import load_prompt
from app.worker.queue import run_pending
from tests.conftest import login, make_user
from tests.test_pitch import _confirmed, _generate


def _outcome(client, pid, **body):
    return client.put(f"/api/projects/{pid}/outcome", json=body)


def test_outcome_rules_and_products_frozen(kb, am_client):
    draft = am_client.post("/api/projects", json={"client_name": "PT Contoh", "start_research": False}).json()
    r = _outcome(am_client, draft["id"], outcome="won")
    assert r.status_code == 422 and "Confirm" in r.json()["detail"]

    p = _confirmed(am_client)
    assert _outcome(am_client, p["id"], outcome="lost").status_code == 422  # reason required
    assert _outcome(am_client, p["id"], outcome="lost", reason="gossip").status_code == 422
    r = _outcome(am_client, p["id"], outcome="pitched")
    assert r.status_code == 200 and r.json()["pitched_at"] and r.json()["outcome_at"] is None
    r = _outcome(am_client, p["id"], outcome="won", reason="product_fit", deal_value_idr=3_500_000_000,
                 competitor="Operator B", note="Signed PoC")
    out = r.json()
    assert out["outcome"] == "won" and out["deal_value_idr"] == 3_500_000_000 and out["outcome_at"]
    assert "TelcoScore" in out["outcome_products"] and out["outcome_competitor"] == "Operator B"
    listed = next(x for x in am_client.get("/api/projects").json() if x["id"] == p["id"])
    assert listed["outcome"] == "won" and "outcome_competitor" not in listed  # internal detail only on the detail view
    r = _outcome(am_client, p["id"], outcome="open")
    assert r.json()["outcome_products"] is None and r.json()["outcome_reason"] is None


def test_ratings_carry_prompt_versions(kb, am_client):
    p = _confirmed(am_client)
    assert am_client.post(f"/api/projects/{p['id']}/feedback", json={"target": "deck", "rating": 1}).status_code == 409
    r = am_client.post(f"/api/projects/{p['id']}/feedback", json={"target": "research", "rating": 1})
    assert r.status_code == 201 and r.json()["prompt_versions"]["problem_statements"] == load_prompt("problem_statements").version
    d = _generate(am_client, p["id"])
    r = am_client.post(f"/api/projects/{p['id']}/feedback",
                       json={"target": "script", "rating": -1, "comment": "Too technical for a CRO", "draft_id": d["id"]})
    assert r.json()["prompt_versions"] == {"pitch_script": "1.1.0"} and r.json()["draft_id"] == d["id"]
    assert am_client.post(f"/api/projects/{p['id']}/feedback", json={"target": "deck", "rating": 5}).status_code == 422
    assert len(am_client.get(f"/api/projects/{p['id']}/feedback").json()) == 2


def test_outcomes_and_ratings_become_lessons_without_leaks(kb, am_client):
    fake = FakeProvider()
    set_llm(LLMClient(fake))
    first = _confirmed(am_client, industry="Multifinance")
    _generate(am_client, first["id"])
    am_client.post(f"/api/projects/{first['id']}/feedback",
                   json={"target": "deck", "rating": -1, "comment": "Operator B is cheaper; slides too long for a CRO"})
    _outcome(am_client, first["id"], outcome="lost", reason="price", competitor="Operator B",
             note="Lost to Operator B at Rp 2 miliar")

    second = _confirmed(am_client, client_name="PT Sejahtera Multifinance", industry="multifinance")
    fake.calls.clear()
    _generate(am_client, second["id"])
    sol = next(c for c in fake.calls if c["prompt"] == "integrated_solution")["variables"]["lessons"]
    assert "lost on price / commercial terms" in sol and "PoC" in sol
    assert "slides too long for a CRO" in sol
    assert "Operator B" not in sol and "Rp 2 miliar" not in sol  # free-text notes and competitors never reused
    assert next(c for c in fake.calls if c["prompt"] == "pitch_script")["variables"]["lessons"] == sol

    # a client in another industry gets no lessons
    third = _confirmed(am_client, client_name="PT Lain Sekali", industry="Retail")
    fake.calls.clear()
    _generate(am_client, third["id"])
    assert next(c for c in fake.calls if c["prompt"] == "deck_content")["variables"]["lessons"] == "(no lessons yet)"


def test_usage_events_hold_no_content(kb, am_client):
    p = _confirmed(am_client)
    d = _generate(am_client, p["id"])
    am_client.get(f"/api/projects/{p['id']}/drafts/{d['id']}/download/pdf")
    am_client.post("/api/kb/ask", json={"query": "What does VeriFi check?"})
    with SessionLocal() as db:
        events = db.scalars(select(UsageEvent)).all()
    names = {e.event for e in events}
    assert {"login", "project_created", "research_started", "project_confirmed", "pitch_generated",
            "pitch_downloaded", "kb_question"} <= names
    dl = next(e for e in events if e.event == "pitch_downloaded")
    assert dl.meta == {"format": "pdf", "language": "id"}
    assert all("Maju" not in str(e.meta) and "VeriFi" not in str(e.meta) for e in events)


def test_dashboard_figures_and_scope(kb, client, am_client):
    won = _confirmed(am_client, industry="Multifinance")
    _generate(am_client, won["id"])
    _outcome(am_client, won["id"], outcome="won", reason="product_fit", deal_value_idr=1_000_000_000)
    lost = _confirmed(am_client, client_name="PT Dua", industry="Multifinance")
    _outcome(am_client, lost["id"], outcome="lost", reason="price", deal_value_idr=400_000_000)
    am_client.post("/api/projects", json={"client_name": "PT Tiga", "start_research": False})

    o = am_client.get("/api/analytics/overview?days=30").json()
    assert o["scope"] == "am" and "owners" not in o
    f = {x["stage"]: x["count"] for x in o["funnel"]}
    assert f == {"Created": 3, "Researched": 2, "Confirmed": 2, "Pitch generated": 1, "Pitched": 2, "Won": 1}
    assert o["outcomes"]["win_rate"] == 0.5 and o["outcomes"]["won_value_idr"] == 1_000_000_000
    ts = next(r for r in o["per_product"] if r["product"] == "TelcoScore")
    assert ts["proposed"] == 2 and ts["won"] == 1 and ts["lost"] == 1 and ts["win_rate"] == 0.5
    assert o["loss_reasons"] == [{"reason": "price", "label": "Price / commercial terms", "count": 1}]
    assert o["per_am"][0]["won"] == 1 and o["per_am"][0]["pitches"] == 1
    assert sum(w["actions"] for w in o["usage"]["weeks"]) > 0 and o["usage"]["weeks"][-1]["active_users"] == 1

    # another AM sees only their own (empty) figures, even when asking for someone else's
    make_user("am2@test.local", Role.am)
    login(client, "am2@test.local")
    me = client.get(f"/api/analytics/overview?owner_id={won['owner_id']}").json()
    assert me["funnel"][0]["count"] == 0
    # managers see everyone, can filter by AM, and export CSV
    make_user("mgr@test.local", Role.manager)
    login(client, "mgr@test.local")
    allv = client.get("/api/analytics/overview?days=30").json()
    assert allv["scope"] == "all" and allv["funnel"][0]["count"] == 3 and len(allv["owners"]) == 2
    one = client.get(f"/api/analytics/overview?days=30&owner_id={won['owner_id']}").json()
    assert one["funnel"][0]["count"] == 3
    rows = list(csv.DictReader(io.StringIO(client.get("/api/analytics/projects.csv").text)))
    assert len(rows) == 3 and {r["outcome"] for r in rows} == {"won", "lost", "open"}
    assert client.get("/api/analytics/prompts").status_code == 403
    assert client.get("/api/analytics/overview?days=1").status_code == 422


def test_gap_problems_reported_for_product_team(kb, am_client):
    p = am_client.post("/api/projects", json={"client_name": "PT Maju Bersama Finance",
                                               "known_problems": ["We need a new core banking ledger"]}).json()
    run_pending()
    p = am_client.get(f"/api/projects/{p['id']}").json()
    for prob in p["problems"]:
        am_client.patch(f"/api/projects/{p['id']}/problems/{prob['id']}", json={"decision": "relevant"})
    gap = next(x for x in p["problems"] if "ledger" in x["statement"])
    for m in gap["mappings"]:
        am_client.patch(f"/api/projects/{p['id']}/mappings/{m['id']}", json={"selected": False})
    assert am_client.post(f"/api/projects/{p['id']}/confirm").status_code == 200
    o = am_client.get("/api/analytics/overview").json()
    assert any("ledger" in g["statement"] for g in o["gaps"]["items"])


def test_prompt_quality_for_admin(kb, admin_client):
    p = _confirmed(admin_client)
    _generate(admin_client, p["id"])
    admin_client.post(f"/api/projects/{p['id']}/feedback", json={"target": "solution", "rating": -1, "comment": "Too generic"})
    admin_client.post(f"/api/projects/{p['id']}/feedback", json={"target": "solution", "rating": 1})
    rows = admin_client.get("/api/analytics/prompts").json()
    sol = next(r for r in rows if r["prompt"] == "integrated_solution" and r["version"] == "1.1.0")
    assert sol["up"] == 1 and sol["down"] == 1 and sol["satisfaction"] == 0.5 and sol["comments"] == ["Too generic"]
    assert sol["calls"] >= 1 and sol["error_rate"] == 0


def test_demo_history_seed_feeds_the_dashboard(kb, admin_client):
    from app.cli import DEMO_HISTORY, DEMO_USERS, _upsert_user, seed_history

    with SessionLocal() as db:
        for email, name, role, pw in DEMO_USERS:
            _upsert_user(db, email, name, role, pw)
        db.commit()
        seed_history(db)
        seed_history(db)  # idempotent
    o = admin_client.get("/api/analytics/overview?days=180").json()
    assert o["funnel"][0]["count"] == len(DEMO_HISTORY)
    assert o["outcomes"]["won"] == 3 and o["outcomes"]["lost"] == 3 and o["gaps"]["count"] == 2
    assert {r["name"] for r in o["per_am"]} == {"Andi Pratama (AM)", "Budi Santoso (AM)"}
