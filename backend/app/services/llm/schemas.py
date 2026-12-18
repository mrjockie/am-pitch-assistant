"""Structured-output schemas for LLM calls. The model's JSON is validated against these."""
from pydantic import BaseModel, Field


class TagSuggestion(BaseModel):
    product_name: str | None = None
    category: str | None = None
    industries: list[str] = Field(default_factory=list)
    personas: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    summary: str | None = None
    language: str | None = None


class KBAnswer(BaseModel):
    answer_found: bool
    answer: str
    citations: list[str] = Field(default_factory=list, description="Passage ids used, e.g. 'P3'")


# ------------------------------------------------------------------ Phase 2: research & mapping
class SourcedPoint(BaseModel):
    point: str
    source_ids: list[str] = Field(default_factory=list, description="Source ids such as 'S2'")


class ProblemDraft(BaseModel):
    statement: str = Field(description="One problem, written from the client's point of view")
    evidence: str = Field(description="Why we believe it, citing the facts found")
    source_ids: list[str] = Field(default_factory=list, description="Source ids such as 'S1'")
    category: str = Field(description="client_specific or industry_wide")
    confidence: str = Field(description="high, medium or low")
    persona_relevance: str = Field(description="Why this matters (or not) to the persona being met")


class ResearchStructured(BaseModel):
    client_overview: SourcedPoint
    client_industry: str | None = None
    industry_context: list[SourcedPoint] = Field(default_factory=list)
    problems: list[ProblemDraft] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list, description="Important things the research could not establish")


class ProductMatch(BaseModel):
    passage_ids: list[str] = Field(description="Passage ids (e.g. 'P4') that support this product for the problem")
    rationale: str = Field(description="How the product addresses the problem, using only the cited passages")
    fit: str = Field(description="strong or partial")


class ProblemMapping(BaseModel):
    problem_id: str = Field(description="Problem id, e.g. 'Q1'")
    products: list[ProductMatch] = Field(default_factory=list)
    gap_note: str | None = Field(default=None, description="If no passage fits: what kind of solution would be needed")


class SolutionMappingOut(BaseModel):
    mappings: list[ProblemMapping] = Field(default_factory=list)


# ------------------------------------------------------------------ Phase 3: solution, deck, script
class SolutionComponent(BaseModel):
    product_name: str = Field(description="Exactly one of the selected product names")
    role: str = Field(description="What this product does in the integrated solution")
    problem_ids: list[str] = Field(default_factory=list, description="Problems it addresses, e.g. 'Q1'")
    passage_ids: list[str] = Field(default_factory=list, description="Toolkit passages supporting the claims, e.g. 'P3'")


class ImplementationStep(BaseModel):
    name: str
    duration: str | None = Field(default=None, description="Only if a passage states it; otherwise null")
    activities: list[str] = Field(default_factory=list)
    passage_ids: list[str] = Field(default_factory=list)


class Outcome(BaseModel):
    text: str
    problem_ids: list[str] = Field(default_factory=list)
    passage_ids: list[str] = Field(default_factory=list)
    is_assumption: bool = Field(description="True if not directly supported by a passage (estimate to validate)")


class SolutionGap(BaseModel):
    problem_id: str
    note: str


class IntegratedSolution(BaseModel):
    name: str = Field(description="Short name for the integrated solution")
    headline: str = Field(description="One-sentence value proposition for the persona")
    summary: str = Field(description="3-4 sentences: how the solution solves the confirmed problems")
    components: list[SolutionComponent] = Field(default_factory=list)
    how_it_fits_together: str = Field(description="How the products work together as one solution")
    implementation: list[ImplementationStep] = Field(default_factory=list)
    outcomes: list[Outcome] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    gaps: list[SolutionGap] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class SlideDraft(BaseModel):
    kind: str = Field(description="title, agenda, context, problem, solution, component, roadmap, outcomes, next_steps or closing")
    title: str
    subtitle: str | None = None
    bullets: list[str] = Field(default_factory=list, description="At most 5 short bullets")
    notes: str = Field(description="Speaker notes: what to say and what to ask on this slide")
    problem_ids: list[str] = Field(default_factory=list)
    passage_ids: list[str] = Field(default_factory=list, description="Toolkit passages behind product claims on this slide")
    source_ids: list[str] = Field(default_factory=list, description="External sources behind client facts, e.g. 'S2'")


class DeckContent(BaseModel):
    slides: list[SlideDraft] = Field(default_factory=list)


class ScriptSection(BaseModel):
    slide_no: int
    title: str
    minutes: float
    talk_track: str = Field(description="What the AM says, in natural spoken language")
    transition: str | None = Field(default=None, description="One sentence leading to the next slide")


class Objection(BaseModel):
    objection: str
    response: str
    passage_ids: list[str] = Field(default_factory=list)


class PitchScript(BaseModel):
    opening: str
    sections: list[ScriptSection] = Field(default_factory=list)
    discovery_questions: list[str] = Field(default_factory=list)
    objections: list[Objection] = Field(default_factory=list)
    closing: str


class SlideRegeneration(BaseModel):
    slide: SlideDraft
    talk_track: str
    transition: str | None = None


class ScriptPart(BaseModel):
    text: str | None = Field(default=None, description="For 'opening' or 'closing'")
    questions: list[str] = Field(default_factory=list, description="For 'discovery_questions'")
    objections: list[Objection] = Field(default_factory=list, description="For 'objections'")


class TranslatedDraft(BaseModel):
    solution: IntegratedSolution
    slides: list[SlideDraft]
    script: PitchScript


# ------------------------------------------------------------------ Phase 4: opportunity radar
SIGNAL_TYPES = ("tender", "regulation", "expansion", "digital_initiative", "news", "hiring")


class SignalDraft(BaseModel):
    source_ids: list[str] = Field(description="Source ids (e.g. 'S3') whose text states this signal")
    signal_type: str = Field(description="tender, regulation, expansion, digital_initiative, news or hiring")
    organization: str | None = Field(default=None, description="The organisation the signal is about, as named in the source")
    title: str = Field(description="Short factual headline of the signal (max ~15 words)")
    summary: str = Field(description="One or two sentences: what happened and why it could create a need")
    published_date: str | None = Field(default=None, description="YYYY-MM-DD if the source states it, else null")
    deadline: str | None = Field(default=None, description="Tender/registration deadline YYYY-MM-DD if the source states it, else null")
    value: str | None = Field(default=None, description="Budget/contract value exactly as written in the source, else null")


class RadarSignalsOut(BaseModel):
    signals: list[SignalDraft] = Field(default_factory=list)


class SignalProductMapping(BaseModel):
    signal_id: str = Field(description="Signal id, e.g. 'G1'")
    products: list[ProductMatch] = Field(default_factory=list)


class SignalMappingOut(BaseModel):
    mappings: list[SignalProductMapping] = Field(default_factory=list)
