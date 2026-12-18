"""Phase 4: opportunity radar — scoring, grounding validation, connectors, runs, alerts, scheduler, access."""
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Job, Notification, PitchProject, RadarSearch, RadarSignal, Role
from app.services.llm.client import AnthropicProvider, CallContext, LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.services.llm.prompts import load_prompt
from app.services.llm.schemas import SignalDraft
from app.services.radar import connectors as conn_mod
from app.services.radar.connectors import ConnectorResult, FeedConnector, item_matches, parse_feed
from app.services.radar.run import enqueue_due_searches, url_hash, validate_signals
from app.services.radar.scoring import score_signal
from app.worker.queue import run_pending
from tests.conftest import login, make_user

TODAY = date(2026, 12, 18)


# ------------------------------------------------------------------ scoring (pure)
def test_score_components_and_bounds():
    strong = [{"product_name": "TelcoScore", "fit": "strong"}]
    total, b = score_signal("tender", strong, TODAY - timedelta(days=5), TODAY + timedelta(days=10), TODAY)
    assert total == 100 and b["fit"]["points"] == 55 and b["deadline"]["note"] == "10 days left"

    total, b = score_signal("news", [{"product_name": "X", "fit": "partial"}], TODAY - timedelta(days=60), None, TODAY)
    assert (b["fit"]["points"], b["type"]["points"], b["recency"]["points"], b["deadline"]["points"]) == (33, 10, 9, 5)
    assert total == 57

    total, b = score_signal("hiring", [], None, None, TODAY)
    assert b["fit"]["note"] == "no matching product in the knowledge base"
    assert total == 0 + 8 + 6 + 5

    total, b = score_signal("tender", strong, TODAY - timedelta(days=400), TODAY - timedelta(days=1), TODAY)
    assert b["closed"] is True and b["deadline"]["points"] == 0 and b["recency"]["points"] == 0
    assert total == 75


def test_url_hash_ignores_scheme_www_slash_and_fragment():
    assert url_hash("https://www.Example.com/a/") == url_hash("http://example.com/a#top")
    assert url_hash("https://example.com/a") != url_hash("https://example.com/b")


# ------------------------------------------------------------------ validation (pure)
def _search(**kw):
    base = dict(mode="client", client_name="PT Contoh", signal_types=[], keywords=None, industry=None)
    return SimpleNamespace(**{**base, **kw})


def _result():
    notes = ("SIGNAL: tender | PT Contoh | RFP scoring | Needs scoring | published 2026-12-01 | deadline 2027-01-10 "
             "| value Rp 3,5 miliar [S1]\nSIGNAL: news | PT Contoh | Fraud news | Fraud up | published unknown [S2]")
    return ConnectorResult("web_search", notes, [
        {"sid": "S1", "url": "https://example.com/rfp", "title": "RFP", "page_age": "2026-12-01"},
        {"sid": "S2", "url": "https://example.com/news", "title": "News", "page_age": "2026-11-20"},
    ])


def _draft(**kw):
    base = dict(source_ids=["S1"], signal_type="tender", organization=None, title="RFP scoring", summary="Needs scoring",
                published_date="2026-12-01", deadline="2027-01-10", value="Rp 3,5 miliar")
    return SignalDraft(**{**base, **kw})


def test_signal_without_a_real_source_is_dropped():
    found, warns = validate_signals([_draft(source_ids=["S9"]), _draft(source_ids=[])], _result(), _search(), TODAY)
    assert found == [] and len(warns) == 2 and "no valid source" in warns[0]


