"""Tombstone garbage collection and per-user quotas for ``/api/v3/sync`` (KAN-230).

**Tombstones.** A delete reaches the user's other devices as a row with ``deleted_at`` set
(``api/v2/sync._drop_tombstone_content`` blanks its content but must leave the row so those devices
learn of the delete). Nothing ever removed the row, so a table only grew. This purges tombstones
older than the *device-offline window* (``AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS``, default 90).

Purging is safe only if a device that was offline across it cannot read "nothing was deleted"
from a pull that no longer contains the delete. The purge therefore records the highest
``sync_txid`` of any tombstone it removed in ``aura_sync_state`` (the *watermark*, migration 0058),
in the same transaction as the delete. A pull whose cursor is at or below the watermark may have
missed a delete; ``pull_sync`` answers ``resync_required`` and the device rebuilds from a full pull.

**Quotas.** ``MAX_PUSH_MUTATIONS`` bounds a batch, not an account. A client in a loop (or a hostile
one) could write rows and ciphertext without limit. :func:`usage` measures a person's live rows and
``*_enc`` bytes in one pass over the synced tables and :class:`SyncQuota` decides whether a push may
add to them. Deleting is never refused: a person over quota must always be able to get under it.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text

logger = logging.getLogger("aura_backend.sync_retention")

__all__ = [
    "WATERMARK_KEY", "DEFAULT_TOMBSTONE_MAX_AGE_DAYS", "tombstone_max_age_days", "read_watermark",
    "purge_tombstones", "Usage", "SyncQuota", "quota_from_env", "measure_usage",
]

WATERMARK_KEY = "tombstone_watermark"
DEFAULT_TOMBSTONE_MAX_AGE_DAYS = 90
#: Rows deleted per statement, so a purge of millions of tombstones never holds one long lock.
PURGE_BATCH = 5000

#: A person's live-row ceiling across every synced table, and their ``*_enc`` ciphertext ceiling.
#: Generous: a heavy user has tens of thousands of messages. The point is a bound, not a plan limit.
DEFAULT_MAX_ROWS = 250_000
DEFAULT_MAX_CIPHERTEXT_BYTES = 512 * 1024 * 1024


def _int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if value < minimum:
        # A typo must not turn a limit off: only an explicit 0 does.
        logger.warning("ignoring %s=%r: not a non-negative integer", name, raw)
        return default
    return value


def tombstone_max_age_days() -> int:
    """``AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS``; ``0`` disables the purge (tombstones are kept)."""
    return _int_env("AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS", DEFAULT_TOMBSTONE_MAX_AGE_DAYS)


# -- watermark -------------------------------------------------------------------------------


async def read_watermark(db: Any) -> Optional[int]:
    """The highest purged tombstone ``sync_txid``, or ``None`` when nothing was ever purged."""
    from sqlalchemy.exc import ProgrammingError

    try:
        # In a SAVEPOINT: a failed statement would otherwise abort the pull's whole transaction.
        async with db.begin_nested():
            value = (await db.execute(
                text("SELECT value FROM aura_sync_state WHERE key = :k"), {"k": WATERMARK_KEY}
            )).scalar()
    except ProgrammingError:
        # Migration 0058 has not run yet (code deployed first, or a schema built without Alembic):
        # nothing was ever purged, so there is no watermark. A pull must not fail for that.
        logger.warning("aura_sync_state is missing; run `alembic upgrade head` (migration 0058)")
        return None
    return None if value is None else int(value)


_BUMP = text(
    "INSERT INTO aura_sync_state (key, value, updated_at) VALUES (:k, :v, now()) "
    "ON CONFLICT (key) DO UPDATE SET value = GREATEST(aura_sync_state.value, EXCLUDED.value), "
    "updated_at = now()"
)


async def purge_tombstones(
    session_factory: Any, *, now: Optional[datetime] = None, max_age_days: Optional[int] = None,
    batch: int = PURGE_BATCH, models: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Delete tombstones older than ``max_age_days`` from every synced table; return the counts.

    One transaction per batch: the rows go and the watermark moves together, so a crash between
    them cannot leave a purged delete that the watermark does not cover. Idempotent, and safe to
    run concurrently (``SKIP LOCKED``): overlapping runs converge.
    """
    from infrastructure.db.models import SYNCABLE_MODELS

    days = tombstone_max_age_days() if max_age_days is None else max_age_days
    if days <= 0:
        return {"status": "disabled", "purged": {}, "total": 0, "watermark": None}
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    purged: dict[str, int] = {}
    top: Optional[int] = None
    for table in (models or SYNCABLE_MODELS):
        total = 0
        while True:
            async with session_factory() as db:
                # ``table`` comes from the model registry, never from a request.
                row = (await db.execute(text(
                    f"WITH doomed AS (SELECT id FROM {table} WHERE deleted_at IS NOT NULL "  # noqa: S608
                    "AND deleted_at < :cutoff ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED), "
                    f"gone AS (DELETE FROM {table} t USING doomed WHERE t.id = doomed.id "  # noqa: S608
                    "RETURNING t.sync_txid) SELECT count(*) AS n, max(sync_txid) AS top FROM gone"
                ), {"cutoff": cutoff, "batch": batch})).one()
                if row.n:
                    await db.execute(_BUMP, {"k": WATERMARK_KEY, "v": int(row.top)})
                await db.commit()
            total += int(row.n)
            if row.n:
                top = max(top or 0, int(row.top))
            if row.n < batch:
                break
        if total:
            purged[table] = total
    logger.info("sync tombstones purged", extra={"purged": purged, "cutoff": cutoff.isoformat()})
    return {"status": "ok", "purged": purged, "total": sum(purged.values()),
            "watermark": top, "cutoff": cutoff.isoformat()}


