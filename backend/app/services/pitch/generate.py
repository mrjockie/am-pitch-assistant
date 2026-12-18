"""Generate, regenerate and translate pitch drafts (background jobs).

generate_pitch:  confirmed project -> integrated solution -> main slides -> script -> appendix -> checks -> v(n)
regenerate_slide / regenerate_script_part / translate_draft: copy the current draft, change one part, -> v(n+1)
Every new version is a full copy, so the AM can always go back.
"""
from __future__ import annotations

import copy
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import DeckTemplate, PitchDraft, PitchProject, ProjectStatus, SlideAsset, Toolkit
from app.services import storage
from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import (
    DeckContent,
    IntegratedSolution,
    PitchScript,
    ScriptPart,
    SlideRegeneration,
    TranslatedDraft,
)
from app.services.pitch import grounding as g
from app.services.pitch.context import PitchContext, build_context, dumps
from app.services.pitch.render import L10N
from app.services.learning import PITCH_PROMPTS, prompt_versions
from app.worker.queue import JobContext, handler

GENERATE_JOB = "generate_pitch"
REGEN_SLIDE_JOB = "regenerate_slide"
REGEN_SCRIPT_JOB = "regenerate_script_part"
TRANSLATE_JOB = "translate_draft"

SLIDE_TARGET = {15: 10, 30: 12, 45: 15}
MIN_MAIN, MAX_MAIN = 10, 15
OFFICIAL_SLIDES_PER_PRODUCT = 2
SCRIPT_PARTS = ("opening", "closing", "discovery_questions", "objections")


class PitchError(RuntimeError):
    pass


# ------------------------------------------------------------------ helpers
def current_draft(db: Session, project_id: uuid.UUID) -> PitchDraft | None:
    return db.scalar(select(PitchDraft).where(PitchDraft.project_id == project_id)
                     .order_by(PitchDraft.version_no.desc()).limit(1))


def _next_version(db: Session, project_id: uuid.UUID) -> int:
    return (db.scalar(select(func.max(PitchDraft.version_no)).where(PitchDraft.project_id == project_id)) or 0) + 1


def _default_template(db: Session) -> DeckTemplate | None:
    return db.scalar(select(DeckTemplate).where(DeckTemplate.is_default.is_(True)).limit(1))


def main_slides(slides: list[dict]) -> list[dict]:
    return [s for s in slides if s.get("section", "main") == "main"]


def fit_slide_count(slides: list[dict], warnings: list[str]) -> list[dict]:
    if len(slides) > MAX_MAIN:
        warnings.append(f"The model wrote {len(slides)} main slides; trimmed to {MAX_MAIN} (closing slide kept).")
        slides = slides[:MAX_MAIN - 1] + slides[-1:]
    elif len(slides) < MIN_MAIN:
        warnings.append(f"Only {len(slides)} main slides (target {MIN_MAIN}–{MAX_MAIN}).")
    return slides


def normalise_timing(script: dict, n_slides: int, pitch_length: int) -> None:
    """One section per main slide; minutes scaled so the talk uses ~85% of the slot (rest is discussion)."""
    by_no = {s.get("slide_no"): s for s in script.get("sections", [])}
    script["sections"] = [by_no.get(i) or {"slide_no": i, "title": "", "minutes": 1, "talk_track": "", "transition": None}
                          for i in range(1, n_slides + 1)]
    target = pitch_length * 0.85
    total = sum(max(float(s.get("minutes") or 0), 0.0) for s in script["sections"]) or 1.0
    for s in script["sections"]:
        s["minutes"] = max(0.5, round(max(float(s.get("minutes") or 0), 0.25) * target / total * 2) / 2)


def _image_exists(key: str) -> bool:
    try:
        return storage.path_for(key).is_file()
    except ValueError:
        return False


