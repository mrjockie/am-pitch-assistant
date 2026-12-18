"""Extract text, tables and slide content from toolkit files, keeping the location of every piece.

Each parser returns a ParsedDocument whose sections carry a location (page / slide / sheet / heading),
so every retrieved chunk can be cited back to an exact place in the source file.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

SUPPORTED = {"pdf", "pptx", "docx", "xlsx"}


class UnsupportedFileType(ValueError):
    pass


@dataclass
class Section:
    kind: str  # page | slide | sheet | section
    number: int | None
    text: str
    title: str | None = None
    sheet: str | None = None

    def location(self) -> dict:
        return {"kind": self.kind, "number": self.number, "sheet": self.sheet, "section_title": self.title}


@dataclass
class ParsedDocument:
    sections: list[Section] = field(default_factory=list)
    page_count: int = 0
    image_count: int = 0

    @property
    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.sections if s.text.strip())


def file_kind(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED:
        raise UnsupportedFileType(f"Unsupported file type '.{ext}'. Use PDF, PPTX, DOCX or XLSX.")
    return ext


def parse(data: bytes, kind: str) -> ParsedDocument:
    if kind == "pdf":
        return parse_pdf(data)
    if kind == "pptx":
        return parse_pptx(data)
    if kind == "docx":
        return parse_docx(data)
    if kind == "xlsx":
        return parse_xlsx(data)
    raise UnsupportedFileType(kind)


def _clean(text: str) -> str:
    text = text.replace("\x00", "").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _first_line(text: str, max_len: int = 120) -> str | None:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:max_len]
    return None


def _rows_to_text(rows: list[list[str]]) -> str:
    out = []
    for row in rows:
        cells = [c.strip() for c in row]
        if any(cells):
            out.append(" | ".join(cells))
    return "\n".join(out)


# ---------------------------------------------------------------- PDF
def parse_pdf(data: bytes) -> ParsedDocument:
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    parsed = ParsedDocument(page_count=doc.page_count)
    for i, page in enumerate(doc, start=1):
        text = page.get_text("text") or ""
        parts = [text]
        try:
            for table in page.find_tables().tables:
                rows = [[c if c is not None else "" for c in r] for r in table.extract()]
                if rows:
                    parts.append("[Table]\n" + _rows_to_text(rows))
        except Exception:  # table detection is best-effort
            pass
        parsed.image_count += len(page.get_images(full=False))
        body = _clean("\n\n".join(parts))
        if body:
            parsed.sections.append(Section("page", i, body, title=_first_line(body)))
    doc.close()
    return parsed


# ---------------------------------------------------------------- PPTX
def _shape_texts(shape, counter: dict) -> list[str]:
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    texts: list[str] = []
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for s in shape.shapes:
            texts.extend(_shape_texts(s, counter))
        return texts
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        counter["images"] += 1
    if getattr(shape, "has_table", False) and shape.has_table:
        rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
        texts.append("[Table]\n" + _rows_to_text(rows))
    elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        t = shape.text_frame.text
        if t.strip():
            texts.append(t)
    if getattr(shape, "has_chart", False) and shape.has_chart:
        chart = shape.chart
        try:
            title = chart.chart_title.text_frame.text if chart.has_title else ""
        except Exception:
            title = ""
        texts.append(f"[Chart] {title}".strip())
    return texts


def parse_pptx(data: bytes) -> ParsedDocument:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    parsed = ParsedDocument(page_count=len(prs.slides))
    counter = {"images": 0}
    for i, slide in enumerate(prs.slides, start=1):
        title = None
        if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text_frame.text.strip() or None
        texts: list[str] = []
        for shape in slide.shapes:
            texts.extend(_shape_texts(shape, counter))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text if slide.notes_slide.notes_text_frame else ""
            if notes.strip():
                texts.append("[Speaker notes]\n" + notes)
        body = _clean("\n".join(texts))
        if body:
            parsed.sections.append(Section("slide", i, body, title=title or _first_line(body)))
    parsed.image_count = counter["images"]
    return parsed


# ---------------------------------------------------------------- DOCX
def parse_docx(data: bytes) -> ParsedDocument:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(data))
    parsed = ParsedDocument(image_count=len(d.inline_shapes))
    current_title: str | None = None
    buf: list[str] = []
    n = 0

    def flush():
        nonlocal buf, n
        body = _clean("\n".join(buf))
        if body:
            n += 1
            parsed.sections.append(Section("section", n, body, title=current_title or _first_line(body)))
        buf = []

    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            style = (p.style.name or "") if p.style is not None else ""
            text = p.text.strip()
            if style.lower().startswith("heading") or style.lower() == "title":
                if text:
                    flush()
                    current_title = text
                    buf.append(text)
                continue
            if text:
                buf.append(text)
        elif tag == "tbl":
            t = Table(child, d)
            rows = [[c.text for c in r.cells] for r in t.rows]
            buf.append("[Table]\n" + _rows_to_text(rows))
    flush()
    parsed.page_count = len(parsed.sections)
    return parsed


# ---------------------------------------------------------------- XLSX
def parse_xlsx(data: bytes) -> ParsedDocument:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    parsed = ParsedDocument(page_count=len(wb.sheetnames))
    for i, ws in enumerate(wb.worksheets, start=1):
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else str(v) for v in row]
            if any(c.strip() for c in cells):
                rows.append(cells)
        body = _clean(_rows_to_text(rows))
        if body:
            parsed.sections.append(Section("sheet", i, body, title=ws.title, sheet=ws.title))
    wb.close()
    return parsed


# ---------------------------------------------------------------- language
_ID_WORDS = {"yang", "dan", "untuk", "dengan", "dari", "ini", "adalah", "dalam", "pada", "tidak", "dapat", "kami", "atau", "akan"}
_EN_WORDS = {"the", "and", "for", "with", "from", "this", "is", "in", "on", "not", "can", "we", "or", "will", "of"}


def detect_language(text: str) -> str | None:
    words = re.findall(r"[a-zA-Z]+", text.lower()[:20000])
    if not words:
        return None
    id_score = sum(w in _ID_WORDS for w in words)
    en_score = sum(w in _EN_WORDS for w in words)
    if id_score == en_score == 0:
        return None
    return "id" if id_score > en_score else "en"
