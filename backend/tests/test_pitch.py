"""Phase 3: integrated solution, deck, script, grounding checks, regeneration, translation, rendering."""
import io
import json
import uuid
import zipfile

import pytest
from pptx import Presentation
from sqlalchemy import select

from app.db import SessionLocal
from app.models import LLMCall, Role, SlideAsset, Toolkit
from app.services import storage
from app.services.llm.client import LLMClient, set_llm
from app.services.llm.fake import FakeProvider
from app.services.pitch import generate as gen
from app.services.pitch.context import PitchContext
from app.services.pitch.grounding import check_slides, glossary_warnings, scrub_confidential
from app.services.pitch.render import neutral_template_bytes, open_template
from app.worker.queue import run_pending
from tests.conftest import login, make_user

COMPETITOR = "Operator B"


def _confirmed(client, **extra):
    body = {"client_name": "PT Maju Bersama Finance", "persona": "Chief Risk Officer (CRO)", "pitch_length": 30, **extra}
    p = client.post("/api/projects", json=body).json()
    run_pending()
    p = client.get(f"/api/projects/{p['id']}").json()
    for prob in p["problems"]:
        s = prob["statement"]
        if "OTP and payment-reminder" in s:
            body = {"decision": "served", "served_by": "competitor", "competitor_name": COMPETITOR, "reason": "contract to 2027"}
        elif "core financing system" in s:
            body = {"decision": "not_relevant", "reason": "IT-led"}
        else:
            body = {"decision": "relevant"}
        assert client.patch(f"/api/projects/{p['id']}/problems/{prob['id']}", json=body).status_code == 200
    r = client.post(f"/api/projects/{p['id']}/confirm")
    assert r.status_code == 200, r.text
    return r.json()


def _generate(client, pid, **body):
    r = client.post(f"/api/projects/{pid}/drafts", json=body)
    assert r.status_code == 202, r.text
    run_pending()
    r = client.get(f"/api/projects/{pid}/drafts/current")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def project(kb, am_client):
    return _confirmed(am_client)


def _main(d):
    return [s for s in d["slides"] if s["section"] == "main"]


def test_generate_full_pitch(project, am_client):
    d = _generate(am_client, project["id"])
    assert d["version_no"] == 1 and d["language"] == "id" and d["is_current"] and not d["outdated"]
    main = _main(d)
    assert len(main) == 12  # 30-minute pitch
    assert main[0]["kind"] == "title" and main[-1]["kind"] == "closing"
    assert all(s["notes"] for s in main)
    kinds = [s["kind"] for s in d["slides"] if s["section"] == "appendix"]
    assert kinds[0] == "appendix_divider" and "appendix_sources" in kinds and "appendix_assumptions" in kinds
    assert "appendix_product" in kinds  # no rendered slide images in tests -> text product slides

    # Grounding: every cited passage exists; products are the AM's selected ones only.
    for s in d["slides"]:
        assert set(s["passage_ids"]) <= set(d["passages"])
        assert set(s["source_ids"]) <= set(d["sources"])
    selected = {m["product_name"] for p in project["problems"] if p["decision"] == "relevant"
                for m in p["mappings"] if m["selected"]}
    assert {c["product_name"] for c in d["solution"]["components"]} <= selected
    assert "SMSBank Connect" not in selected  # only mapped to the 'already served' problem
    assert d["solution"]["gaps"] == []  # the only gap (core system) was marked not relevant

    # Script: one section per main slide; timing fits the slot with time left for discussion.
    secs = d["script"]["sections"]
    assert [s["slide_no"] for s in secs] == list(range(1, 13))
    assert 23 <= sum(s["minutes"] for s in secs) <= 28
    assert d["script"]["discovery_questions"] and d["script"]["objections"]

    # Confidential notes never reach generated content; served / not-relevant problems are not pitched.
    blob = json.dumps({"slides": d["slides"], "script": d["script"], "solution": d["solution"]})
    assert COMPETITOR not in blob and "contract to 2027" not in blob and "IT-led" not in blob
    assert "OTP and payment-reminder" not in blob and "core financing system" not in blob

    with SessionLocal() as db:
        names = {c.prompt_name for c in db.scalars(select(LLMCall).where(LLMCall.project_id == uuid.UUID(project["id"])))}
    assert {"integrated_solution", "deck_content", "pitch_script"} <= names