def build_appendix(db: Session, ctx: PitchContext, solution: dict, slides: list[dict]) -> list[dict]:
    """Deterministic appendix: official toolkit slides per product, external sources, assumptions."""
    t = L10N.get(ctx.language, L10N["en"])
    out = [{"section": "appendix", "kind": "appendix_divider", "title": t["appendix"], "bullets": [], "notes": "",
            "passage_ids": [], "source_ids": [], "problem_ids": []}]
    products = [c["product_name"] for c in solution.get("components", [])] or list(ctx.products)
    for product in dict.fromkeys(products):
        toolkit_id = ctx.products.get(product)
        toolkit = db.get(Toolkit, toolkit_id) if toolkit_id else None
        version = next((v for v in toolkit.versions if v.is_current), None) if toolkit else None
        cited = [p for p in ctx.passages.values() if p["product_name"] == product]
        wanted = [p["location"].get("number") for p in cited if p.get("location", {}).get("kind") in ("slide", "page")]
        assets = []
        if version is not None:
            all_assets = [a for a in db.scalars(select(SlideAsset).where(SlideAsset.toolkit_version_id == version.id,
                                                                         SlideAsset.image_path.is_not(None))
                                                .order_by(SlideAsset.slide_no)) if _image_exists(a.image_path)]
            by_no = {a.slide_no: a for a in all_assets}
            assets = [by_no[n] for n in dict.fromkeys(wanted) if n in by_no][:OFFICIAL_SLIDES_PER_PRODUCT]
            if not assets:
                assets = all_assets[:OFFICIAL_SLIDES_PER_PRODUCT]
        if assets:
            for a in assets:
                out.append({"section": "appendix", "kind": "appendix_official_slide",
                            "title": f"{product}" + (f" — {a.title}" if a.title else ""), "bullets": [], "notes": "",
                            "image_asset_id": str(a.id), "passage_ids": [], "source_ids": [], "problem_ids": []})
        else:
            pids = [pid for pid, p in ctx.passages.items() if p["product_name"] == product][:3]
            bullets = []
            for pid in pids:
                first = ctx.passages[pid]["text"].strip().splitlines()
                line = next((x.strip(" -•") for x in first[1:] if len(x.strip()) > 20), first[0] if first else "")
                bullets.append(line[:160])
            out.append({"section": "appendix", "kind": "appendix_product", "title": f"{t['product']}: {product}",
                        "bullets": bullets, "notes": "", "passage_ids": pids, "source_ids": [], "problem_ids": []})
    used = []
    for s in slides:
        used += s.get("source_ids", [])
    for p in ctx.problems:
        used += p["sids"]
    used = [sid for sid in dict.fromkeys(used) if sid in ctx.sources]
    if used:
        bullets = [f"[{sid[1:]}] {ctx.sources[sid]['title'] or ctx.sources[sid]['url']} — {ctx.sources[sid]['url']} "
                   f"({t['retrieved']} {ctx.sources[sid]['retrieved_at'][:10]})" for sid in used[:12]]
        out.append({"section": "appendix", "kind": "appendix_sources", "title": t["sources"], "bullets": bullets,
                    "notes": "", "passage_ids": [], "source_ids": used, "problem_ids": []})
    assumptions = list(solution.get("assumptions", [])) + [o["text"] for o in solution.get("outcomes", []) if o.get("is_assumption")]
    if assumptions:
        out.append({"section": "appendix", "kind": "appendix_assumptions", "title": t["assumptions"],
                    "bullets": list(dict.fromkeys(assumptions))[:8], "notes": "", "passage_ids": [], "source_ids": [],
                    "problem_ids": []})
    return out


def finalize(db: Session, ctx: PitchContext, solution: dict, slides: list[dict], script: dict,
             warnings: list[str]) -> tuple[list[dict], dict, list[str]]:
    """Run every check on main slides + script, then rebuild the appendix."""
    slides = [dict(s, section="main") for s in main_slides(slides)]
    warnings += g.check_slides(slides, ctx)
    warnings += g.scrub_confidential(slides, script, ctx)
    normalise_timing(script, len(slides), ctx.pitch_length)
    for sec, s in zip(script["sections"], slides):
        sec["title"] = s["title"]
    warnings += g.glossary_warnings(g.all_texts(slides, script), ctx)
    appendix = build_appendix(db, ctx, solution, slides)
    return slides + appendix, script, list(dict.fromkeys(warnings))


def _save(db: Session, project: PitchProject, ctx: PitchContext, reason: str, solution: dict, slides: list[dict],
          script: dict, warnings: list[str], user_id: uuid.UUID | None) -> PitchDraft:
    tmpl = _default_template(db)
    draft = PitchDraft(project_id=project.id, version_no=_next_version(db, project.id), language=ctx.language,
                       reason=reason, solution=solution, slides=slides, script=script, passages=ctx.passages,
                       warnings=warnings, template_id=tmpl.id if tmpl else None,
                       based_on_confirmed_at=project.confirmed_at, created_by=user_id,
                       prompt_versions=prompt_versions(PITCH_PROMPTS))
    db.add(draft)
    db.commit()
    return draft


