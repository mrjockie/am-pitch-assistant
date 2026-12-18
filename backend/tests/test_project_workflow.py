"""Unit tests: workflow state machine, decisions, confirmation rules, duplicate detection, source numbering."""
import uuid
from types import SimpleNamespace

import pytest

from app.models import PitchProject, ProblemStatement, ProjectStatus as S
from app.services.llm.client import WebResearchResult, build_research_notes
from app.services.projects import workflow as wf
from app.services.projects.research import feedback_prompt_text, is_duplicate, similarity


def _project(status: S) -> PitchProject:
    return PitchProject(client_name="X", client_name_norm="x", status=status.value)


ALLOWED = {
    (S.draft, S.researching),
    (S.researching, S.awaiting_confirmation),
    (S.researching, S.research_failed),
    (S.research_failed, S.researching),
    (S.awaiting_confirmation, S.researching),
    (S.awaiting_confirmation, S.confirmed),
    (S.confirmed, S.awaiting_confirmation),
}


@pytest.mark.parametrize("src", list(S))
@pytest.mark.parametrize("dst", list(S))
def test_transition_table(src, dst):
    p = _project(src)
    if (src, dst) in ALLOWED:
        wf.transition(p, dst)
        assert p.status == dst.value
    else:
        with pytest.raises(wf.WorkflowError):
            wf.transition(p, dst)
        assert p.status == src.value


@pytest.mark.parametrize("name,norm", [
    ("PT Maju Bersama Finance", "maju bersama finance"),
    ("PT. Maju Bersama Finance Tbk", "maju bersama finance"),
    ("  maju   BERSAMA finance ", "maju bersama finance"),
    ("Bank Rakyat (Persero) Tbk", "bank rakyat"),
])
def test_normalize_client_name(name, norm):
    assert wf.normalize_client_name(name) == norm


def test_require_editable():
    wf.require_editable(_project(S.awaiting_confirmation))
    for s in (S.draft, S.researching, S.confirmed, S.research_failed):
        with pytest.raises(wf.WorkflowError):
            wf.require_editable(_project(s))


def test_apply_decision_rules():
    p = ProblemStatement(statement="s", decision="pending")
    with pytest.raises(wf.WorkflowError):
        wf.apply_decision(p, "served")  # who serves it?
    with pytest.raises(wf.WorkflowError):
        wf.apply_decision(p, "served", "competitor")  # which competitor?
    with pytest.raises(wf.WorkflowError):
        wf.apply_decision(p, "maybe")
    wf.apply_decision(p, "served", "competitor", " Operator B ", "3-year contract")
    assert (p.decision, p.served_by, p.competitor_name, p.decision_reason) == ("served", "competitor", "Operator B", "3-year contract")
    wf.apply_decision(p, "served", "telkomsel", "ignored")
    assert p.competitor_name is None
    wf.apply_decision(p, "not_relevant", reason="No budget")
    assert (p.served_by, p.decision_reason) == (None, "No budget")
    wf.apply_decision(p, "pending", reason="x")
    assert p.decision_reason is None


def test_confirmation_blockers():
    project = _project(S.awaiting_confirmation)
    assert wf.confirmation_blockers(project) == ["There are no problem statements."]
    a = ProblemStatement(statement="a", decision="pending", mapping_status="done")
    b = ProblemStatement(statement="b", decision="not_relevant", mapping_status="done")
    project.problems = [a, b]
    blockers = wf.confirmation_blockers(project)
    assert any("need a decision" in x for x in blockers) and any("at least one" in x for x in blockers)
    a.decision, a.mapping_status = "relevant", "mapping"
    assert wf.confirmation_blockers(project) == ["Product mapping is still running for some problems."]
    a.mapping_status = "done"
    assert wf.confirmation_blockers(project) == []


def test_duplicate_detection():
    a = "Non-performing loans are rising in the digital cash-loan portfolio"
    assert similarity(a, a) == 1.0
    assert is_duplicate("Rising non-performing loans in the digital cash-loan portfolio", [a])
    assert not is_duplicate("Choosing locations for new branches is difficult", [a])


def test_feedback_prompt_text_keeps_competitor_internal_and_scopes_exclusions():
    project = SimpleNamespace(client_name_norm="maju bersama finance")
    rows = [
        SimpleNamespace(client_name_norm="maju bersama finance", decision="served", served_by="competitor",
                        competitor_name="Operator B", statement="OTP delivery", reason=None, industry="Multifinance"),
        SimpleNamespace(client_name_norm="other finance", decision="not_relevant", served_by=None,
                        competitor_name=None, statement="Branch location", reason="Closing branches", industry="Multifinance"),
    ]
    text, excl = feedback_prompt_text(project, rows)
    assert "competitor (Operator B)" in text and "another Multifinance client" in text
    assert "OTP delivery" in excl and "Branch location" in excl
    assert feedback_prompt_text(project, []) == ("(none)", "(none)")


def test_research_notes_only_use_real_search_results():
    result = WebResearchResult(
        segments=[("Fact one.\n", ["https://a.example/1"]),
                  ("Fact two.", ["https://b.example/2", "https://a.example/1", "https://invented.example/x"]),
                  (" Uncited inference.", [])],
        results=[{"url": "https://a.example/1", "title": "A"}, {"url": "https://b.example/2", "title": "B"},
                 {"url": "https://a.example/1", "title": "A again"}, {"url": "https://c.example/3", "title": "C"}],
    )
    notes = build_research_notes(result)
    assert [s["sid"] for s in notes.sources] == ["S1", "S2", "S3"]  # de-duplicated, in search order
    assert notes.text == "Fact one. [S1]\nFact two. [S2] [S1] Uncited inference."
    assert "invented" not in notes.text
