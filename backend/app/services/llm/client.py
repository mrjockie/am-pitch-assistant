"""One entry point for every LLM call: render a versioned prompt, call the model, validate the JSON
against a Pydantic schema, and write a PII-masked audit record.

Providers:
- AnthropicProvider: Claude API (model names from config; strong vs fast tier).
- FakeProvider: deterministic, offline (tests and key-less demos). See services/llm/fake.py.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel
from app.config import get_settings
from app.models import LLMCall
from app.services.llm.prompts import PromptTemplate, load_prompt
from app.services.llm.redact import redact

T = TypeVar("T", bound=BaseModel)

# Models that accept server-side refusal fallbacks (beta server-side-fallback-2026-07-01).
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


@dataclass
class CallContext:
    project_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None


@dataclass
class ProviderResult:
    data: BaseModel
    raw: dict = field(default_factory=dict)
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str = ""


@dataclass
class WebResearchResult:
    """Raw output of a web-search turn.

    segments: the model's text, split where its citations change: [(text, [cited urls])].
    results:  every page the search tool returned, in order: [{"url", "title", "page_age"}].
    """

    segments: list[tuple[str, list[str]]]
    results: list[dict]
    raw: dict = field(default_factory=dict)
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str = ""


@dataclass
class ResearchNotes:
    """Research text where every cited claim ends with [S#] markers that point to `sources`."""

    text: str
    sources: list[dict]  # [{"sid": "S1", "url", "title", "page_age"}]


def build_research_notes(result: WebResearchResult) -> ResearchNotes:
    """Number real search results S1..Sn and mark each cited text segment with the ids of its sources.
    Only URLs returned by the search tool become sources, so the model cannot invent a source."""
    by_url: dict[str, dict] = {}
    for r in result.results:
        url = (r.get("url") or "").strip()
        if url and url not in by_url:
            by_url[url] = {"sid": f"S{len(by_url) + 1}", "url": url, "title": r.get("title"), "page_age": r.get("page_age")}
    parts: list[str] = []
    for text, urls in result.segments:
        sids = []
        for u in urls:
            src = by_url.get((u or "").strip())
            if src and src["sid"] not in sids:
                sids.append(src["sid"])
        if sids:
            body = text.rstrip()
            parts.append(body + "".join(f" [{sid}]" for sid in sids) + text[len(body):])
        else:
            parts.append(text)
    return ResearchNotes(text="".join(parts).strip(), sources=list(by_url.values()))


class Provider(Protocol):
    def structured(
        self, *, prompt: PromptTemplate, system: str, user: str, output: type[T], model: str, effort: str,
        variables: dict[str, Any],
    ) -> ProviderResult: ...

    def web_research(
        self, *, prompt: PromptTemplate, system: str, user: str, model: str, effort: str, max_uses: int,
        variables: dict[str, Any], allowed_domains: list[str] | None = None,
    ) -> WebResearchResult: ...


class AnthropicProvider:
    def __init__(self) -> None:
        import anthropic

        s = get_settings()
        # Credentials come from the environment (ANTHROPIC_API_KEY or an `ant auth login` profile).
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(timeout=s.llm_timeout_seconds)

    def structured(self, *, prompt, system, user, output, model, effort, variables) -> ProviderResult:
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=output,
            output_config={"effort": effort},
        )
        if model in FALLBACK_MODELS:
            resp = self._client.beta.messages.parse(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            resp = self._client.messages.parse(**kwargs)

        if resp.stop_reason == "refusal":
            details = getattr(resp, "stop_details", None)
            raise LLMRefusal(f"Model declined the request ({getattr(details, 'category', None)})")
        if resp.stop_reason == "max_tokens":
            raise LLMError("Model output was cut off (max_tokens)")
        parsed = resp.parsed_output
        if parsed is None:
            raise LLMError("Model returned no structured output")
        return ProviderResult(
            data=parsed,
            raw={"stop_reason": resp.stop_reason, "request_id": getattr(resp, "_request_id", None)},
            tokens_in=resp.usage.input_tokens,
            tokens_out=resp.usage.output_tokens,
            model=resp.model,
        )


    MAX_RESUMES = 5

    def web_research(self, *, prompt, system, user, model, effort, max_uses, variables,
                     allowed_domains=None) -> WebResearchResult:
        """Free-text research with Anthropic's server-side web search tool.

        Long searches can stop with stop_reason "pause_turn": the paused assistant content is sent back
        unchanged so the server continues the same turn (capped at MAX_RESUMES).
        """
        tools = [{
            "type": "web_search_20260318",
            "name": "web_search",
            "max_uses": max_uses,
            "user_location": {"type": "approximate", "country": "ID", "timezone": "Asia/Jakarta"},
        }]
        if allowed_domains:
            tools[0]["allowed_domains"] = list(allowed_domains)
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        container_id: str | None = None
        segments: list[tuple[str, list[str]]] = []
        results: list[dict] = []
        tokens_in = tokens_out = 0
        resp = None
        for _ in range(self.MAX_RESUMES + 1):
            kwargs: dict[str, Any] = dict(
                model=model, max_tokens=16000, system=system, messages=messages, tools=tools,
                output_config={"effort": effort},
            )
            if container_id:
                kwargs["container"] = container_id
            if model in FALLBACK_MODELS:
                resp = self._client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                resp = self._client.messages.create(**kwargs)
            tokens_in += resp.usage.input_tokens or 0
            tokens_out += resp.usage.output_tokens or 0
            container = getattr(resp, "container", None)
            if container is not None and getattr(container, "id", None):
                container_id = container.id
            for block in resp.content:
                btype = getattr(block, "type", None)
                if btype == "web_search_tool_result":
                    content = getattr(block, "content", None)
                    if isinstance(content, list):  # an error result is a single object, not a list
                        for item in content:
                            if getattr(item, "url", None):
                                results.append({"url": item.url, "title": getattr(item, "title", None),
                                                "page_age": getattr(item, "page_age", None)})
                elif btype == "text":
                    urls = [c.url for c in (getattr(block, "citations", None) or []) if getattr(c, "url", None)]
                    segments.append((block.text, urls))
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            break
        assert resp is not None
        if resp.stop_reason == "refusal":
            details = getattr(resp, "stop_details", None)
            raise LLMRefusal(f"Model declined the request ({getattr(details, 'category', None)})")
        if resp.stop_reason == "pause_turn":
            raise LLMError("Web research did not finish (too many paused turns)")
        if resp.stop_reason == "max_tokens":
            raise LLMError("Research output was cut off (max_tokens)")
        return WebResearchResult(
            segments=segments, results=results,
            raw={"stop_reason": resp.stop_reason, "request_id": getattr(resp, "_request_id", None)},
            tokens_in=tokens_in, tokens_out=tokens_out, model=resp.model,
        )


class LLMClient:
    def __init__(self, provider: Provider):
        self.provider = provider

    def web_research(self, prompt_name: str, ctx: CallContext | None = None, max_uses: int = 8,
                     allowed_domains: list[str] | None = None, **variables: Any) -> ResearchNotes:
        """Run a web-search research prompt. Returns notes whose [S#] markers point to real search results."""
        s = get_settings()
        prompt = load_prompt(prompt_name)
        system, user = prompt.render(**variables)
        model = s.llm_model_strong if prompt.tier == "strong" else s.llm_model_fast
        effort = s.llm_effort_strong if prompt.tier == "strong" else s.llm_effort_fast
        ctx = ctx or CallContext()
        log = self._new_log(prompt, model, system, user, ctx)
        start = time.monotonic()
        try:
            result = self.provider.web_research(
                prompt=prompt, system=system, user=user, model=model, effort=effort, max_uses=max_uses,
                variables=variables, allowed_domains=allowed_domains,
            )
        except LLMRefusal as e:
            log.status, log.error = "refusal", str(e)
            raise
        except Exception as e:
            log.status, log.error = "error", f"{type(e).__name__}: {e}"
            raise
        else:
            notes = build_research_notes(result)
            log.response_redacted = redact({"notes": notes.text, "sources": notes.sources, **result.raw})
            log.tokens_in, log.tokens_out = result.tokens_in, result.tokens_out
            if result.model:
                log.model = result.model
            return notes
        finally:
            self._write_log(log, start)

    @staticmethod
    def _new_log(prompt: PromptTemplate, model: str, system: str, user: str, ctx: CallContext) -> LLMCall:
        return LLMCall(
            project_id=ctx.project_id, job_id=ctx.job_id, user_id=ctx.user_id,
            prompt_name=prompt.name, prompt_version=prompt.version, model=model,
            request_redacted=redact({"system": system, "user": user}), status="ok",
        )

    @staticmethod
    def _write_log(log: LLMCall, start: float) -> None:
        log.latency_ms = int((time.monotonic() - start) * 1000)
        # Audit records are written in their own transaction so a failed job still leaves a trace.
        from app.db import SessionLocal

        with SessionLocal() as audit_db:
            audit_db.add(log)
            audit_db.commit()

    def structured(
        self,
        prompt_name: str,
        output: type[T],
        ctx: CallContext | None = None,
        **variables: Any,
    ) -> T:
        s = get_settings()
        prompt = load_prompt(prompt_name)
        system, user = prompt.render(**variables)
        model = s.llm_model_strong if prompt.tier == "strong" else s.llm_model_fast
        effort = s.llm_effort_strong if prompt.tier == "strong" else s.llm_effort_fast
        ctx = ctx or CallContext()

        log = self._new_log(prompt, model, system, user, ctx)
        start = time.monotonic()
        try:
            result = self.provider.structured(
                prompt=prompt, system=system, user=user, output=output, model=model, effort=effort,
                variables=variables,
            )
        except LLMRefusal as e:
            log.status, log.error = "refusal", str(e)
            raise
        except Exception as e:
            log.status, log.error = "error", f"{type(e).__name__}: {e}"
            raise
        else:
            data = result.data
            if not isinstance(data, output):
                data = output.model_validate(data.model_dump() if isinstance(data, BaseModel) else data)
            log.response_redacted = redact({"output": data.model_dump(mode="json"), **result.raw})
            log.tokens_in, log.tokens_out = result.tokens_in, result.tokens_out
            if result.model:
                log.model = result.model
            return data
        finally:
            self._write_log(log, start)


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        s = get_settings()
        if s.llm_provider == "anthropic":
            _client = LLMClient(AnthropicProvider())
        elif s.llm_provider == "fake":
            from app.services.llm.fake import FakeProvider

            _client = LLMClient(FakeProvider())
        else:
            raise ValueError(f"Unknown LLM_PROVIDER '{s.llm_provider}'")
    return _client


def set_llm(client: LLMClient | None) -> None:
    global _client
    _client = client
