"""What the model is told about the web evidence of a turn (2026-12-20).

The final turn of a gold-price chat computed a gram price from an invented "example" ounce price
although the real one was earlier in the chat. A model given no search result cannot tell "found
nothing" from "never searched", so the kernel says which it was, on the system channel.
"""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

from aura_core.kernel.kernel import AIKernel

_NOTE = AIKernel._web_grounding_notes
_WEB = {"web_search", "calculator"}
_HELPER = SimpleNamespace(id="agent.helper.0", source="agent Research Agent")


def _search(count: int) -> tuple[str, str]:
    return "web_search", json.dumps({"query": "q", "count": count, "results": [{}] * count})


class TestNoWebEvidence:
    def test_a_web_question_with_the_tool_offered_but_unused_is_called_out(self) -> None:
        (note,) = _NOTE("كم سعر الدولار اليوم", _WEB, [], ())
        assert "could not retrieve" in note and "no search result reached" in note
        assert "do not say or imply that you searched" in note.lower()

    def test_without_any_web_tool_the_note_says_so(self) -> None:
        (note,) = _NOTE("كم سعر الدولار اليوم", {"calculator"}, [], ())
        assert "No web tool is available" in note

    def test_a_helper_that_brought_nothing_is_named(self) -> None:
        (note,) = _NOTE("كم سعر الدولار اليوم", {"calculator"}, [], (), helper_tried=True)
        assert "research helper was asked" in note and "No web tool is available" not in note

    def test_a_question_that_needs_no_web_gets_no_note(self) -> None:
        assert _NOTE("الاونصة كم جرام", _WEB, [], ()) == []
        assert _NOTE("what is 12 * 7", _WEB, [], ()) == []


class TestEvidencePresent:
    def test_a_search_with_results_adds_nothing(self) -> None:
        assert _NOTE("كم سعر الدولار اليوم", _WEB, [_search(3)], ()) == []

    def test_a_helper_agents_answer_counts_as_evidence(self) -> None:
        assert _NOTE("كم سعر الدولار اليوم", {"calculator"}, [], (_HELPER,)) == []

    def test_a_search_that_found_nothing_says_so(self) -> None:
        (note,) = _NOTE("كم سعر الدولار اليوم", _WEB, [_search(0)], ())
        assert "returned no results" in note

    def test_one_empty_search_beside_a_good_one_is_not_empty(self) -> None:
        assert _NOTE("كم سعر الدولار اليوم", _WEB, [_search(0), _search(2)], ()) == []

    def test_an_unreadable_result_is_not_called_empty(self) -> None:
        assert _NOTE("كم سعر الدولار اليوم", _WEB, [("web_search", "not json")], ()) == []


def test_a_failed_step_note_names_why() -> None:
    from aura_core.domain.identifiers import PlanId, StepId
    from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus

    step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="web_search",
                    description="Search the web: usd egp", arguments={"query": "usd egp"})
    failed = replace(step, status=StepStatus.FAILED, error_kind="timeout")
    plan = Plan(id=PlanId.new(), goal=Goal(description="usd"), steps=(failed,), max_steps=4)
    (note,) = AIKernel._step_notes(SimpleNamespace(plan=plan))
    assert "[failed: timeout]" in note


def test_a_deployment_with_no_web_tool_adds_no_note() -> None:
    # Nothing could ever search, so a disclaimer on every price-shaped question only adds noise.
    assert _NOTE("كم سعر الدولار اليوم", {"calculator"}, [], (), web_registered=False) == []
