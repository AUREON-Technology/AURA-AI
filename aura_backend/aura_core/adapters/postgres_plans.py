"""Postgres plan stores (SaaS P1-C). Tables owned by Alembic revision 0024; no DDL here (CB-20).

``try_consume`` is a single ``INSERT ... ON CONFLICT DO UPDATE ... WHERE`` statement: the limit check
and the increment happen under the row lock Postgres takes for the upsert, so concurrent requests
on every gateway worker can never both take the last unit.
"""

from __future__ import annotations

from datetime import timezone
from typing import Any

from ..domain.plans import Entitlement, PlanLimitOverride, PlanToolCap, TokenLimitOverride
from .postgres_store import PostgresPool

__all__ = [
    "PostgresEntitlementStore", "PostgresPlanLimitStore", "PostgresPlanToolCapStore",
    "PostgresTokenLimitStore", "PostgresUsageMeter",
]


class PostgresTokenLimitStore:
    """``aura_user_token_limits`` (Alembic 0043)."""

    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def get(self, user_id: str) -> TokenLimitOverride | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT user_id, tokens_per_month, updated_at, updated_by "
                "FROM aura_user_token_limits WHERE user_id = $1",
                user_id,
            )
        if row is None:
            return None
        at = row["updated_at"]
        return TokenLimitOverride(
            user_id=row["user_id"], tokens_per_month=int(row["tokens_per_month"]),
            updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc), updated_by=row["updated_by"],
        )

    async def put(self, o: TokenLimitOverride) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_user_token_limits (user_id, tokens_per_month, updated_at, updated_by) "
                "VALUES ($1, $2, $3, $4) ON CONFLICT (user_id) DO UPDATE SET "
                "tokens_per_month = EXCLUDED.tokens_per_month, updated_at = EXCLUDED.updated_at, "
                "updated_by = EXCLUDED.updated_by",
                o.user_id, o.tokens_per_month, o.updated_at, o.updated_by,
            )

    async def delete(self, user_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_user_token_limits WHERE user_id = $1", user_id)
        return status.endswith(" 1")


class PostgresPlanToolCapStore:
    """``aura_plan_tool_caps`` (Alembic 0061): daily per-person tool caps set per plan in the console."""

    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def list_all(self) -> list[PlanToolCap]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT plan_id, tool, calls, updated_at, updated_by FROM aura_plan_tool_caps "
                "ORDER BY plan_id, tool")
        out = []
        for row in rows:
            at = row["updated_at"]
            out.append(PlanToolCap(
                plan_id=row["plan_id"], tool=row["tool"], calls=int(row["calls"]),
                updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc), updated_by=row["updated_by"]))
        return out

    async def put(self, cap: PlanToolCap) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_plan_tool_caps (plan_id, tool, calls, updated_at, updated_by) "
                "VALUES ($1, $2, $3, $4, $5) ON CONFLICT (plan_id, tool) DO UPDATE SET "
                "calls = EXCLUDED.calls, updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by",
                cap.plan_id, cap.tool, cap.calls, cap.updated_at, cap.updated_by)

    async def delete(self, plan_id: str, tool: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM aura_plan_tool_caps WHERE plan_id = $1 AND tool = $2", plan_id, tool)
        return status.endswith(" 1")


class PostgresPlanLimitStore:
    """``aura_plan_limits`` (Alembic 0062, 0072): each plan's daily, hourly and monthly limits set in the console."""

    _COLUMNS = (
        "plan_id, messages_per_day, hour_share_percent, tokens_per_user_per_day, "
        "messages_per_month, tokens_per_user_per_month, updated_at, updated_by, "
        "coding_tokens_per_user_per_month"
    )

    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def list_all(self) -> list[PlanLimitOverride]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(f"SELECT {self._COLUMNS} FROM aura_plan_limits ORDER BY plan_id")
        out = []
        for row in rows:
            at = row["updated_at"]
            out.append(PlanLimitOverride(
                plan_id=row["plan_id"], messages_per_day=int(row["messages_per_day"]),
                hour_share_percent=int(row["hour_share_percent"]),
                tokens_per_user_per_day=int(row["tokens_per_user_per_day"]),
                messages_per_month=int(row["messages_per_month"]),
                tokens_per_user_per_month=int(row["tokens_per_user_per_month"]),
                coding_tokens_per_user_per_month=(
                    None if row["coding_tokens_per_user_per_month"] is None
                    else int(row["coding_tokens_per_user_per_month"])),
                updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc), updated_by=row["updated_by"]))
        return out

    async def put(self, o: PlanLimitOverride) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_plan_limits ({self._COLUMNS}) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) "
                "ON CONFLICT (plan_id) DO UPDATE SET messages_per_day = EXCLUDED.messages_per_day, "
                "hour_share_percent = EXCLUDED.hour_share_percent, "
                "tokens_per_user_per_day = EXCLUDED.tokens_per_user_per_day, "
                "messages_per_month = EXCLUDED.messages_per_month, "
                "tokens_per_user_per_month = EXCLUDED.tokens_per_user_per_month, "
                "coding_tokens_per_user_per_month = EXCLUDED.coding_tokens_per_user_per_month, "
                "updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by",
                o.plan_id, o.messages_per_day, o.hour_share_percent, o.tokens_per_user_per_day,
                o.messages_per_month, o.tokens_per_user_per_month, o.updated_at, o.updated_by,
                o.coding_tokens_per_user_per_month)

    async def delete(self, plan_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_plan_limits WHERE plan_id = $1", plan_id)
        return status.endswith(" 1")


class PostgresEntitlementStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def get(self, workspace_id: str) -> Entitlement | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT workspace_id, plan_id, seats, source, updated_at, updated_by "
                "FROM aura_workspace_entitlements WHERE workspace_id = $1",
                workspace_id,
            )
        if row is None:
            return None
        at = row["updated_at"]
        return Entitlement(
            workspace_id=row["workspace_id"], plan_id=row["plan_id"], seats=int(row["seats"]),
            source=row["source"], updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc),
            updated_by=row["updated_by"],
        )

    async def put(self, e: Entitlement) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_workspace_entitlements (workspace_id, plan_id, seats, source, updated_at, updated_by) "
                "VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (workspace_id) DO UPDATE SET "
                "plan_id = EXCLUDED.plan_id, seats = EXCLUDED.seats, source = EXCLUDED.source, "
                "updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by",
                e.workspace_id, e.plan_id, e.seats, e.source, e.updated_at, e.updated_by,
            )


