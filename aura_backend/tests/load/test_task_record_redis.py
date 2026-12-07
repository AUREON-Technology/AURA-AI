"""Compare-and-set, task-record updates and cross-worker control events over a real Redis (AG-014, AG-021).

The unit tests prove the logic on the in-memory cache. This proves the Lua script and the pipeline
transaction the Redis adapter uses -- what the in-memory cache cannot stand in for.

Opt-in (``-m load``) and needs ``AURA_REDIS_URL``::

    redis-server --port 6390 --save "" --appendonly no &
    AURA_REDIS_URL=redis://127.0.0.1:6390/0 pytest tests/load/test_task_record_redis.py -m load
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone

import pytest

from aura_core.adapters.redis_cache import RedisCache
from aura_core.kernel import active_turns as at
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.tasks import AgentTask, AgentTaskStore, TaskStatus

pytestmark = [
    pytest.mark.load,
    pytest.mark.skipif(not os.environ.get("AURA_REDIS_URL"), reason="needs AURA_REDIS_URL"),
]

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
async def cache():
    c = RedisCache(os.environ["AURA_REDIS_URL"])
    yield c
    await c.close()


async def test_compare_and_set_writes_only_against_the_expected_bytes(cache) -> None:
    key = f"test:cas:{uuid.uuid4().hex}"
    assert await cache.compare_and_set(key, None, b"a", ttl_s=30) is True
    assert await cache.compare_and_set(key, None, b"b", ttl_s=30) is False  # already there
    assert await cache.compare_and_set(key, b"x", b"b", ttl_s=30) is False
    assert await cache.compare_and_set(key, b"a", b"b", ttl_s=30) is True
    assert await cache.get(key) == b"b"
    await cache.delete(key)


async def test_concurrent_updates_each_keep_their_own_change(cache) -> None:
    store = AgentTaskStore(cache)
    task = AgentTask(id=uuid.uuid4().hex, owner="u", goal="g", persona="orchestrator", status=TaskStatus.RUNNING,
                     priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, attempts=1)
    await store.create(task, {"message": "g"})
    await asyncio.gather(
        *[store.update("u", task.id, lambda t, n=n: t.with_(progress={**(t.progress or {}), f"k{n}": n}))
          for n in range(10)]
    )
    got = await store.get("u", task.id)
    assert sorted(got.progress) == sorted(f"k{n}" for n in range(10))


async def test_a_redirect_is_applied_once_through_a_real_redis(cache, monkeypatch) -> None:
    monkeypatch.setattr(at, "POLL_S", 0.05)
    turns = ActiveTurns(shared=cache)
    box: list = []

    async def turn() -> None:
        with turns.track(f"u-{uuid.uuid4().hex}", "t1", kind="run") as entry:
            box.append(entry)
            await asyncio.sleep(30)

    task = asyncio.create_task(turn())
    await asyncio.sleep(0.3)
    entry = box[0]
    await turns.signal(entry.user_id, "redirect", "do the other thing")
    await asyncio.sleep(0.5)
    assert entry.redirects == ["do the other thing"]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
