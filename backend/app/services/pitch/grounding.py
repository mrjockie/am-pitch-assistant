"""Checks applied to every generated draft before it is saved.

They never silently trust the model:
- citation ids must exist in the context (P# passages, S# sources, Q# problems); others are removed;
- solution components must be selected products;
- outcomes without a supporting passage are labelled as assumptions;
- percentages / money amounts on a slide with no citation are flagged "to be validated";
- confidential content (competitor names, 'already served' wording) is removed from client-facing text;
- glossary terms not used in the target language are reported.
Each check returns human-readable warnings that the UI shows next to the draft.
"""
from __future__ import annotations

import re

from app.services.pitch.context import PitchContext, plain

# Only the AM's internal labels are filtered generically; the word "competitor" itself is fine
# ("applicants move to faster competitors" is a legitimate client problem).
CONFIDENTIAL_WORDS = r"(already served|sudah dilayani|current vendor|vendor saat ini|incumbent)"
FIGURE = re.compile(r"(\d+([.,]\d+)?\s?%|\b(rp|idr|usd)\s?\d|\d+\s?(juta|miliar|million|billion)\b)", re.I)
UNVALIDATED = {"id": " (perkiraan, perlu divalidasi)", "en": " (estimate, to be validated)"}


def _clean_ids(ids: list[str], allowed: set[str], prefix: str) -> tuple[list[str], int]:
    out, dropped = [], 0
    for raw in ids or []:
        i = str(raw).strip().strip("[]").upper()
        if not i.startswith(prefix) and i.isdigit():
            i = f"{prefix}{i}"
        if i in allowed and i not in out:
            out.append(i)
        else:
            dropped += 1
    return out, dropped


def clean_refs(item: dict, ctx: PitchContext, warnings: list[str], where: str) -> None:
    dropped = 0
    if "passage_ids" in item:
        item["passage_ids"], d = _clean_ids(item["passage_ids"], set(ctx.passages), "P")
        dropped += d
    if "source_ids" in item:
        item["source_ids"], d = _clean_ids(item["source_ids"], set(ctx.sources), "S")
        dropped += d
    if "problem_ids" in item:
        item["problem_ids"], d = _clean_ids(item["problem_ids"], {p["qid"] for p in ctx.problems}, "Q")
        dropped += d
    if dropped:
        warnings.append(f"{where}: removed {dropped} citation(s) that did not match the provided material.")


def check_solution(sol: dict, ctx: PitchContext) -> list[str]:
    w: list[str] = []
    allowed = {name.lower(): name for name in ctx.products}
    kept = []
    for c in sol.get("components", []):
        name = allowed.get((c.get("product_name") or "").strip().lower())
        if name is None:
            w.append(f"Solution: removed component '{c.get('product_name')}' — it is not a selected product.")
            continue
        c["product_name"] = name
        clean_refs(c, ctx, w, f"Component {name}")
        kept.append(c)
    sol["components"] = kept
    for s in sol.get("implementation", []):
        clean_refs(s, ctx, w, f"Implementation '{s.get('name')}'")
        if s.get("duration") and not s.get("passage_ids"):
            w.append(f"Implementation '{s.get('name')}': duration '{s['duration']}' has no toolkit source; removed.")
            s["duration"] = None
    for o in sol.get("outcomes", []):
        clean_refs(o, ctx, w, "Outcome")
        if not o.get("passage_ids") and not o.get("is_assumption"):
            o["is_assumption"] = True
            w.append(f"Outcome labelled as an assumption (no toolkit source): “{o['text'][:80]}”")
    gaps = [g for g in sol.get("gaps", []) if g.get("problem_id") in {p["qid"] for p in ctx.problems}]
    known_gaps = {g["problem_id"] for g in gaps}
    for p in ctx.problems:
        if not p["products"] and p["qid"] not in known_gaps:
            gaps.append({"problem_id": p["qid"], "note": p["gap_note"] or "No product in the knowledge base yet."})
    sol["gaps"] = gaps
    return w


INLINE_ID = re.compile(r"\s*\[(?:[PQS]\d+(?:\s*,\s*)?)+\]")


