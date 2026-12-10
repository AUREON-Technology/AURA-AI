"""The task record over a real Redis: what WP-02 and WP-05 claimed on the in-memory substrate (WP-08).

``tests/unit/test_task_store_strict.py`` and ``test_task_actions_hardening.py`` prove the behaviour with
a cache double. This proves the same claims on the adapter production uses, where the failure modes are
real: a connection that is refused, a write Redis rejects for memory, a key it evicts, and two workers
that are separate processes' worth of connections to one server.

Opt-in (``-m load``) and needs ``AURA_REDIS_URL``, e.g. a throwaway server::

    redis-server --port 6391 --save "" --appendonly no &
    AURA_REDIS_URL=redis://127.0.0.1:6391/0 pytest tests/load/test_task_record_redis.py -m load

The eviction tests change the server's ``maxmemory`` and policy, so they run only when
``AURA_REDIS_THROWAWAY=1`` says the server is disposable, and they put the settings back.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone

import pytest

from aura_core.adapters.redis_cache import RedisCache
from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.domain.errors import ConflictError
from aura_core.tasks import AgentTask, AgentTaskQueue, TaskOutcome, TaskStatus
from aura_core.tasks.queue import _Entry
from aura_core.tasks.store import AgentTaskStore, TaskStoreUnavailableError

pytestmark = [
    pytest.mark.load,
    pytest.mark.skipif(not os.environ.get("AURA_REDIS_URL"), reason="needs AURA_REDIS_URL"),
]

T0 = datetime(2026, 12, 10, tzinfo=timezone.utc)


def _url() -> str:
    return os.environ["AURA_REDIS_URL"]


def _task(owner: str, status: TaskStatus = TaskStatus.QUEUED) -> AgentTask:
    return AgentTask(
        id=str(uuid.uuid4()), owner=owner, goal="g", persona="orchestrator", status=status,
        priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, attempts=1)


@pytest.fixture
def owner() -> str:
    # A fresh owner per test, so keys left by an earlier run cannot interfere.
    return f"task-redis-{uuid.uuid4().hex}"


class TestCreate:
    async def test_an_accepted_task_is_readable_from_another_connection(self, owner) -> None:
        mine, other = AgentTaskStore(RedisCache(_url())), AgentTaskStore(RedisCache(_url()))
        task = _task(owner)
        await mine.create(task, {"message": "hello"})
        seen = await other.get(owner, task.id)
        assert seen is not None and seen.id == task.id and seen.status == TaskStatus.QUEUED
        assert (await other.spec(owner, task.id)) == {"message": "hello"}
        assert [t.id for t in await other.list_tasks(owner)] == [task.id]

    async def test_a_taken_id_is_refused_not_overwritten(self, owner) -> None:
        store = AgentTaskStore(RedisCache(_url()))
        task = _task(owner)
        await store.create(task, {"message": "first"})
        with pytest.raises(ConflictError):
            await store.create(task.with_(goal="second"), {"message": "second"})
        assert (await store.spec(owner, task.id)) == {"message": "first"}

    async def test_an_unreachable_redis_is_a_503_and_leaves_nothing_behind(self, owner) -> None:
        # A port nothing listens on: the connection is refused, as when Redis is down.
        dead = AgentTaskStore(RedisCache("redis://127.0.0.1:1/0", socket_timeout_s=0.5))
        task = _task(owner)
        with pytest.raises(TaskStoreUnavailableError) as raised:
            await dead.create(task, {"message": "x"})
        assert raised.value.retry_after >= 1
        with pytest.raises(TaskStoreUnavailableError):
            await dead.claim_idempotency(owner, "key-1", "request-1")
        # Nothing was half-written where Redis *is* reachable.
        live = AgentTaskStore(RedisCache(_url()))
        assert await live.get(owner, task.id) is None
        assert await live.list_tasks(owner) == []


class TestTwoWorkersRunATaskOnce:
    async def test_two_workers_on_one_redis_run_one_queued_task_once(self, owner) -> None:
        runs: list[str] = []

        async def runner(task, spec):
            runs.append(task.id)
            await asyncio.sleep(0.2)  # both workers are inside the run window
            return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})

        def worker() -> AgentTaskQueue:
            # Each worker has its own connection to the one server, as two processes would.
            return AgentTaskQueue(
                store=AgentTaskStore(RedisCache(_url())), runner=runner, clock=FrozenClock(T0),
                settings=AgentTaskSettings(max_concurrent=2, max_concurrent_per_user=2, heartbeat_s=0.5,
                                           stale_after_s=10.0))

        a, b = worker(), worker()
        task = _task(owner)
        await AgentTaskStore(RedisCache(_url())).create(task, {"message": "g"})
        entry = lambda seq: _Entry(task_id=task.id, owner=owner, rank=1, seq=seq, eligible_at=T0)  # noqa: E731

        await asyncio.gather(a._execute(entry(1)), b._execute(entry(2)))

        assert runs == [task.id], f"the task ran {len(runs)} times"
        final = await AgentTaskStore(RedisCache(_url())).get(owner, task.id)
        assert final is not None and final.status == TaskStatus.SUCCEEDED, final


# -- eviction ---------------------------------------------------------------------------------

_throwaway = pytest.mark.skipif(
    os.environ.get("AURA_REDIS_THROWAWAY") != "1",
    reason="changes the server's maxmemory and policy; set AURA_REDIS_THROWAWAY=1 for a disposable server",
)


@pytest.fixture
async def memory_pressure():
    """Cap the server's memory just above what it holds, and put its settings back afterwards."""
    import redis.asyncio as aioredis

    client = aioredis.from_url(_url())
    before = {k: (await client.config_get(k))[k] for k in ("maxmemory", "maxmemory-policy")}
    used = (await client.info("memory"))["used_memory"]

    async def squeeze(policy: str, headroom: int = 600_000) -> None:
        await client.config_set("maxmemory-policy", policy)
        await client.config_set("maxmemory", used + headroom)

    try:
        yield client, squeeze
    finally:
        await client.config_set("maxmemory", before["maxmemory"])
        await client.config_set("maxmemory-policy", before["maxmemory-policy"])
        await client.aclose()