# -- quotas ----------------------------------------------------------------------------------


@dataclass
class Usage:
    rows: int = 0
    ciphertext_bytes: int = 0


@dataclass(frozen=True)
class SyncQuota:
    max_rows: int
    max_ciphertext_bytes: int

    def refusal(self, usage: Usage, *, adding_bytes: int) -> Optional[str]:
        """Why a push that adds ``adding_bytes`` and one row may not proceed, or ``None``."""
        if self.max_rows > 0 and usage.rows >= self.max_rows:
            return (f"sync row quota reached ({usage.rows} of {self.max_rows} rows); delete data "
                    "or contact support")
        if self.max_ciphertext_bytes > 0 and usage.ciphertext_bytes + adding_bytes > self.max_ciphertext_bytes:
            return (f"sync storage quota reached ({usage.ciphertext_bytes + adding_bytes} of "
                    f"{self.max_ciphertext_bytes} bytes); delete data or contact support")
        return None


def quota_from_env() -> SyncQuota:
    """``AURA_SYNC_MAX_ROWS_PER_USER`` / ``AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER``; ``0`` = unlimited."""
    return SyncQuota(
        max_rows=_int_env("AURA_SYNC_MAX_ROWS_PER_USER", DEFAULT_MAX_ROWS),
        max_ciphertext_bytes=_int_env("AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER", DEFAULT_MAX_CIPHERTEXT_BYTES),
    )


#: How long a measured :class:`Usage` is reused for the same person, in seconds. Measuring counts
#: every synced table, which is too much to do on each push of a heavy account; within this window
#: the pushes in between are added to the cached figure instead (conservatively: an edit counts as
#: growth). A quota can therefore be overshot by what one person pushes in one window, never more.
USAGE_TTL_S = 30.0
_CACHE: dict[Any, tuple[float, Usage]] = {}


async def usage_for(db: Any, user_id: Any) -> Usage:
    import time

    hit = _CACHE.get(user_id)
    if hit is not None and time.monotonic() - hit[0] < USAGE_TTL_S:
        return hit[1]
    usage = await measure_usage(db, user_id)
    if len(_CACHE) > 10_000:  # a bound on the cache itself
        _CACHE.clear()
    _CACHE[user_id] = (time.monotonic(), usage)
    return usage


def forget_usage(user_id: Any = None) -> None:
    """Drop the cached figure for one person (or everyone): tests, and a purge or erasure."""
    if user_id is None:
        _CACHE.clear()
    else:
        _CACHE.pop(user_id, None)


async def measure_usage(db: Any, user_id: Any) -> Usage:
    """Live rows and ``*_enc`` bytes the person holds across the synced tables (tombstones count
    until purged: they are rows, and counting them is what makes the purge matter)."""
    from infrastructure.db.models import SYNCABLE_MODELS

    parts = []
    for table, model in SYNCABLE_MODELS.items():
        enc = [c.name for c in model.__table__.columns if c.name.endswith("_enc")]
        size = " + ".join(f"COALESCE(octet_length({c}), 0)" for c in enc) or "0"
        parts.append(f"SELECT count(*) AS n, COALESCE(sum({size}), 0) AS b FROM {table} WHERE user_id = :u")  # noqa: S608
    row = (await db.execute(text(
        "SELECT COALESCE(sum(n), 0) AS n, COALESCE(sum(b), 0) AS b FROM (" + " UNION ALL ".join(parts) + ") t"
    ), {"u": user_id})).one()
    return Usage(rows=int(row.n), ciphertext_bytes=int(row.b))


def payload_ciphertext_bytes(payload: Optional[dict[str, Any]]) -> int:
    """The ciphertext a mutation's payload would store: its ``*_enc`` string values, in bytes."""
    if not payload:
        return 0
    return sum(len(v.encode("utf-8")) for k, v in payload.items() if k.endswith("_enc") and isinstance(v, str))
