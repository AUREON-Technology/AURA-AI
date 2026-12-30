"""Task reminders whose time has come, read and marked on the app's own ``tasks`` rows (ADR-091).

One statement of work: lock the due rows, work out each one's next time, mark them, commit. ``SKIP LOCKED`` lets
every gateway process look without two of them taking the same reminder. A reminder is marked before it is sent,
so a process that dies in between loses that one alert and never sends it twice.

The marks (``reminded_at``, ``next_remind_at``) are not the person's data: the row keeps its ``sync_txid`` and its
clocks, so no device pulls it again and an edit made offline still wins or loses as it would have.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.reminders import DueReminder, due_alert
from ..text.timezone import resolve_timezone
from .postgres_app_users import subjects_and_zones
from .postgres_store import PostgresPool

__all__ = ["PostgresTaskReminderStore"]

_LIVE = "completed_at IS NULL AND deleted_at IS NULL"
#: The first half is a reminder not yet handled since the person last moved it; the second a repeating one's next.
#: ``remind_at <= $1`` in both, so a series moved to a later start waits for it. Each half has its own index (0073).
_DUE = f"""
SELECT id, user_id, remind_at, repeat_rule FROM tasks
 WHERE {_LIVE} AND remind_at <= $1
   AND ((remind_at IS NOT NULL AND (reminded_at IS NULL OR reminded_at < remind_at))
        OR (repeat_rule IS NOT NULL AND next_remind_at <= $1))
 ORDER BY remind_at LIMIT $2 FOR UPDATE SKIP LOCKED
"""


class PostgresTaskReminderStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def claim_due(self, now: datetime, *, limit: int) -> tuple[list[DueReminder], int]:
        """Mark up to ``limit`` due reminders as handled. Returns the ones to alert for (one that is hours late
        is marked and left out) and how many were marked."""
        pool: Any = await self._pool._get_pool()
        async with pool.acquire() as conn, conn.transaction():
            rows = await conn.fetch(_DUE, now, limit)
            people = await subjects_and_zones(conn, {row["user_id"] for row in rows}) if rows else {}
            alerts = []
            for row in rows:
                subject, zone_name = people[row["user_id"]]
                at, following = due_alert(
                    row["remind_at"], row["repeat_rule"], resolve_timezone(zone_name), now=now)
                await conn.execute(
                    "UPDATE tasks SET reminded_at = $2, next_remind_at = $3 WHERE id = $1", row["id"], now, following)
                if at is not None:
                    alerts.append(DueReminder(owner_id=subject, task_id=str(row["id"]), at=at))
        return alerts, len(rows)
