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
