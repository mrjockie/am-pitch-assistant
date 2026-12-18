import pytest

from app.services.ingest.chunking import chunk_section, chunk_sections
from app.services.ingest.parsers import (
    Section,
    UnsupportedFileType,
    detect_language,
    file_kind,
    parse,
)
from tests.conftest import seed_file


def test_file_kind_accepts_supported_and_rejects_others():
    assert file_kind("Deck.PPTX") == "pptx"
    assert file_kind("a.b.pdf") == "pdf"
    with pytest.raises(UnsupportedFileType):
        file_kind("notes.txt")
    with pytest.raises(UnsupportedFileType):
        file_kind("noextension")


def test_pdf_keeps_page_numbers():
    doc = parse(seed_file("TelcoScore_Sales_Toolkit_v2.1.pdf"), "pdf")
    assert doc.page_count == 8
    impact = next(s for s in doc.sections if "Gini" in s.text)
    assert impact.kind == "page" and impact.number == 4
    assert impact.title.startswith("Business impact")


def test_pptx_extracts_slides_tables_and_notes():
    doc = parse(seed_file("LokaSight_Sales_Toolkit_2026.pptx"), "pptx")
    assert [s.number for s in doc.sections] == list(range(1, 9))
    table_slide = doc.sections[-1]
    assert table_slide.title == "Paket LokaSight"
    assert "Enterprise | Nasional | Mingguan + API" in table_slide.text
    assert "[Speaker notes]" in doc.sections[1].text


def test_docx_splits_by_heading_and_reads_tables():
    doc = parse(seed_file("VeriFi_Identity_Toolkit.docx"), "docx")
    titles = [s.title for s in doc.sections]
    assert "Key capabilities" in titles and "Pricing" in titles
    pricing = next(s for s in doc.sections if s.title == "Pricing")
    assert "SIM Swap Check | Per hit" in pricing.text


def test_xlsx_one_section_per_sheet():
    doc = parse(seed_file("TelcoScore_Commercial_Model.xlsx"), "xlsx")
    assert [s.sheet for s in doc.sections] == ["Pricing tiers", "Options"]
    assert "Enterprise | 500001 | | 1200" in doc.sections[0].text


def test_detect_language():
    assert detect_language("Platform insight lokasi yang teragregasi dan dianonimkan untuk pemerintah") == "id"
    assert detect_language("The API returns a score for the applicant and the lender") == "en"
    assert detect_language("12345") is None


def test_short_section_is_one_chunk():
    s = Section("page", 3, "Short text.", title="T")
    chunks = chunk_section(s, target=500, overlap=50)
    assert len(chunks) == 1
    assert chunks[0].location == {"kind": "page", "number": 3, "sheet": None, "section_title": "T"}


def test_long_section_splits_with_overlap_and_keeps_location():
    paras = [f"Paragraph {i}. " + ("word " * 40).strip() + "." for i in range(20)]
    s = Section("slide", 7, "\n\n".join(paras), title="Long")
    chunks = chunk_section(s, target=600, overlap=250)
    assert len(chunks) > 3
    assert all(c.location["number"] == 7 for c in chunks)
    assert all(len(c.text) <= 600 + 250 for c in chunks)
    # consecutive chunks share text (overlap)
    assert chunks[1].text.split("\n")[0] in chunks[0].text
    # every paragraph survives
    joined = "\n".join(c.text for c in chunks)
    assert all(f"Paragraph {i}." in joined for i in range(20))


def test_giant_unbroken_text_is_cut():
    s = Section("sheet", 1, "x" * 5000, sheet="S")
    chunks = chunk_section(s, target=1000, overlap=0)
    assert len(chunks) == 5


def test_chunks_never_cross_sections():
    secs = [Section("page", 1, "alpha " * 50), Section("page", 2, "beta " * 50)]
    chunks = chunk_sections(secs, target=120, overlap=20)
    for c in chunks:
        assert not ("alpha" in c.text and "beta" in c.text)
