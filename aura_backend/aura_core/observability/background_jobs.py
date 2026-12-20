"""The background execution plane's shared state: beat's singleton lock, its schedule manifest, and
each job's last success (ADR-074).

Three processes meet here through the shared cache, none of which can see the others directly:

* **beat** holds :class:`BeatLock` (one beat per deployment, because two send every task twice) and
  publishes the schedule it is actually running (:func:`publish_manifest`), after
  ``AURA_BEAT_QUEUES`` filtering;
* **workers** record each task that ran without reporting a failure (:func:`record_job_success`);
* **the gateway** reads all three (:func:`background_status`) for ``/health/ready`` and the scrape
  gauges, so a missing or failing plane shows up as an alert instead of a quiet absence.

The manifest and the success records outlive the lock on purpose: when beat dies, the lock expires
in seconds, but "the outbox last drained three days ago" is exactly what an operator needs then.

Stdlib and ports only (engine rules, ``tests/architecture/test_dependency_rules.py``): the beat
process (``beat_guard.py``) and the workers (``tasks.py``) bring the concrete cache.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Iterable

from ..ports.runtime import Clock
from ..ports.storage import Cache

__all__ = [
    "ALREADY_RUNNING",
    "BEAT_LOCK_KEY",
    "BEAT_MANIFEST_KEY",
    "LAST_SUCCESS_KEY_PREFIX",
    "STALE_FACTOR",
    "BeatLock",
    "ScheduledJob",
    "background_status",
    "outcome_succeeded",
    "publish_manifest",
    "record_job_success",
]

BEAT_LOCK_KEY = "background:beat:lock"
BEAT_MANIFEST_KEY = "background:beat:manifest"
LAST_SUCCESS_KEY_PREFIX = "background:last_success:"

#: A job is stale once it has not succeeded for this many of its own intervals. Three absorbs one
#: slow run and one missed tick without paging; a schedule that has genuinely stopped crosses it.
STALE_FACTOR = 3.0

#: How long the manifest and success records are kept. Longer than any interval the schedule has
#: (daily), so "last success: four days ago" stays readable after the plane stops.
RECORD_TTL_S = 30 * 86400

#: The ``status`` values the tasks in ``tasks.py`` return when they swallowed an exception.
_FAILED_STATUSES = frozenset({"error", "failed", "failure"})
#: The ``reason`` of a run that stood aside because another run of the same job holds its lock
#: (the outbox drain). It did no work, so it must not refresh the job's freshness: a drain stuck
#: for ten minutes would otherwise look healthy because the ticks behind it kept "succeeding".
ALREADY_RUNNING = "already_running"


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """One beat entry as the gateway needs to judge it: what runs, where, and how often."""

    entry: str
    task: str
    queue: str
    interval_s: float


def outcome_succeeded(result: object) -> bool:
    """Whether a task's return value means it ran. Every task in ``tasks.py`` catches its exception
    and returns ``{"status": "error", ...}``, which Celery counts as a success; a freshness signal
    that trusted Celery's word would never go stale on a job that fails every time."""
    if isinstance(result, dict):
        status = result.get("status")
        if result.get("reason") == ALREADY_RUNNING:
            return False
        return not (isinstance(status, str) and status.strip().lower() in _FAILED_STATUSES)
    return True


async def record_job_success(cache: Cache, task: str, *, at: float) -> None:
    """Note that ``task`` just ran. Best-effort, like every plain cache write: a lost record makes a
    job look older than it is, which errs towards an alert, never towards silence."""
    await cache.set(LAST_SUCCESS_KEY_PREFIX + task, json.dumps({"at": at}).encode(), ttl_s=RECORD_TTL_S)


async def publish_manifest(cache: Cache, jobs: Iterable[ScheduledJob], *, owner: str, at: float) -> None:
    """Record the schedule beat is running, so the gateway judges the jobs this deployment actually
    schedules rather than a copy of the schedule that could drift from it."""
    body = {"owner": owner, "at": at, "jobs": [asdict(job) for job in jobs]}
    await cache.set(BEAT_MANIFEST_KEY, json.dumps(body).encode(), ttl_s=RECORD_TTL_S)


def _decode(raw: bytes | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, tz=timezone.utc).isoformat()