class PostgresUsageMeter:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def _conn(self) -> Any:
        return await self._pool._get_pool()

    async def try_consume(self, workspace_id: str, metric: str, period: str, amount: int, limit: int) -> tuple[bool, int]:
        pool = await self._conn()
        async with pool.acquire() as conn:
            admitted = await conn.fetchval(
                "INSERT INTO aura_usage_counters AS c (workspace_id, metric, period, value) "
                "SELECT $1::text, $2::text, $3::text, $4::bigint WHERE $4::bigint <= $5::bigint "
                "ON CONFLICT (workspace_id, metric, period) DO UPDATE SET value = c.value + EXCLUDED.value "
                "WHERE c.value + EXCLUDED.value <= $5::bigint RETURNING value",
                workspace_id, metric, period, amount, limit,
            )
            if admitted is not None:
                return True, int(admitted)
            current = await conn.fetchval(
                "SELECT value FROM aura_usage_counters WHERE workspace_id = $1 AND metric = $2 AND period = $3",
                workspace_id, metric, period,
            )
        return False, int(current or 0)

    async def release(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        pool = await self._conn()
        async with pool.acquire() as conn:
            value = await conn.fetchval(
                "UPDATE aura_usage_counters SET value = GREATEST(value - $4::bigint, 0) "
                "WHERE workspace_id = $1 AND metric = $2 AND period = $3 RETURNING value",
                workspace_id, metric, period, abs(amount),
            )
        return int(value or 0)

    async def add(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        pool = await self._conn()
        async with pool.acquire() as conn:
            value = await conn.fetchval(
                "INSERT INTO aura_usage_counters AS c (workspace_id, metric, period, value) "
                "VALUES ($1, $2, $3, GREATEST($4::bigint, 0)) "
                "ON CONFLICT (workspace_id, metric, period) DO UPDATE SET value = GREATEST(c.value + $4::bigint, 0) "
                "RETURNING value",
                workspace_id, metric, period, amount,
            )
        return int(value)

    async def get(self, workspace_id: str, metric: str, period: str) -> int:
        pool = await self._conn()
        async with pool.acquire() as conn:
            value = await conn.fetchval(
                "SELECT value FROM aura_usage_counters WHERE workspace_id = $1 AND metric = $2 AND period = $3",
                workspace_id, metric, period,
            )
        return int(value or 0)

    async def purge_short_windows(self, hour_before: str, day_before: str) -> int:
        """Delete hour counters (``YYYY-MM-DDTHH``) older than ``hour_before`` and day counters
        (``YYYY-MM-DD``) older than ``day_before``. Months, storage and other periods are kept."""
        pool = await self._conn()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM aura_usage_counters WHERE "
                "(period ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}$' AND period < $1) OR "
                "(period ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND period < $2)",
                hour_before, day_before,
            )
        return int(status.rsplit(" ", 1)[-1])
