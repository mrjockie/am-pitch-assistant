import io
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import Chunk, Job, JobStatus, ToolkitVersion
from app.services.llm.client import LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.worker.queue import run_pending
from tests.conftest import seed_file


def upload(client, name, data=None, **form):
    data = data if data is not None else seed_file(name)
    r = client.post("/api/toolkits/upload", files={"file": (name, data)}, data={k: str(v) for k, v in form.items()})
    assert r.status_code == 202, r.text
    return r.json()


def make_docx(text: str) -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Product sheet", level=1)
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_upload_queues_job_and_ingestion_makes_it_searchable(admin_client):
    up = upload(admin_client, "TelcoScore_Sales_Toolkit_v2.1.pdf", product_name="TelcoScore")
    job = admin_client.get(f"/api/jobs/{up['job_id']}").json()
    assert job["status"] == "queued"
    assert admin_client.post("/api/kb/search", json={"query": "Gini"}).json() == []  # not searchable yet

    assert run_pending() == 1
    job = admin_client.get(f"/api/jobs/{up['job_id']}").json()
    assert job["status"] == "succeeded" and job["progress"] == 1.0

    tk = admin_client.get(f"/api/toolkits/{up['toolkit_id']}").json()
    assert tk["searchable"] is True
    cv = tk["current_version"]
    assert cv["status"] == "ready" and cv["chunk_count"] == 8 and cv["page_count"] == 8
    assert cv["suggested_tags"]["product_name"]
    assert "Multifinance" in tk["industries"]  # pre-filled from suggestion
    assert tk["tags_confirmed"] is False

    hits = admin_client.post("/api/kb/search", json={"query": "Gini coefficient improvement"}).json()
    assert hits and all(h["product_name"] == "TelcoScore" for h in hits)
    # the offline hash embedder is crude, so only require the right page near the top
    page4 = next(h for h in hits[:3] if h["location"]["number"] == 4)
    assert "TelcoScore v1" in page4["citation"] and "p.4" in page4["citation"]


def test_all_formats_ingest(admin_client):
    for name in ["LokaSight_Sales_Toolkit_2026.pptx", "VeriFi_Identity_Toolkit.docx", "TelcoScore_Commercial_Model.xlsx",
                 "SMSBank_Connect_Toolkit_2026.pdf"]:
        upload(admin_client, name)
    assert run_pending() == 4
    toolkits = admin_client.get("/api/toolkits").json()
    assert len(toolkits) == 4
    assert all(t["searchable"] for t in toolkits), toolkits
    lang = {t["product_name"]: t["current_version"]["language"] for t in toolkits}
    assert lang["LokaSight_Sales_Toolkit_2026"] == "id"


def test_new_version_replaces_old_for_retrieval_but_old_is_archived(admin_client):
    v1 = upload(admin_client, "sheet.docx", make_docx("Old feature: legacy pigeon delivery integration."), product_name="Demo")
    run_pending()
    v2 = upload(admin_client, "sheet.docx", make_docx("New feature: realtime satellite uplink integration."), toolkit_id=v1["toolkit_id"])
    # while v2 is still queued, v1 stays current
    assert admin_client.post("/api/kb/search", json={"query": "pigeon"}).json()
    run_pending()

    tk = admin_client.get(f"/api/toolkits/{v1['toolkit_id']}").json()
    versions = {v["version_no"]: v for v in tk["versions"]}
    assert versions[2]["is_current"] and not versions[1]["is_current"]
    assert versions[1]["archived_at"] is not None
    texts = [h["text"] for h in admin_client.post("/api/kb/search", json={"query": "pigeon satellite integration"}).json()]
    assert any("satellite" in t for t in texts)
    assert not any("pigeon" in t for t in texts)

    # rollback
    r = admin_client.post(f"/api/toolkits/versions/{v1['version_id']}/make-current")
    assert r.status_code == 200
    texts = [h["text"] for h in admin_client.post("/api/kb/search", json={"query": "pigeon satellite integration"}).json()]
    assert any("pigeon" in t for t in texts) and not any("satellite" in t for t in texts)


