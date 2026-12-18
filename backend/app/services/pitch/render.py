"""Render a pitch draft to files: PPTX (deck, speaker notes, appendix with official toolkit slides),
DOCX and PDF (pitching script). Rendering is deterministic and fast, so files are built on download.
"""
from __future__ import annotations

import copy
import html
import io
import re
import zipfile
from datetime import date

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.util import Emu, Inches, Pt

ACCENT = RGBColor(0xC8, 0x10, 0x2E)
WIDE = (Inches(13.333), Inches(7.5))

L10N = {
    "id": {"appendix": "Lampiran", "sources": "Sumber eksternal", "assumptions": "Asumsi yang perlu divalidasi",
           "retrieved": "diakses", "product": "Detail produk", "script": "Naskah presentasi",
           "internal": "Internal — untuk Account Manager, jangan dibagikan ke klien", "minutes": "menit",
           "opening": "Pembukaan", "closing": "Penutup", "questions": "Pertanyaan discovery",
           "objections": "Menjawab keberatan", "slide": "Slide", "transition": "Transisi", "meeting": "Pertemuan dengan",
           "length": "Durasi", "solution": "Solusi terintegrasi", "toolkit_refs": "Referensi toolkit (untuk AM)"},
    "en": {"appendix": "Appendix", "sources": "External sources", "assumptions": "Assumptions to validate",
           "retrieved": "retrieved", "product": "Product details", "script": "Pitching script",
           "internal": "Internal — for the Account Manager, do not share with the client", "minutes": "min",
           "opening": "Opening", "closing": "Closing", "questions": "Discovery questions",
           "objections": "Handling objections", "slide": "Slide", "transition": "Transition", "meeting": "Meeting with",
           "length": "Length", "solution": "Integrated solution", "toolkit_refs": "Toolkit references (for the AM)"},
}


# ------------------------------------------------------------------ templates
def open_template(data: bytes) -> Presentation:
    """Open a .pptx or .potx (a .potx only differs by its main content type)."""
    try:
        return Presentation(io.BytesIO(data))
    except ValueError:
        src = zipfile.ZipFile(io.BytesIO(data))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                content = src.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    content = content.replace(b"presentationml.template.main+xml", b"presentationml.presentation.main+xml")
                dst.writestr(item, content)
        return Presentation(io.BytesIO(out.getvalue()))


def neutral_template_bytes() -> bytes:
    """A plain 16:9 template (python-pptx defaults stretched to widescreen, red accent bar).
    Used when no template has been uploaded; also saved as the demo master template by the seed script."""
    prs = Presentation()
    scale = WIDE[0] / prs.slide_width
    prs.slide_width, prs.slide_height = WIDE
    master = prs.slide_master
    # Layouts first: a layout placeholder without its own position reports the master's (still unscaled) one,
    # and gets an explicit scaled position. Scaling the master first would scale those twice.
    for owner in [*master.slide_layouts, master]:
        for ph in owner.placeholders:
            left, top, width, height = ph.left, ph.top, ph.width, ph.height
            if None in (left, top, width, height):
                continue
            # Write all four: setting only x/width on an inherited position would create top=0, height=0.
            ph.left, ph.top = Emu(int(left * scale)), Emu(top)
            ph.width, ph.height = Emu(int(width * scale)), Emu(height)
    # The master's shape collection has no add_shape(): draw the bar on a scratch slide and move its XML.
    scratch = prs.slides.add_slide(prs.slide_layouts[6])
    bar = scratch.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.12))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    master.shapes._spTree.insert(2, copy.deepcopy(bar._element))
    _clear_slides(prs)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _clear_slides(prs: Presentation) -> None:
    ids = prs.slides._sldIdLst
    for sld in list(ids):
        prs.part.drop_rel(sld.rId)
        ids.remove(sld)