async def _fill(client, prefix: str, *, until_oom: bool) -> int:
    """Write 50 KB values until the server pushes back (noeviction) or has evicted for room."""
    from redis.exceptions import ResponseError

    blob, written = b"x" * 50_000, 0
    for i in range(400):
        try:
            await client.set(f"{prefix}:{i}", blob)
            written += 1
        except ResponseError:
            if until_oom:
                return written
            raise
    return written


@_throwaway
class TestEviction:
    async def test_under_allkeys_lru_a_task_record_can_be_evicted_for_room(self, owner, memory_pressure) -> None:
        """What the VPS compose files run (``allkeys-lru``): task records share the server with every
        other key, and a full server evicts the least recently used. The queue then finds no record
        (``agent_tasks_total{status="failed",error_kind="lost"}``, alert ``AuraTasksLost``). This test
        shows the loss is real, so the policy decision for the Railway Redis is an informed one."""
        client, squeeze = memory_pressure
        store = AgentTaskStore(RedisCache(_url()))
        task = _task(owner)
        await store.create(task, {"message": "x"})
        await squeeze("allkeys-lru")
        # The task is read once and then left idle while newer keys arrive.
        await _fill(client, f"filler-{owner}", until_oom=False)
        survivors = [await store.get(owner, task.id)]
        await client.delete(*[f"filler-{owner}:{i}" for i in range(400)])
        assert survivors == [None], "expected the idle record to be evicted under allkeys-lru memory pressure"

    async def test_under_noeviction_a_full_redis_refuses_the_task_loudly(self, owner, memory_pressure) -> None:
        """With ``noeviction`` nothing is lost silently: the write that does not fit is rejected, and the
        caller gets ``503 task_store_unavailable`` instead of a 202 for a task nobody stored."""
        client, squeeze = memory_pressure
        store = AgentTaskStore(RedisCache(_url()))
        await squeeze("noeviction")
        await _fill(client, f"filler-{owner}", until_oom=True)
        task = _task(owner)
        try:
            with pytest.raises(TaskStoreUnavailableError):
                await store.create(task, {"message": "x" * 20_000})
            # And nothing half-written is left to find.
            assert await store.get(owner, task.id) is None
        finally:
            await client.delete(*[f"filler-{owner}:{i}" for i in range(400)])