def test_figures_must_appear_in_the_cited_source_text():
    ok, warns = validate_signals([_draft()], _result(), _search(), TODAY)
    assert ok[0].deadline == date(2027, 1, 10) and ok[0].value_text == "Rp 3,5 miliar" and not warns
    # the same figures cited only to S2 (whose text does not contain them) are blanked
    bad, warns = validate_signals([_draft(source_ids=["S2"], published_date=None, deadline="2027-01-10",
                                          value="Rp 9 miliar")],
                                  _result(), _search(), TODAY)
    assert bad[0].deadline is None and bad[0].value_text is None and len(warns) == 2
    # missing published date falls back to the page age; client mode fills the organisation
    assert bad[0].published_date == date(2026, 11, 20) and bad[0].organization == "PT Contoh"
    assert bad[0].url == "https://example.com/news"


def test_signal_type_is_normalised_and_filtered():
    found, _ = validate_signals([_draft(signal_type="Digital Initiative"), _draft(signal_type="rumour", source_ids=["S2"])],
                                _result(), _search(), TODAY)
    assert [f.signal_type for f in found] == ["digital_initiative", "news"]
    found, _ = validate_signals([_draft(), _draft(signal_type="news", source_ids=["S2"])], _result(),
                                _search(signal_types=["tender"]), TODAY)
    assert [f.signal_type for f in found] == ["tender"]


# ------------------------------------------------------------------ feeds connector
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>LPSE</title>
<item><title>Pengadaan layanan SMS OTP Bank Contoh</title><link>https://lpse.example.go.id/1</link>
<description>&lt;p&gt;Paket tender SMS OTP, pagu Rp 1,2 miliar&lt;/p&gt;</description><pubDate>Mon, 14 Dec 2026 08:00:00 +0700</pubDate></item>
<item><title>Pengadaan alat tulis kantor</title><link>https://lpse.example.go.id/2</link><description>ATK</description></item>
</channel></rss>"""
ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>News</title>
<entry><title>Bank Contoh expands fraud team</title><link href="https://news.example.com/x"/>
<summary>Fraud verification</summary><updated>2026-12-10T00:00:00Z</updated></entry></feed>"""


def test_parse_rss_and_atom():
    items = parse_feed(RSS) + parse_feed(ATOM)
    assert [i["url"] for i in items] == ["https://lpse.example.go.id/1", "https://lpse.example.go.id/2", "https://news.example.com/x"]
    assert items[0]["published"] == "2026-12-14" and "<p>" not in items[0]["summary"]
    assert items[2]["published"] == "2026-12-10"


def test_feed_connector_filters_by_search_and_survives_a_broken_feed(monkeypatch):
    monkeypatch.setattr(conn_mod, "get_settings", lambda: SimpleNamespace(
        radar_feed_urls=["https://feed/rss", "https://feed/atom", "https://feed/broken"], radar_feed_timeout_seconds=1))
    pages = {"https://feed/rss": RSS, "https://feed/atom": ATOM}

    def fetch(url):
        if url not in pages:
            raise ConnectionError("down")
        return pages[url]

    res = FeedConnector(fetch=fetch).collect(_search(mode="discovery", keywords="otp fraud"), TODAY, CallContext())
    assert [s["url"] for s in res.sources] == ["https://lpse.example.go.id/1", "https://news.example.com/x"]
    assert res.notes.splitlines()[0].endswith("[S1]") and "broken" in res.warnings[0]
    assert item_matches(_search(client_name="Bank Contoh"), {"title": "Bank Contoh expands", "summary": ""})
    assert not item_matches(_search(client_name="Bank Contoh"), {"title": "Contoh Retail", "summary": ""})