def strip_inline_ids(text: str) -> str:
    """Remove citation markers such as [P3] or [Q1, S2] from client-facing text (ids belong in id fields)."""
    return INLINE_ID.sub("", text) if text else text


def check_slides(slides: list[dict], ctx: PitchContext) -> list[str]:
    w: list[str] = []
    for n, s in enumerate(slides, start=1):
        for key in ("title", "subtitle", "notes"):
            s[key] = strip_inline_ids(s.get(key))
        s["bullets"] = [strip_inline_ids(b) for b in s.get("bullets", [])]
        clean_refs(s, ctx, w, f"Slide {n}")
        if not s.get("passage_ids") and not s.get("source_ids"):
            for i, b in enumerate(s.get("bullets", [])):
                if FIGURE.search(b) and UNVALIDATED["en"].strip() not in b and UNVALIDATED["id"].strip() not in b:
                    s["bullets"][i] = b + UNVALIDATED.get(ctx.language, UNVALIDATED["en"])
                    w.append(f"Slide {n}: figure without a source marked “to be validated”: “{b[:70]}”")
    return w


def _confidential_pattern(ctx: PitchContext) -> re.Pattern:
    names = [re.escape(n) for n in ctx.competitor_names if len(n.strip()) >= 2]
    return re.compile(r"\b(" + "|".join(names + [CONFIDENTIAL_WORDS]) + r")\b", re.I)


def _strip_sentences(text: str, pat: re.Pattern) -> tuple[str, int]:
    if not text or not pat.search(text):
        return text, 0
    parts = re.split(r"(?<=[.!?])\s+", text)
    kept = [p for p in parts if not pat.search(p)]
    return " ".join(kept).strip(), len(parts) - len(kept)


def scrub_confidential(slides: list[dict], script: dict | None, ctx: PitchContext) -> list[str]:
    """Remove competitor names and 'already served' notes from client-facing slides and the script."""
    pat = _confidential_pattern(ctx)
    removed = 0
    for s in slides:
        before = len(s.get("bullets", []))
        s["bullets"] = [b for b in s.get("bullets", []) if not pat.search(b)]
        removed += before - len(s["bullets"])
        for key in ("title", "subtitle", "notes"):
            if s.get(key):
                s[key], n = _strip_sentences(s[key], pat)
                removed += n
    if script:
        for key in ("opening", "closing"):
            script[key], n = _strip_sentences(script.get(key) or "", pat)
            removed += n
        for sec in script.get("sections", []):
            for key in ("talk_track", "transition"):
                if sec.get(key):
                    sec[key], n = _strip_sentences(sec[key], pat)
                    removed += n
        before = len(script.get("discovery_questions", [])) + len(script.get("objections", []))
        script["discovery_questions"] = [q for q in script.get("discovery_questions", []) if not pat.search(q)]
        script["objections"] = [o for o in script.get("objections", [])
                                if not pat.search(o.get("objection", "")) and not pat.search(o.get("response", ""))]
        removed += before - len(script["discovery_questions"]) - len(script["objections"])
        for o in script["objections"]:
            clean_refs(o, ctx, [], "Objection")
    return [f"Removed {removed} sentence(s)/bullet(s) mentioning competitors or internal notes."] if removed else []


def glossary_warnings(texts: list[str], ctx: PitchContext) -> list[str]:
    """In Indonesian output, report English glossary terms used where an Indonesian term is preferred."""
    if ctx.language != "id":
        return []
    blob = " ".join(texts).lower()
    out = []
    for g in ctx.glossary:
        if g["keep_as_is"]:
            continue
        en, id_ = plain(g["term_en"]).lower(), plain(g["term_id"]).lower()
        if en and id_ and en != id_ and re.search(rf"(?<![a-z]){re.escape(en)}", blob) and id_ not in blob:
            out.append(f"Glossary: use “{g['term_id']}” instead of “{g['term_en']}”.")
    return out


def all_texts(slides: list[dict], script: dict) -> list[str]:
    texts = []
    for s in slides:
        texts += [s.get("title") or "", s.get("subtitle") or "", s.get("notes") or "", *s.get("bullets", [])]
    texts += [script.get("opening") or "", script.get("closing") or ""]
    texts += [sec.get("talk_track") or "" for sec in script.get("sections", [])]
    return texts
