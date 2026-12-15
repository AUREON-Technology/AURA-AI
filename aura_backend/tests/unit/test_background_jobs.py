"""ADR-074: the beat singleton lock and background-job freshness, over the real in-memory cache.

Every timing below is driven by a ``FrozenClock`` the cache also reads, so a lock expiring after its
TTL is tested by advancing time, never by sleeping.
"""

from __future__ import annotations

import json

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.background_jobs import (
    BEAT_LOCK_KEY,
    BEAT_MANIFEST_KEY,
    BeatLock,
    ScheduledJob,
    background_status,
    outcome_succeeded,
    publish_manifest,
    record_job_success,
)


def _cache(clock: FrozenClock) -> InMemoryCache:
    return InMemoryCache(time_source=lambda: clock.now().timestamp())


def _now(clock: FrozenClock) -> float:
    return clock.now().timestamp()


class TestInMemoryCacheTimeSource:
    async def test_expiry_follows_the_injected_time_source(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await cache.set("k", b"v", ttl_s=10)
        clock.advance(9)
        assert await cache.get("k") == b"v"
        clock.advance(2)
        assert await cache.get("k") is None

    async def test_compare_and_set_sees_an_expired_key_as_absent(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        assert await cache.compare_and_set("k", None, b"a", ttl_s=10)
        clock.advance(11)
        assert await cache.compare_and_set("k", None, b"b", ttl_s=10)


class TestBeatLock:
    async def test_the_first_beat_holds_it_and_a_second_is_refused(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        second = BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90)

        assert await first.acquire()
        assert not await second.acquire()
        holder = await first.holder()
        assert holder is not None and holder["owner"] == "beat-a"

    async def test_refreshing_keeps_the_lock_past_its_ttl(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        second = BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90)
        assert await first.acquire()

        for _ in range(5):  # 300 s in all, more than three TTLs
            clock.advance(60)
            assert await first.refresh()
            assert not await second.acquire()

    async def test_a_lock_whose_holder_stopped_refreshing_expires_and_can_be_taken(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        second = BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90)
        assert await first.acquire()

        clock.advance(91)
        assert await second.acquire()
        # The first beat comes back (a long pause, a frozen container): it must learn it lost.
        assert not await first.refresh()

    async def test_a_holder_whose_own_key_expired_unclaimed_takes_it_back(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        assert await first.acquire()
        clock.advance(120)
        assert await first.refresh()
        holder = await first.holder()
        assert holder is not None and holder["owner"] == "beat-a"

    async def test_waiting_acquires_once_a_redeployed_predecessor_lets_go(self) -> None:
        # The redeploy overlap: the new beat starts while the old one still holds the key.
        clock = FrozenClock()
        cache = _cache(clock)
        old = BeatLock(cache, owner="beat-old", clock=clock, ttl_s=90)
        new = BeatLock(cache, owner="beat-new", clock=clock, ttl_s=90)
        assert await old.acquire()
        start = _now(clock)

        assert await new.acquire(wait_s=120, poll_s=5)  # the old beat was stopped: it never refreshes
        assert 90 <= _now(clock) - start <= 120
        holder = await new.holder()
        assert holder is not None and holder["owner"] == "beat-new"

    async def test_waiting_gives_up_while_a_live_beat_keeps_refreshing(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        live = BeatLock(cache, owner="beat-live", clock=clock, ttl_s=90)
        assert await live.acquire()

        async def sleep_while_live_refreshes(seconds: float) -> None:
            clock.advance(seconds)
            await live.refresh()

        second = BeatLock(cache, owner="beat-second", clock=clock, ttl_s=90, sleep=sleep_while_live_refreshes)
        assert not await second.acquire(wait_s=200, poll_s=5)

    async def test_release_removes_only_its_own_key(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        second = BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90)
        assert await first.acquire()
        clock.advance(91)
        assert await second.acquire()

        await first.release()  # stale: must not delete beat-b's key
        holder = await second.holder()
        assert holder is not None and holder["owner"] == "beat-b"

        await second.release()
        assert await cache.get(BEAT_LOCK_KEY) is None

    def test_ttl_must_be_positive(self) -> None:
        with pytest.raises(ValueError):
            BeatLock(_cache(FrozenClock()), owner="x", clock=FrozenClock(), ttl_s=0)


class TestOutcome:
    @pytest.mark.parametrize("result", [{"status": "ok"}, {"status": "success"}, {"status": "skipped"},
                                        {"purged": 3}, None, 7, True])
    def test_anything_but_a_reported_failure_counts_as_ran(self, result: object) -> None:
        assert outcome_succeeded(result)

    @pytest.mark.parametrize("result", [{"status": "error"}, {"status": "ERROR"}, {"status": "failed"},
                                        {"status": "failure"}])
    def test_a_swallowed_error_is_not_a_success(self, result: object) -> None:
        # Every task in tasks.py catches its exception and returns {"status": "error"}: Celery calls
        # that a success, and a freshness signal built on Celery's word would never go stale.
        assert not outcome_succeeded(result)


_JOBS = (
    ScheduledJob(entry="drain-event-outbox", task="tasks.drain_event_outbox_task", queue="realtime", interval_s=60.0),
    ScheduledJob(entry="purge-audit-and-telemetry", task="tasks.purge_audit_and_telemetry_task",
                 queue="realtime", interval_s=86400.0),
)


class TestBackgroundStatus:
    async def test_no_beat_ever_reports_absent_with_no_jobs(self) -> None:
        clock = FrozenClock()
        status = await background_status(_cache(clock), now=_now(clock), expected=True)
        assert status["expected"] is True
        assert status["beat"] == {"alive": False, "last_seen_age_s": None}
        assert status["jobs"] == []
        assert status["stale"] == []

    async def test_fresh_and_never_run_jobs(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        lock = BeatLock(cache, owner="beat-a", clock=clock, ttl_s=90)
        assert await lock.acquire()
        await publish_manifest(cache, _JOBS, owner="beat-a", at=_now(clock))
        await record_job_success(cache, "tasks.drain_event_outbox_task", at=_now(clock))
        clock.advance(30)

        status = await background_status(cache, now=_now(clock), expected=True)
        assert status["beat"]["alive"] is True
        assert status["beat"]["last_seen_age_s"] == pytest.approx(30)
        by_entry = {job["job"]: job for job in status["jobs"]}
        outbox = by_entry["drain-event-outbox"]
        assert outbox["stale"] is False
        assert outbox["age_s"] == pytest.approx(30)
        assert outbox["last_success_at"].startswith("2026-01-01T00:00:00")
        purge = by_entry["purge-audit-and-telemetry"]
        assert purge["last_success_at"] is None and purge["age_s"] is None
        # Never ran counts as stale only once the manifest is older than three intervals.
        assert purge["stale"] is False

    async def test_a_job_goes_stale_after_three_intervals(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await publish_manifest(cache, _JOBS, owner="beat-a", at=_now(clock))
        await record_job_success(cache, "tasks.drain_event_outbox_task", at=_now(clock))

        clock.advance(179)
        status = await background_status(cache, now=_now(clock), expected=True)
        assert status["stale"] == []
        clock.advance(2)
        status = await background_status(cache, now=_now(clock), expected=True)
        assert status["stale"] == ["drain-event-outbox"]
        assert status["beat"]["alive"] is False  # nothing ever took the lock

    async def test_a_scheduled_job_that_never_ran_goes_stale(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await publish_manifest(cache, _JOBS, owner="beat-a", at=_now(clock))
        clock.advance(181)
        status = await background_status(cache, now=_now(clock), expected=False)
        assert "drain-event-outbox" in status["stale"]
        assert status["expected"] is False

    async def test_success_records_outlive_the_lock(self) -> None:
        # The gateway must still see the last success after beat died: that is when it matters.
        clock = FrozenClock()
        cache = _cache(clock)
        await record_job_success(cache, "tasks.drain_event_outbox_task", at=_now(clock))
        await publish_manifest(cache, _JOBS, owner="beat-a", at=_now(clock))
        clock.advance(3 * 86400)
        status = await background_status(cache, now=_now(clock), expected=True)
        outbox = next(job for job in status["jobs"] if job["job"] == "drain-event-outbox")
        assert outbox["age_s"] == pytest.approx(3 * 86400)

    async def test_an_unreadable_manifest_reads_as_none(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await cache.set(BEAT_MANIFEST_KEY, b"{not json", ttl_s=0)
        status = await background_status(cache, now=_now(clock), expected=True)
        assert status["jobs"] == []

    async def test_manifest_round_trip(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await publish_manifest(cache, _JOBS, owner="beat-a", at=_now(clock))
        raw = await cache.get(BEAT_MANIFEST_KEY)
        assert raw is not None
        manifest = json.loads(raw)
        assert manifest["owner"] == "beat-a"
        assert [job["entry"] for job in manifest["jobs"]] == ["drain-event-outbox", "purge-audit-and-telemetry"]
