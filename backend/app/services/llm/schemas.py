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
