"""A pass writes its tool-completion audit rows together, and never defers the rows a crash
must not lose (KAN-51, second half; KAN-204 stays as it was)."""

from __future__ import annotations

from typing import Any

import pytest

from aura_core.adapters.runtime import InMemoryAuditSink
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import ToolSensitivity, ToolSpec
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import FunctionTool
from aura_core.tools.registry import ToolRegistry


class _CountingSink(InMemoryAuditSink):
    """The real in-memory sink, counting awaited write calls and recording their order."""

    def __init__(self) -> None:
        super().__init__()
        self.writes = 0
        self.log: list[str] = []

    async def record(self, event: Any) -> None:
        self.writes += 1
        self.log.append(f"one:{event.outcome}")
        await super().record(event)

    async def record_many(self, events: Any) -> None:
        self.writes += 1
        self.log.append(f"many:{len(events)}")
        for event in events:
            await InMemoryAuditSink.record(self, event)


def _ctx() -> ToolContext:
    return ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0)


def _call(name: str, n: int = 1) -> ToolCall:
    return ToolCall(ToolCallId(f"call-{n}"), name, {})


def _tool(name: str, handler: Any, *, writes: bool = False) -> FunctionTool:
    return FunctionTool(
        ToolSpec(name=name, description="d", side_effecting=writes,
                 sensitivity=ToolSensitivity.PERSONAL),
        handler,
    )


async def _ok() -> str:
    return "ok"


def _registry(audit: Any) -> ToolRegistry:
    registry = ToolRegistry(audit=audit)
    registry.register(_tool("read", _ok))
    registry.register(_tool("push", _ok, writes=True))
    return registry


class TestBatching:
    async def test_five_read_only_calls_cost_one_write_not_five(self) -> None:
        audit = _CountingSink()
        registry = _registry(audit)
        async with registry.audit_batch():
            for n in range(5):
                await registry.execute(_call("read", n), _ctx())
            assert audit.writes == 0  # held until the pass ends
        assert audit.writes == 1
        assert audit.log == ["many:5"]
        assert len(await audit.query(limit=50)) == 5

    async def test_outside_a_pass_behaviour_is_unchanged(self) -> None:
        audit = _CountingSink()
        registry = _registry(audit)
        await registry.execute(_call("read"), _ctx())
        assert audit.log == ["one:success"]

    async def test_the_attempted_row_of_a_side_effect_is_still_written_before_it_runs(self) -> None:
        audit = _CountingSink()
        seen: list[list[str]] = []

        async def handler() -> str:
            seen.append(list(audit.log))  # what is already on disk when the tool runs
            return "ok"

        registry = ToolRegistry(audit=audit)
        registry.register(_tool("push", handler, writes=True))
        async with registry.audit_batch():
            await registry.execute(_call("push"), _ctx())
        assert seen == [["one:attempted"]]
        outcomes = [e.outcome for e in reversed(await audit.query(limit=50))]
        assert outcomes == ["attempted", "success"]

    async def test_a_crash_mid_pass_still_leaves_the_attempt_and_flushes_the_rest(self) -> None:
        audit = _CountingSink()
        registry = _registry(audit)
        with pytest.raises(RuntimeError):
            async with registry.audit_batch():
                await registry.execute(_call("read", 1), _ctx())
                await registry.execute(_call("push", 2), _ctx())
                raise RuntimeError("pass blew up")
        outcomes = sorted(e.outcome for e in await audit.query(limit=50))
        assert outcomes == ["attempted", "success", "success"]

    async def test_a_denied_call_is_written_at_once_not_held(self) -> None:
        audit = _CountingSink()
        registry = _registry(audit)
        async with registry.audit_batch():
            result, _ = await registry.execute(_call("nope"), _ctx())
            assert not result.ok
            assert audit.log == ["one:denied"]

    async def test_a_failing_sink_is_counted_and_does_not_fail_the_pass(self) -> None:
        class _Broken(_CountingSink):
            async def record_many(self, events: Any) -> None:
                raise OSError("db down")

        audit = _Broken()
        registry = _registry(audit)
        async with registry.audit_batch():
            result, _ = await registry.execute(_call("read"), _ctx())
            result2, _ = await registry.execute(_call("read", 2), _ctx())
        assert result.ok and result2.ok

    async def test_nested_passes_join_the_outer_one(self) -> None:
        audit = _CountingSink()
        registry = _registry(audit)
        async with registry.audit_batch():
            async with registry.audit_batch():
                await registry.execute(_call("read", 1), _ctx())
            assert audit.writes == 0
            await registry.execute(_call("read", 2), _ctx())
        assert audit.log == ["many:2"]


class TestExecutionEnginePass:
    async def test_a_plan_of_read_only_steps_is_audited_with_one_write(self) -> None:
        from aura_core.domain.identifiers import PlanId, StepId
        from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
        from aura_core.execution import ExecutionEngine

        audit = _CountingSink()
        registry = _registry(audit)
        steps = tuple(
            PlanStep(id=StepId(f"s{i}"), kind=StepKind.TOOL, tool="read",
                     description=f"read {i}", arguments={})
            for i in range(1, 5)
        )
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)
        outcome = await ExecutionEngine(tools=registry, max_parallel=4).execute(
            plan, context=_ctx()
        )
        assert outcome.plan.steps and all(s.status.value == "succeeded" for s in outcome.plan.steps)
        assert audit.log == ["many:4"]
