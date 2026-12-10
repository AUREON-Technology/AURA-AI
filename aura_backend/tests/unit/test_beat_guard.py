"""ADR-074 decisions 1 and 6: the singleton beat and the success records the workers leave.

The guard runs over the real in-memory cache with a ``FrozenClock`` the cache also reads; the
scheduler tests build the same ``PersistentScheduler`` subclass the ``celery beat`` CLI instantiates,
against an in-memory broker and a temporary schedule file.
"""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from celery import Celery
from celery.schedules import crontab, schedule

from aura_core.adapters.runtime import FrozenClock
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.background_jobs import (
    BEAT_LOCK_KEY,
    BEAT_MANIFEST_KEY,
    LAST_SUCCESS_KEY_PREFIX,
    BeatLock,
)

from beat_guard import (
    BeatGuard,
    BeatLockLost,
    BeatLockRefused,
    GuardedPersistentScheduler,
    interval_seconds,
    jobs_from_schedule,
)


def _cache(clock: FrozenClock) -> InMemoryCache:
    return InMemoryCache(time_source=lambda: clock.now().timestamp())


def _guard(cache: InMemoryCache, clock: FrozenClock, owner: str, **kwargs) -> BeatGuard:
    return BeatGuard(BeatLock(cache, owner=owner, clock=clock, ttl_s=90), clock=clock, **kwargs)


def _read(guard: BeatGuard, cache: InMemoryCache, key: str) -> dict | None:
    raw = guard.run(cache.get(key))
    return json.loads(raw) if raw is not None else None


_SCHEDULE = {
    "drain-event-outbox": {"task": "tasks.drain_event_outbox_task", "schedule": 60.0,
                           "options": {"queue": "realtime"}},
    "purge-audit-and-telemetry": {"task": "tasks.purge_audit_and_telemetry_task",
                                  "schedule": crontab(minute=20, hour=3), "options": {"queue": "realtime"}},
}


class TestIntervals:
    @pytest.mark.parametrize(("value", "expected"), [
        (60.0, 60.0),
        (3600, 3600.0),
        (timedelta(minutes=30), 1800.0),
        (schedule(run_every=timedelta(seconds=120)), 120.0),
        (crontab(minute=0), 3600.0),
        (crontab(minute=20, hour=3), 86400.0),
        (crontab(minute="*/15"), 900.0),
        (crontab(minute=0, hour=2, day_of_week="mon"), 7 * 86400.0),
    ])
    def test_average_interval(self, value: object, expected: float) -> None:
        assert interval_seconds(value) == pytest.approx(expected)

    def test_every_real_entry_has_a_positive_interval(self) -> None:
        from celery_app import _beat_schedule

        jobs = jobs_from_schedule(_beat_schedule)
        assert {job.entry for job in jobs} == set(_beat_schedule)
        for job in jobs:
            assert job.interval_s > 0, job.entry
            assert job.queue, job.entry

    def test_jobs_carry_task_and_queue(self) -> None:
        jobs = {job.entry: job for job in jobs_from_schedule(_SCHEDULE)}
        assert jobs["drain-event-outbox"].task == "tasks.drain_event_outbox_task"
        assert jobs["drain-event-outbox"].queue == "realtime"
        assert jobs["purge-audit-and-telemetry"].interval_s == pytest.approx(86400.0)


