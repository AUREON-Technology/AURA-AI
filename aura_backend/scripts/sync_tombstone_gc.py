"""Purge sync tombstones older than the device-offline window (KAN-230).

A delete reaches a user's other devices as a tombstone row; nothing used to remove it, so the synced
tables only grew. This deletes tombstones older than ``AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS`` (default
90; ``0`` keeps them) and records a watermark, so a device that was offline longer than that is told
to resync instead of silently keeping a row that was deleted elsewhere (``resync_required``).

Scheduler-agnostic, like ``cloud_session_retention.py``: production (Railway) has no Celery beat, so
run this from a Railway cron service or any cron that can reach the database; daily is plenty. Where
a beat does run, ``tasks.purge_sync_tombstones_task`` calls the same function.

    python scripts/sync_tombstone_gc.py [--max-age-days N] [--dry-run]

``--dry-run`` only counts what would go. Prints the counts as JSON; exits 0 on success.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def _dry_run(days: int) -> dict:
    from sqlalchemy import text

    from infrastructure.db.base import get_session_factory
    from infrastructure.db.models import SYNCABLE_MODELS

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    counts = {}
    async with get_session_factory()() as db:
        for table in SYNCABLE_MODELS:
            n = (await db.execute(text(
                f"SELECT count(*) FROM {table} WHERE deleted_at IS NOT NULL AND deleted_at < :c"  # noqa: S608
            ), {"c": cutoff})).scalar()
            if n:
                counts[table] = int(n)
    return {"status": "dry_run", "would_purge": counts, "total": sum(counts.values()), "cutoff": cutoff.isoformat()}


async def _run(args: argparse.Namespace) -> int:
    from infrastructure.db.base import get_engine, get_session_factory, is_configured
    from services import sync_retention

    if not is_configured():
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    days = args.max_age_days if args.max_age_days is not None else sync_retention.tombstone_max_age_days()
    try:
        if args.dry_run:
            summary = await _dry_run(days) if days > 0 else {"status": "disabled"}
        else:
            summary = await sync_retention.purge_tombstones(get_session_factory(), max_age_days=days)
    finally:
        await get_engine().dispose()
    print(json.dumps(summary))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--max-age-days", type=int, default=None, help="override AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS")
    parser.add_argument("--dry-run", action="store_true", help="count, delete nothing")
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
