"""Background delegation limits across workers, and a task whose worker stopped (KAN-193).

Two ``AgentTaskManager`` instances on one shared cache stand in for two workers: the cache is where
the per-user places and the heartbeats live, as it is in production (Redis).
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.agents.tasks import LEASE_S, AgentTaskLimitError, AgentTaskManager, TaskResult
from aura_core.llm.cache import InMemoryCache

OWNER = "alice"


class SlowCache(InMemoryCache):
    """A cache a network away: every call yields, so two workers' read-then-write really interleave
    (the plain in-memory one never does, which would hide a check-then-act race)."""

    async def incr(self, key, *, ttl_s=None, amount=1):
        # Atomic, as Redis' INCR is: one step with no yield between the read and the write.
        await asyncio.sleep(0)
        raw = await InMemoryCache.get(self, key)  # the parent's: it never yields
        value = (int(raw) if raw else 0) + int(amount)
        await InMemoryCache.set(self, key, str(value).encode(), ttl_s=ttl_s)
        return value

    async def get(self, *args, **kwargs):
        await asyncio.sleep(0)
        return await super().get(*args, **kwargs)

    async def set(self, *args, **kwargs):
        await asyncio.sleep(0)
        return await super().set(*args, **kwargs)


@pytest.fixture
def cache() -> InMemoryCache:
    return SlowCache(max_entries=512, default_ttl_s=3600)


class Gate:
    def __init__(self) -> None:
        self.release = asyncio.Event()

    async def __call__(self) -> TaskResult:
        await self.release.wait()
        return TaskResult(ok=True, text="done")


async def _start(manager: AgentTaskManager, gate: Gate, owner: str = OWNER):
    return await manager.submit(owner_id=owner, agent_id="research_agent", subtask="x", runner=gate)


class TestPerUserCapAcrossWorkers:
    async def test_eight_simultaneous_calls_across_two_workers_run_at_most_per_user(self, cache) -> None:
        workers = [AgentTaskManager(cache, per_user=3), AgentTaskManager(cache, per_user=3)]
        gate = Gate()

        async def attempt(i: int):
            try:
                return await _start(workers[i % 2], gate)
            except AgentTaskLimitError as exc:
                return exc

        results = await asyncio.gather(*(attempt(i) for i in range(8)))
        started = [r for r in results if not isinstance(r, AgentTaskLimitError)]
        refused = [r for r in results if isinstance(r, AgentTaskLimitError)]
        assert len(started) == 3 and len(refused) == 5
        assert all(r.scope == "user" for r in refused)
        assert sum(w.running_here for w in workers) == 3
        gate.release.set()
        await asyncio.gather(*(w.drain() for w in workers))

    async def test_a_finished_task_gives_its_place_back(self, cache) -> None:
        a, b = AgentTaskManager(cache, per_user=1), AgentTaskManager(cache, per_user=1)
        gate = Gate()
        await _start(a, gate)
        with pytest.raises(AgentTaskLimitError):
            await _start(b, Gate())
        gate.release.set()
        await a.drain()
        second = Gate()
        await _start(b, second)
        second.release.set()
        await b.drain()

    async def test_another_user_is_not_held_back(self, cache) -> None:
        a, b = AgentTaskManager(cache, per_user=1), AgentTaskManager(cache, per_user=1)
        g1, g2 = Gate(), Gate()
        await _start(a, g1, "alice")
        await _start(b, g2, "bob")
        g1.release.set(), g2.release.set()
        await asyncio.gather(a.drain(), b.drain())

    async def test_a_cache_outage_does_not_switch_delegation_off(self, cache) -> None:
        class Broken(InMemoryCache):
            async def incr(self, *args, **kwargs):
                raise RuntimeError("cache down")

        manager = AgentTaskManager(Broken(max_entries=64, default_ttl_s=3600), per_user=1)
        gate = Gate()
        await _start(manager, gate)  # still admitted, still bounded by the record count
        with pytest.raises(AgentTaskLimitError):
            await _start(manager, Gate())
        gate.release.set()
        await manager.drain()


class TestInterruptedNotRunning:
    async def test_a_task_started_before_a_restart_reads_interrupted(self, cache) -> None:
        now = [1_000.0]
        old = AgentTaskManager(cache, clock=lambda: now[0])
        gate = Gate()
        task = await _start(old, gate)
        await old.shutdown()  # the restart: its running work is cut off and says so

        fresh = AgentTaskManager(cache, clock=lambda: now[0])  # the new process
        read = await fresh.get(OWNER, task.id)
        assert read.status == "interrupted" and not read.active
        assert "restart" in read.error

    async def test_a_task_whose_worker_died_without_shutdown_reads_interrupted_after_one_lease(self, cache) -> None:
        now = [1_000.0]
        dead = AgentTaskManager(cache, clock=lambda: now[0])
        task = await _start(dead, Gate())
        # The process is killed: no shutdown, no more heartbeats. Its heartbeat and place expire.
        await cache.delete(f"agent-task-alive:v1:u{len(OWNER)}:{OWNER}:{task.id}")
        await cache.delete(f"agent-task-slot:v1:u{len(OWNER)}:{OWNER}:0")

        reader = AgentTaskManager(cache, clock=lambda: now[0])
        assert (await reader.get(OWNER, task.id)).status == "running"  # too soon to say: just started
        now[0] += LEASE_S + 1
        read = await reader.get(OWNER, task.id)
        assert read.status == "interrupted"
        assert (await reader.list(OWNER))[0].status == "interrupted"
        # and its place is free for a new task
        again = Gate()
        await _start(AgentTaskManager(cache, per_user=1, clock=lambda: now[0]), again)
        again.release.set()

    async def test_a_running_task_is_never_called_interrupted_while_its_heartbeat_lives(self, cache) -> None:
        now = [1_000.0]
        owner_worker = AgentTaskManager(cache, clock=lambda: now[0])
        task = await _start(owner_worker, Gate())
        now[0] += LEASE_S * 10
        reader = AgentTaskManager(cache, clock=lambda: now[0])
        assert (await reader.get(OWNER, task.id)).status == "running"

    async def test_a_live_task_whose_heartbeat_lapsed_still_records_its_real_answer(self, cache) -> None:
        """A reader's judgement that a worker went quiet is a reading, not a verdict. The worker may only
        have stalled for a lease (a long blocking call); if the reading were saved as the final record, the
        task's real answer would be thrown away when it finished."""
        now = [1_000.0]
        release = asyncio.Event()

        async def runner() -> TaskResult:
            await release.wait()
            return TaskResult(ok=True, text="the real answer")

        owner_worker = AgentTaskManager(cache, clock=lambda: now[0], poll_s=3600)  # its heartbeat stalls
        task = await owner_worker.submit(owner_id=OWNER, agent_id="research_agent", subtask="x", runner=runner)
        await cache.delete(f"agent-task-alive:v1:u{len(OWNER)}:{OWNER}:{task.id}")
        now[0] += LEASE_S + 1

        reader = AgentTaskManager(cache, clock=lambda: now[0])
        assert (await reader.get(OWNER, task.id)).status == "interrupted"  # what the reader can tell

        release.set()
        await owner_worker.drain()
        final = await reader.get(OWNER, task.id)
        assert final.status == "succeeded" and final.result == "the real answer"

    async def test_a_reading_of_interrupted_is_not_written_to_the_record(self, cache) -> None:
        now = [1_000.0]
        dead = AgentTaskManager(cache, clock=lambda: now[0])
        task = await _start(dead, Gate())
        await cache.delete(f"agent-task-alive:v1:u{len(OWNER)}:{OWNER}:{task.id}")
        now[0] += LEASE_S + 1
        reader = AgentTaskManager(cache, clock=lambda: now[0])
        assert (await reader.get(OWNER, task.id)).status == "interrupted"
        stored = await reader._load(OWNER, task.id)
        assert stored.status == "running", "the stored record is only ever written by the worker running it"

    async def test_a_persons_cancel_is_still_cancelled(self, cache) -> None:
        manager = AgentTaskManager(cache)
        task = await _start(manager, Gate())
        await manager.cancel(OWNER, task.id)
        assert (await manager.get(OWNER, task.id)).status == "cancelled"


