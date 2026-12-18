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


class Provider(Protocol):
    def structured(
        self, *, prompt: PromptTemplate, system: str, user: str, output: type[T], model: str, effort: str,
        variables: dict[str, Any],
    ) -> ProviderResult: ...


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


class LLMClient:
    def __init__(self, provider: Provider):
        self.provider = provider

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

        log = LLMCall(
            project_id=ctx.project_id,
            job_id=ctx.job_id,
            user_id=ctx.user_id,
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            model=model,
            request_redacted=redact({"system": system, "user": user}),
            status="ok",
        )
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
            log.latency_ms = int((time.monotonic() - start) * 1000)
            # Audit records are written in their own transaction so a failed job still leaves a trace.
            from app.db import SessionLocal

            with SessionLocal() as audit_db:
                audit_db.add(log)
                audit_db.commit()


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
