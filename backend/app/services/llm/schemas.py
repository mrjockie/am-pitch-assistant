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
