"""The execution engine's own retry cannot step around the per-user tool share (ADR-061).

``ExecutionEngine.execute`` puts a failed read-only step back to PENDING (``engine.py``, "Retry
only when the step can be safely repeated") and its scheduler relaunches it, after a backoff when a
``RecoveryPolicy`` is wired (ADR-039). This drives that real mechanism: a real ``ExecutionEngine``
over a real ``ToolRegistry`` with a share of one, plans whose steps fail on the first attempt and
are retried by the engine -- no loop around ``registry.execute``.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus
from aura_core.domain.tools import ToolCategory, ToolSensitivity
from aura_core.execution.engine import ExecutionEngine
from aura_core.execution.recovery import RecoveryPolicy
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import param, tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry

ALICE, BOB = UserId("alice-retry"), UserId("bob-retry")


class _World:
    """Counts concurrent entries into the tool, per user, and dispatches per (user, step)."""

    def __init__(self) -> None:
        self.now: dict[str, int] = {}
        self.peak: dict[str, int] = {}
        self.total_now = 0
        self.total_peak = 0
        self.dispatches: dict[tuple[str, str], int] = {}


def _registry(world: _World, *, pool: int, share: int, fail: str) -> ToolRegistry:
    """``fail`` is how the first dispatch of each step fails: ``timeout`` (a transient kind the
    recovery policy retries) or ``error`` (the original rule retries any failed read-only step)."""
    registry = ToolRegistry(policy=ToolPolicy(), max_parallel=pool, user_max_parallel=share)

    @tool("flaky_read", "Fails its first dispatch of a step, then works.", param("step", "string", "step label"), category=ToolCategory.UTILITY,
          sensitivity=ToolSensitivity.PUBLIC, timeout_s=0.1)
    async def flaky_read(step: str, context: ToolContext) -> str:
        user = str(context.user_id)
        key = (user, step)
        world.dispatches[key] = world.dispatches.get(key, 0) + 1
        world.now[user] = world.now.get(user, 0) + 1
        world.total_now += 1
        world.peak[user] = max(world.peak.get(user, 0), world.now[user])
        world.total_peak = max(world.total_peak, world.total_now)
        try:
            if world.dispatches[key] == 1:
                if fail == "timeout":
                    await asyncio.sleep(5)  # past the tool's 0.1 s timeout: registry cancels it
                raise RuntimeError("first attempt fails")
            await asyncio.sleep(0.05)
            return "ok"
        finally:
            world.now[user] -= 1
            world.total_now -= 1

    registry.register(flaky_read)
    return registry


def _plan(n: int) -> Plan:
    steps = tuple(
        PlanStep(id=StepId(f"s{i}"), kind=StepKind.TOOL, tool="flaky_read", description=f"read {i}",
                 arguments={"step": f"s{i}"})
        for i in range(n))
    return Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)


def _engine(registry: ToolRegistry, *, recovery: RecoveryPolicy | None) -> ExecutionEngine:
    return ExecutionEngine(tools=registry, max_parallel=4, recovery=recovery, deadline_s=30.0)


def _context(user: UserId) -> ToolContext:
    return ToolContext(user_id=user, correlation_id=f"c-{user}", deadline_s=30.0)


@pytest.mark.parametrize("fail,recovery", [
    ("timeout", RecoveryPolicy(backoff_base_s=0.01)),  # ADR-039: classified transient, retried after backoff
    ("error", None),                                    # original rule: any failed read-only step retries
])
class TestTheEnginesOwnRetry:
    async def test_retries_run_inside_the_share_and_the_engine_really_retried(self, fail, recovery) -> None:
        world = _World()
        registry = _registry(world, pool=4, share=1, fail=fail)
        outcome = await _engine(registry, recovery=recovery).execute(_plan(4), context=_context(ALICE))

        steps = {s.id.value: s for s in outcome.plan.steps}
        assert all(s.status is StepStatus.SUCCEEDED for s in steps.values()), {k: str(v.status) for k, v in steps.items()}
        assert all(s.attempts == 2 for s in steps.values()), "the engine did not retry (or retried more than once)"
        assert all(world.dispatches[(str(ALICE), k)] == 2 for k in steps), world.dispatches
        assert world.peak[str(ALICE)] == 1, "first attempts and retries together ran past a share of one"
        assert registry._user_slots == {} and registry.user_tools_in_flight(ALICE) == 0

    async def test_without_the_share_the_same_plan_does_run_wide(self, fail, recovery) -> None:
        """Control: the assertion above is not vacuous (the engine launches 4 steps at once)."""
        world = _World()
        registry = _registry(world, pool=4, share=0, fail=fail)
        await _engine(registry, recovery=recovery).execute(_plan(4), context=_context(ALICE))
        assert world.peak[str(ALICE)] > 1

    async def test_two_users_retrying_at_once_each_keep_their_own_share(self, fail, recovery) -> None:
        world = _World()
        registry = _registry(world, pool=4, share=1, fail=fail)
        engine = _engine(registry, recovery=recovery)
        outcomes = await asyncio.gather(
            engine.execute(_plan(3), context=_context(ALICE)),
            engine.execute(_plan(3), context=_context(BOB)),
        )
        assert all(s.status is StepStatus.SUCCEEDED for o in outcomes for s in o.plan.steps)
        assert world.peak == {str(ALICE): 1, str(BOB): 1}
        assert world.total_peak == 2
        assert registry._user_slots == {}