def _layout(prs: Presentation, kind: str):
    names = {
        "title": ["title slide", "judul"],
        "section": ["section header", "section", "divider", "bagian"],
        "content": ["title and content", "content", "konten", "isi"],
        "title_only": ["title only", "judul saja"],
    }[kind]
    layouts = list(prs.slide_layouts)
    for want in names:
        for lay in layouts:
            if want in lay.name.lower():
                return lay
    fallback = {"title": 0, "section": 2, "content": 1, "title_only": 5}[kind]
    return layouts[min(fallback, len(layouts) - 1)]


def _placeholder(slide, *types):
    for ph in slide.placeholders:
        if ph.placeholder_format.type in types:
            return ph
    return None


def _body(slide):
    for ph in slide.placeholders:
        t = ph.placeholder_format.type
        if t in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT) and ph.placeholder_format.idx != 0:
            return ph
    return None


def _set_title(slide, text: str) -> None:
    ph = _placeholder(slide, PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
    if ph is not None:
        ph.text = text
        size = 24 if len(text) > 90 else 28 if len(text) > 55 else None
        if size:
            for r in ph.text_frame.paragraphs[0].runs:
                r.font.size = Pt(size)
    else:
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(12), Inches(1))
        box.text_frame.text = text
        box.text_frame.paragraphs[0].runs[0].font.size = Pt(32)


def _set_bullets(slide, prs, bullets: list[str]) -> None:
    body = _body(slide)
    if body is None:
        body = slide.shapes.add_textbox(Inches(0.8), Inches(1.7), prs.slide_width - Inches(1.6), Inches(5))
    tf = body.text_frame
    tf.word_wrap = True
    for i, b in enumerate(bullets):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.text = b
        para.level = 0
        longest = max((len(x) for x in bullets), default=0)
        size = 14 if longest > 160 or len(bullets) > 6 else 18 if longest > 90 or len(bullets) > 4 else None
        if size:
            for r in para.runs:
                r.font.size = Pt(size)


def _remove_empty_placeholders(slide) -> None:
    for ph in list(slide.placeholders):
        if ph.has_text_frame and not ph.text_frame.text.strip():
            ph._element.getparent().remove(ph._element)


def render_pptx(draft: dict, client_name: str, template: bytes | None, images: dict[str, bytes]) -> bytes:
    """`images`: slide-asset id -> PNG bytes for appendix slides that reuse official toolkit slides."""
    prs = open_template(template) if template else open_template(neutral_template_bytes())
    _clear_slides(prs)
    for s in draft["slides"]:
        kind = s.get("kind", "")
        if kind == "title":
            slide = prs.slides.add_slide(_layout(prs, "title"))
            _set_title(slide, s["title"])
            sub = _placeholder(slide, PP_PLACEHOLDER.SUBTITLE)
            subtitle = s.get("subtitle") or " · ".join(filter(None, [client_name, date.today().strftime("%d %B %Y")]))
            if sub is not None:
                sub.text = subtitle
        elif kind == "appendix_divider":
            slide = prs.slides.add_slide(_layout(prs, "section"))
            _set_title(slide, s["title"])
        elif kind == "appendix_official_slide" and s.get("image_asset_id") in images:
            slide = prs.slides.add_slide(_layout(prs, "title_only"))
            _set_title(slide, s["title"])
            top = Inches(1.5)
            max_w, max_h = prs.slide_width - Inches(1.2), prs.slide_height - top - Inches(0.4)
            pic = slide.shapes.add_picture(io.BytesIO(images[s["image_asset_id"]]), Inches(0.6), top)
            ratio = min(max_w / pic.width, max_h / pic.height)
            pic.width, pic.height = int(pic.width * ratio), int(pic.height * ratio)
            pic.left = int((prs.slide_width - pic.width) / 2)
        else:
            slide = prs.slides.add_slide(_layout(prs, "content"))
            _set_title(slide, s["title"])
            bullets = list(s.get("bullets") or [])
            if kind == "appendix_official_slide":
                bullets = bullets or ["(Official toolkit slide image not available — see the toolkit in the knowledge base.)"]
            if s.get("subtitle") and not bullets:
                bullets = [s["subtitle"]]
            _set_bullets(slide, prs, bullets)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
        _remove_empty_placeholders(slide)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ script
