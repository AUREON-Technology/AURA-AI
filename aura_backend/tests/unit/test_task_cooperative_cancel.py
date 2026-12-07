"""A cancel asks a running task to stop at the next step, and only then cuts it off (KAN-199).

The queue is real, the store is real, and the loop and its gate are the real ones
(``AgenticExecutor`` over ``ExecutionEngine``). The only stand-in is what a step does: a handler
that records itself and can be held open, like a tool that is in the middle of its work.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.domain.agent_runs import AgentBudget
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.domain.side_effects import mark_side_effect, settle_side_effect
from aura_core.execution import ExecutionEngine
from aura_core.execution.agentic_loop import AgenticExecutor
from aura_core.llm.cache import InMemoryCache
from aura_core.ports.runtime import ToolContext
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _plan(n: int) -> Plan:
    steps = tuple(
        PlanStep(id=StepId(f"s{i}"), kind=StepKind.GENERATE, description=f"step {i}",
                 depends_on=(StepId(f"s{i - 1}"),) if i > 1 else ())
        for i in range(1, n + 1)
    )
    return Plan(id=PlanId.new(), goal=Goal(description="do it"), steps=steps)


class Steps:
    """A plan of side-effecting steps; ``hold`` keeps the first one open until released."""

    def __init__(self, *, hold_first: bool = True) -> None:
        self.started: list[str] = []
        self.finished: list[str] = []
        self.first_running = asyncio.Event()
        self.release = asyncio.Event()
        if not hold_first:
            self.release.set()
        self._hold_first = hold_first

    async def __call__(self, step: PlanStep) -> str:
        await mark_side_effect("git_push")  # as the tool registry does before a write
        self.started.append(step.id.value)
        if step.id.value == "s1":
            self.first_running.set()
            await self.release.wait()
        settle_side_effect("git_push")
        self.finished.append(step.id.value)
        return f"did {step.id.value}"

    async def runner(self, task: AgentTask, spec) -> TaskOutcome:
        loop = AgenticExecutor(planner=None, executor=ExecutionEngine(tools=None, max_parallel=1))
        context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0)
        outcome = await loop.run(_plan(3), context=context, max_iterations=0, deadline_s=30.0,
                                 budget=AgentBudget(max_iterations=0),
                                 handlers={StepKind.GENERATE: self})
        return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "done",
                                                                 "succeeded": outcome.succeeded})


class Rig:
    def __init__(self, runner, **settings) -> None:
        self.store = AgentTaskStore(InMemoryCache(max_entries=1000))
        defaults = dict(max_concurrent=1, max_concurrent_per_user=1, heartbeat_s=0.2,
                        stale_after_s=5.0, cancel_grace_s=5.0)
        defaults.update(settings)
        self.queue = AgentTaskQueue(store=self.store, runner=runner, clock=FrozenClock(T0),
                                    settings=AgentTaskSettings(**defaults))

    async def submit(self) -> AgentTask:
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            heartbeat_at=T0, attempts=1)
        return await self.queue.submit(task, {"message": "g"})

    async def get(self, task: AgentTask) -> AgentTask:
        return await self.store.get("u", task.id)

    async def until(self, task: AgentTask, status: str, rounds: int = 150) -> AgentTask:
        for _ in range(rounds):
            self.queue.poke()
            await asyncio.sleep(0.02)
            got = await self.get(task)
            if got.status == status:
                return got
        raise AssertionError(f"never became {status}: {(await self.get(task)).status}")


class TestCooperativeCancel:
    async def test_the_step_in_flight_finishes_and_nothing_further_starts(self) -> None:
        steps = Steps()
        rig = Rig(steps.runner)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(steps.first_running.wait(), 3)
            cancelling = asyncio.ensure_future(rig.queue.cancel(await rig.get(task)))
            await asyncio.sleep(0.2)
            assert not cancelling.done(), "it waits for the step instead of cutting it off"
            assert steps.finished == []
            steps.release.set()
            await cancelling
            done = await rig.until(task, TaskStatus.CANCELLED)
        finally:
            await rig.queue.stop()
        assert steps.started == ["s1"] and steps.finished == ["s1"], "s2 and s3 never began"
        assert done.result["stopped_at"] == "step_boundary"
        assert "outcome_unknown" not in done.result, "nothing was cut off, so nothing is unknown"

    async def test_a_cancel_asked_through_another_worker_is_cooperative_too(self) -> None:
        steps = Steps()
        rig = Rig(steps.runner)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(steps.first_running.wait(), 3)
            await rig.store.save((await rig.get(task)).with_(cancel_requested=True))  # the flag
            await rig.queue._beat()
            await asyncio.sleep(0.2)
            assert steps.finished == [], "still inside the step"
            steps.release.set()
            done = await rig.until(task, TaskStatus.CANCELLED)
        finally:
            await rig.queue.stop()
        assert steps.started == ["s1"] and done.result["stopped_at"] == "step_boundary"

    async def test_a_step_that_outlasts_the_grace_period_is_cut_off_and_recorded_unknown(self) -> None:
        steps = Steps()  # its first step never finishes
        rig = Rig(steps.runner, cancel_grace_s=0.3)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(steps.first_running.wait(), 3)
            await rig.queue.cancel(await rig.get(task))
            done = await rig.until(task, TaskStatus.CANCELLED)
        finally:
            await rig.queue.stop()
        assert done.result["outcome_unknown"] == ["git_push"]
        assert "stopped_at" not in done.result

    async def test_a_cancel_that_arrives_after_the_last_step_does_not_turn_a_success_into_a_cancel(self) -> None:
        steps = Steps(hold_first=False)
        finished = asyncio.Event()

        async def runner(task, spec):
            out = await steps.runner(task, spec)
            finished.set()
            await asyncio.sleep(0.3)  # the task is still "running" for a moment after its work
            return out

        rig = Rig(runner)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(finished.wait(), 3)
            await rig.queue.cancel(await rig.get(task))
            done = await rig.get(task)
        finally:
            await rig.queue.stop()
        assert steps.finished == ["s1", "s2", "s3"]
        assert done.status == TaskStatus.SUCCEEDED, "it completed; the stop had nothing left to stop"

    async def test_a_grace_of_zero_cancels_hard_at_once(self) -> None:
        steps = Steps()
        rig = Rig(steps.runner, cancel_grace_s=0.0)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(steps.first_running.wait(), 3)
            await rig.queue.cancel(await rig.get(task))
            done = await rig.until(task, TaskStatus.CANCELLED)
        finally:
            await rig.queue.stop()
        assert done.result["outcome_unknown"] == ["git_push"] and steps.finished == []


class _CountingTask(asyncio.Task):
    """Counts the hard cancels delivered to a queue's runner task (the ``agent-task-*`` ones)."""

    cancels = 0

    def cancel(self, msg=None):  # type: ignore[override]
        if (self.get_name() or "").startswith("agent-task-"):
            _CountingTask.cancels += 1
        return super().cancel(msg)


