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


class TestTheQueuedLimitAcrossWorkers:
    """``MAX_QUEUED_PER_USER`` counts a user's waiting tasks wherever they are held."""

    @staticmethod
    def _fleet(per_user_queued: int = 2) -> Fleet:
        fleet = Fleet(per_user=1)
        fleet.settings = AgentTaskSettings(
            max_concurrent=4, max_concurrent_per_user=1, max_queued_per_user=per_user_queued,
            heartbeat_s=30.0, stale_after_s=60.0)  # no beat inside a test: ages are the clock's
        return fleet

    @staticmethod
    async def _later(fleet: Fleet, q: AgentTaskQueue, goal: str, owner: str = "u") -> AgentTask:
        """A task scheduled for tomorrow: it stays ``queued``."""
        from datetime import timedelta
        task = AgentTask(
            id=str(uuid.uuid4()), owner=owner, goal=goal, persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            run_at=T0 + timedelta(days=1), heartbeat_at=T0, attempts=1)
        return await q.submit(task, {"message": goal})

    async def test_a_second_worker_sees_the_first_worker_s_waiting_tasks(self) -> None:
        import pytest
        from aura_core.tasks.queue import TaskQueueFullError
        fleet = self._fleet(2)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await self._later(fleet, a, "1")
            await self._later(fleet, a, "2")
            with pytest.raises(TaskQueueFullError) as refused:
                await self._later(fleet, b, "3")  # b holds none of its own
            assert refused.value.details["scope"] == "user"
            assert refused.value.details["queued"] == 2 and refused.value.details["limit"] == 2
        finally:
            await fleet.stop()

    async def test_another_user_is_not_counted(self) -> None:
        fleet = self._fleet(2)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await self._later(fleet, a, "1")
            await self._later(fleet, a, "2")
            await self._later(fleet, b, "other", owner="bob")  # no error
        finally:
            await fleet.stop()

    async def test_a_task_that_left_the_queue_stops_counting(self) -> None:
        fleet = self._fleet(1)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            first = await self._later(fleet, a, "1")
            await a.cancel(first)
            await self._later(fleet, b, "2")  # room again
        finally:
            await fleet.stop()

    async def test_a_silent_workers_stale_task_does_not_hold_the_limit(self) -> None:
        fleet = self._fleet(1)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await self._later(fleet, a, "1")
            fleet.clock.advance(600)  # nobody has refreshed it: its worker is gone
            await self._later(fleet, b, "2")
        finally:
            await fleet.stop()

    async def test_an_unreadable_store_leaves_the_local_limit_in_force(self) -> None:
        fleet = self._fleet(2)

        async def broken(*args, **kwargs):
            raise ConnectionError("redis is down")

        a = await fleet.worker()
        fleet.store.list_tasks = broken  # type: ignore[method-assign]
        try:
            await self._later(fleet, a, "still accepted")
        finally:
            await fleet.stop()


class TestSharedFleetLimits:
    """With ``shared_limits``, ``MAX_CONCURRENT`` and ``MAX_QUEUED`` are the fleet's, not a worker's."""

    @staticmethod
    def _fleet(**extra) -> Fleet:
        fleet = Fleet(per_user=1)
        defaults = dict(max_concurrent=2, max_concurrent_per_user=1, max_queued=3,
                        max_queued_per_user=50, heartbeat_s=0.2, stale_after_s=5.0,
                        shared_limits=True)
        defaults.update(extra)
        fleet.settings = AgentTaskSettings(**defaults)
        return fleet

    async def test_the_fleet_runs_no_more_than_max_concurrent_across_workers(self) -> None:
        fleet = self._fleet(max_queued=10)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            for i, (q, owner) in enumerate([(a, "u1"), (b, "u2"), (a, "u3"), (b, "u4")]):
                await fleet.submit(q, f"t{i}", owner=owner)
            await fleet.settle()
            assert sum(fleet.live.values()) == 2, "two workers, two places, however they are spread"
            fleet.gate.set()
            for _ in range(10):
                await fleet.settle(advance=2.0)
            assert len(fleet.done) == 4
            assert sum(fleet.peak.values()) <= 4  # each owner ran once; the cap held at any instant
        finally:
            await fleet.stop()

    async def test_without_the_flag_each_worker_keeps_its_own_cap(self) -> None:
        fleet = self._fleet(shared_limits=False, max_queued=10)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            for i, (q, owner) in enumerate([(a, "u1"), (b, "u2"), (a, "u3"), (b, "u4")]):
                await fleet.submit(q, f"t{i}", owner=owner)
            await fleet.settle()
            assert sum(fleet.live.values()) == 4, "2 per worker x 2 workers, as before"
        finally:
            await fleet.stop()

    async def test_a_place_is_given_back_so_the_next_task_can_take_it(self) -> None:
        fleet = self._fleet(max_concurrent=1, max_queued=10)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            await fleet.submit(a, "first", owner="u1")
            await fleet.submit(b, "second", owner="u2")
            await fleet.settle()
            assert sum(fleet.live.values()) == 1
            fleet.gate.set()
            for _ in range(10):
                await fleet.settle(advance=2.0)
            assert sorted(fleet.done) == ["first", "second"]
        finally:
            await fleet.stop()

    async def test_the_waiting_limit_is_the_fleets(self) -> None:
        import pytest
        from datetime import timedelta
        from aura_core.tasks.queue import TaskQueueFullError
        fleet = self._fleet(max_queued=2, heartbeat_s=30.0, stale_after_s=60.0)
        a, b = await fleet.worker(), await fleet.worker()
        try:
            async def later(q, goal, owner):
                task = AgentTask(
                    id=str(uuid.uuid4()), owner=owner, goal=goal, persona="orchestrator",
                    status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
                    run_at=T0 + timedelta(days=1), heartbeat_at=T0, attempts=1)
                return await q.submit(task, {"message": goal})

            await later(a, "1", "u1")
            await later(b, "2", "u2")
            with pytest.raises(TaskQueueFullError) as refused:
                await later(a, "3", "u3")  # a holds one itself; the fleet already holds two
            assert refused.value.details["scope"] == "global"
            assert refused.value.details["queued"] == 2
        finally:
            await fleet.stop()