class TestBeatGuard:
    def test_start_takes_the_lock_and_publishes_the_manifest(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))
        try:
            manifest = _read(guard, cache, BEAT_MANIFEST_KEY)
            assert manifest is not None and manifest["owner"] == "beat-a"
            assert {job["entry"] for job in manifest["jobs"]} == set(_SCHEDULE)
            assert _read(guard, cache, BEAT_LOCK_KEY)["owner"] == "beat-a"
        finally:
            guard.stop()

    def test_a_second_beat_is_refused_and_names_the_holder(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = _guard(cache, clock, "beat-a")
        first.start(jobs_from_schedule(_SCHEDULE))

        async def sleep_while_first_refreshes(seconds: float) -> None:
            clock.advance(seconds)
            await first._lock.refresh()

        second = BeatGuard(
            BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90, sleep=sleep_while_first_refreshes),
            clock=clock,
        )
        try:
            with pytest.raises(BeatLockRefused, match="beat-a"):
                second.start(jobs_from_schedule(_SCHEDULE))
        finally:
            first.stop()
            second.stop()

    def test_refresh_runs_every_third_of_the_ttl(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))
        try:
            assert guard.refresh_every_s == pytest.approx(30)
            before = _read(guard, cache, BEAT_LOCK_KEY)["at"]
            clock.advance(10)
            guard.maybe_refresh()
            assert _read(guard, cache, BEAT_LOCK_KEY)["at"] == before  # not due yet
            clock.advance(25)
            guard.maybe_refresh()
            assert _read(guard, cache, BEAT_LOCK_KEY)["at"] == pytest.approx(before + 35)
        finally:
            guard.stop()

    def test_the_manifest_keeps_its_start_time_across_refreshes(self) -> None:
        # A job that never ran is judged by the manifest's age: if each refresh reset it, a schedule
        # whose jobs never run would never go stale.
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))
        try:
            started = _read(guard, cache, BEAT_MANIFEST_KEY)["at"]
            for _ in range(4):
                clock.advance(31)
                guard.maybe_refresh()
            assert _read(guard, cache, BEAT_MANIFEST_KEY)["at"] == started
        finally:
            guard.stop()

    def test_a_lost_lock_stops_the_beat(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))
        try:
            clock.advance(91)  # paused past its TTL
            assert guard.run(BeatLock(cache, owner="beat-b", clock=clock, ttl_s=90).acquire())
            with pytest.raises(BeatLockLost, match="beat-b"):
                guard.maybe_refresh()
        finally:
            guard.stop()

    def test_a_cache_outage_during_refresh_is_tolerated(self, caplog) -> None:
        # Without Redis beat cannot enqueue anyway; dying would only add a restart loop. If another
        # beat takes the key meanwhile, the first refresh after the outage reports the loss.
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))

        async def broken(*_args, **_kwargs):
            raise ConnectionError("redis down")

        try:
            cache.compare_and_set = broken  # type: ignore[method-assign]
            clock.advance(31)
            guard.maybe_refresh()
            assert "could not refresh" in caplog.text
        finally:
            del cache.compare_and_set
            guard.stop()

    def test_stop_releases_the_lock(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        guard.start(jobs_from_schedule(_SCHEDULE))
        guard.stop()
        probe = BeatGuard(BeatLock(cache, owner="probe", clock=clock, ttl_s=90), clock=clock)
        try:
            assert probe.run(cache.get(BEAT_LOCK_KEY)) is None
        finally:
            probe.stop()


class TestGuardedScheduler:
    def _app(self) -> Celery:
        app = Celery("test_beat_guard", broker="memory://", backend="cache+memory://")
        app.conf.beat_schedule = {}
        return app

    def test_the_scheduler_holds_the_lock_from_construction_to_close(self, tmp_path) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        guard = _guard(cache, clock, "beat-a")
        scheduler = GuardedPersistentScheduler(
            app=self._app(), schedule_filename=str(tmp_path / "schedule"), guard=guard,
        )
        assert _read(guard, cache, BEAT_LOCK_KEY)["owner"] == "beat-a"

        next_wake = scheduler.tick()
        assert 0 < next_wake <= guard.refresh_every_s  # never sleeps past a refresh

        scheduler.close()
        probe = BeatGuard(BeatLock(cache, owner="probe", clock=clock, ttl_s=90), clock=clock)
        try:
            assert probe.run(cache.get(BEAT_LOCK_KEY)) is None
        finally:
            probe.stop()

    def test_a_second_scheduler_refuses_to_start(self, tmp_path) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        first = GuardedPersistentScheduler(
            app=self._app(), schedule_filename=str(tmp_path / "a"), guard=_guard(cache, clock, "beat-a"),
        )
        try:
            with pytest.raises(BeatLockRefused):
                GuardedPersistentScheduler(
                    app=self._app(), schedule_filename=str(tmp_path / "b"),
                    guard=_guard(cache, clock, "beat-b", wait_s=0),
                )
        finally:
            first.close()

    def test_errors_are_runtime_errors_so_beat_exits_non_zero(self) -> None:
        # celery.beat.Service.start swallows SystemExit (a clean exit 0); any Exception propagates out
        # of Beat.start_scheduler, which logs it critically and re-raises: a non-zero exit.
        assert issubclass(BeatLockRefused, RuntimeError)
        assert issubclass(BeatLockLost, RuntimeError)

    def test_the_app_uses_the_guarded_scheduler_by_default(self) -> None:
        from celery_app import celery_app

        assert celery_app.conf.beat_scheduler is GuardedPersistentScheduler

    def test_beat_resolves_the_scheduler_after_celery_drops_the_app_directory(self) -> None:
        # The CLI puts the working directory on sys.path only while it imports the -A app
        # (celery.app.utils.find_app's cwd_in_path); the scheduler is resolved afterwards. A dotted
        # "beat_guard:..." string then failed with ModuleNotFoundError and every assurance stack's beat
        # exited 1 (PR #487). Reproduced here in a clean interpreter.
        import subprocess
        import sys
        from pathlib import Path

        backend = Path(__file__).resolve().parents[2]
        script = "; ".join([
            "import sys",
            "sys.path.insert(0, '.')",
            "import celery_app",
            "sys.path.remove('.')",
            "from kombu.utils.imports import symbol_by_name",
            # What `celery beat` does with -S's default (celery/bin/beat.py, celery/beat.py get_scheduler).
            "print(symbol_by_name(celery_app.celery_app.conf.beat_scheduler).__name__)",
        ])
        done = subprocess.run(
            [sys.executable, "-I", "-c", script], cwd=backend, capture_output=True, text=True, timeout=120,
        )
        assert done.returncode == 0, done.stderr[-2000:]
        assert done.stdout.strip().splitlines()[-1] == "GuardedPersistentScheduler"

    def test_the_banners_lazy_scheduler_builds_no_guard(self, tmp_path, monkeypatch) -> None:
        # Celery builds a throwaway scheduler (lazy=True) just to print its banner; only the real one,
        # whose setup_schedule runs, may take the lock.
        import beat_guard

        calls: list[int] = []
        monkeypatch.setattr(beat_guard, "guard_from_env", lambda: calls.append(1))
        scheduler = GuardedPersistentScheduler(
            app=self._app(), schedule_filename=str(tmp_path / "lazy"), lazy=True,
        )
        assert calls == []
        assert scheduler.tick.__func__ is GuardedPersistentScheduler.tick


class TestWorkerSuccessRecords:
    async def test_a_successful_run_is_recorded_with_the_container_clock(self, container, monkeypatch) -> None:
        import tasks

        async def cached():
            return container

        monkeypatch.setattr(tasks, "_ensure_worker_container", cached)
        await tasks._record_background_success("tasks.drain_event_outbox_task", {"status": "ok"})
        raw = await container.cache_backend.get(LAST_SUCCESS_KEY_PREFIX + "tasks.drain_event_outbox_task")
        assert raw is not None
        assert json.loads(raw)["at"] == pytest.approx(container.clock.now().timestamp())

    async def test_a_reported_failure_is_not_recorded(self, container, monkeypatch) -> None:
        import tasks

        async def cached():
            return container

        monkeypatch.setattr(tasks, "_ensure_worker_container", cached)
        await tasks._record_background_success("tasks.drain_event_outbox_task", {"status": "error"})
        assert await container.cache_backend.get(LAST_SUCCESS_KEY_PREFIX + "tasks.drain_event_outbox_task") is None

    def test_the_hook_is_connected_to_task_success(self, monkeypatch) -> None:
        from celery.signals import task_success

        import tasks

        seen: list[object] = []

        def capture(coro):
            seen.append(coro)
            coro.close()

        monkeypatch.setattr(tasks, "_run_async", capture)
        class _Task:  # a signal sender must be hashable, as Celery's task objects are
            name = "tasks.drain_event_outbox_task"

        task_success.send(sender=_Task(), result={"status": "ok"})
        assert len(seen) == 1

    def test_the_hook_never_fails_the_task(self, monkeypatch) -> None:
        import tasks

        def explode(coro):
            coro.close()
            raise RuntimeError("cache unreachable")

        monkeypatch.setattr(tasks, "_run_async", explode)
        tasks._on_task_success(sender=SimpleNamespace(name="tasks.drain_event_outbox_task"), result={"status": "ok"})
