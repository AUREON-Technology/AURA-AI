"""A task stopped mid side-effecting tool says its outcome is unknown, and is not replayed (KAN-199).

The queue is real, over the real store. The runner stands in for a turn: it announces a
side-effecting call exactly as the tool registry does and then waits, so the task can be cancelled,
time out or be shut down while the call is "in flight". The registry tests use the real registry.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.side_effects import (SideEffectLog, mark_side_effect, settle_side_effect,
                                            side_effect_scope)
from aura_core.domain.tools import ToolSensitivity, ToolSpec
from aura_core.llm.cache import InMemoryCache
from aura_core.ports.runtime import ToolContext
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus
from aura_core.tools.base import FunctionTool
from aura_core.tools.registry import ToolRegistry

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class Rig:
    def __init__(self, runner, **settings) -> None:
        self.store = AgentTaskStore(InMemoryCache(max_entries=1000))
        defaults = dict(max_concurrent=1, max_concurrent_per_user=1, heartbeat_s=0.2,
                        stale_after_s=5.0, cancel_grace_s=0.05)  # these runners never stop themselves
        defaults.update(settings)
        self.queue = AgentTaskQueue(store=self.store, runner=runner,
                                    settings=AgentTaskSettings(**defaults), clock=FrozenClock(T0))

    async def submit(self) -> AgentTask:
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            heartbeat_at=T0, attempts=1)
        return await self.queue.submit(task, {"message": "g"})

    def other_process(self, later_s: float = 600.0) -> AgentTaskQueue:
        """A second process over the same store, ``later_s`` after the first one went silent."""
        clock = FrozenClock(T0)
        clock.advance(later_s)
        return AgentTaskQueue(
            store=self.store, runner=lambda task, spec: None, clock=clock,
            settings=AgentTaskSettings(max_concurrent=1, max_concurrent_per_user=1,
                                       heartbeat_s=0.2, stale_after_s=5.0))

    async def get(self, task: AgentTask) -> AgentTask:
        return await self.store.get("u", task.id)

    async def until(self, task: AgentTask, status: str, rounds: int = 60) -> AgentTask:
        for _ in range(rounds):
            self.queue.poke()
            await asyncio.sleep(0.02)
            got = await self.get(task)
            if got.status == status:
                return got
        raise AssertionError(f"never became {status}: {(await self.get(task)).status}")


async def _sleeping_tool(runner_started: asyncio.Event | None = None) -> TaskOutcome:
    await mark_side_effect("git_push")
    if runner_started is not None:
        runner_started.set()
    await asyncio.sleep(30)  # the tool's own work
    settle_side_effect("git_push")
    return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})


class TestCancel:
    async def test_cancelling_while_a_side_effecting_tool_runs_lists_it_as_unknown(self) -> None:
        started = asyncio.Event()
        rig = Rig(lambda task, spec: _sleeping_tool(started))
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(started.wait(), 3)
            await rig.queue.cancel(await rig.get(task))
            done = await rig.until(task, TaskStatus.CANCELLED)
            assert done.result["outcome_unknown"] == ["git_push"]
            assert done.side_effects is True
        finally:
            await rig.queue.stop()

    async def test_cancelling_between_tools_says_nothing_is_unknown(self) -> None:
        started = asyncio.Event()

        async def run(task, spec) -> TaskOutcome:
            await mark_side_effect("git_push")
            settle_side_effect("git_push")  # it finished
            started.set()
            await asyncio.sleep(30)
            return TaskOutcome(status=TaskStatus.SUCCEEDED)

        rig = Rig(run)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(started.wait(), 3)
            await rig.queue.cancel(await rig.get(task))
            done = await rig.until(task, TaskStatus.CANCELLED)
            assert "outcome_unknown" not in (done.result or {})
        finally:
            await rig.queue.stop()


class TestTimeoutAndCrash:
    async def test_a_timeout_mid_tool_records_the_tool_and_closes_the_retry(self) -> None:
        rig = Rig(lambda task, spec: _sleeping_tool(), task_timeout_s=0.2)
        await rig.queue.start()
        try:
            task = await rig.submit()
            done = await rig.until(task, TaskStatus.FAILED, rounds=100)
        finally:
            await rig.queue.stop()
        assert done.error["kind"] == "timeout"
        assert done.error["retryable"] is False
        assert done.error["details"]["outcome_unknown"] is True
        assert done.error["details"]["in_flight_tools"] == ["git_push"]

    async def test_a_process_that_died_after_a_side_effect_reads_unknown_and_is_not_retryable(self) -> None:
        rig = Rig(lambda task, spec: None)
        task = await rig.submit()
        stale = (await rig.get(task)).with_(
            status=TaskStatus.RUNNING, side_effects=True, heartbeat_at=T0, started_at=T0)
        await rig.store.save(stale)
        settled = await rig.other_process().settle_stale(stale)
        assert settled.status == TaskStatus.FAILED
        assert settled.error["retryable"] is False
        assert settled.error["details"]["outcome_unknown"] is True

    async def test_a_process_that_died_with_no_side_effect_stays_retryable(self) -> None:
        rig = Rig(lambda task, spec: None)
        task = await rig.submit()
        stale = (await rig.get(task)).with_(status=TaskStatus.RUNNING, heartbeat_at=T0, started_at=T0)
        await rig.store.save(stale)
        settled = await rig.other_process().settle_stale(stale)
        assert settled.error["retryable"] is True and settled.error["details"] == {}


class TestTheRegistrySettlesOnlyAnAnsweredCall:
    @staticmethod
    def _registry(handler) -> ToolRegistry:
        registry = ToolRegistry()
        registry.register(FunctionTool(
            ToolSpec(name="push", description="d", side_effecting=True,
                     sensitivity=ToolSensitivity.PERSONAL), handler))
        return registry

    @staticmethod
    def _ctx() -> ToolContext:
        return ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0)

    @staticmethod
    def _call() -> ToolCall:
        return ToolCall(ToolCallId("c-1"), "push", {})

    async def test_a_finished_call_is_settled(self) -> None:
        async def ok() -> str:
            return "ok"

        log = SideEffectLog()
        with side_effect_scope(log):
            await self._registry(ok).execute(self._call(), self._ctx())
        assert log.tools == ["push"] and log.in_flight == []

    async def test_a_clean_tool_failure_is_settled(self) -> None:
        async def boom() -> str:
            raise ToolExecutionError("nope")

        log = SideEffectLog()
        with side_effect_scope(log):
            await self._registry(boom).execute(self._call(), self._ctx())
        assert log.in_flight == []

    async def test_a_cancelled_call_stays_in_flight(self) -> None:
        async def slow() -> str:
            await asyncio.sleep(30)
            return "late"

        log = SideEffectLog()

        async def go() -> None:
            with side_effect_scope(log):
                await self._registry(slow).execute(self._call(), self._ctx())

        task = asyncio.ensure_future(go())
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert log.in_flight == ["push"]

    async def test_a_tool_that_raised_unexpectedly_is_settled_too(self) -> None:
        """A tool that implements the ``Tool`` protocol itself (the MCP bridge, delegation) can raise
        something other than ``ToolExecutionError``; ``FunctionTool`` never does. The registry reports
        it back as a failure, so it is not still running: a later cancel must not list it as in flight.
        The audit row keeps saying its effect is unknown."""
        class RawTool:
            spec = ToolSpec(name="push", description="d", side_effecting=True,
                            sensitivity=ToolSensitivity.PERSONAL)

            async def execute(self, arguments, context) -> str:
                raise RuntimeError("a bug in the tool")

        registry = ToolRegistry()
        registry.register(RawTool())
        log = SideEffectLog()
        with side_effect_scope(log):
            await registry.execute(self._call(), self._ctx())
        assert log.tools == ["push"], "the task still counts as having let a side effect through"
        assert log.in_flight == []
