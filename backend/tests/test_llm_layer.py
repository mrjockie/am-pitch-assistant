import pytest
from pydantic import BaseModel

from app.db import SessionLocal
from app.models import LLMCall
from app.services.llm.client import LLMClient, LLMRefusal
from app.services.llm.fake import FakeProvider
from app.services.llm.prompts import list_prompts, parse_prompt
from app.services.llm.redact import redact, redact_text
from app.services.llm.schemas import TagSuggestion


def test_redaction_masks_pii():
    text = "Call Budi at 0812-3456-7890 or +6281234567890, email budi@corp.co.id, NIK 3174012345678901."
    out = redact_text(text)
    assert "budi@corp.co.id" not in out and "[EMAIL]" in out
    assert "3174012345678901" not in out and "[NIK]" in out
    assert "0812-3456-7890" not in out and "+6281234567890" not in out
    assert out.count("[PHONE]") == 2
    assert redact({"a": ["x@y.com", 5]}) == {"a": ["[EMAIL]", 5]}
    # ordinary business numbers stay
    assert redact_text("Gini improved from 0.38 to 0.47 in 2025") == "Gini improved from 0.38 to 0.47 in 2025"


def test_prompt_parsing_and_rendering():
    p = parse_prompt("---\nname: t\nversion: 1.2.0\ntier: fast\n---\n## system\nSys {{a}}\n## user\nHello {{ b }}\n")
    assert (p.name, p.version, p.tier) == ("t", "1.2.0", "fast")
    assert p.render(a="X", b="Y") == ("Sys X", "Hello Y")
    with pytest.raises(KeyError):
        p.render(a="X")
    with pytest.raises(ValueError):
        parse_prompt("no front matter")


def test_all_repo_prompts_load():
    names = {p.name for p in list_prompts()}
    assert {"tag_suggestion", "kb_answer"} <= names


def test_llm_call_is_logged_with_redaction():
    client = LLMClient(FakeProvider(overrides={"tag_suggestion": {"product_name": "X", "industries": ["Banking"]}}))
    out = client.structured("tag_suggestion", TagSuggestion, filename="f.pdf", excerpt="Contact sales@telco.id for details")
    assert out.product_name == "X"
    with SessionLocal() as s:
        log = s.query(LLMCall).one()
        assert log.prompt_name == "tag_suggestion" and log.prompt_version == "1.0.0"  # from prompts/tag_suggestion.md
        assert log.model == "fake" and log.status == "ok"
        assert "sales@telco.id" not in log.request_redacted["user"]
        assert log.response_redacted["output"]["product_name"] == "X"


def test_refusal_is_logged_and_raised():
    def refuse(_):
        raise LLMRefusal("declined")

    client = LLMClient(FakeProvider(overrides={"tag_suggestion": refuse}))
    with pytest.raises(LLMRefusal):
        client.structured("tag_suggestion", TagSuggestion, filename="f", excerpt="e")
    with SessionLocal() as s:
        assert s.query(LLMCall).one().status == "refusal"


def test_invalid_model_output_fails_validation():
    class Strict(BaseModel):
        answer_found: bool
        answer: str

    client = LLMClient(FakeProvider(overrides={"kb_answer": {"answer": "missing flag"}}))
    with pytest.raises(Exception):
        client.structured("kb_answer", Strict, question="q", passages="p")
