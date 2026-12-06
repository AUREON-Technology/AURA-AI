"""Queued and scheduled tasks survive a restart; interrupted ones give back their reservation (KAN-191).

Real queue over the real task store (in-memory cache). The runner is the only stand-in. A
"restart" is a second ``AgentTaskQueue`` built over the *same store*, which is what a new process
on the same Redis is.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.llm.cache import InMemoryCache
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


@dataclass
class Reserved:
    workspace_id: str
    metric: str = "messages"
    period: str = "2026-12"
    amount: int = 1


class Ledger:
    """Stands in for the plan meter: counts what was given back."""

    def __init__(self) -> None:
        self.released: list[str] = []

    @staticmethod
    def dump(r: Reserved) -> dict:
        return {"workspace_id": r.workspace_id, "metric": r.metric, "period": r.period,
                "amount": r.amount}

    @staticmethod
    def load(record: dict) -> Reserved:
        return Reserved(**record)

    async def release(self, r: Reserved) -> None:
        self.released.append(r.workspace_id)


class World:
    """One shared store, any number of queues ("processes") over it."""

    def __init__(self, **settings) -> None:
        defaults = dict(max_concurrent=1, max_concurrent_per_user=1, max_queued=50,
                        max_queued_per_user=50, heartbeat_s=0.2, stale_after_s=5.0)
        defaults.update(settings)
        self.settings = AgentTaskSettings(**defaults)
        self.clock = FrozenClock(T0)
        self.store = AgentTaskStore(InMemoryCache(max_entries=10_000))
        self.ledger = Ledger()
        self.finished: list[tuple[str, str]] = []
        self.ran: list[str] = []
        self.gate = asyncio.Event()

    async def _run(self, task: AgentTask, spec) -> TaskOutcome:
        self.ran.append(task.goal)
        await self.gate.wait()
        return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})

    async def _on_finished(self, task: AgentTask) -> None:
        self.finished.append((task.id, task.status))

    def process(self) -> AgentTaskQueue:
        return AgentTaskQueue(
            store=self.store, runner=self._run, settings=self.settings, clock=self.clock,
            on_finished=self._on_finished, reservations=self.ledger,
        )

    async def submit(self, queue: AgentTaskQueue, goal: str, *, run_at: datetime | None = None,
                     workspace: str = "ws1") -> AgentTask:
        now = self.clock.now()
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal=goal, persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=now, updated_at=now,
            run_at=run_at, heartbeat_at=now, attempts=1,
        )
        return await queue.submit(task, {"message": goal}, reservation=Reserved(workspace),
                                  release=self.ledger.release)

    async def status(self, task: AgentTask) -> str:
        return (await self.store.get(task.owner, task.id)).status


async def _settle(queue: AgentTaskQueue) -> None:
    for _ in range(8):
        queue.poke()
        await asyncio.sleep(0.02)


class TestAScheduledTaskSurvivesARestart:
    async def test_a_task_with_a_future_run_at_runs_after_stop_and_start(self) -> None:
        w = World()
        first = w.process()
        later = T0 + timedelta(hours=2)
        task = await w.submit(first, "scheduled", run_at=later)
        await first.stop()  # the deploy
        assert await w.status(task) == TaskStatus.QUEUED  # not failed

        second = w.process()  # the new process, same store
        await second.start()
        try:
            assert second.owns(task.id)
            await _settle(second)
            assert w.ran == []  # its time has not come
            w.clock.advance(3 * 3600)
            w.gate.set()
            await _settle(second)
            assert w.ran == ["scheduled"]
            assert await w.status(task) == TaskStatus.SUCCEEDED
            assert w.ledger.released == []  # it ran, so the message was used, not given back
        finally:
            await second.stop()

    async def test_a_task_handed_back_on_stop_is_picked_up_by_the_same_queue_starting_again(self) -> None:
        w = World()
        q = w.process()
        task = await w.submit(q, "again", run_at=T0 + timedelta(hours=1))
        await q.stop()
        await q.start()
        try:
            assert q.owns(task.id)
        finally:
            await q.stop()

    async def test_two_processes_starting_together_run_it_once(self) -> None:
        w = World()
        first = w.process()
        task = await w.submit(first, "once", run_at=T0 + timedelta(minutes=1))
        await first.stop()
        a, b = w.process(), w.process()
        await asyncio.gather(a.start(), b.start())
        try:
            assert [q.owns(task.id) for q in (a, b)].count(True) == 1
            w.clock.advance(120)
            w.gate.set()
            await _settle(a)
            await _settle(b)
            assert w.ran == ["once"]
        finally:
            await a.stop()
            await b.stop()

    async def test_a_task_that_keeps_being_lost_is_failed_after_the_bound(self) -> None:
        w = World(max_recoveries=1)
        q = w.process()
        task = await w.submit(q, "doomed", run_at=T0 + timedelta(hours=1))
        for _ in range(2):  # stop, start: recovered once; stop, start: over the bound
            await q.stop()
            q = w.process()
            await q.start()
        try:
            final = await w.store.get("u", task.id)
            assert final.status == TaskStatus.FAILED and final.error["kind"] == "interrupted"
            assert w.ledger.released == ["ws1"]
        finally:
            await q.stop()


class TestACrashedTask:
    async def test_a_crashed_running_task_is_failed_with_its_reservation_returned_and_no_get(self) -> None:
        w = World()
        dead = w.process()
        task = await w.submit(dead, "was running")
        await _settle(dead)
        assert w.ran == ["was running"]
        # The process is killed: no stop(), no more heartbeats. Time passes.
        for t in (dead._loop_task, dead._beat_task):
            t.cancel()
        w.clock.advance(60)

        survivor = w.process()
        await survivor.start()  # nobody has polled the task
        try:
            final = await w.store.get("u", task.id)
            assert final.status == TaskStatus.FAILED
            assert final.error["kind"] == "interrupted" and final.error["retryable"] is True
            assert w.ledger.released == ["ws1"]
            assert (task.id, TaskStatus.FAILED) in w.finished  # the notification hook ran
        finally:
            await survivor.stop()

    async def test_the_reservation_is_returned_once_however_many_workers_find_it(self) -> None:
        w = World()
        dead = w.process()
        task = await w.submit(dead, "was running")
        await _settle(dead)
        for t in (dead._loop_task, dead._beat_task):
            t.cancel()
        w.clock.advance(60)
        a, b, c = w.process(), w.process(), w.process()
        await asyncio.gather(a.start(), b.start(), c.start())
        try:
            assert w.ledger.released == ["ws1"]
            assert w.finished.count((task.id, TaskStatus.FAILED)) == 1
        finally:
            for q in (a, b, c):
                await q.stop()

    async def test_a_queued_task_of_a_killed_worker_is_requeued_after_its_heartbeat_goes_stale(self) -> None:
        w = World()
        dead = w.process()
        task = await w.submit(dead, "waiting", run_at=T0 + timedelta(hours=1))
        for t in (dead._loop_task, dead._beat_task):
            t.cancel()
        w.clock.advance(60)  # its heartbeat is now stale
        survivor = w.process()
        await survivor.start()
        try:
            assert survivor.owns(task.id)
            assert await w.status(task) == TaskStatus.QUEUED
        finally:
            await survivor.stop()

    async def test_a_task_another_live_worker_vouches_for_is_left_alone(self) -> None:
        w = World()
        live = w.process()
        await live.start()
        task = await w.submit(live, "mine", run_at=T0 + timedelta(hours=1))
        other = w.process()
        await other.start()
        try:
            assert live.owns(task.id) and not other.owns(task.id)
            assert w.ledger.released == []
        finally:
            await other.stop()
            await live.stop()

    async def test_a_stale_task_is_settled_by_a_read_not_just_reported(self) -> None:
        w = World()
        dead = w.process()
        task = await w.submit(dead, "was running")
        await _settle(dead)
        for t in (dead._loop_task, dead._beat_task):
            t.cancel()
        w.clock.advance(60)
        reader = w.process()
        record = await w.store.get("u", task.id)
        seen = await reader.settle_stale(record)
        assert seen.status == TaskStatus.FAILED and seen.error["kind"] == "interrupted"
        assert w.ledger.released == ["ws1"]
        again = await reader.settle_stale(await w.store.get("u", task.id))
        assert again.status == TaskStatus.FAILED
        assert w.ledger.released == ["ws1"]  # not twice


class TestOnlyOneWorkerWinsAClaim:
    async def test_two_workers_holding_the_same_stale_snapshot_do_not_both_recover_it(self) -> None:
        w = World()
        dead = w.process()
        task = await w.submit(dead, "was running")
        await _settle(dead)
        for t in (dead._loop_task, dead._beat_task):
            t.cancel()
        w.clock.advance(60)
        snapshot = await w.store.get("u", task.id)  # both workers read this before either acts
        a, b = w.process(), w.process()
        results = await asyncio.gather(
            a._recover_one(snapshot, requeue=True), b._recover_one(snapshot, requeue=True)
        )
        assert [r is not None for r in results].count(True) == 1
        assert w.ledger.released == ["ws1"]
        assert w.finished.count((task.id, TaskStatus.FAILED)) == 1

    async def test_two_workers_holding_the_same_orphaned_snapshot_requeue_it_once(self) -> None:
        w = World()
        first = w.process()
        task = await w.submit(first, "later", run_at=T0 + timedelta(hours=1))
        await first.stop()
        snapshot = await w.store.get("u", task.id)
        a, b = w.process(), w.process()
        await asyncio.gather(a._recover_one(snapshot, requeue=True),
                             b._recover_one(snapshot, requeue=True))
        assert [q.owns(task.id) for q in (a, b)].count(True) == 1
