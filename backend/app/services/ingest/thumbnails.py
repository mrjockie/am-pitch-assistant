"""Render slides / PDF pages to PNG so official product slides can be reused in deck appendices.

PPTX -> PDF uses LibreOffice (soffice) in headless mode; PDF -> PNG uses PyMuPDF. Best-effort:
if LibreOffice is missing, ingestion continues without thumbnails.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


def soffice_binary() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def pptx_to_pdf(data: bytes, timeout: int = 180) -> bytes | None:
    binary = soffice_binary()
    if not binary:
        log.warning("LibreOffice not found; skipping slide thumbnails")
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "deck.pptx"
        src.write_bytes(data)
        profile = Path(tmp) / "profile"
        try:
            subprocess.run(
                [binary, f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf",
                 "--outdir", tmp, str(src)],
                check=True, timeout=timeout, capture_output=True,
            )
        except (subprocess.SubprocessError, OSError) as e:
            log.warning("PPTX to PDF conversion failed: %s", e)
            return None
        out = Path(tmp) / "deck.pdf"
        return out.read_bytes() if out.exists() else None


def render_pdf_pages(pdf: bytes, max_pages: int = 80, width_px: int = 960) -> list[bytes]:
    import pymupdf

    images = []
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        zoom = width_px / max(page.rect.width, 1)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        images.append(pix.tobytes("png"))
    doc.close()
    return images