def test_downloads(project, am_client):
    d = _generate(am_client, project["id"])
    base = f"/api/projects/{project['id']}/drafts/{d['id']}/download"
    r = am_client.get(f"{base}/pptx")
    assert r.status_code == 200 and "PT_Maju_Bersama_Finance_deck_v1_id.pptx" in r.headers["content-disposition"]
    prs = Presentation(io.BytesIO(r.content))
    assert len(prs.slides) == len(d["slides"])
    assert prs.slides[0].shapes.title.text == d["slides"][0]["title"]
    assert prs.slides[1].notes_slide.notes_text_frame.text == d["slides"][1]["notes"]
    all_text = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert COMPETITOR not in all_text
    assert abs(prs.slide_width / prs.slide_height - 16 / 9) < 0.01

    r = am_client.get(f"{base}/docx")
    assert r.status_code == 200
    import docx
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs)
    assert "Naskah presentasi" in text and "Internal" in text and COMPETITOR not in text
    r = am_client.get(f"{base}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert am_client.get(f"{base}/xlsx").status_code == 404


def test_requires_confirmed_project(project, am_client):
    assert am_client.post(f"/api/projects/{project['id']}/reopen").status_code == 200
    r = am_client.post(f"/api/projects/{project['id']}/drafts", json={})
    assert r.status_code == 409
    assert am_client.get(f"/api/projects/{project['id']}/drafts/current").status_code == 404


def test_deck_grounding_and_confidentiality(project, am_client):
    def deck(v):
        slides = [{"kind": "title", "title": "Judul", "bullets": [], "notes": "n"}]
        slides += [{"kind": "context", "title": f"Slide {i}", "notes": "Talk. Operator B already provides OTP today.",
                    "bullets": ["Turunkan NPL hingga 50%", "Operator B is the current vendor", "Fakta klien"],
                    "passage_ids": ["P999"], "source_ids": ["S77"], "problem_ids": ["Q42"]} for i in range(2, 13)]
        return {"slides": slides}
    set_llm(LLMClient(FakeProvider(overrides={"deck_content": deck})))
    d = _generate(am_client, project["id"])
    s = _main(d)[1]
    assert s["passage_ids"] == [] and s["source_ids"] == [] and s["problem_ids"] == []
    assert s["bullets"] == ["Turunkan NPL hingga 50% (perkiraan, perlu divalidasi)", "Fakta klien"]
    assert s["notes"] == "Talk."
    w = " ".join(d["warnings"])
    assert "removed 3 citation" in w and "to be validated" in w and "competitors or internal notes" in w


def test_solution_grounding(project, am_client):
    def solution(v):
        return {"name": "X", "headline": "h", "summary": "s", "how_it_fits_together": "-",
                "components": [{"product_name": "telcoscore", "role": "r", "problem_ids": ["Q1"], "passage_ids": ["P1"]},
                               {"product_name": "Made Up Product", "role": "r", "problem_ids": ["Q1"], "passage_ids": []}],
                "implementation": [{"name": "PoC", "duration": "2 weeks", "activities": [], "passage_ids": []}],
                "outcomes": [{"text": "NPL turun 90%", "problem_ids": ["Q1"], "passage_ids": [], "is_assumption": False}],
                "assumptions": [], "gaps": [], "next_steps": []}
    set_llm(LLMClient(FakeProvider(overrides={"integrated_solution": solution})))
    d = _generate(am_client, project["id"])
    sol = d["solution"]
    assert [c["product_name"] for c in sol["components"]] == ["TelcoScore"]  # exact name restored, invented one removed
    assert sol["implementation"][0]["duration"] is None
    assert sol["outcomes"][0]["is_assumption"] is True
    assert "NPL turun 90%" in next(s for s in d["slides"] if s["kind"] == "appendix_assumptions")["bullets"]


def test_regenerate_edit_restore(project, am_client):
    d1 = _generate(am_client, project["id"])
    base = f"/api/projects/{project['id']}/drafts"
    r = am_client.post(f"{base}/{d1['id']}/slides/3/regenerate", json={"instruction": "make it shorter"})
    assert r.status_code == 202
    run_pending()
    d2 = am_client.get(f"{base}/current").json()
    assert d2["version_no"] == 2 and d2["reason"] == "Regenerated slide 4"
    assert _main(d2)[3]["title"].endswith("✱") and len(_main(d2)[3]["bullets"]) <= 2
    assert [s["title"] for i, s in enumerate(_main(d2)) if i != 3] == [s["title"] for i, s in enumerate(_main(d1)) if i != 3]
    assert d2["script"]["sections"][3]["talk_track"].startswith("(revised: make it shorter)")
    assert am_client.post(f"{base}/{d1['id']}/slides/40/regenerate", json={}).status_code == 422

    r = am_client.patch(f"{base}/{d2['id']}/slides/1", json={"title": "Agenda kita", "bullets": ["Satu", f"{COMPETITOR} sudah dilayani", " "]})
    d3 = r.json()
    assert r.status_code == 200 and d3["version_no"] == 3
    assert _main(d3)[1]["title"] == "Agenda kita" and _main(d3)[1]["bullets"] == ["Satu"]

    assert am_client.post(f"{base}/{d3['id']}/script/opening/regenerate", json={"instruction": "warmer"}).status_code == 202
    assert am_client.post(f"{base}/{d3['id']}/script/bogus/regenerate", json={}).status_code == 422
    run_pending()
    d4 = am_client.get(f"{base}/current").json()
    assert d4["script"]["opening"].startswith("(revised)")

    d5 = am_client.post(f"{base}/{d1['id']}/restore").json()
    assert d5["version_no"] == 5 and [s["title"] for s in d5["slides"]] == [s["title"] for s in d1["slides"]]
    assert [x["version_no"] for x in am_client.get(base).json()] == [5, 4, 3, 2, 1]
    old = am_client.get(f"{base}/{d1['id']}").json()
    assert old["is_current"] is False


def test_translate_switches_language_and_keeps_structure(project, am_client):
    d1 = _generate(am_client, project["id"])
    base = f"/api/projects/{project['id']}/drafts"
    assert am_client.post(f"{base}/{d1['id']}/translate", json={"language": "id"}).status_code == 409
    assert am_client.post(f"{base}/{d1['id']}/translate", json={"language": "en"}).status_code == 202
    run_pending()
    d2 = am_client.get(f"{base}/current").json()
    assert d2["language"] == "en" and d2["reason"] == "Translated to English"
    m1, m2 = _main(d1), _main(d2)
    assert len(m1) == len(m2)
    assert all(b["title"].startswith("[EN]") for b in m2)
    assert [s["passage_ids"] for s in m1] == [s["passage_ids"] for s in m2]
    assert next(s for s in d2["slides"] if s["kind"] == "appendix_divider")["title"] == "Appendix"
    r = am_client.get(f"{base}/{d2['id']}/download/docx")
    import docx
    assert "Pitching script" in "\n".join(p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs)


def test_generate_in_english_directly(project, am_client):
    d = _generate(am_client, project["id"], language="en")
    assert d["language"] == "en" and _main(d)[1]["title"] == "Agenda"
    assert next(s for s in d["slides"] if s["kind"] == "appendix_sources")["title"] == "External sources"


def test_outdated_after_reconfirm(project, am_client):
    _generate(am_client, project["id"])
    am_client.post(f"/api/projects/{project['id']}/reopen")
    am_client.post(f"/api/projects/{project['id']}/confirm")
    assert am_client.get(f"/api/projects/{project['id']}/drafts/current").json()["outdated"] is True


def test_access(project, am_client, client):
    d = _generate(am_client, project["id"])
    make_user("am2@test.local", Role.am)
    make_user("mgr@test.local", Role.manager)
    login(client, "am2@test.local")
    assert client.get(f"/api/projects/{project['id']}/drafts/current").status_code == 404
    login(client, "mgr@test.local")
    assert client.get(f"/api/projects/{project['id']}/drafts/current").status_code == 200
    assert client.get(f"/api/projects/{project['id']}/drafts/{d['id']}/download/pdf").status_code == 200
    assert client.post(f"/api/projects/{project['id']}/drafts", json={}).status_code == 403


def test_official_toolkit_slides_in_appendix_and_template(kb, am_client, admin_client):
    # A rendered slide image for LokaSight (thumbnails are off in tests) and an uploaded .potx template.
    import pymupdf
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 160, 90), 0)
    pix.clear_with(200)
    with SessionLocal() as db:
        t = db.scalar(select(Toolkit).where(Toolkit.product_name == "LokaSight"))
        v = next(x for x in t.versions if x.is_current)
        key = storage.put_bytes(f"test/{uuid.uuid4()}.png", pix.tobytes("png"))
        db.add(SlideAsset(toolkit_version_id=v.id, slide_no=99, title="Paket LokaSight", image_path=key))
        db.commit()
    potx = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(neutral_template_bytes())) as src, zipfile.ZipFile(potx, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(b"presentation.main+xml", b"template.main+xml")
            dst.writestr(item, data)
    r = admin_client.post("/api/templates", data={"name": "Demo master", "make_default": "true"},
                          files={"file": ("master.potx", potx.getvalue())})
    assert r.status_code == 201, r.text

    project = _confirmed(am_client)
    d = _generate(am_client, project["id"])
    assert d["template_name"] == "Demo master"
    official = [s for s in d["slides"] if s["kind"] == "appendix_official_slide"]
    assert official and official[0]["title"] == "LokaSight — Paket LokaSight"
    r = am_client.get(f"/api/projects/{project['id']}/drafts/{d['id']}/download/pptx")
    prs = Presentation(io.BytesIO(r.content))
    idx = d["slides"].index(official[0])
    assert any(sh.shape_type == 13 for sh in prs.slides[idx].shapes)  # 13 = picture


# ------------------------------------------------------------------ unit checks
def _ctx(**kw) -> PitchContext:
    base = dict(project_id=uuid.uuid4(), client_name="C", industry="", persona="", pitch_length=30, language="id")
    base.update(kw)
    return PitchContext(**base)


def test_unit_timing_and_slide_count():
    script = {"sections": [{"slide_no": 1, "minutes": 10}, {"slide_no": 3, "minutes": 10}]}
    gen.normalise_timing(script, 4, 15)
    assert [s["slide_no"] for s in script["sections"]] == [1, 2, 3, 4]
    assert 11 <= sum(s["minutes"] for s in script["sections"]) <= 14
    w = []
    slides = [{"title": str(i)} for i in range(18)]
    out = gen.fit_slide_count(slides, w)
    assert len(out) == 15 and out[-1]["title"] == "17" and w


def test_unit_glossary_and_confidential_filters():
    ctx = _ctx(glossary=[{"term_en": "non-performing loan (NPL)", "term_id": "kredit bermasalah (NPL)", "keep_as_is": False},
                         {"term_en": "API", "term_id": "API", "keep_as_is": True}],
               competitor_names=["Operator B"])
    assert glossary_warnings(["Rising non-performing loan via API"], ctx) == ["Glossary: use “kredit bermasalah (NPL)” instead of “non-performing loan (NPL)”."]
    assert glossary_warnings(["kredit bermasalah naik"], ctx) == []
    slides = [{"title": "Applicants go to faster competitors", "bullets": ["ok", "operator b is cheaper"], "notes": "A. Already served by them."}]
    script = {"opening": "Hi. Operator B is there.", "closing": "", "sections": [], "discovery_questions": [], "objections": []}
    w = scrub_confidential(slides, script, ctx)
    assert slides[0]["title"] == "Applicants go to faster competitors"  # the generic word is allowed
    assert slides[0]["bullets"] == ["ok"] and slides[0]["notes"] == "A." and script["opening"] == "Hi."
    assert w
    s = [{"bullets": ["Biaya turun Rp 5 juta", "Naik 20%"], "passage_ids": ["P1"], "source_ids": []}]
    assert check_slides(s, _ctx(passages={"P1": {}})) == [] and s[0]["bullets"] == ["Biaya turun Rp 5 juta", "Naik 20%"]


def test_unit_inline_ids_are_stripped():
    s = [{"title": "Risk down [P3]", "bullets": ["Faster decisions [Q1, S2]", "Launch in Q3 2027"], "notes": "Say it [S1].",
          "passage_ids": [], "source_ids": []}]
    check_slides(s, _ctx())
    assert s[0]["title"] == "Risk down" and s[0]["bullets"] == ["Faster decisions", "Launch in Q3 2027"]
    assert s[0]["notes"] == "Say it."


def test_unit_open_template_accepts_potx():
    prs = open_template(neutral_template_bytes())
    assert len(prs.slides) == 0 and "Title Slide" in [l.name for l in prs.slide_layouts]


def test_unit_rendered_shapes_fit_the_slide():
    """Regression: placeholders of the widescreen template were once scaled twice and ran off the slide."""
    from app.services.pitch.render import render_pptx
    slides = [{"kind": "title", "title": "A fairly long title for the opening slide of the pitch", "bullets": [], "notes": "n"},
              {"kind": "context", "title": "x" * 100, "bullets": ["b" * 200, "short"], "notes": ""},
              {"kind": "appendix_official_slide", "section": "appendix", "title": "Missing image", "image_asset_id": "nope",
               "bullets": [], "notes": ""}]
    prs = Presentation(io.BytesIO(render_pptx({"slides": slides}, "Client", None, {})))
    for slide in prs.slides:
        for sh in slide.shapes:
            assert sh.left >= 0 and sh.left + sh.width <= prs.slide_width + 10, (sh.name, sh.left, sh.width)
            assert sh.top >= 0 and sh.height > 0 and sh.top + sh.height <= prs.slide_height + 10, (sh.name, sh.top, sh.height)
    assert "not available" in prs.slides[2].shapes[-1].text_frame.text
