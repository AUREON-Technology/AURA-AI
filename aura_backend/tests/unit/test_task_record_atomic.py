"""A task record changed by two workers at once keeps both changes (AG-021).

Every writer used to read the whole record, change a field and write the whole record back, so
whichever wrote last erased what the other had just written: a heartbeat undid a cancel flag set
through another worker, and a finishing worker's result replaced a cancel that landed an instant
earlier. The interleaving is forced by a cache that runs a hook right after a chosen read, which is
exactly the gap between one worker's read and its write.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.llm.cache import InMemoryCache
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class RacingCache(InMemoryCache):
    """After the next read of a task record, runs ``hook`` once (another worker getting in)."""

    def __init__(self) -> None:
        super().__init__(max_entries=1000)
        self.hook = None

    async def get(self, key):
        value = await super().get(key)
        if self.hook is not None and key.startswith("aura:task:v1:"):
            hook, self.hook = self.hook, None
            await hook(key, value)
        return value


def _task(**kw) -> AgentTask:
    base = dict(id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator", status=TaskStatus.RUNNING,
                priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, attempts=1)
    base.update(kw)
    return AgentTask(**base)


async def _other_worker(store: AgentTaskStore, task_id: str, **changes) -> None:
    """What another worker writes: its own read-modify-write, landing between ours."""
    current = await store.get("u", task_id)
    await store.save(current.with_(**changes))


class TestAtomicRecord:
    async def test_update_keeps_a_write_that_landed_between_its_read_and_its_write(self) -> None:
        cache = RacingCache()
        store = AgentTaskStore(cache)
        task = _task()
        await store.create(task, {"message": "g"})

        async def intrude(key, value):
            await _other_worker(store, task.id, cancel_requested=True)

        cache.hook = intrude
        result = await store.update("u", task.id, lambda t: t.with_(progress={"note": "beat"}))
        assert result is not None
        got = await store.get("u", task.id)
        assert got.cancel_requested is True and got.progress == {"note": "beat"}

    async def test_a_heartbeat_does_not_erase_a_cancel_flagged_through_another_worker(self) -> None:
        cache = RacingCache()
        store = AgentTaskStore(cache)
        release = asyncio.Event()

        async def runner(task, spec):
            await release.wait()
            return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "x"})

        queue = AgentTaskQueue(store=store, runner=runner, clock=FrozenClock(T0),
                               settings=AgentTaskSettings(max_concurrent=1, heartbeat_s=60.0, stale_after_s=600.0,
                                                          cancel_grace_s=0.0))
        await queue.start()
        try:
            task = await queue.submit(_task(status=TaskStatus.QUEUED), {"message": "g"})
            for _ in range(100):
                queue.poke()
                await asyncio.sleep(0.02)
                if (await store.get("u", task.id)).status == TaskStatus.RUNNING:
                    break

            async def intrude(key, value):
                await _other_worker(store, task.id, cancel_requested=True)

            cache.hook = intrude
            await queue._beat()  # reads the record, another worker flags the cancel, then it writes
            assert (await store.get("u", task.id)).cancel_requested is True
        finally:
            release.set()
            await queue.stop()

    async def test_a_result_does_not_replace_a_cancel_that_landed_first(self) -> None:
        cache = RacingCache()
        store = AgentTaskStore(cache)
        release = asyncio.Event()

        async def runner(task, spec):
            await release.wait()
            return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "done"})

        queue = AgentTaskQueue(store=store, runner=runner, clock=FrozenClock(T0),
                               settings=AgentTaskSettings(max_concurrent=1, heartbeat_s=60.0, stale_after_s=600.0))
        await queue.start()
        try:
            task = await queue.submit(_task(status=TaskStatus.QUEUED), {"message": "g"})
            for _ in range(100):
                queue.poke()
                await asyncio.sleep(0.02)
                if (await store.get("u", task.id)).status == TaskStatus.RUNNING:
                    break

            async def cancel_lands(key, value):
                await _other_worker(store, task.id, status=TaskStatus.CANCELLED, finished_at=T0)

            cache.hook = cancel_lands  # fires on _finish's own read of the record
            release.set()
            for _ in range(100):
                await asyncio.sleep(0.02)
                if cache.hook is None:
                    break
            await asyncio.sleep(0.2)
            assert (await store.get("u", task.id)).status == TaskStatus.CANCELLED
        finally:
            release.set()
            await queue.stop()