class BeatLock:
    """At most one beat per deployment, enforced through the shared cache (ADR-074 decision 1).

    The key holds ``{"owner", "at"}`` with a TTL; the holder rewrites it well inside the TTL, and
    every write is a compare-and-set against the exact bytes it last wrote, so a beat that lost the
    key (it paused past the TTL and another took over) learns so on its next refresh instead of
    carrying on beside the new holder. ``compare_and_set`` raises on a backend failure; callers
    decide what a cache outage means for them (beat_guard.py: fatal at startup, tolerated later).
    """

    def __init__(
        self,
        cache: Cache,
        *,
        owner: str,
        clock: Clock,
        ttl_s: int = 90,
        key: str = BEAT_LOCK_KEY,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        if ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        self._cache = cache
        self._owner = owner
        self._clock = clock
        self._ttl = int(ttl_s)
        self._key = key
        self._sleep = sleep or clock.sleep
        self._raw: bytes | None = None

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def ttl_s(self) -> int:
        return self._ttl

    @property
    def cache(self) -> Cache:
        return self._cache

    def _value(self) -> bytes:
        return json.dumps({"owner": self._owner, "at": self._clock.now().timestamp()}).encode()

    async def _try_take(self) -> bool:
        raw = self._value()
        if await self._cache.compare_and_set(self._key, None, raw, ttl_s=self._ttl):
            self._raw = raw
            return True
        return False

    async def acquire(self, *, wait_s: float = 0.0, poll_s: float = 5.0) -> bool:
        """Take the lock, waiting up to ``wait_s`` for a holder to let go.

        The wait is for a redeploy, where the new beat starts while the old one still holds the
        key: once the old one is stopped its key expires within one TTL. A holder that keeps
        refreshing for the whole wait is a live second beat, and the answer is ``False``.
        """
        started = self._clock.monotonic()
        while True:
            if await self._try_take():
                return True
            remaining = wait_s - (self._clock.monotonic() - started)
            if remaining <= 0:
                return False
            await self._sleep(min(poll_s, remaining))

    async def refresh(self) -> bool:
        """Extend the lock. ``False`` means another beat holds it now."""
        raw = self._value()
        if self._raw is not None and await self._cache.compare_and_set(self._key, self._raw, raw, ttl_s=self._ttl):
            self._raw = raw
            return True
        # Our key is gone: expired while unclaimed (take it back) or taken by another beat (lost).
        return await self._try_take()

    async def release(self) -> None:
        """Drop the lock on a clean shutdown, so the next beat need not wait out the TTL. Only our own
        key is removed: one that changed since our last write belongs to another beat."""
        if self._raw is not None and await self._cache.get(self._key) == self._raw:
            await self._cache.delete(self._key)
        self._raw = None

    async def holder(self) -> dict[str, Any] | None:
        return _decode(await self._cache.get(self._key))


async def background_status(cache: Cache, *, now: float, expected: bool) -> dict[str, Any]:
    """The plane as the gateway sees it, for ``/health/ready`` and the scrape gauges.

    ``expected`` is the deployment's own statement that it runs a plane
    (``AURA_BACKGROUND_JOBS_EXPECTED``); it gates the alerts, not this reading. A job that has a
    success record is judged by its age; one that never ran, by the manifest's age, so a beat that
    just started is not reported stale before its first tick.
    """
    found = await cache.get_many([BEAT_LOCK_KEY, BEAT_MANIFEST_KEY])
    lock = _decode(found.get(BEAT_LOCK_KEY))
    manifest = _decode(found.get(BEAT_MANIFEST_KEY)) or {}
    beat_at = lock.get("at") if lock else None
    beat = {
        "alive": lock is not None,
        "last_seen_age_s": (now - float(beat_at)) if isinstance(beat_at, (int, float)) else None,
    }

    jobs: list[ScheduledJob] = []
    for item in manifest.get("jobs") or ():
        try:
            jobs.append(ScheduledJob(entry=str(item["entry"]), task=str(item["task"]),
                                     queue=str(item["queue"]), interval_s=float(item["interval_s"])))
        except (KeyError, TypeError, ValueError):
            continue
    manifest_at = manifest.get("at")
    manifest_age = (now - float(manifest_at)) if isinstance(manifest_at, (int, float)) else None

    successes = await cache.get_many([LAST_SUCCESS_KEY_PREFIX + job.task for job in jobs]) if jobs else {}
    rows: list[dict[str, Any]] = []
    stale: list[str] = []
    for job in jobs:
        record = _decode(successes.get(LAST_SUCCESS_KEY_PREFIX + job.task))
        at = record.get("at") if record else None
        age = (now - float(at)) if isinstance(at, (int, float)) else None
        judged_age = age if age is not None else manifest_age
        is_stale = judged_age is not None and judged_age > STALE_FACTOR * job.interval_s
        if is_stale:
            stale.append(job.entry)
        rows.append({
            "job": job.entry,
            "task": job.task,
            "queue": job.queue,
            "interval_s": job.interval_s,
            "last_success_at": _iso(float(at)) if age is not None else None,
            "last_success_ts": float(at) if age is not None else None,
            "age_s": age,
            "stale": is_stale,
        })
    return {"expected": bool(expected), "beat": beat, "jobs": rows, "stale": stale}
