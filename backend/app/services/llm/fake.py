"""Deterministic offline LLM provider.

Used by tests and for demos without an API key (LLM_PROVIDER=fake). It produces plausible, *grounded*
outputs with simple heuristics (keyword tagging, extractive answers). It is not a substitute for Claude's
quality; it exists so the whole pipeline can be exercised end-to-end without network access.

Tests can override any prompt with `FakeProvider(overrides={"prompt_name": callable_or_dict})`.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from app.services.llm.client import ProviderResult

_INDUSTRY_WORDS = {
    "Banking": ["bank", "perbankan"],
    "Multifinance": ["multifinance", "leasing", "pembiayaan"],
    "Insurance": ["insurance", "asuransi"],
    "Fintech": ["fintech", "paylater", "p2p", "pinjaman online"],
    "Retail": ["retail", "ritel", "store", "toko"],
    "Government": ["government", "pemerintah", "ministry", "kementerian", "pemda"],
    "Transportation": ["transport", "logistik", "logistics"],
    "Property": ["property", "properti", "real estate"],
}
_PERSONA_WORDS = {
    "CRO": ["cro", "chief risk", "risk officer"],
    "Head of Risk": ["head of risk", "risk management", "manajemen risiko"],
    "CMO": ["cmo", "chief marketing"],
    "Head of Marketing": ["marketing", "pemasaran"],
    "CIO/CTO": ["cio", "cto", "it ", "technology"],
    "CFO": ["cfo", "finance director"],
    "Head of Operations": ["operations", "operasional"],
}


def _fake_tags(variables: dict[str, Any]) -> dict:
    text = variables.get("excerpt", "")
    low = text.lower()
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    product = re.sub(r"^\[.*?\]\s*", "", first)[:80] or variables.get("filename", "Unknown product")
    industries = [k for k, words in _INDUSTRY_WORDS.items() if any(w in low for w in words)]
    personas = [k for k, words in _PERSONA_WORDS.items() if any(w in low for w in words)]
    use_cases = []
    for line in text.splitlines():
        line = line.strip(" -•*\t")
        if "dummy" in line.lower():
            continue
        if 15 < len(line) < 90 and re.search(r"(use case|kasus|untuk |for |reduce|menurunkan|increase|meningkatkan)", line.lower()):
            use_cases.append(line)
        if len(use_cases) >= 5:
            break
    id_hits = len(re.findall(r"\b(yang|dan|untuk|dengan)\b", low))
    en_hits = len(re.findall(r"\b(the|and|for|with)\b", low))
    return {
        "product_name": product,
        "category": None,
        "industries": industries,
        "personas": personas,
        "use_cases": use_cases,
        "summary": None,
        "language": "id" if id_hits > en_hits else "en",
    }


def _fake_kb_answer(variables: dict[str, Any]) -> dict:
    passages = re.findall(r'<passage id="(P\d+)" source="([^"]*)">\n(.*?)\n</passage>', variables.get("passages", ""), re.S)
    q_tokens = {t for t in re.findall(r"[a-z0-9]+", variables.get("question", "").lower()) if len(t) > 3}
    scored = []
    for pid, _src, text in passages:
        overlap = len(q_tokens & set(re.findall(r"[a-z0-9]+", text.lower())))
        scored.append((overlap, pid, text))
    scored.sort(reverse=True)
    best = [s for s in scored if s[0] > 0][:2]
    if not best:
        return {"answer_found": False, "answer": "The provided toolkit passages do not answer this question.", "citations": []}
    bullets = []
    for _, pid, text in best:
        sentence = re.split(r"(?<=[.!?])\s+", text.strip().replace("\n", " "))[0][:300]
        bullets.append(f"- {sentence} [{pid}]")
    return {"answer_found": True, "answer": "(offline demo answer, extracted from toolkit)\n" + "\n".join(bullets),
            "citations": [pid for _, pid, _ in best]}


DEFAULT_HANDLERS: dict[str, Callable[[dict[str, Any]], dict]] = {
    "tag_suggestion": _fake_tags,
    "kb_answer": _fake_kb_answer,
}


class FakeProvider:
    def __init__(self, overrides: dict[str, Any] | None = None):
        self.overrides = overrides or {}
        self.calls: list[dict[str, Any]] = []

    def structured(self, *, prompt, system, user, output, model, effort, variables) -> ProviderResult:
        self.calls.append({"prompt": prompt.name, "variables": variables, "model": model})
        handler = self.overrides.get(prompt.name, DEFAULT_HANDLERS.get(prompt.name))
        if handler is None:
            raise NotImplementedError(f"FakeProvider has no handler for prompt '{prompt.name}'")
        data = handler(variables) if callable(handler) else handler
        return ProviderResult(data=output.model_validate(data), raw={"fake": True}, tokens_in=0, tokens_out=0, model="fake")