def _require_confirmed(project: PitchProject | None) -> PitchProject:
    if project is None:
        raise PitchError("Project not found")
    if project.status != ProjectStatus.confirmed.value:
        raise PitchError("Confirm the problems and solutions first")
    if not any(p.decision == "relevant" for p in project.problems):
        raise PitchError("No relevant problems to pitch")
    return project


# ------------------------------------------------------------------ full generation
def generate_pitch(project_id: uuid.UUID, language: str | None, call: CallContext, progress=lambda f, m=None: None) -> uuid.UUID:
    llm = get_llm()
    with SessionLocal() as db:
        project = _require_confirmed(db.get(PitchProject, project_id))
        ctx = build_context(db, project, language)
        base = ctx.base_vars()

        progress(0.1, "Designing the integrated solution")
        solution = llm.structured("integrated_solution", IntegratedSolution, call, problems=ctx.problems_text(),
                                  **base).model_dump()
        warnings = g.check_solution(solution, ctx)

        progress(0.4, "Writing the slides")
        target = SLIDE_TARGET.get(ctx.pitch_length, 12)
        deck = llm.structured("deck_content", DeckContent, call, problems=ctx.problems_text(), context=ctx.context_text(),
                              solution=dumps(solution), slide_target=str(target), **base)
        slides = fit_slide_count([s.model_dump() for s in deck.slides], warnings)

        progress(0.7, "Writing the pitching script")
        script = llm.structured("pitch_script", PitchScript, call, slides=dumps(slides), solution=dumps(solution),
                                **base).model_dump()

        progress(0.9, "Checking sources and confidentiality")
        slides, script, warnings = finalize(db, ctx, solution, slides, script, warnings)
        draft = _save(db, project, ctx, "Generated", solution, slides, script, warnings, call.user_id)
        progress(1.0, "Pitch ready")
        return draft.id


# ------------------------------------------------------------------ partial regeneration
def _load_for_change(db: Session, draft_id: uuid.UUID) -> tuple[PitchDraft, PitchProject, PitchContext]:
    draft = db.get(PitchDraft, draft_id)
    if draft is None:
        raise PitchError("Draft not found")
    project = _require_confirmed(db.get(PitchProject, draft.project_id))
    ctx = build_context(db, project, draft.language)
    # Keep the passage numbering of the draft so existing citations stay valid.
    ctx.passages = copy.deepcopy(draft.passages) or ctx.passages
    return draft, project, ctx


def regenerate_slide(draft_id: uuid.UUID, index: int, instruction: str, call: CallContext) -> uuid.UUID:
    llm = get_llm()
    with SessionLocal() as db:
        draft, project, ctx = _load_for_change(db, draft_id)
        slides = main_slides(copy.deepcopy(draft.slides))
        if not 0 <= index < len(slides):
            raise PitchError("Only main slides can be regenerated")
        script = copy.deepcopy(draft.script)
        sec = next((s for s in script["sections"] if s.get("slide_no") == index + 1), None)
        out = llm.structured(
            "slide_regenerate", SlideRegeneration, call, instruction=instruction or "Improve this slide.",
            previous=slides[index - 1]["title"] if index > 0 else "(none)",
            next=slides[index + 1]["title"] if index + 1 < len(slides) else "(none)",
            slide=dumps(slides[index]), talk_track=(sec or {}).get("talk_track", ""), solution=dumps(draft.solution),
            **ctx.base_vars(),
        )
        new = out.slide.model_dump()
        if slides[index].get("kind") == "title":
            new["kind"] = "title"
        slides[index] = new
        if sec is not None:
            sec["talk_track"], sec["transition"] = out.talk_track, out.transition
        warnings = [w for w in draft.warnings if not w.startswith(f"Slide {index + 1}:")]
        slides, script, warnings = finalize(db, ctx, draft.solution, slides, script, warnings)
        return _save(db, project, ctx, f"Regenerated slide {index + 1}", copy.deepcopy(draft.solution), slides, script,
                     warnings, call.user_id).id


def regenerate_script_part(draft_id: uuid.UUID, part: str, instruction: str, call: CallContext) -> uuid.UUID:
    if part not in SCRIPT_PARTS:
        raise PitchError(f"Unknown script part '{part}'")
    llm = get_llm()
    with SessionLocal() as db:
        draft, project, ctx = _load_for_change(db, draft_id)
        script = copy.deepcopy(draft.script)
        out = llm.structured("script_part", ScriptPart, call, part=part, instruction=instruction or "Improve this part.",
                             current=dumps(script.get(part)), slides=dumps(main_slides(draft.slides)), **ctx.base_vars())
        if part in ("opening", "closing"):
            if not (out.text or "").strip():
                raise PitchError("The model returned an empty text")
            script[part] = out.text
        elif part == "discovery_questions":
            script[part] = out.questions or script[part]
        else:
            script[part] = [o.model_dump() for o in out.objections] or script[part]
        slides, script, warnings = finalize(db, ctx, draft.solution, copy.deepcopy(draft.slides), script,
                                            list(draft.warnings))
        return _save(db, project, ctx, f"Regenerated script: {part.replace('_', ' ')}", copy.deepcopy(draft.solution),
                     slides, script, warnings, call.user_id).id


