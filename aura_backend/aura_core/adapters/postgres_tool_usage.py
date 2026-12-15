"""Postgres :class:`~aura_core.ports.tool_usage.ToolUsageCounter` (FR-TL-02, DATA-TL-02).

Table owned by Alembic revision 0056; no DDL here, and no other module names the table.

``admit`` is one statement. ``INSERT ... ON CONFLICT DO UPDATE ... WHERE calls < cap RETURNING`` takes the
row lock, re-checks the cap against the committed value and increments, so two connections racing for the
last unit of an allowance cannot both be admitted, and a refused call changes nothing. No advisory lock
and no read-then-write.
"""

from __future__ import annotations

from datetime import date, timedelta

from .postgres_store import PostgresPool

__all__ = ["PostgresToolUsageCounter"]

#: Days of history kept. Yesterday's row is the newest that can matter; a week is slack for clock skew.
_KEEP_DAYS = 7


class PostgresToolUsageCounter:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)
        self._writes = 0

    async def admit(self, owner_key: str, tool: str, day: str, cap: int) -> tuple[bool, int]:
        when = date.fromisoformat(day)
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            # The first call of a day inserts with calls = 1 (cap >= 1 is a startup guarantee). A later
            # call updates only while under the cap; the WHERE makes a full row return nothing.
            row = await conn.fetchrow(
                "INSERT INTO aura_tool_usage (owner_key, tool, day, calls) VALUES ($1, $2, $3, 1) "
                "ON CONFLICT (owner_key, tool, day) DO UPDATE SET calls = aura_tool_usage.calls + 1 "
                "WHERE aura_tool_usage.calls < $4 RETURNING calls",
                owner_key, tool, when, cap,
            )
            if row is not None:
                await self._prune(conn, when)
                return True, int(row["calls"])
            used = await conn.fetchval(
                "SELECT calls FROM aura_tool_usage WHERE owner_key = $1 AND tool = $2 AND day = $3",
                owner_key, tool, when,
            )
            return False, int(used or 0)

    async def _prune(self, conn, today: date) -> None:
        """Every 200th write, drop rows nobody will read again. Best effort; never fails an admit."""
        self._writes += 1
        if self._writes % 200:
            return
        try:
            await conn.execute("DELETE FROM aura_tool_usage WHERE day < $1", today - timedelta(days=_KEEP_DAYS))
        except Exception:  # noqa: BLE001 -- housekeeping only
            pass

    async def used(self, owner_key: str, tool: str, day: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            value = await conn.fetchval(
                "SELECT calls FROM aura_tool_usage WHERE owner_key = $1 AND tool = $2 AND day = $3",
                owner_key, tool, date.fromisoformat(day),
            )
        return int(value or 0)

    async def delete_all_for_owner(self, owner_key: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_tool_usage WHERE owner_key = $1", owner_key)
        return int(status.rsplit(" ", 1)[-1])
