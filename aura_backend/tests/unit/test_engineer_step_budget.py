"""A plan carries its own total step budget, so the Engineer can build more than 12 steps' worth
of project across its passes (audit COMP-002, Phase 2 Task 1). Each planning call is still capped
at the deployment's ``PLANNING_MAX_STEPS``; other personas are unchanged."""

from __future__ import annotations

import json

import pytest

from aura_core.agents import build_default_agent_registry
from aura_core.domain.errors import PlanningError
from aura_core.domain.planning import Goal, StepStatus
from aura_core.planning import PlanningEngine
from aura_core.prompts import build_default_registry

TOOLS = [{"name": "calculator", "description": "Evaluate an arithmetic expression."}]


class _Router:
    def __init__(self, n_steps: int) -> None:
        self.n_steps = n_steps
        self.calls = 0

    async def complete(self, request):  # noqa: ANN001
        self.calls += 1
        steps = [
            {"id": f"s{i + 1}", "kind": "tool", "tool": "calculator",
             "arguments": {"expression": "1+1"}, "description": f"step {i + 1}"}
            for i in range(self.n_steps)
        ]

        class Response:
            text = json.dumps({"steps": steps})

        return Response()


def _engine(n_steps: int = 20) -> tuple[PlanningEngine, _Router]:
    router = _Router(n_steps)
    return PlanningEngine(router=router, prompts=build_default_registry(), max_steps=12,
                          max_replans=20), router


async def test_without_total_steps_nothing_changes() -> None:
    engine, _ = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS)
    assert plan.max_steps == 12 and len(plan.steps) == 12


async def test_a_plan_with_a_larger_total_budget_carries_it() -> None:
    engine, _ = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS, total_steps=48)
    assert plan.max_steps == 48
    assert len(plan.steps) == 12, "one planning call still writes at most PLANNING_MAX_STEPS"


async def test_the_total_is_never_above_the_hard_cap() -> None:
    engine, _ = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS, total_steps=500)
    assert plan.max_steps == 64


async def test_a_replan_extends_up_to_the_plans_own_budget() -> None:
    engine, _ = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS, total_steps=48)
    done = plan.revised(steps=[s.succeeded("ok", 1.0) for s in plan.steps], reason="ran")
    # One failed step left to replan around would be the usual trigger; succeeded-only is enough
    # to exercise the budget arithmetic.
    revised = await engine.replan(done, reason="continue", available_tools=TOOLS, limit=8)
    assert revised.max_steps == 48
    assert len(revised.steps) == 24


async def test_a_replan_never_exceeds_the_plans_own_budget() -> None:
    engine, _ = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS, total_steps=20)
    done = plan.revised(steps=[s.succeeded("ok", 1.0) for s in plan.steps], reason="ran")
    revised = await engine.replan(done, reason="continue", available_tools=TOOLS, limit=8)
    assert len(revised.steps) == 20, "12 kept + 8 new, not 12 + 12"


async def test_a_replan_at_the_budget_stops_cleanly_without_a_model_call() -> None:
    """Before: with every budgeted step done, ``max_steps=0`` read as "no limit", the replan
    produced 12 more steps and the merged plan raised in ``Plan.__post_init__``."""
    engine, router = _engine()
    plan = await engine.plan(Goal(description="g"), available_tools=TOOLS)  # 12 of 12
    done = plan.revised(steps=[s.succeeded("ok", 1.0) for s in plan.steps], reason="ran")
    calls = router.calls
    with pytest.raises(PlanningError) as raised:
        await engine.replan(done, reason="continue", available_tools=TOOLS, limit=8)
    assert raised.value.details.get("reason") == "step_budget_exhausted"
    assert router.calls == calls


def test_the_engineer_spec_declares_a_larger_budget_and_others_do_not() -> None:
    registry = build_default_agent_registry()
    assert registry.get("engineer").max_plan_steps == 48
    assert registry.get("analyst").max_plan_steps is None
    assert registry.get("orchestrator").max_plan_steps is None
