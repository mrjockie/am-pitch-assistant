"""Deterministic offline LLM provider.

Used by tests and for demos without an API key (LLM_PROVIDER=fake). It produces plausible, *grounded*
outputs with simple heuristics (keyword tagging, extractive answers). It is not a substitute for Claude's
quality; it exists so the whole pipeline can be exercised end-to-end without network access.

Tests can override any prompt with `FakeProvider(overrides={"prompt_name": callable_or_dict})`.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from app.services.llm.client import ProviderResult, WebResearchResult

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


# ------------------------------------------------------------------ Phase 2: offline research
# The fake web search returns canned research: the fictional seed client from seed/clients/*.json, or a
# generic industry template. Every source is an example.com URL that is clearly labelled as not real.
_GENERIC = {
    "_default": [
        ("Manual, paper-based processes slow down customer onboarding and raise operating costs.", "industry_wide", "low"),
        ("Fraud and identity misuse in digital channels is increasing.", "industry_wide", "medium"),
        ("Customer contact data becomes outdated, which lowers the reach of service and marketing messages.", "industry_wide", "low"),
        ("Limited data on where customers live and move makes network or branch expansion decisions harder.", "industry_wide", "low"),
        ("OTP and notification SMS are not always delivered on time, which hurts digital customer experience.", "industry_wide", "low"),
        ("Assessing new customers with little formal financial history is difficult.", "industry_wide", "low"),
    ],
}


def _load_seed_clients() -> list[dict]:
    import json

    from app.config import REPO_ROOT

    out = []
    for path in sorted((REPO_ROOT / "seed" / "clients").glob("*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def _match_seed_client(name: str) -> dict | None:
    norm = re.sub(r"[^a-z0-9 ]", "", name.lower()).strip()
    norm = re.sub(r"^(pt|cv|tbk)\s+|\s+(tbk)$", "", norm).strip()
    for c in _load_seed_clients():
        names = [c["client_name"].lower(), *[a.lower() for a in c.get("aliases", [])]]
        if any(norm == re.sub(r"^(pt)\s+", "", re.sub(r"[^a-z0-9 ]", "", n)).strip() for n in names):
            return c
    return None


def fake_web_research(variables: dict[str, Any]) -> WebResearchResult:
    client = variables.get("client_name", "")
    seed = _match_seed_client(client)
    segments: list[tuple[str, list[str]]] = []
    if seed:
        urls = {src["id"]: src["url"] for src in seed["sources"]}
        results = [{"url": src["url"], "title": src["title"], "page_age": src.get("page_age")} for src in seed["sources"]]
        segments.append((f"PROFILE: {seed['overview']}\n", [urls[i] for i in seed.get("overview_sources", [])]))
        segments.append((f"INDUSTRY: {seed.get('industry') or ''}\n", []))
        for ctx in seed.get("industry_context", []):
            segments.append((f"CONTEXT: {ctx['point']}\n", [urls[i] for i in ctx["sources"]]))
        for p in seed["problems"]:
            line = "PROBLEM: " + " | ".join([p["category"], p["confidence"], p["statement"], p["evidence"], p.get("persona_relevance", "")])
            segments.append((line + "\n", [urls[i] for i in p["sources"]]))
        for u in seed.get("unknowns", []):
            segments.append((f"UNKNOWN: {u}\n", []))
        return WebResearchResult(segments=segments, results=results, raw={"fake": True}, tokens_in=0, tokens_out=0, model="fake")

    industry = (variables.get("industry") or "").strip() or "its industry"
    slug = re.sub(r"[^a-z0-9]+", "-", client.lower()).strip("-") or "client"
    profile_url = f"https://example.com/offline-demo/{slug}/profile"
    industry_url = f"https://example.com/offline-demo/industry/{re.sub(r'[^a-z0-9]+', '-', industry.lower())}"
    results = [
        {"url": profile_url, "title": f"Offline demo source for {client} (not real research)", "page_age": None},
        {"url": industry_url, "title": f"Offline demo industry template: {industry} (not real research)", "page_age": None},
    ]
    segments.append((f"PROFILE: Offline demo mode: no web research was done for {client}. Connect the Claude API for real research.\n", [profile_url]))
    segments.append((f"INDUSTRY: {variables.get('industry') or ''}\n", []))
    segments.append((f"CONTEXT: Generic challenges for companies in {industry} (template, not researched).\n", [industry_url]))
    for statement, category, confidence in _GENERIC["_default"]:
        line = "PROBLEM: " + " | ".join([category, confidence, statement, f"Generic template for {industry}; verify with the client.", "Check with the persona whether this is a priority."])
        segments.append((line + "\n", [industry_url]))
    segments.append(("UNKNOWN: Everything specific to this client (offline demo mode).\n", []))
    return WebResearchResult(segments=segments, results=results, raw={"fake": True}, tokens_in=0, tokens_out=0, model="fake")


def _fake_problem_statements(variables: dict[str, Any]) -> dict:
    notes = variables.get("notes", "")
    excluded = variables.get("exclusions", "").lower()

    def split_sids(line: str) -> tuple[str, list[str]]:
        sids = re.findall(r"\[(S\d+)\]", line)
        return re.sub(r"\s*\[S\d+\]", "", line).strip(), sids

    overview, overview_sids, industry, context, problems, unknowns = "", [], None, [], [], []
    for raw in notes.splitlines():
        line, sids = split_sids(raw)
        if line.startswith("PROFILE:"):
            overview, overview_sids = line[8:].strip(), sids
        elif line.startswith("INDUSTRY:"):
            industry = line[9:].strip() or None
        elif line.startswith("CONTEXT:"):
            context.append({"point": line[8:].strip(), "source_ids": sids})
        elif line.startswith("UNKNOWN:"):
            unknowns.append(line[8:].strip())
        elif line.startswith("PROBLEM:"):
            parts = [x.strip() for x in line[8:].split("|")]
            category, confidence, statement, evidence, relevance = (parts + [""] * 5)[:5]
            if statement and statement.lower()[:60] in excluded:
                continue
            problems.append({"statement": statement, "evidence": evidence, "source_ids": sids, "category": category,
                             "confidence": confidence, "persona_relevance": relevance or "Not assessed (offline demo)."})
    return {"client_overview": {"point": overview, "source_ids": overview_sids}, "client_industry": industry,
            "industry_context": context, "problems": problems, "unknowns": unknowns}


def _fake_solution_mapping(variables: dict[str, Any]) -> dict:
    """Pick passages that share enough words with the problem (the same idea as the extractive KB answer)."""
    text = variables.get("problems", "")
    stop = {"with", "that", "from", "this", "have", "their", "which", "more", "less", "into", "over", "does", "when",
            "where", "about", "they", "time", "data", "high", "makes", "harder", "hurts", "yang", "untuk", "dengan"}
    mappings = []
    for block in re.findall(r'<problem id="(Q\d+)">(.*?)</problem>', text, re.S):
        qid, body = block
        stmt = re.search(r"<statement>(.*?)</statement>", body, re.S)
        terms = re.search(r"<glossary_translations>(.*?)</glossary_translations>", body, re.S)
        q_text = (stmt.group(1) if stmt else "") + " " + (terms.group(1) if terms else "")
        q_tokens = {t for t in re.findall(r"[a-z0-9]+", q_text.lower()) if len(t) > 3} - stop
        scored = []
        for pid, product, ptext in re.findall(r'<passage id="(P\d+)" product="([^"]*)"[^>]*>\n(.*?)\n</passage>', body, re.S):
            overlap = len(q_tokens & set(re.findall(r"[a-z0-9]+", ptext.lower())))
            if overlap >= 2:
                scored.append((overlap, pid, product, ptext))
        scored.sort(key=lambda x: -x[0])
        by_product: dict[str, list] = {}
        for overlap, pid, product, ptext in scored:
            if product not in by_product and len(by_product) >= 2:
                continue
            by_product.setdefault(product, []).append((overlap, pid, ptext))
        products = []
        for product, items in by_product.items():
            items = items[:2]
            first = re.split(r"(?<=[.!?])\s+", items[0][2].strip().replace("\n", " "))[0][:220]
            products.append({"passage_ids": [pid for _, pid, _ in items],
                             "rationale": f"(offline demo) {product}: {first}",
                             "fit": "strong" if items[0][0] >= 4 else "partial"})
        mappings.append({"problem_id": qid, "products": products,
                         "gap_note": None if products else "No toolkit passage matches this problem (offline demo)."})
    return {"mappings": mappings}


DEFAULT_HANDLERS: dict[str, Callable[[dict[str, Any]], dict]] = {
    "tag_suggestion": _fake_tags,
    "kb_answer": _fake_kb_answer,
    "problem_statements": _fake_problem_statements,
    "solution_mapping": _fake_solution_mapping,
}


WEB_HANDLERS: dict[str, Callable[[dict[str, Any]], WebResearchResult]] = {}


def _register_phase3() -> None:
    from app.services.llm.fake_pitch import HANDLERS
    from app.services.llm.fake_radar import HANDLERS as RADAR_HANDLERS, WEB_HANDLERS as RADAR_WEB

    DEFAULT_HANDLERS.update(HANDLERS)
    DEFAULT_HANDLERS.update(RADAR_HANDLERS)
    WEB_HANDLERS.update(RADAR_WEB)


_register_phase3()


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

    def web_research(self, *, prompt, system, user, model, effort, max_uses, variables,
                     allowed_domains=None) -> WebResearchResult:
        self.calls.append({"prompt": prompt.name, "variables": variables, "model": model, "web": True,
                           "allowed_domains": allowed_domains})
        handler = self.overrides.get(prompt.name, WEB_HANDLERS.get(prompt.name, fake_web_research))
        result = handler(variables) if callable(handler) else handler
        return result
