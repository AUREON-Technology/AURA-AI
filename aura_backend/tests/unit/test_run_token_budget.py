"""An agent run's ``token_budget`` counts every generation, not just the planner's (KAN-194).

The Engineer writes a project one ``generate`` step per file; before this, only the planner's own
tokens counted against the run's budget, so those steps could spend without limit. The ceiling is
the turn's usage ledger -- the real one, charged by the real ``TurnBudget.consume`` -- and the
loop and its gate are the real ones. The only stand-in is what a generate step does: it charges
the turn what a provider call would, which is what the router does on every real generation.
"""

from __future__ import annotations

import pytest

from aura_core.domain.agent_runs import AgentBudget
from aura_core.domain.errors import BudgetExceededError
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.llm import TokenUsage
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.execution import ExecutionEngine
from aura_core.execution.agentic_loop import AgenticExecutor
from aura_core.llm.router import TurnBudget, current_turn_budget, turn_budget_scope
from aura_core.ports.runtime import ToolContext


def _generate_plan(n: int) -> Plan:
    steps = tuple(
        PlanStep(
            id=StepId(f"s{i}"), kind=StepKind.GENERATE, description=f"write file {i}",
            depends_on=(StepId(f"s{i - 1}"),) if i > 1 else (),
        )
        for i in range(1, n + 1)
    )
    return Plan(id=PlanId.new(), goal=Goal(description="build it"), steps=steps)


class _Authoring:
    """A generate handler: each file costs ``tokens`` of a provider that reports no price."""

    def __init__(self, tokens: int) -> None:
        self.tokens = tokens
        self.written: list[str] = []

    async def __call__(self, step: PlanStep) -> str:
        current_turn_budget().consume(
            generation=False, cost_usd=0.0, purpose="authoring",
            usage=TokenUsage(prompt_tokens=self.tokens * 2 // 3, completion_tokens=self.tokens // 3),
        )
        self.written.append(step.id.value)
        return f"wrote {step.id.value}"


async def _run(plan: Plan, *, handler: _Authoring, token_budget: int | None, turn: TurnBudget):
    loop = AgenticExecutor(planner=None, executor=ExecutionEngine(tools=None, max_parallel=1))
    context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0)
    with turn_budget_scope(turn):
        return await loop.run(
            plan, context=context, max_iterations=0, deadline_s=30.0,
            budget=AgentBudget(max_iterations=0, token_budget=token_budget),
            handlers={StepKind.GENERATE: handler},
        )


class TestGenerateStepsCountAgainstTheRunBudget:
    async def test_a_run_whose_generate_steps_pass_the_budget_stops_with_token_budget_exhausted(self) -> None:
        handler = _Authoring(600)
        outcome = await _run(_generate_plan(5), handler=handler, token_budget=1_000,
                             turn=TurnBudget(max_generations=8))
        assert outcome.loop.stop_reason == "token_budget_exhausted"
        # Two files fit (600, then 1200 >= 1000); the third was refused before it spent more.
        assert handler.written == ["s1", "s2"]
        assert outcome.blocked_reason == "token_budget_exhausted"

    async def test_a_run_inside_the_budget_is_untouched(self) -> None:
        handler = _Authoring(100)
        outcome = await _run(_generate_plan(5), handler=handler, token_budget=1_000,
                             turn=TurnBudget(max_generations=8))
        assert outcome.succeeded and handler.written == ["s1", "s2", "s3", "s4", "s5"]

    async def test_no_token_budget_means_no_limit_from_this_gate(self) -> None:
        handler = _Authoring(5_000)
        outcome = await _run(_generate_plan(4), handler=handler, token_budget=None,
                             turn=TurnBudget(max_generations=8))
        assert outcome.succeeded and len(handler.written) == 4

    async def test_the_overrun_is_bounded_by_one_step_not_by_the_plan(self) -> None:
        handler = _Authoring(900)
        outcome = await _run(_generate_plan(20), handler=handler, token_budget=1_000,
                             turn=TurnBudget(max_generations=8))
        assert len(handler.written) == 2  # 900 < 1000 lets a second through; then it is shut


class TestTheTurnCeilings:
    def test_a_token_ceiling_refuses_the_next_generation_without_any_cost_reported(self) -> None:
        turn = TurnBudget(max_generations=8, max_cost_usd=5.0, max_tokens=1_000)
        turn.check_cost()
        turn.consume(cost_usd=0.0, usage=TokenUsage(prompt_tokens=700, completion_tokens=400))
        assert turn.cost_used_usd == 0.0  # the dollar ceiling can never trip for this provider
        with pytest.raises(BudgetExceededError) as raised:
            turn.check_cost()
        assert raised.value.details["limit_tokens"] == 1_000

    def test_a_zero_token_ceiling_is_off(self) -> None:
        turn = TurnBudget(max_generations=8, max_tokens=0)
        turn.consume(usage=TokenUsage(prompt_tokens=10**9))
        turn.check_cost()

    def test_a_delegated_sub_turn_cannot_reset_the_parents_token_ceiling(self) -> None:
        parent = TurnBudget(max_generations=8, max_tokens=500)
        child = TurnBudget(max_generations=8, max_tokens=0, parent=parent)
        child.consume(usage=TokenUsage(prompt_tokens=600))
        with pytest.raises(BudgetExceededError):
            child.check_cost()
