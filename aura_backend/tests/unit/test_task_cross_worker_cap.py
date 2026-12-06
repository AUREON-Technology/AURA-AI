"""The per-user running cap holds across workers, not per process (KAN-195).

Two real queues over one real store are two gateway workers over one Redis. The runner is the only
stand-in; it records how many of a user's tasks are running at once across both queues.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.llm.cache import InMemoryCache
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class Fleet:
    """One store, any number of workers, one count of what is running for each user."""

    def __init__(self, *, per_user: int = 1, stale_after_s: float = 5.0) -> None:
        self.store = AgentTaskStore(InMemoryCache(max_entries=10_000))
        self.clock = FrozenClock(T0)
        self.settings = AgentTaskSettings(
            max_concurrent=4, max_concurrent_per_user=per_user, heartbeat_s=0.2,
            stale_after_s=stale_after_s)
        self.live: dict[str, int] = defaultdict(int)
        self.peak: dict[str, int] = defaultdict(int)
        self.done: list[str] = []
        self.gate = asyncio.Event()
        self.queues: list[AgentTaskQueue] = []

    async def _run(self, task: AgentTask, spec) -> TaskOutcome:
        self.live[task.owner] += 1
        self.peak[task.owner] = max(self.peak[task.owner], self.live[task.owner])
        try:
            await self.gate.wait()
        finally:
            self.live[task.owner] -= 1
        self.done.append(task.goal)
        return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})

    async def worker(self) -> AgentTaskQueue:
        q = AgentTaskQueue(store=self.store, runner=self._run, settings=self.settings,
                           clock=self.clock)
        await q.start()
        self.queues.append(q)
        return q

    async def submit(self, q: AgentTaskQueue, goal: str, owner: str = "u") -> AgentTask:
        task = AgentTask(
            id=str(uuid.uuid4()), owner=owner, goal=goal, persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            heartbeat_at=T0, attempts=1)
        return await q.submit(task, {"message": goal})

    async def settle(self, *, advance: float = 0.0, rounds: int = 12) -> None:
        if advance:
            self.clock.advance(advance)
        for _ in range(rounds):
            for q in self.queues:
                q.poke()
            await asyncio.sleep(0.02)

    async def stop(self) -> None:
        self.gate.set()
        for q in self.queues:
            await q.stop()


class TestOneUserAcrossWorkers:
    async def test_two_workers_never_run_more_than_the_cap_for_one_user(self) -> None:
        fleet = Fleet(per_user=1)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await fleet.submit(a, "one")
            await fleet.submit(b, "two")
            await fleet.settle()
            assert fleet.live["u"] == 1, "the other worker waits instead of running it too"
            fleet.gate.set()
            for _ in range(8):
                await fleet.settle(advance=2.0)
            assert sorted(fleet.done) == ["one", "two"], "the waiting one runs once the place is free"
            assert fleet.peak["u"] == 1
        finally:
            await fleet.stop()

    async def test_a_cap_of_two_lets_two_run_and_holds_the_third(self) -> None:
        fleet = Fleet(per_user=2)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            for goal, q in (("1", a), ("2", b), ("3", a)):
                await fleet.submit(q, goal)
            await fleet.settle()
            assert fleet.live["u"] == 2
            fleet.gate.set()
            for _ in range(8):
                await fleet.settle(advance=2.0)
            assert len(fleet.done) == 3 and fleet.peak["u"] == 2
        finally:
            await fleet.stop()

    async def test_another_user_is_not_held_by_the_first(self) -> None:
        fleet = Fleet(per_user=1)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await fleet.submit(a, "alice-task", owner="alice")
            await fleet.submit(b, "bob-task", owner="bob")
            await fleet.settle()
            assert fleet.live["alice"] == 1 and fleet.live["bob"] == 1
        finally:
            await fleet.stop()


class TestAPlaceIsALease:
    async def test_a_worker_that_died_holding_a_place_stops_blocking_after_its_lease(self) -> None:
        fleet = Fleet(per_user=1, stale_after_s=1.0)  # lease: 1 s
        b = await fleet.worker()
        try:
            # worker A took the user's only place and was killed: nobody refreshes or releases it
            assert await fleet.store.claim_user_slot("u", 1, 1) == 0
            await fleet.submit(b, "waits")
            await fleet.settle()
            assert fleet.live["u"] == 0, "the dead worker's place still counts for its lease"
            time.sleep(1.2)
            fleet.gate.set()
            for _ in range(8):
                await fleet.settle(advance=2.0)
            assert fleet.done == ["waits"]
        finally:
            await fleet.stop()

    async def test_the_place_is_given_back_when_the_task_finishes(self) -> None:
        fleet = Fleet(per_user=1)
        a = await fleet.worker()
        try:
            await fleet.submit(a, "x")
            fleet.gate.set()
            await fleet.settle()
            assert fleet.done == ["x"]
            assert await fleet.store.claim_user_slot("u", 1, 5) == 0, "free again"
        finally:
            await fleet.stop()

    async def test_refreshing_a_place_extends_its_lease(self) -> None:
        store = AgentTaskStore(InMemoryCache(max_entries=100))
        assert await store.claim_user_slot("u", 1, 1) == 0
        await asyncio.sleep(0.6)
        await store.refresh_user_slot("u", 0, 2)
        await asyncio.sleep(0.8)  # past the first lease, inside the refreshed one
        assert await store.claim_user_slot("u", 1, 1) is None

    async def test_the_running_worker_refreshes_its_place_on_each_heartbeat(self) -> None:
        fleet = Fleet(per_user=1, stale_after_s=1.0)
        refreshed: list[int] = []
        original = fleet.store.refresh_user_slot

        async def spy(owner, index, lease_s):
            refreshed.append(index)
            await original(owner, index, lease_s)

        fleet.store.refresh_user_slot = spy  # type: ignore[method-assign]
        a = await fleet.worker()
        try:
            await fleet.submit(a, "long")
            for _ in range(10):
                await fleet.settle(rounds=5)
            assert len(refreshed) >= 2 and set(refreshed) == {0}
        finally:
            await fleet.stop()


class TestAnUnreachableStoreDoesNotStopTasks:
    async def test_it_falls_back_to_the_process_cap(self) -> None:
        fleet = Fleet(per_user=1)

        async def broken(*args, **kwargs):
            raise ConnectionError("redis is down")

        fleet.store.claim_user_slot = broken  # type: ignore[method-assign]
        a = await fleet.worker()
        try:
            await fleet.submit(a, "still runs")
            await fleet.settle()
            assert fleet.live["u"] == 1
        finally:
            await fleet.stop()
