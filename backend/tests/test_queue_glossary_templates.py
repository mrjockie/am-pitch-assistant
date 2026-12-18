import io

from app.db import SessionLocal
from app.models import Job, JobStatus
from app.worker.queue import HANDLERS, claim_next, enqueue, handler, run_pending


def test_job_lifecycle_and_failure_is_recorded():
    calls = []

    @handler("test_ok")
    def ok(ctx):
        ctx.progress(0.5, "halfway")
        calls.append(ctx.payload["n"])

    @handler("test_fail")
    def fail(ctx):
        raise ValueError("bad input")

    try:
        with SessionLocal() as db:
            a = enqueue(db, "test_ok", {"n": 1})
            b = enqueue(db, "test_fail", {})
            db.commit()
            a_id, b_id = a.id, b.id
        assert run_pending() == 2
        with SessionLocal() as db:
            a, b = db.get(Job, a_id), db.get(Job, b_id)
            assert a.status == JobStatus.succeeded and a.progress == 1.0 and a.finished_at
            assert b.status == JobStatus.failed and "bad input" in b.error
        assert calls == [1]
    finally:
        HANDLERS.pop("test_ok", None)
        HANDLERS.pop("test_fail", None)


def test_claim_skips_locked_jobs():
    @handler("test_noop")
    def noop(ctx):
        pass

    try:
        with SessionLocal() as db:
            enqueue(db, "test_noop", {})
            enqueue(db, "test_noop", {})
            db.commit()
        s1, s2 = SessionLocal(), SessionLocal()
        j1 = s1.execute(
            __import__("sqlalchemy").select(Job).order_by(Job.created_at).limit(1).with_for_update(skip_locked=True)
        ).scalar_one()
        j2 = claim_next(s2)  # must not get the row locked by s1
        assert j2 is not None and j2.id != j1.id
        s1.rollback()
        s1.close()
        s2.close()
    finally:
        HANDLERS.pop("test_noop", None)


def test_enqueue_unknown_type_fails():
    import pytest

    with SessionLocal() as db, pytest.raises(ValueError):
        enqueue(db, "nope", {})


def test_glossary_crud_and_csv(admin_client, am_client):
    r = admin_client.post("/api/glossary", json={"term_en": "Credit Scoring", "term_id": "", "keep_as_is": True})
    assert r.status_code == 201 and r.json()["term_id"] == "Credit Scoring"
    assert admin_client.post("/api/glossary", json={"term_en": "credit scoring", "term_id": "x"}).status_code == 409
    assert admin_client.post("/api/glossary", json={"term_en": "churn", "term_id": ""}).status_code == 400
    csv_data = "term_en,term_id,keep_as_is,notes\nchurn,churn pelanggan,no,\ncredit scoring,credit scoring,yes,updated\n"
    r = admin_client.post("/api/glossary/import", files={"file": ("g.csv", csv_data.encode())})
    assert r.json() == {"created": 1, "updated": 1}
    terms = am_client.get("/api/glossary").json()
    assert {t["term_en"] for t in terms} == {"Credit Scoring", "churn"}
    export = am_client.get("/api/glossary/export").text
    assert "churn,churn pelanggan,no" in export
    tid = terms[0]["id"]
    assert admin_client.delete(f"/api/glossary/{tid}").status_code == 204


def test_template_upload_lists_layouts_and_default(admin_client):
    from pptx import Presentation

    buf = io.BytesIO()
    Presentation().save(buf)
    r = admin_client.post("/api/templates", files={"file": ("brand.pptx", buf.getvalue())}, data={"name": "Brand"})
    assert r.status_code == 201
    t1 = r.json()
    assert t1["is_default"] is True  # first template becomes default
    names = [l["name"] for l in t1["layouts"]]
    assert "Title Slide" in names and "Title and Content" in names
    r = admin_client.post("/api/templates", files={"file": ("b2.pptx", buf.getvalue())}, data={"name": "B2", "make_default": "true"})
    t2 = r.json()
    assert t2["is_default"]
    listed = {t["id"]: t["is_default"] for t in admin_client.get("/api/templates").json()}
    assert listed == {t1["id"]: False, t2["id"]: True}
    assert admin_client.delete(f"/api/templates/{t2['id']}").status_code == 400
    assert admin_client.post("/api/templates", files={"file": ("x.pdf", b"x")}, data={"name": "bad"}).status_code == 400
    assert admin_client.post("/api/templates", files={"file": ("x.pptx", b"junk")}, data={"name": "bad"}).status_code == 400
