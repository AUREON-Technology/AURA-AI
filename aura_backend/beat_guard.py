"""One Celery beat per deployment, and the schedule it runs published for the gateway (ADR-074).

Two beats send every scheduled task twice: two outbox drains racing for the same rows, two
retention purges, two briefings. Compose has always run exactly one, but that was a fact of a
file; on Railway it is a replica count in a dashboard. :class:`GuardedPersistentScheduler` makes it
a checked property instead. ``celery_app.py`` names it as ``beat_scheduler``, so plain
``celery -A celery_app beat`` uses it:

* **at startup** it takes the beat lock in the shared Redis, waiting up to one TTL plus a margin for
  a redeployed predecessor to let go. A holder that keeps refreshing for that long is a live second
  beat: this one raises :class:`BeatLockRefused` and the process exits non-zero;
* **every tick** it refreshes the lock (each third of the TTL) and never sleeps past a refresh. A
  refresh that finds another beat holding the key raises :class:`BeatLockLost`;
* it publishes the schedule it actually runs, after ``AURA_BEAT_QUEUES`` filtering, so
  ``/health/ready`` judges the jobs this deployment schedules rather than a copy that could drift;
* **on a clean shutdown** it releases the lock, so the next beat does not wait out the TTL.

Both errors are ``RuntimeError`` on purpose: ``celery.beat.Service.start`` swallows ``SystemExit``
(a clean exit 0, which an "on failure" restart policy would not restart), while any ``Exception``
propagates out of ``Beat.start_scheduler``, which logs it critically and re-raises.

The guard is on whenever the broker is Redis; ``AURA_BEAT_SINGLETON_GUARD=false`` turns it off
(and says so in the log), for a deployment that knowingly runs something else.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import uuid
from collections.abc import Iterable, Mapping
from datetime import timedelta
from typing import Any, Coroutine, TypeVar

from celery.beat import PersistentScheduler
from celery.schedules import crontab
from celery.schedules import schedule as interval_schedule

from aura_core.observability.background_jobs import (
    BEAT_LOCK_KEY,
    BeatLock,
    ScheduledJob,
    publish_manifest,
)

logger = logging.getLogger("aura_backend.beat_guard")

T = TypeVar("T")

__all__ = [
    "BeatGuard",
    "BeatLockLost",
    "BeatLockRefused",
    "GuardedPersistentScheduler",
    "guard_from_env",
    "interval_seconds",
    "jobs_from_schedule",
]


class BeatLockRefused(RuntimeError):
    """Another beat holds the lock and kept it for the whole startup wait."""


class BeatLockLost(RuntimeError):
    """This beat's lock was taken by another beat while it ran."""


def interval_seconds(value: Any) -> float:
    """The average time between runs of one beat entry's schedule.

    Exact for an interval; for a crontab, the mean over a year, which is what a staleness threshold
    of a few intervals needs (``crontab(minute=20, hour=3)`` is 86 400 s, ``day_of_week="mon"`` adds
    a factor of seven).
    """
    if isinstance(value, bool):
        raise TypeError("a schedule is not a boolean")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, crontab):
        runs_per_day = (
            len(value.minute) * len(value.hour)
            * (len(value.day_of_week) / 7) * (len(value.day_of_month) / 31) * (len(value.month_of_year) / 12)
        )
        return 86400.0 / runs_per_day
    if isinstance(value, interval_schedule):
        return float(value.run_every.total_seconds())
    raise TypeError(f"unsupported beat schedule {type(value).__name__}")


def jobs_from_schedule(schedule: Mapping[str, Mapping[str, Any]]) -> list[ScheduledJob]:
    """The beat entries as the gateway judges them (``aura_core.observability.background_jobs``)."""
    return [
        ScheduledJob(
            entry=name,
            task=str(entry["task"]),
            queue=str((entry.get("options") or {}).get("queue") or "celery"),
            interval_s=interval_seconds(entry["schedule"]),
        )
        for name, entry in schedule.items()
    ]