class TestOneStopPerTask:
    async def test_repeated_heartbeats_cut_a_task_off_once_not_once_per_beat(self) -> None:
        """A cancel flagged through another worker is seen by every heartbeat until the task is done.
        Each beat must not start another grace-then-cancel: a second hard cancel landing while the
        first is still unwinding would interrupt the task's own clean-up (its record, its place)."""
        started = asyncio.Event()

        async def runner(task, spec) -> TaskOutcome:
            started.set()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                await asyncio.sleep(0.6)  # clean-up that takes a while
                raise
            return TaskOutcome(status=TaskStatus.SUCCEEDED)

        loop = asyncio.get_running_loop()
        _CountingTask.cancels = 0
        loop.set_task_factory(lambda lp, coro, **kw: _CountingTask(coro, loop=lp, **kw))
        rig = Rig(runner, cancel_grace_s=0.3)
        try:
            await rig.queue.start()
            try:
                task = await rig.submit()
                await asyncio.wait_for(started.wait(), 3)
                await rig.store.save((await rig.get(task)).with_(cancel_requested=True))
                for _ in range(14):  # about 1.4 s of heartbeats: across the grace period and the clean-up
                    await rig.queue._beat()
                    await asyncio.sleep(0.1)
                await rig.until(task, TaskStatus.CANCELLED)
                hard_cancels = _CountingTask.cancels  # before the queue's own shutdown cancels its loops
            finally:
                await rig.queue.stop()
        finally:
            loop.set_task_factory(None)
        assert hard_cancels == 1

    async def test_a_cancel_asked_while_one_is_already_stopping_waits_for_that_stop(self) -> None:
        steps = Steps()
        rig = Rig(steps.runner)
        await rig.queue.start()
        try:
            task = await rig.submit()
            await asyncio.wait_for(steps.first_running.wait(), 3)
            await rig.store.save((await rig.get(task)).with_(cancel_requested=True))
            await rig.queue._beat()  # another worker's flag starts the stop
            cancelling = asyncio.ensure_future(rig.queue.cancel(await rig.get(task)))
            await asyncio.sleep(0.2)
            assert not cancelling.done(), "it joins the stop already under way instead of returning early"
            steps.release.set()
            await cancelling
            done = await rig.until(task, TaskStatus.CANCELLED)
        finally:
            await rig.queue.stop()
        assert done.result["stopped_at"] == "step_boundary" and steps.started == ["s1"]

