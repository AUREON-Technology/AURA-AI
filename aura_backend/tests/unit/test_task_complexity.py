"""A project's complexity picks the Engineer's model tier (owner decision D-3, audit COMP-013,
ADR-062): the analyst rates the plan, the rating rides on the Engineer task and turn, and a
``high`` Engineer turn prefers the ``reasoning`` pool -- a preference, never a requirement."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import ModelPool, WorkloadClass
from aura_core.domain.project import plan_complexity
from aura_core.kernel import TurnRequest
from aura_core.llm.workload import workload_for_turn
from aura_core.tasks import AgentTask, spec_to_turn, turn_to_spec


@pytest.mark.parametrize("text, expected", [
    ("## Summary\nx\n## Complexity\nhigh: many services", "high"),
    ("## Complexity\n\nMedium -- one service", "medium"),
    ("## Complexity (low, medium or high, and one reason)\nlow, it is one file", "low"),
    ("Complexity: HIGH — many services", "high"),
    ("## Complexity\nextreme", None),
    ("## التعقيد\nعالي", None),
    ("no section at all", None),
    ("", None),
])
def test_complexity_is_read_leniently_and_unknown_is_none(text, expected) -> None:
    assert plan_complexity(text) == expected


def test_the_complexity_section_is_the_one_read() -> None:
    plan = "## Summary\nA high-traffic API\n## Complexity\nlow: it is a stub"
    assert plan_complexity(plan) == "low", "a word elsewhere in the plan is not the rating"


def _hint(agent: str, complexity: str | None):
    return workload_for_turn(route="chat", agent=agent, user_key="u", complexity=complexity)


def test_a_high_engineer_turn_prefers_the_reasoning_pool() -> None:
    hint = _hint("engineer", "high")
    assert hint.workload is WorkloadClass.ENGINEER and hint.pool is ModelPool.REASONING


@pytest.mark.parametrize("complexity", ["low", "medium", None, "nonsense"])
def test_low_and_medium_keep_the_coder_pool(complexity) -> None:
    assert _hint("engineer", complexity).pool is ModelPool.CODER


def test_non_engineer_turns_ignore_complexity() -> None:
    assert _hint("orchestrator", "high").pool is ModelPool.GENERAL_FAST
    # The analyst's turns are Engineer work (its own pool, `coder`), but the rating is for the
    # build, not for the planning: it does not move the analyst to `reasoning`.
    assert _hint("analyst", "high").pool is ModelPool.CODER


def test_the_preference_is_never_strict() -> None:
    hint = _hint("engineer", "high")
    assert not getattr(hint, "strict_pool", False)


def test_the_stored_request_round_trips_complexity() -> None:
    turn = TurnRequest(message="m", user_id=UserId("u"), agent="engineer", complexity="high")
    now = datetime.now(timezone.utc)
    task = AgentTask(id="t1", owner="u", goal="m", persona="engineer", status="queued",
                     priority="normal", created_at=now, updated_at=now)
    assert spec_to_turn(turn_to_spec(turn), task=task).complexity == "high"


async def test_the_kernel_routes_a_high_engineer_turn_to_reasoning(container) -> None:
    turn = TurnRequest(message="build it", user_id=UserId("u"), agent="engineer",
                       capabilities=("engineer_agent",), complexity="high")
    assert container.kernel._compute_workload_hint(turn).pool is ModelPool.REASONING
    plain = TurnRequest(message="build it", user_id=UserId("u"), agent="engineer",
                        capabilities=("engineer_agent",))
    assert container.kernel._compute_workload_hint(plain).pool is ModelPool.CODER
