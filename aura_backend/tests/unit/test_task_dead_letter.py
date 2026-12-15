"""A failed task is final once it used its attempts, and not replayed once it changed the world (KAN-192).

Real queue over the real task store. The runner is the only stand-in; it calls
``mark_side_effect`` exactly where the tool registry does, just before a side-effecting tool runs.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.domain.side_effects import mark_side_effect
from aura_core.llm.cache import InMemoryCache
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _failure(kind: str = "timeout") -> dict:
    return {"kind": kind, "message": "x", "retryable": True, "details": {}}


async def _run_one(*, attempts: int, tools: list[str], max_attempts: int = 3,
                   settings_extra: dict | None = None) -> AgentTask:
    store = AgentTaskStore(InMemoryCache(max_entries=1000))
    calls: list[str] = []

    async def runner(task: AgentTask, spec) -> TaskOutcome:
        for name in tools:
            await mark_side_effect(name)
            calls.append(name)
        return TaskOutcome(status=TaskStatus.FAILED, error=_failure())

    queue = AgentTaskQueue(
        store=store, runner=runner, clock=FrozenClock(T0),
        settings=AgentTaskSettings(max_concurrent=1, max_concurrent_per_user=1,
                                   heartbeat_s=0.2, stale_after_s=5.0, max_attempts=max_attempts,
                                   **(settings_extra or {})),
    )
    await queue.start()
    try:
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            heartbeat_at=T0, attempts=attempts,
        )
        await queue.submit(task, {"message": "g"})
        for _ in range(20):
            queue.poke()
            await asyncio.sleep(0.02)
            done = await store.get("u", task.id)
            if done.status == TaskStatus.FAILED:
                return done
        raise AssertionError("the task did not finish")
    finally:
        await queue.stop()


class TestDeadLetter:
    async def test_a_failure_before_the_cap_stays_retryable(self) -> None:
        done = await _run_one(attempts=2, tools=[])
        assert done.error["retryable"] is True and "dead_letter" not in done.error["details"]

    async def test_a_failure_on_the_last_attempt_is_dead_lettered(self) -> None:
        done = await _run_one(attempts=3, tools=[])
        assert done.error["retryable"] is False
        assert done.error["details"]["dead_letter"] is True
        assert done.error["details"]["max_attempts"] == 3
        assert done.error["kind"] == "timeout"  # the reason is kept

    async def test_a_cap_of_zero_means_no_cap(self) -> None:
        done = await _run_one(attempts=99, tools=[], max_attempts=0)
        assert done.error["retryable"] is True


class TestSideEffectsAreNotReplayed:
    async def test_a_failed_attempt_that_ran_a_side_effecting_tool_is_not_retryable(self) -> None:
        done = await _run_one(attempts=1, tools=["git_push", "git_push", "send_email"])
        assert done.error["retryable"] is False
        assert done.error["details"]["side_effects_ran"] is True
        assert done.error["details"]["side_effect_tools"] == ["git_push", "send_email"]
        assert done.side_effects is True, "recorded on the task, so a crash cannot lose it"

    async def test_a_failed_attempt_that_changed_nothing_stays_retryable(self) -> None:
        done = await _run_one(attempts=1, tools=[])
        assert done.error["retryable"] is True and done.side_effects is False
        assert "side_effects_ran" not in done.error["details"]


class TestTheRegistryMarksIt:
    """The real tool registry is what calls ``mark_side_effect``: a read does not, a write does."""

    async def test_only_a_side_effecting_call_is_marked(self) -> None:
        from aura_core.domain.identifiers import ToolCallId, UserId
        from aura_core.domain.messages import ToolCall
        from aura_core.domain.side_effects import SideEffectLog, side_effect_scope
        from aura_core.domain.tools import ToolSensitivity, ToolSpec
        from aura_core.ports.runtime import ToolContext
        from aura_core.tools.base import FunctionTool
        from aura_core.tools.registry import ToolRegistry

        async def ok() -> str:
            return "ok"

        registry = ToolRegistry()
        for name, writes in (("read", False), ("push", True)):
            registry.register(FunctionTool(
                ToolSpec(name=name, description="d", side_effecting=writes,
                         sensitivity=ToolSensitivity.PERSONAL), ok))
        ctx = ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0)
        log = SideEffectLog()
        with side_effect_scope(log):
            await registry.execute(ToolCall(ToolCallId("c-1"), "read", {}), ctx)
            assert not log.ran
            await registry.execute(ToolCall(ToolCallId("c-2"), "push", {}), ctx)
        assert log.tools == ["push"]