def _script_blocks(draft: dict, meta: dict) -> list[tuple[str, str]]:
    """Script as (kind, text) blocks shared by the DOCX and PDF renderers.
    kinds: h1, h2, h3, meta, p, bullet, small"""
    t = L10N.get(draft["language"], L10N["en"])
    sol, script = draft["solution"], draft["script"]
    main = [s for s in draft["slides"] if s.get("section", "main") == "main"]
    b: list[tuple[str, str]] = [
        ("small", t["internal"]),
        ("h1", f"{t['script']} — {meta['client_name']}"),
        ("meta", f"{t['meeting']}: {meta.get('persona') or '-'} · {t['length']}: {meta['pitch_length']} {t['minutes']} · v{meta['version_no']}"),
        ("h2", t["solution"]),
        ("p", f"{sol.get('name', '')}: {sol.get('headline', '')}"),
        ("p", sol.get("summary", "")),
        ("h2", t["opening"]),
        ("p", script.get("opening", "")),
    ]
    for sec in script.get("sections", []):
        n = sec.get("slide_no")
        title = sec.get("title") or (main[n - 1]["title"] if n and 0 < n <= len(main) else "")
        b.append(("h3", f"{t['slide']} {n}: {title} ({sec.get('minutes', 0):g} {t['minutes']})"))
        b.append(("p", sec.get("talk_track", "")))
        if sec.get("transition"):
            b.append(("small", f"{t['transition']}: {sec['transition']}"))
    b += [("h2", t["closing"]), ("p", script.get("closing", ""))]
    if script.get("discovery_questions"):
        b.append(("h2", t["questions"]))
        b += [("bullet", q) for q in script["discovery_questions"]]
    if script.get("objections"):
        b.append(("h2", t["objections"]))
        for o in script["objections"]:
            b.append(("h3", o.get("objection", "")))
            b.append(("p", o.get("response", "")))
    refs = meta.get("references") or []
    if refs:
        b.append(("h2", t["toolkit_refs"]))
        b += [("small", r) for r in refs]
    return [(k, v) for k, v in b if v]


def render_docx(draft: dict, meta: dict) -> bytes:
    import docx
    from docx.shared import Pt as DPt, RGBColor as DRGB

    d = docx.Document()
    for kind, text in _script_blocks(draft, meta):
        if kind == "h1":
            d.add_heading(text, level=0)
        elif kind == "h2":
            d.add_heading(text, level=1)
        elif kind == "h3":
            d.add_heading(text, level=2)
        elif kind == "bullet":
            d.add_paragraph(text, style="List Bullet")
        else:
            para = d.add_paragraph()
            run = para.add_run(text)
            if kind in ("small", "meta"):
                run.font.size = DPt(9)
                run.font.color.rgb = DRGB(0x64, 0x74, 0x8B)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def render_pdf(draft: dict, meta: dict) -> bytes:
    import pymupdf

    tags = {"h1": "h1", "h2": "h2", "h3": "h3", "p": "p", "meta": "p class='meta'", "small": "p class='small'"}
    parts, in_list = [], False
    for kind, text in _script_blocks(draft, meta):
        esc = html.escape(text).replace("\n", "<br/>")
        if kind == "bullet":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{esc}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        tag = tags[kind]
        parts.append(f"<{tag}>{esc}</{tag.split()[0]}>")
    if in_list:
        parts.append("</ul>")
    css = ("body{font-family:sans-serif;font-size:10.5pt;line-height:1.4} h1{font-size:18pt;color:#C8102E} "
           "h2{font-size:13pt;margin-top:12pt} h3{font-size:11pt;margin-top:8pt} .meta,.small{font-size:8.5pt;color:#64748B}")
    story = pymupdf.Story(html="".join(parts), user_css=css)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    rect = pymupdf.paper_rect("a4")
    area = rect + (50, 50, -50, -50)
    more = True
    while more:
        dev = writer.begin_page(rect)
        more, _ = story.place(area)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:60] or "pitch"
