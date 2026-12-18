"""Integration tests: research job, grounding validation, mapping, confirmation, feedback, access, history."""
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import ClientFeedback, LLMCall, PitchProject, Role, Toolkit
from app.services.llm.client import AnthropicProvider, LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.services.llm.prompts import load_prompt
from app.worker.queue import run_pending
from tests.conftest import login, make_user

DUMMY = "PT Maju Bersama Finance"


def _create(client, **body):
    body.setdefault("client_name", DUMMY)
    r = client.post("/api/projects", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _get(client, pid):
    r = client.get(f"/api/projects/{pid}")
    assert r.status_code == 200, r.text
    return r.json()


def _researched(client, **body):
    p = _create(client, **body)
    assert p["status"] == "researching"
    run_pending()
    return _get(client, p["id"])


def _find(project, words):
    return next(p for p in project["problems"] if words.lower() in p["statement"].lower())


def _decide_all(client, project, decision="relevant"):
    for p in project["problems"]:
        r = client.patch(f"/api/projects/{project['id']}/problems/{p['id']}", json={"decision": decision})
        assert r.status_code == 200, r.text


# ------------------------------------------------------------------ acceptance criterion
def test_client_name_only_gives_sourced_and_mapped_problems(kb, am_client):
    """Phase 2 acceptance: AM enters only a client name -> >= 5 problems with sources,
    each mapped to products with citations or marked as a gap."""
    p = _researched(am_client)
    assert p["status"] == "awaiting_confirmation", p["research_error"]
    assert len(p["problems"]) >= 5
    sources = {s["id"]: s for s in p["sources"]}
    assert all(s["url"].startswith("https://") and s["retrieved_at"] for s in sources.values())
    for prob in p["problems"]:
        assert prob["source_ids"] and all(sid in sources for sid in prob["source_ids"])
        assert prob["mapping_status"] == "done"
        if prob["mappings"]:
            for m in prob["mappings"]:
                assert m["citations"], m
                assert all(c["chunk_id"] and c["label"] and c["excerpt"] for c in m["citations"])
        else:
            assert prob["gap_note"]
    assert p["research"]["client_overview"]["text"] and p["research"]["client_overview"]["source_ids"]
    assert p["research"]["researched_at"]

    # Grounded mapping: the obvious products are found; an IT programme with no matching toolkit is a gap.
    def products(words):
        return {m["product_name"] for m in _find(p, words)["mappings"]}
    assert "TelcoScore" in products("non-performing loans")
    assert "VeriFi Identity" in products("application fraud")
    assert "LokaSight" in products("locations for 30 planned new branches")
    assert "SMSBank Connect" in products("OTP and payment-reminder SMS")
    core = _find(p, "core financing system")
    assert core["mappings"] == [] and core["gap_note"]

    # Every LLM step is audited against the project.
    with SessionLocal() as db:
        names = {c.prompt_name for c in db.scalars(select(LLMCall).where(LLMCall.project_id == uuid.UUID(p["id"])))}
    assert {"client_research", "problem_statements", "solution_mapping"} <= names


def test_unknown_client_still_gets_five_labelled_problems(kb, am_client):
    p = _researched(am_client, client_name="PT Contoh Ritel Nusantara", industry="Retail")
    assert p["status"] == "awaiting_confirmation"
    assert len(p["problems"]) >= 5
    assert all("offline demo" in (s["title"] or "").lower() or "offline-demo" in s["url"] for s in p["sources"])


def test_ai_problem_without_valid_source_is_dropped(kb, am_client):
    structured = {
        "client_overview": {"point": "Overview", "source_ids": ["S1"]},
        "industry_context": [],
        "problems": [
            {"statement": "Supported problem about fraud in onboarding", "evidence": "e", "source_ids": ["S1"],
             "category": "client_specific", "confidence": "high", "persona_relevance": "r"},
            {"statement": "Invented problem with a made-up source", "evidence": "e", "source_ids": ["S99"],
             "category": "client_specific", "confidence": "high", "persona_relevance": "r"},
            {"statement": "Problem with no source at all", "evidence": "e", "source_ids": [],
             "category": "industry_wide", "confidence": "low", "persona_relevance": "r"},
        ],
        "unknowns": [],
    }
    set_llm(LLMClient(FakeProvider(overrides={"problem_statements": structured})))
    p = _researched(am_client)
    assert [x["statement"] for x in p["problems"]] == ["Supported problem about fraud in onboarding"]
    reasons = {d["statement"]: d["reason"] for d in p["research"]["dropped"]}
    assert reasons["Invented problem with a made-up source"] == "no valid source"
    assert reasons["Problem with no source at all"] == "no valid source"
    assert "Only 1 problem" in p["research"]["warning"]


def test_mapping_drops_citations_outside_the_candidate_set(kb, am_client):
    """The model may only cite passages retrieved for that problem; the product comes from the chunk."""
    def mapping(vars):
        import re
        out = []
        for qid in re.findall(r'<problem id="(Q\d+)">', vars["problems"]):
            out.append({"problem_id": qid, "products": [
                {"passage_ids": ["P999"], "rationale": "invented", "fit": "strong"}]})
        return {"mappings": out}
    set_llm(LLMClient(FakeProvider(overrides={"solution_mapping": mapping})))
    p = _researched(am_client)
    assert all(prob["mappings"] == [] and prob["gap_note"] for prob in p["problems"])


def test_persona_and_notes_reach_the_prompts(kb, am_client):
    fake = FakeProvider()
    set_llm(LLMClient(fake))
    _researched(am_client, persona="Chief Risk Officer", meeting_notes="Met at a fintech event")
    research = next(c for c in fake.calls if c["prompt"] == "client_research")
    assert research["variables"]["persona"] == "Chief Risk Officer"
    assert research["variables"]["meeting_notes"] == "Met at a fintech event"
    for name in ("problem_statements", "solution_mapping"):
        assert next(c for c in fake.calls if c["prompt"] == name)["variables"]["persona"] == "Chief Risk Officer"


def test_research_failure_and_retry(kb, am_client):
    def boom(_vars):
        raise RuntimeError("search unavailable")
    set_llm(LLMClient(FakeProvider(overrides={"client_research": boom})))
    p = _researched(am_client)
    assert p["status"] == "research_failed" and "search unavailable" in p["research_error"]
    assert p["job"]["status"] == "failed"
    set_llm(None)
    r = am_client.post(f"/api/projects/{p['id']}/research")
    assert r.status_code == 202 and r.json()["status"] == "researching"
    run_pending()
    assert _get(am_client, p["id"])["status"] == "awaiting_confirmation"


# ------------------------------------------------------------------ confirmation UI actions
def test_confirm_flow_and_feedback(kb, am_client):
    p = _researched(am_client)
    pid = p["id"]
    r = am_client.post(f"/api/projects/{pid}/confirm")
    assert r.status_code == 409 and "need a decision" in r.json()["detail"]

    otp = _find(p, "OTP and payment-reminder")
    r = am_client.patch(f"/api/projects/{pid}/problems/{otp['id']}", json={"decision": "served", "served_by": "competitor"})
    assert r.status_code == 409  # competitor name required
    _decide_all(am_client, p)
    r = am_client.patch(f"/api/projects/{pid}/problems/{otp['id']}",
                        json={"decision": "served", "served_by": "competitor", "competitor_name": "Operator B"})
    assert r.json()["competitor_name"] == "Operator B"
    core = _find(p, "core financing system")
    am_client.patch(f"/api/projects/{pid}/problems/{core['id']}", json={"decision": "not_relevant", "reason": "IT-led"})

    # Edit wording keeps the original; rank changes are saved.
    npl = _find(p, "non-performing loans")
    r = am_client.patch(f"/api/projects/{pid}/problems/{npl['id']}", json={"statement": "NPL is rising in digital loans"})
    assert r.json()["original_statement"].startswith("Non-performing loans")
    order = [x["id"] for x in reversed(_get(am_client, pid)["problems"])]
    assert am_client.post(f"/api/projects/{pid}/problems/reorder", json={"order": order}).status_code == 200
    assert [x["id"] for x in _get(am_client, pid)["problems"]] == order
    assert am_client.post(f"/api/projects/{pid}/problems/reorder", json={"order": order[:2]}).status_code == 422

    r = am_client.post(f"/api/projects/{pid}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed" and r.json()["confirmed_at"]
    with SessionLocal() as db:
        fb = {f.decision: f for f in db.scalars(select(ClientFeedback))}
    assert fb["served"].competitor_name == "Operator B" and fb["served"].client_name_norm == "maju bersama finance"
    assert fb["not_relevant"].reason == "IT-led"

    # Confirmed projects are read-only until reopened.
    assert am_client.patch(f"/api/projects/{pid}/problems/{npl['id']}", json={"decision": "pending"}).status_code == 409
    assert am_client.post(f"/api/projects/{pid}/reopen").json()["status"] == "awaiting_confirmation"
    assert am_client.patch(f"/api/projects/{pid}/problems/{npl['id']}", json={"decision": "relevant"}).status_code == 200


def test_feedback_makes_next_research_smarter(kb, am_client):
    p = _researched(am_client)
    _decide_all(am_client, p)
    otp = _find(p, "OTP and payment-reminder")
    am_client.patch(f"/api/projects/{p['id']}/problems/{otp['id']}",
                    json={"decision": "served", "served_by": "telkomsel"})
    assert am_client.post(f"/api/projects/{p['id']}/confirm").status_code == 200

    fake = FakeProvider()
    set_llm(LLMClient(fake))
    p2 = _researched(am_client, client_name="PT. Maju Bersama Finance Tbk")  # same client, different spelling
    research = next(c for c in fake.calls if c["prompt"] == "client_research")
    assert "Already served by Telkomsel" in research["variables"]["prior_feedback"]
    statements = [x["statement"] for x in p2["problems"]]
    assert not any("OTP and payment-reminder" in s for s in statements)
    assert p2["research"]["prior_feedback_used"] == 1
    assert len(p2["problems"]) == len(p["problems"]) - 1


def test_rerun_keeps_decided_and_am_problems(kb, am_client):
    p = _researched(am_client, known_problems=["Collection agents spend too long finding the right customer phone number"])
    am = next(x for x in p["problems"] if x["origin"] == "am")
    assert am["decision"] == "relevant" and am["mapping_status"] == "done"
    npl = _find(p, "non-performing loans")
    am_client.patch(f"/api/projects/{p['id']}/problems/{npl['id']}", json={"decision": "relevant"})
    total = len(p["problems"])

    assert am_client.post(f"/api/projects/{p['id']}/research").status_code == 202
    run_pending()
    p2 = _get(am_client, p["id"])
    ids = {x["id"] for x in p2["problems"]}
    assert am["id"] in ids and npl["id"] in ids
    assert len(p2["problems"]) == total  # pending AI problems were replaced, not duplicated
    assert len(p2["sources"]) == len(p["sources"])  # same URLs are reused


def test_add_new_problem_maps_it_in_background(kb, am_client):
    p = _researched(am_client)
    r = am_client.post(f"/api/projects/{p['id']}/problems",
                       json={"statement": "Detect SIM swap before approving high-value loan disbursement"})
    assert r.status_code == 201
    new = r.json()
    assert (new["origin"], new["decision"], new["mapping_status"]) == ("am", "relevant", "mapping")
    run_pending()
    new = next(x for x in _get(am_client, p["id"])["problems"] if x["id"] == new["id"])
    assert new["mapping_status"] == "done"
    assert "VeriFi Identity" in {m["product_name"] for m in new["mappings"]}

    # AM-written problems can be deleted; AI ones cannot (mark them not relevant instead).
    ai = next(x for x in p["problems"] if x["origin"] == "ai")
    assert am_client.delete(f"/api/projects/{p['id']}/problems/{ai['id']}").status_code == 409
    assert am_client.delete(f"/api/projects/{p['id']}/problems/{new['id']}").status_code == 204


def test_add_and_remove_products(kb, am_client):
    p = _researched(am_client)
    core = _find(p, "core financing system")
    with SessionLocal() as db:
        lokasight = db.scalar(select(Toolkit).where(Toolkit.product_name == "LokaSight"))
    r = am_client.post(f"/api/projects/{p['id']}/problems/{core['id']}/mappings",
                       json={"toolkit_id": str(lokasight.id), "rationale": "Branch rationalisation during migration"})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["origin"] == "am" and m["citations"] and m["product_name"] == "LokaSight"
    assert am_client.patch(f"/api/projects/{p['id']}/mappings/{m['id']}", json={"selected": False}).json()["selected"] is False
    assert am_client.delete(f"/api/projects/{p['id']}/mappings/{m['id']}").status_code == 204
    r = am_client.post(f"/api/projects/{p['id']}/problems/{core['id']}/mappings", json={"toolkit_id": str(uuid.uuid4())})
    assert r.status_code == 422


def test_remap_keeps_manual_products(kb, am_client):
    p = _researched(am_client)
    npl = _find(p, "non-performing loans")
    with SessionLocal() as db:
        lokasight = db.scalar(select(Toolkit).where(Toolkit.product_name == "LokaSight"))
    am_client.post(f"/api/projects/{p['id']}/problems/{npl['id']}/mappings", json={"toolkit_id": str(lokasight.id)})
    assert am_client.post(f"/api/projects/{p['id']}/problems/{npl['id']}/remap").status_code == 202
    run_pending()
    npl = _find(_get(am_client, p["id"]), "non-performing loans")
    assert {"TelcoScore", "LokaSight"} <= {m["product_name"] for m in npl["mappings"]}


# ------------------------------------------------------------------ access & history
def test_access_rules(kb, client, am_client):
    p = _create(am_client, start_research=False)
    make_user("am2@test.local", Role.am)
    make_user("mgr@test.local", Role.manager)
    login(client, "am2@test.local")
    assert client.get(f"/api/projects/{p['id']}").status_code == 404
    assert client.get("/api/projects").json() == []
    login(client, "mgr@test.local")
    assert client.get(f"/api/projects/{p['id']}").json()["can_edit"] is False
    assert len(client.get("/api/projects").json()) == 1
    assert client.post(f"/api/projects/{p['id']}/research").status_code == 403
    assert am_client.get(f"/api/projects/{p['id']}").json()["can_edit"] is True


def test_validation(am_client):
    assert am_client.post("/api/projects", json={"client_name": "X Corp", "pitch_length": 20}).status_code == 422
    assert am_client.post("/api/projects", json={"client_name": "X Corp", "output_language": "fr"}).status_code == 422
    p = _create(am_client, start_research=False)
    assert p["status"] == "draft"
    assert am_client.post(f"/api/projects/{p['id']}/confirm").status_code == 409
    assert am_client.patch(f"/api/projects/{p['id']}", json={"persona": "CFO", "pitch_length": 45}).json()["persona"] == "CFO"


def test_snapshots_and_restore(kb, am_client):
    p = _researched(am_client)
    snaps = am_client.get(f"/api/projects/{p['id']}/snapshots").json()
    assert [s["reason"] for s in snaps] == ["Research completed"]
    _decide_all(am_client, p, "not_relevant")
    r = am_client.post(f"/api/projects/{p['id']}/snapshots/{snaps[0]['id']}/restore")
    assert r.status_code == 200, r.text
    restored = r.json()
    assert all(x["decision"] == "pending" for x in restored["problems"])
    assert len(restored["problems"]) == len(p["problems"])
    assert sum(len(x["mappings"]) for x in restored["problems"]) == sum(len(x["mappings"]) for x in p["problems"])
    reasons = [s["reason"] for s in am_client.get(f"/api/projects/{p['id']}/snapshots").json()]
    assert reasons[:2] == ["Restored version 1", "Before restoring version 1"]


# ------------------------------------------------------------------ real provider loop (mocked SDK)
def _resp(content, stop_reason, container=None):
    return SimpleNamespace(content=content, stop_reason=stop_reason, model="claude-x",
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5), container=container)


def test_anthropic_web_research_resumes_paused_turns():
    """pause_turn: the paused content is sent back unchanged; container id is kept; results are collected."""
    calls = []
    responses = [
        _resp([SimpleNamespace(type="web_search_tool_result", content=[
            SimpleNamespace(url="https://a.example/1", title="A", page_age="2026-01-01")])],
            "pause_turn", container=SimpleNamespace(id="cont_1")),
        _resp([SimpleNamespace(type="web_search_tool_result", content=SimpleNamespace(error_code="unavailable")),
               SimpleNamespace(type="text", text="Finding.", citations=[SimpleNamespace(url="https://a.example/1")])],
              "end_turn"),
    ]

    def create(**kwargs):
        calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return responses[len(calls) - 1]

    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider._client = SimpleNamespace(messages=SimpleNamespace(create=create),
                                       beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    out = provider.web_research(prompt=load_prompt("client_research"), system="s", user="u", model="claude-haiku-5-5",
                                effort="low", max_uses=3, variables={})
    assert len(calls) == 2
    assert calls[1]["messages"][1] == {"role": "assistant", "content": responses[0].content}
    assert calls[1]["container"] == "cont_1" and "container" not in calls[0]
    assert calls[0]["tools"][0]["type"] == "web_search_20260318" and calls[0]["tools"][0]["max_uses"] == 3
    assert out.results == [{"url": "https://a.example/1", "title": "A", "page_age": "2026-01-01"}]
    assert out.segments == [("Finding.", ["https://a.example/1"])]
    assert out.tokens_in == 20


def test_glossary_expansion_bridges_languages(db):
    from app.models import GlossaryTerm
    from app.services.glossary import expand_query, translations

    db.add_all([GlossaryTerm(term_en="branch", term_id="kantor cabang"),
                GlossaryTerm(term_en="non-performing loan (NPL)", term_id="kredit bermasalah (NPL)"),
                GlossaryTerm(term_en="API", term_id="API", keep_as_is=True)])
    db.commit()
    assert translations(db, "Where to open new branches") == ["kantor cabang"]
    assert translations(db, "Kredit bermasalah naik") == ["non-performing loan"]
    assert translations(db, "API latency") == []
    assert translations(db, "subbranch") == []  # whole-word start only
    assert expand_query(db, "new branch and kantor cabang") == "new branch and kantor cabang"