class TestChargedToTheUser:
    async def test_a_background_child_counts_its_tokens_against_the_callers_plan(self, cache) -> None:
        """The child outlives the turn that started it, but its tokens are still the caller's: its
        request carries the parent turn's plan-token counter (ToolContext.metadata["on_tokens"])."""
        from tests.unit.test_background_delegation import _HeldKernel, _build, _context

        async def counter(tokens: int) -> None:
            return None

        kernel = _HeldKernel()
        tools, manager, _ = _build(kernel, cache)
        await tools["delegate_to_agent"].execute(
            {"target_agent_id": "finance_advisor", "subtask": "x", "background": True},
            _context(metadata={"on_tokens": counter}),
        )
        await kernel.started.wait()
        assert kernel.requests[0].on_tokens is counter
        kernel.release.set()
        await manager.drain()


class TestFleetWideCap:
    async def test_the_global_cap_is_the_whole_fleets_not_each_workers(self, cache) -> None:
        workers = [AgentTaskManager(cache, per_user=3, global_cap=2), AgentTaskManager(cache, per_user=3, global_cap=2)]
        gate = Gate()

        async def attempt(i: int):
            try:
                return await _start(workers[i % 2], gate, owner=f"user{i}")
            except AgentTaskLimitError as exc:
                return exc

        results = await asyncio.gather(*(attempt(i) for i in range(8)))
        refused = [r for r in results if isinstance(r, AgentTaskLimitError)]
        assert len(results) - len(refused) == 2, "two for the whole fleet, not two per worker"
        assert all(r.scope == "global" for r in refused)
        gate.release.set()
        await asyncio.gather(*(w.drain() for w in workers))

    async def test_a_refusal_for_the_users_own_cap_does_not_keep_a_fleet_place(self, cache) -> None:
        a, b = AgentTaskManager(cache, per_user=1, global_cap=2), AgentTaskManager(cache, per_user=1, global_cap=2)
        gate = Gate()
        await _start(a, gate, "alice")
        with pytest.raises(AgentTaskLimitError) as refused:
            await _start(b, Gate(), "alice")
        assert refused.value.scope == "user"
        other = Gate()
        await _start(b, other, "bob")  # the second fleet place was never taken by the refused call
        gate.release.set(), other.release.set()
        await asyncio.gather(a.drain(), b.drain())

    async def test_a_finished_task_gives_its_fleet_place_back(self, cache) -> None:
        a, b = AgentTaskManager(cache, global_cap=1), AgentTaskManager(cache, global_cap=1)
        gate = Gate()
        await _start(a, gate, "alice")
        with pytest.raises(AgentTaskLimitError):
            await _start(b, Gate(), "bob")
        gate.release.set()
        await a.drain()
        second = Gate()
        await _start(b, second, "bob")
        second.release.set()
        await b.drain()

    async def test_the_old_per_process_cap_is_still_available(self, cache) -> None:
        workers = [AgentTaskManager(cache, per_user=9, global_cap=1, global_shared=False) for _ in range(2)]
        gate = Gate()
        await _start(workers[0], gate, "alice")
        await _start(workers[1], gate, "bob")  # each worker has its own single place
        with pytest.raises(AgentTaskLimitError):
            await _start(workers[0], Gate(), "carol")
        gate.release.set()
        await asyncio.gather(*(w.drain() for w in workers))