def translate_draft(draft_id: uuid.UUID, language: str, call: CallContext) -> uuid.UUID:
    llm = get_llm()
    with SessionLocal() as db:
        draft, project, ctx = _load_for_change(db, draft_id)
        if draft.language == language:
            raise PitchError("The draft is already in this language")
        ctx.language = language
        main = main_slides(draft.slides)
        out = llm.structured("translate_draft", TranslatedDraft, call, language_name=ctx.language_name,
                             glossary=ctx.glossary_text(),
                             draft=dumps({"solution": draft.solution, "slides": main, "script": draft.script}))
        if len(out.slides) != len(main):
            raise PitchError("Translation changed the number of slides; try again")
        slides = []
        for orig, tr in zip(main, out.slides):  # ids and structure always come from the original
            s = tr.model_dump()
            for k in ("kind", "problem_ids", "passage_ids", "source_ids"):
                s[k] = orig.get(k, s.get(k))
            slides.append(s)
        solution = out.solution.model_dump()
        warnings = g.check_solution(solution, ctx)
        script = out.script.model_dump()
        slides, script, warnings = finalize(db, ctx, solution, slides, script, warnings)
        return _save(db, project, ctx, f"Translated to {ctx.language_name}", solution, slides, script, warnings,
                     call.user_id).id


def edit_slide(db: Session, draft: PitchDraft, index: int, changes: dict, user_id: uuid.UUID | None) -> PitchDraft:
    """Manual edit by the AM: no LLM, same checks, new version."""
    project = _require_confirmed(db.get(PitchProject, draft.project_id))
    ctx = build_context(db, project, draft.language)
    ctx.passages = copy.deepcopy(draft.passages) or ctx.passages
    slides = main_slides(copy.deepcopy(draft.slides))
    if not 0 <= index < len(slides):
        raise PitchError("Only main slides can be edited")
    for k in ("title", "subtitle", "notes"):
        if k in changes and changes[k] is not None:
            slides[index][k] = changes[k].strip()
    if changes.get("bullets") is not None:
        slides[index]["bullets"] = [b.strip() for b in changes["bullets"] if b.strip()][:8]
    script = copy.deepcopy(draft.script)
    if changes.get("talk_track") is not None:
        for sec in script["sections"]:
            if sec.get("slide_no") == index + 1:
                sec["talk_track"] = changes["talk_track"].strip()
    warnings = [w for w in draft.warnings if not w.startswith(f"Slide {index + 1}:")]
    slides, script, warnings = finalize(db, ctx, draft.solution, slides, script, warnings)
    return _save(db, project, ctx, f"Edited slide {index + 1}", copy.deepcopy(draft.solution), slides, script,
                 warnings, user_id)


# ------------------------------------------------------------------ jobs
def _call(job: JobContext) -> CallContext:
    p = job.payload
    return CallContext(project_id=uuid.UUID(p["project_id"]), job_id=job.job_id,
                       user_id=uuid.UUID(p["user_id"]) if p.get("user_id") else None)


@handler(GENERATE_JOB)
def _generate_job(job: JobContext) -> None:
    generate_pitch(uuid.UUID(job.payload["project_id"]), job.payload.get("language"), _call(job), job.progress)


@handler(REGEN_SLIDE_JOB)
def _regen_slide_job(job: JobContext) -> None:
    regenerate_slide(uuid.UUID(job.payload["draft_id"]), int(job.payload["index"]), job.payload.get("instruction", ""),
                     _call(job))


@handler(REGEN_SCRIPT_JOB)
def _regen_script_job(job: JobContext) -> None:
    regenerate_script_part(uuid.UUID(job.payload["draft_id"]), job.payload["part"], job.payload.get("instruction", ""),
                           _call(job))


@handler(TRANSLATE_JOB)
def _translate_job(job: JobContext) -> None:
    translate_draft(uuid.UUID(job.payload["draft_id"]), job.payload["language"], _call(job))