class BeatGuard:
    """:class:`BeatLock` driven from beat's synchronous loop.

    Beat is not async, and the Redis client binds to the loop it first ran on, so the guard owns one
    event loop for its life and runs every cache call on it.
    """

    def __init__(
        self,
        lock: BeatLock,
        *,
        clock: Any,
        wait_s: float | None = None,
        poll_s: float = 5.0,
    ) -> None:
        self._lock = lock
        self._clock = clock
        self._wait_s = float(lock.ttl_s + 30) if wait_s is None else float(wait_s)
        self._poll_s = poll_s
        self._loop: asyncio.AbstractEventLoop | None = None
        self._jobs: list[ScheduledJob] = []
        self._started_at: float | None = None
        self._last_refresh = 0.0

    @property
    def refresh_every_s(self) -> float:
        """A third of the TTL: two refreshes can fail in a row before the key lapses."""
        return self._lock.ttl_s / 3.0

    def run(self, coro: Coroutine[Any, Any, T]) -> T:
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
        return self._loop.run_until_complete(coro)

    def _holder_name(self) -> str:
        try:
            holder = self.run(self._lock.holder())
        except Exception:  # noqa: BLE001 -- only used to word the error
            return "unknown"
        return str((holder or {}).get("owner") or "unknown")

    def start(self, jobs: Iterable[ScheduledJob]) -> None:
        """Take the lock (or raise :class:`BeatLockRefused`) and publish the schedule. A cache that
        cannot be reached here raises too: a beat that cannot check is not allowed to assume."""
        if not self.run(self._lock.acquire(wait_s=self._wait_s, poll_s=self._poll_s)):
            raise BeatLockRefused(
                f"another beat holds {BEAT_LOCK_KEY} (owner {self._holder_name()}); exactly one beat may "
                "run per deployment (ADR-074). Check the beat service's replica count."
            )
        self._jobs = list(jobs)
        self._started_at = self._clock.now().timestamp()
        self._last_refresh = self._clock.monotonic()
        self.run(publish_manifest(self._lock.cache, self._jobs, owner=self._lock.owner, at=self._started_at))
        logger.info(
            "beat lock held by %s (ttl %ss); %d scheduled job(s) published",
            self._lock.owner, self._lock.ttl_s, len(self._jobs),
        )

    def maybe_refresh(self) -> None:
        """Refresh the lock when a third of its TTL has passed since the last refresh."""
        if self._started_at is None:
            return
        now = self._clock.monotonic()
        if now - self._last_refresh < self.refresh_every_s:
            return
        self._last_refresh = now
        try:
            held = self.run(self._lock.refresh())
        except Exception:  # noqa: BLE001 -- a cache outage: see below
            # Without Redis beat cannot enqueue anything either, so dying would only add a restart
            # loop to the outage. If another beat takes the key meanwhile, the first refresh after the
            # outage finds it and raises BeatLockLost.
            logger.warning("could not refresh the beat lock; will retry next tick", exc_info=True)
            return
        if not held:
            raise BeatLockLost(
                f"{BEAT_LOCK_KEY} is now held by {self._holder_name()}, not {self._lock.owner}; stopping "
                "so the deployment keeps exactly one beat (ADR-074)."
            )
        try:
            # Same start time on purpose: a job that never ran is judged by the manifest's age.
            self.run(publish_manifest(self._lock.cache, self._jobs, owner=self._lock.owner, at=self._started_at))
        except Exception:  # noqa: BLE001 -- the manifest is advisory; the lock is what matters
            logger.warning("could not republish the beat manifest", exc_info=True)

    def stop(self) -> None:
        """Release the lock and close the loop. Safe to call more than once."""
        try:
            if self._started_at is not None:
                self.run(self._lock.release())
        except Exception:  # noqa: BLE001 -- the key expires on its own within one TTL
            logger.warning("could not release the beat lock", exc_info=True)
        finally:
            self._started_at = None
            if self._loop is not None and not self._loop.is_closed():
                self._loop.close()


def _truthy(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def guard_from_env(environ: Mapping[str, str] | None = None) -> BeatGuard | None:
    """The guard for a real ``celery beat`` process: the same Redis as the broker, the wall clock."""
    environ = os.environ if environ is None else environ
    if not _truthy(environ.get("AURA_BEAT_SINGLETON_GUARD"), True):
        logger.warning("AURA_BEAT_SINGLETON_GUARD is off: nothing stops a second beat (ADR-074)")
        return None
    from celery_app import broker_url

    url = broker_url(environ)
    if not url.startswith(("redis://", "rediss://")):
        logger.warning("beat singleton guard off: broker %s is not Redis", url.split("://", 1)[0])
        return None
    from aura_core.adapters.redis_cache import RedisCache
    from aura_core.adapters.runtime import SystemClock

    try:
        ttl_s = int(environ.get("AURA_BEAT_LOCK_TTL_S") or 90)
    except ValueError:
        ttl_s = 90
    clock = SystemClock()
    owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    return BeatGuard(BeatLock(RedisCache(url), owner=owner, clock=clock, ttl_s=max(ttl_s, 15)), clock=clock)


class GuardedPersistentScheduler(PersistentScheduler):
    """Celery's ``PersistentScheduler`` holding the beat lock from setup to close."""

    def __init__(self, *args: Any, guard: BeatGuard | None = None, **kwargs: Any) -> None:
        # Set before super().__init__, which calls setup_schedule (unless lazy).
        self._given_guard = guard
        self._guard: BeatGuard | None = None
        super().__init__(*args, **kwargs)

    def setup_schedule(self) -> None:
        # Built here, not in __init__: celery builds a throwaway lazy scheduler just to print its
        # banner, and only the scheduler that actually runs may take the lock.
        self._guard = self._given_guard if self._given_guard is not None else guard_from_env()
        if self._guard is not None:
            self._guard.start(jobs_from_schedule(self.app.conf.beat_schedule or {}))
        super().setup_schedule()

    def tick(self, *args: Any, **kwargs: Any) -> float:
        if self._guard is not None:
            self._guard.maybe_refresh()
        interval = super().tick(*args, **kwargs)
        if self._guard is not None and interval is not None:
            interval = min(interval, self._guard.refresh_every_s)
        return interval

    def close(self) -> None:
        try:
            super().close()
        finally:
            if self._guard is not None:
                self._guard.stop()