class TestAMessageForEachBackgroundChild:
    """KAN-193: a child that outlives the turn is one more message of the caller's plan."""

    @staticmethod
    def _admit(calls: list[str], *, refuse: bool = False):
        async def admit_child():
            if refuse:
                raise RuntimeError("this workspace has used its messages for the month")
            calls.append("reserved")

            async def give_back() -> None:
                calls.append("given back")

            return give_back

        return admit_child

    async def _delegate(self, cache, kernel, admit):
        from tests.unit.test_background_delegation import _build, _context

        tools, manager, _ = _build(kernel, cache)
        out = await tools["delegate_to_agent"].execute(
            {"target_agent_id": "finance_advisor", "subtask": "x", "background": True},
            _context(metadata={"admit_child": admit}),
        )
        return out, manager

    async def test_a_child_reserves_a_message_and_a_success_keeps_it(self, cache) -> None:
        from tests.unit.test_background_delegation import _HeldKernel

        calls: list[str] = []
        kernel = _HeldKernel()
        _out, manager = await self._delegate(cache, kernel, self._admit(calls))
        assert calls == ["reserved"]
        await kernel.started.wait()
        assert kernel.requests[0].admit_child is not None, "a grandchild is charged too"
        kernel.release.set()
        await manager.drain()
        assert calls == ["reserved"], "an answer was produced, so the message stays used"

    async def test_a_plan_with_no_messages_left_refuses_the_child_and_starts_nothing(self, cache) -> None:
        from aura_core.domain.errors import ToolExecutionError
        from tests.unit.test_background_delegation import _HeldKernel

        kernel = _HeldKernel()
        with pytest.raises(ToolExecutionError, match="used its messages"):
            await self._delegate(cache, kernel, self._admit([], refuse=True))
        assert kernel.requests == []

    async def test_a_child_that_failed_gives_its_message_back(self, cache) -> None:
        from types import SimpleNamespace

        from tests.unit.test_background_delegation import _HeldKernel

        calls: list[str] = []
        failed = SimpleNamespace(text="", needs_confirmation=("push",), pending_tool_calls=(),
                                 tool_calls=(), plan_summary=())
        kernel = _HeldKernel(failed)
        _out, manager = await self._delegate(cache, kernel, self._admit(calls))
        await kernel.started.wait()
        kernel.release.set()
        await manager.drain()
        assert calls == ["reserved", "given back"]

    async def test_a_cancelled_child_gives_its_message_back(self, cache) -> None:
        import json

        from tests.unit.test_background_delegation import _HeldKernel

        calls: list[str] = []
        kernel = _HeldKernel()
        out, manager = await self._delegate(cache, kernel, self._admit(calls))
        await kernel.started.wait()
        await manager.cancel("alice-bg", json.loads(out)["agent_task_id"])
        assert calls == ["reserved", "given back"]

    async def test_a_child_refused_for_a_cap_gives_its_message_back(self, cache) -> None:
        from aura_core.domain.errors import ToolExecutionError
        from tests.unit.test_background_delegation import _HeldKernel, _build, _context

        calls: list[str] = []
        kernel = _HeldKernel()
        tools, manager, _ = _build(kernel, cache, per_user=1)
        args = {"target_agent_id": "finance_advisor", "subtask": "x", "background": True}
        ctx = _context(metadata={"admit_child": self._admit(calls)})
        await tools["delegate_to_agent"].execute(args, ctx)
        with pytest.raises(ToolExecutionError):
            await tools["delegate_to_agent"].execute(args, ctx)
        assert calls == ["reserved", "reserved", "given back"]
        kernel.release.set()
        await manager.drain()
