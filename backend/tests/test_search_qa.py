import uuid
from datetime import date, timedelta

import pytest

from app.db import SessionLocal
from app.models import Toolkit, ToolkitVersion
from app.services.ingest.pipeline import create_upload
from app.services.llm.client import LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.services.qa import ask, renumber_citations, validate_citations
from app.services.search import SearchFilters, search
from app.worker.queue import run_pending
from tests.conftest import seed_file


@pytest.fixture
def kb():
    """Ingest the five seed toolkits."""
    ids = {}
    with SessionLocal() as db:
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


def top_product(db, q, **f):
    hits = search(db, q, k=5, filters=SearchFilters(**f))
    return hits[0].product_name if hits else None


@pytest.mark.parametrize("query,expected", [
    ("SIM swap check account takeover", "VeriFi Identity"),
    ("thin-file applicants credit score Gini", "TelcoScore"),
    ("pemilihan lokasi toko kepadatan populasi", "LokaSight"),
    ("OTP SMS banking bank daerah", "SMSBank Connect"),
    ("pricing tiers monthly hits price per hit IDR", "TelcoScore Commercial Model"),
])
def test_hybrid_search_finds_the_right_product(kb, db, query, expected):
    assert top_product(db, query) == expected


def test_expired_toolkit_is_never_retrieved(kb, db):
    _, vid = kb["VeriFi Identity"]
    v = db.get(ToolkitVersion, vid)
    v.valid_until = date.today() - timedelta(days=1)
    db.commit()
    hits = search(db, "SIM swap check number recycling", k=10)
    assert all(h.product_name != "VeriFi Identity" for h in hits)
    # but it is still valid if we look at an earlier date
    assert top_product(db, "SIM swap check", as_of=date.today() - timedelta(days=2)) == "VeriFi Identity"


def test_retired_toolkit_is_not_retrieved(kb, db):
    tid, _ = kb["LokaSight"]
    db.get(Toolkit, tid).retired = True
    db.commit()
    assert all(h.product_name != "LokaSight" for h in search(db, "lokasi kepadatan", k=10))


def test_product_and_industry_filters(kb, db):
    tid, _ = kb["SMSBank Connect"]
    hits = search(db, "fraud prevention", k=10, filters=SearchFilters(toolkit_ids=[tid]))
    assert hits and {h.product_name for h in hits} == {"SMSBank Connect"}
    lok, _ = kb["LokaSight"]
    db.get(Toolkit, lok).industries = ["Government"]
    db.commit()
    hits = search(db, "data", k=20, filters=SearchFilters(industries=["Government"]))
    assert hits and {h.product_name for h in hits} == {"LokaSight"}


def test_empty_and_unmatched_queries(kb, db):
    assert search(db, "   ") == []
    assert search(db, "!!!") is not None  # punctuation only: no crash


def test_validate_citations_drops_invented_ids(kb, db):
    hits = search(db, "SIM swap", k=3)
    valid, dropped = validate_citations(["P1", "P1", "p2", "P9", "X", "3"], hits)
    assert [h.chunk_id for h in valid] == [hits[0].chunk_id, hits[2].chunk_id] or len(valid) == 2
    assert "P9" in dropped and "X" in dropped


def test_ask_returns_grounded_answer_with_citations(kb, db):
    r = ask(db, "What does the SIM swap check tell us?")
    assert r.answer_found
    assert r.citations and all(c.product_name == "VeriFi Identity" for c in r.citations[:1])


def test_answer_without_valid_citation_is_withheld(kb, db):
    set_llm(LLMClient(FakeProvider(overrides={"kb_answer": {"answer_found": True, "answer": "It costs IDR 1.", "citations": ["P42"]}})))
    r = ask(db, "How much does VeriFi cost?")
    assert r.answer_found is False
    assert "withheld" in r.answer
    assert r.dropped_citations == ["P42"]


def test_ask_with_no_matching_content(db):
    r = ask(db, "anything at all")
    assert r.answer_found is False and r.citations == []


def test_ask_endpoint(kb, am_client):
    r = am_client.post("/api/kb/ask", json={"query": "Bagaimana LokaSight menjaga privasi data?"})
    assert r.status_code == 200
    body = r.json()
    assert body["passages"]
    assert all("citation" in c for c in body["citations"])


def test_renumber_citations_maps_passage_ids_to_source_numbers(kb, db):
    hits = search(db, "SIM swap account takeover", k=4)
    valid, _ = validate_citations(["P3", "P1"], hits)
    text = "First fact [P3]. Second [P1, P3]. Invented [P9]. Uncited [P2]."
    assert renumber_citations(text, hits, valid) == "First fact [1]. Second [2, 1]. Invented. Uncited."
