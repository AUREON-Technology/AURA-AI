"""One outbox drain at a time (aura-worker OOM, 2026-12-20).

A stalled drain let sixty-second beat ticks pile up and then start together, one per pool
process. ``run_outbox_drain_exclusive`` makes a tick skip while another drain holds the lock,
frees the lock when it finishes or by TTL when it was killed, and never stops delivery because
the cache is down.
"""

from __future__ import annotations

import asyncio

from aura_core.learning.jobs import OUTBOX_DRAIN_LOCK_KEY, run_outbox_drain_exclusive
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.background_jobs import ALREADY_RUNNING, outcome_succeeded

import celery_app


def _ok() -> dict:
    return {"status": "success", "claimed": 0}


class _BrokenCache(InMemoryCache):
    async def compare_and_set(self, *args, **kwargs):  # noqa: ANN002, ANN003
        raise ConnectionError("redis down")


async def test_a_lone_drain_runs_and_releases_the_lock() -> None:
    cache = InMemoryCache()

    async def drain() -> dict:
        assert await cache.get(OUTBOX_DRAIN_LOCK_KEY) == b"a"
        return _ok()

    assert await run_outbox_drain_exclusive(cache, drain, owner="a", ttl_s=690) == _ok()
    assert await cache.get(OUTBOX_DRAIN_LOCK_KEY) is None


async def test_a_second_drain_skips_while_the_first_runs() -> None:
    cache = InMemoryCache()
    started, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def slow() -> dict:
        calls.append("slow")
        started.set()
        await release.wait()
        return _ok()

    async def other() -> dict:
        calls.append("other")
        return _ok()

    first = asyncio.ensure_future(run_outbox_drain_exclusive(cache, slow, owner="a", ttl_s=690))
    await started.wait()
    second = await run_outbox_drain_exclusive(cache, other, owner="b", ttl_s=690)
    release.set()
    assert await first == _ok()
    assert second == {"status": "skipped", "reason": ALREADY_RUNNING}
    assert calls == ["slow"]
    # Once the first finished, the next tick runs.
    assert await run_outbox_drain_exclusive(cache, other, owner="c", ttl_s=690) == _ok()


async def test_the_lock_is_released_when_the_drain_raises() -> None:
    cache = InMemoryCache()

    async def boom() -> dict:
        raise RuntimeError("dispatch blew up")

    try:
        await run_outbox_drain_exclusive(cache, boom, owner="a", ttl_s=690)
    except RuntimeError:
        pass
    assert await cache.get(OUTBOX_DRAIN_LOCK_KEY) is None


async def test_a_killed_drains_lock_is_not_released_by_someone_else() -> None:
    cache = InMemoryCache()
    await cache.compare_and_set(OUTBOX_DRAIN_LOCK_KEY, None, b"killed", ttl_s=690)

    async def drain() -> dict:
        return _ok()

    assert (await run_outbox_drain_exclusive(cache, drain, owner="b", ttl_s=690))["reason"] == ALREADY_RUNNING
    assert await cache.get(OUTBOX_DRAIN_LOCK_KEY) == b"killed"


async def test_a_cache_outage_drains_without_the_lock() -> None:
    async def drain() -> dict:
        return _ok()

    assert await run_outbox_drain_exclusive(_BrokenCache(), drain, owner="a", ttl_s=690) == _ok()


def test_a_skipped_tick_does_not_count_as_a_run_for_freshness() -> None:
    assert not outcome_succeeded({"status": "skipped", "reason": ALREADY_RUNNING})
    assert outcome_succeeded({"status": "skipped", "reason": "workspaces_not_enabled"})


def test_the_lock_outlives_the_hard_time_limit() -> None:
    import inspect

    import tasks

    source = inspect.getsource(tasks._run_outbox_drain)
    assert "TASK_TIME_LIMIT_S + 30" in source
    assert celery_app.TASK_TIME_LIMIT_S + 30 > celery_app.TASK_SOFT_TIME_LIMIT_S


def test_an_unstarted_drain_tick_expires_before_the_next_one() -> None:
    entry = celery_app.celery_app.conf.beat_schedule["drain-event-outbox"]
    assert 0 < entry["options"]["expires"] < entry["schedule"]