# ------------------------------------------------------------------ runs through the API
def _create(client, **body):
    r = client.post("/api/radar/searches", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _signals(client, sid, **params):
    r = client.get(f"/api/radar/searches/{sid}/signals", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_client_watch_finds_sourced_scored_signals_and_alerts(kb, am_client):
    fake = FakeProvider()
    set_llm(LLMClient(fake))
    s = _create(am_client, mode="client", client_name="Maju Bersama Finance", industry="Multifinance", alert_min_score=60)
    assert s["name"] == "Watch: Maju Bersama Finance" and s["job"]["status"] == "queued"
    assert s["next_run_at"] is not None  # weekly by default
    run_pending()

    sigs = _signals(am_client, s["id"])
    assert len(sigs) == 3
    assert [x["score"] for x in sigs] == sorted((x["score"] for x in sigs), reverse=True)
    top = sigs[0]
    assert top["signal_type"] == "tender" and top["url"].startswith("https://example.com/")
    assert top["deadline"] and top["value_text"] == "Rp 3,5 miliar" and not top["score_breakdown"]["closed"]
    assert any(p["product_name"] == "TelcoScore" and p["citations"] for p in top["products"])
    assert all(x["organization"] == "PT Maju Bersama Finance" for x in sigs)

    web = next(c for c in fake.calls if c.get("web"))
    assert web["prompt"] == "radar_search" and "go.id" in web["allowed_domains"]

    detail = am_client.get(f"/api/radar/searches/{s['id']}").json()
    assert detail["last_run_summary"]["new"] == 3 and detail["new_count"] == 3 and detail["job"]["status"] == "succeeded"
    alerts = detail["last_run_summary"]["alerts"]
    assert alerts >= 1
    notes = am_client.get("/api/notifications").json()
    assert len(notes) == 1 and notes[0]["link"] == f"/radar/{s['id']}" and "Maju Bersama" in notes[0]["body"]
    assert am_client.get("/api/notifications/unread-count").json() == {"count": 1}
    assert am_client.post("/api/notifications/read", json={}).json() == {"updated": 1}
    assert am_client.get("/api/notifications/unread-count").json() == {"count": 0}

    # a second run finds the same URLs: nothing new stored, no new alert
    assert am_client.post(f"/api/radar/searches/{s['id']}/run").status_code == 202
    run_pending()
    detail = am_client.get(f"/api/radar/searches/{s['id']}").json()
    assert detail["last_run_summary"]["new"] == 0 and detail["last_run_summary"]["duplicates"] == 3
    assert len(_signals(am_client, s["id"])) == 3 and len(am_client.get("/api/notifications").json()) == 1


def test_discovery_by_keywords_industry_and_type(kb, am_client):
    set_llm(LLMClient(FakeProvider()))
    s = _create(am_client, mode="discovery", keywords="fraud identity verification", schedule="off")
    assert s["next_run_at"] is None
    run_pending()
    sigs = _signals(am_client, s["id"])
    orgs = {x["organization"] for x in sigs}
    assert {"PT Kredit Kilat Indonesia", "PT Asuransi Prima Digital"} <= orgs
    assert any(p["product_name"] == "VeriFi Identity" for x in sigs for p in x["products"])

    t = _create(am_client, mode="discovery", industry="Banking", keywords="sms otp", signal_types=["tender"])
    run_pending()
    sigs = _signals(am_client, t["id"])
    assert [x["organization"] for x in sigs] == ["PT Bank Daerah Nusantara"]
    assert any(p["product_name"] == "SMSBank Connect" for p in sigs[0]["products"])


def test_invented_signal_never_reaches_the_list(kb, am_client):
    def extraction(v):
        return {"signals": [
            {"source_ids": ["S1"], "signal_type": "tender", "organization": "PT Maju Bersama Finance",
             "title": "Real RFP", "summary": "credit scoring", "published_date": None, "deadline": "2031-02-03",
             "value": "Rp 77 triliun"},
            {"source_ids": ["S42"], "signal_type": "tender", "organization": "PT Maju Bersama Finance",
             "title": "Invented mega tender", "summary": "x", "published_date": None, "deadline": None, "value": None},
        ]}
    set_llm(LLMClient(FakeProvider(overrides={"radar_signals": extraction})))
    s = _create(am_client, mode="client", client_name="PT Maju Bersama Finance")
    run_pending()
    sigs = _signals(am_client, s["id"])
    assert [x["title"] for x in sigs] == ["Real RFP"]
    assert sigs[0]["deadline"] is None and sigs[0]["value_text"] is None  # not in the source text
    warns = am_client.get(f"/api/radar/searches/{s['id']}").json()["last_run_summary"]["warnings"]
    assert any("Invented mega tender" in w for w in warns) and any("Deadline removed" in w for w in warns)


def test_feed_signals_run_end_to_end(kb, am_client, monkeypatch):
    monkeypatch.setattr(conn_mod, "get_settings", lambda: SimpleNamespace(
        radar_feed_urls=["https://feed/rss"], radar_feed_timeout_seconds=1))
    monkeypatch.setattr("app.services.radar.run.active_connectors", lambda: [FeedConnector(fetch=lambda u: RSS)])

    def extraction(v):
        assert "ITEM: Pengadaan layanan SMS OTP" in v["notes"] and "alat tulis" not in v["notes"]
        return {"signals": [{"source_ids": ["S1"], "signal_type": "tender", "organization": "Bank Contoh",
                             "title": "Bank Contoh tenders SMS OTP service", "summary": "SMS OTP notification tender",
                             "published_date": "2026-12-14", "deadline": None, "value": "Rp 1,2 miliar"}]}
    set_llm(LLMClient(FakeProvider(overrides={"radar_signals": extraction})))
    s = _create(am_client, mode="discovery", keywords="sms otp")
    run_pending()
    sigs = _signals(am_client, s["id"])
    assert len(sigs) == 1 and sigs[0]["connector"] == "feeds" and sigs[0]["value_text"] == "Rp 1,2 miliar"
    assert sigs[0]["publisher"] == "lpse.example.go.id"


def test_failed_sources_mark_the_run_failed(kb, am_client, monkeypatch):
    class Broken:
        name = "web_search"

        def collect(self, *a):
            raise RuntimeError("search API down")
    monkeypatch.setattr("app.services.radar.run.active_connectors", lambda: [Broken()])
    s = _create(am_client, mode="client", client_name="PT Maju Bersama Finance")
    run_pending()
    d = am_client.get(f"/api/radar/searches/{s['id']}").json()
    assert d["job"]["status"] == "failed" and "search API down" in d["last_run_summary"]["connectors"]["web_search"]["error"]


def test_triage_and_convert_to_pitch_project(kb, am_client):
    set_llm(LLMClient(FakeProvider()))
    s = _create(am_client, mode="client", client_name="PT Maju Bersama Finance", industry="Multifinance")
    run_pending()
    sigs = _signals(am_client, s["id"])
    hiring = next(x for x in sigs if x["signal_type"] == "hiring")
    assert am_client.patch(f"/api/radar/signals/{hiring['id']}", json={"status": "dismissed"}).json()["status"] == "dismissed"
    assert len(_signals(am_client, s["id"])) == 2
    assert [x["id"] for x in _signals(am_client, s["id"], status="dismissed")] == [hiring["id"]]
    assert len(_signals(am_client, s["id"], status="all")) == 3
    assert len(_signals(am_client, s["id"], min_score=101)) == 0

    top = sigs[0]
    r = am_client.post(f"/api/radar/signals/{top['id']}/convert", json={"persona": "Chief Risk Officer"})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["client_name"] == "PT Maju Bersama Finance" and p["status"] == "researching"
    assert p["persona"] == "Chief Risk Officer" and top["url"] in p["meeting_notes"] and p["industry"] == "Multifinance"
    converted = next(x for x in _signals(am_client, s["id"]) if x["id"] == top["id"])
    assert converted["status"] == "converted" and converted["project_id"] == p["id"]
    assert am_client.post(f"/api/radar/signals/{top['id']}/convert", json={}).status_code == 409
    assert am_client.patch(f"/api/radar/signals/{top['id']}", json={"status": "saved"}).status_code == 409
    run_pending()
    assert am_client.get(f"/api/projects/{p['id']}").json()["status"] == "awaiting_confirmation"


def test_access_rules(kb, client, am_client):
    set_llm(LLMClient(FakeProvider()))
    s = _create(am_client, mode="client", client_name="PT Maju Bersama Finance", run_now=False)
    make_user("am2@test.local", Role.am)
    make_user("mgr@test.local", Role.manager)
    login(client, "am2@test.local")
    assert client.get(f"/api/radar/searches/{s['id']}").status_code == 404
    assert client.get("/api/radar/searches").json() == []
    login(client, "mgr@test.local")
    assert client.get(f"/api/radar/searches/{s['id']}").json()["can_edit"] is False
    assert len(client.get("/api/radar/searches").json()) == 1
    assert client.post(f"/api/radar/searches/{s['id']}/run").status_code == 403
    assert client.delete(f"/api/radar/searches/{s['id']}").status_code == 403
    assert am_client.delete(f"/api/radar/searches/{s['id']}").status_code == 204


def test_validation_and_update(am_client):
    assert am_client.post("/api/radar/searches", json={"mode": "client"}).status_code == 422
    assert am_client.post("/api/radar/searches", json={"mode": "discovery"}).status_code == 422
    assert am_client.post("/api/radar/searches", json={"mode": "discovery", "keywords": "x",
                                                       "signal_types": ["gossip"]}).status_code == 422
    s = _create(am_client, mode="discovery", keywords="fraud", schedule="off", run_now=False)
    r = am_client.patch(f"/api/radar/searches/{s['id']}", json={"schedule": "daily", "alert_min_score": 80, "name": "Fraud"})
    assert r.status_code == 200 and r.json()["next_run_at"] and r.json()["alert_min_score"] == 80 and r.json()["name"] == "Fraud"
    assert am_client.patch(f"/api/radar/searches/{s['id']}", json={"keywords": ""}).status_code == 422


# ------------------------------------------------------------------ scheduler
def test_scheduler_queues_due_searches_once(am_client):
    s = _create(am_client, mode="discovery", keywords="fraud", schedule="daily", run_now=False)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.get(RadarSearch, uuid.UUID(s["id"])).next_run_at = now - timedelta(minutes=1)
        db.commit()
        assert enqueue_due_searches(db, now) == 1
        assert enqueue_due_searches(db, now) == 0  # next_run_at moved a day ahead
        row = db.get(RadarSearch, uuid.UUID(s["id"]))
        db.refresh(row)
        assert row.next_run_at > now + timedelta(hours=23)
        # due again while the first run is still queued: no second job
        row.next_run_at = now - timedelta(minutes=1)
        db.commit()
        assert enqueue_due_searches(db, now) == 1
        jobs = db.scalars(select(Job).where(Job.type == "radar_run")).all()
        assert len(jobs) == 1


# ------------------------------------------------------------------ provider
def test_anthropic_web_search_tool_gets_allowed_domains():
    seen = {}

    def create(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(content=[], stop_reason="end_turn", model="m",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1), container=None)
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider._client = SimpleNamespace(messages=SimpleNamespace(create=create),
                                       beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    provider.web_research(prompt=load_prompt("radar_search"), system="s", user="u", model="claude-haiku-5-5",
                          effort="low", max_uses=2, variables={}, allowed_domains=["go.id", "bisnis.com"])
    assert seen["tools"][0]["allowed_domains"] == ["go.id", "bisnis.com"]


def test_empty_domain_setting_never_means_unrestricted(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("RADAR_ALLOWED_DOMAINS", "")
    monkeypatch.setenv("RADAR_CONNECTORS", "")
    s = Settings()
    assert "go.id" in s.radar_domains and s.radar_connector_names == ["web_search", "feeds"]
    monkeypatch.setenv("RADAR_ALLOWED_DOMAINS", "lpse.example.go.id, Bisnis.com")
    assert Settings().radar_domains == ["lpse.example.go.id", "bisnis.com"]
