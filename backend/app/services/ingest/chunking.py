"""Split parsed sections into overlapping chunks that never cross a page/slide/sheet boundary.

Keeping chunks inside one location means every citation points to one exact page or slide.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.ingest.parsers import Section


@dataclass
class ChunkDraft:
    text: str
    location: dict


def _split_units(text: str) -> list[str]:
    """Paragraphs first; very long paragraphs are split into sentences."""
    units: list[str] = []
    for para in re.split(r"\n\s*\n|\n(?=[-•*] )", text):
        para = para.strip()
        if not para:
            continue
        units.append(para)
    return units


def _hard_split(unit: str, target: int) -> list[str]:
    if len(unit) <= target:
        return [unit]
    sentences = re.split(r"(?<=[.!?])\s+|\n", unit)
    out, buf = [], ""
    for s in sentences:
        if len(s) > target:  # a single giant "sentence" (e.g. a table row dump): cut by length
            if buf:
                out.append(buf)
                buf = ""
            out.extend(s[i : i + target] for i in range(0, len(s), target))
            continue
        if len(buf) + len(s) + 1 > target and buf:
            out.append(buf)
            buf = s
        else:
            buf = f"{buf} {s}".strip()
    if buf:
        out.append(buf)
    return out


def chunk_section(section: Section, target: int = 1200, overlap: int = 200) -> list[ChunkDraft]:
    text = section.text.strip()
    if not text:
        return []
    loc = section.location()
    if len(text) <= target:
        return [ChunkDraft(text, loc)]

    units: list[str] = []
    for u in _split_units(text):
        units.extend(_hard_split(u, target))

    chunks: list[str] = []
    buf: list[str] = []
    size = 0
    for u in units:
        if size + len(u) > target and buf:
            chunks.append("\n".join(buf))
            # carry the tail of the previous chunk forward as overlap
            tail: list[str] = []
            tail_size = 0
            for prev in reversed(buf):
                if tail_size + len(prev) > overlap:
                    break
                tail.insert(0, prev)
                tail_size += len(prev)
            buf, size = tail, tail_size
        buf.append(u)
        size += len(u)
    if buf:
        chunks.append("\n".join(buf))
    return [ChunkDraft(c, loc) for c in chunks]


def chunk_sections(sections: list[Section], target: int = 1200, overlap: int = 200) -> list[ChunkDraft]:
    out: list[ChunkDraft] = []
    for s in sections:
        out.extend(chunk_section(s, target, overlap))
    return out