def test_new_version_inherits_expiry_unless_given(admin_client):
    first = str(date.today() + timedelta(days=30))
    v1 = upload(admin_client, "a.docx", make_docx("Some content."), product_name="Demo", valid_until=first)
    run_pending()
    upload(admin_client, "b.docx", make_docx("More content."), toolkit_id=v1["toolkit_id"])
    explicit = str(date.today() + timedelta(days=90))
    upload(admin_client, "c.docx", make_docx("Even more."), toolkit_id=v1["toolkit_id"], valid_until=explicit)
    versions = {v["version_no"]: v for v in admin_client.get(f"/api/toolkits/{v1['toolkit_id']}").json()["versions"]}
    assert versions[2]["valid_until"] == first
    assert versions[3]["valid_until"] == explicit


def test_failed_version_keeps_previous_current(admin_client):
    v1 = upload(admin_client, "a.docx", make_docx("Working content about fraud prevention."), product_name="Demo")
    run_pending()
    upload(admin_client, "broken.pdf", b"%PDF-1.4 this is not really a pdf", toolkit_id=v1["toolkit_id"])
    run_pending()
    tk = admin_client.get(f"/api/toolkits/{v1['toolkit_id']}").json()
    latest = tk["latest_version"]
    assert latest["status"] == "failed" and latest["error"]
    assert tk["current_version"]["version_no"] == 1 and tk["searchable"]
    with SessionLocal() as s:
        assert s.query(Job).filter(Job.status == JobStatus.failed).count() == 1


def test_tag_suggestion_failure_does_not_block_ingestion(admin_client):
    def boom(_):
        raise RuntimeError("LLM down")

    set_llm(LLMClient(FakeProvider(overrides={"tag_suggestion": boom})))
    up = upload(admin_client, "VeriFi_Identity_Toolkit.docx")
    run_pending()
    tk = admin_client.get(f"/api/toolkits/{up['toolkit_id']}").json()
    assert tk["searchable"]
    assert "error" in tk["current_version"]["suggested_tags"]


def test_upload_validation(admin_client):
    r = admin_client.post("/api/toolkits/upload", files={"file": ("notes.txt", b"hello")})
    assert r.status_code == 400 and "Unsupported" in r.json()["detail"]
    r = admin_client.post("/api/toolkits/upload", files={"file": ("empty.pdf", b"")})
    assert r.status_code == 400


def test_admin_confirms_tags_and_sets_validity(admin_client):
    up = upload(admin_client, "VeriFi_Identity_Toolkit.docx", product_name="VeriFi")
    run_pending()
    r = admin_client.patch(f"/api/toolkits/{up['toolkit_id']}", json={
        "industries": ["Banking", " banking ", "E-wallet"], "personas": ["Head of Fraud"], "tags_confirmed": True,
    })
    assert r.status_code == 200
    assert r.json()["industries"] == ["Banking", "E-wallet"] and r.json()["tags_confirmed"]
    r = admin_client.patch(f"/api/toolkits/versions/{up['version_id']}", json={"valid_until": str(date.today() - timedelta(days=1))})
    assert r.json()["expired"] is True
    assert admin_client.get(f"/api/toolkits/{up['toolkit_id']}").json()["searchable"] is False


def test_reprocess_replaces_chunks(admin_client):
    up = upload(admin_client, "VeriFi_Identity_Toolkit.docx")
    run_pending()
    with SessionLocal() as s:
        before = s.query(Chunk).count()
    assert admin_client.post(f"/api/toolkits/versions/{up['version_id']}/reprocess").status_code == 202
    run_pending()
    with SessionLocal() as s:
        assert s.query(Chunk).count() == before
        assert s.get(ToolkitVersion, up["version_id"]).status.value == "ready"
