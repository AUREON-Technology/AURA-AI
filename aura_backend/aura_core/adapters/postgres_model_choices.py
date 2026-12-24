"""``aura_model_choice_policy`` (Alembic 0069): the price line and hidden models set in the console.

One row. The table is owned by the migration; no DDL here (CB-20).
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..domain.model_choices import ModelChoicePolicy
from .postgres_store import PostgresPool

__all__ = ["PostgresModelChoiceStore"]


class PostgresModelChoiceStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def get(self) -> ModelChoicePolicy | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT max_input_usd_per_m, max_output_usd_per_m, hidden, updated_at, updated_by "
                "FROM aura_model_choice_policy WHERE id = 1")
        if row is None:
            return None
        at = row["updated_at"]
        return ModelChoicePolicy(
            max_input_usd_per_m=row["max_input_usd_per_m"],
            max_output_usd_per_m=row["max_output_usd_per_m"],
            hidden=frozenset(row["hidden"] or ()),
            updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc),
            updated_by=row["updated_by"],
        )

    async def put(self, policy: ModelChoicePolicy) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_model_choice_policy "
                "(id, max_input_usd_per_m, max_output_usd_per_m, hidden, updated_at, updated_by) "
                "VALUES (1, $1, $2, $3, $4, $5) ON CONFLICT (id) DO UPDATE SET "
                "max_input_usd_per_m = EXCLUDED.max_input_usd_per_m, "
                "max_output_usd_per_m = EXCLUDED.max_output_usd_per_m, hidden = EXCLUDED.hidden, "
                "updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by",
                policy.max_input_usd_per_m, policy.max_output_usd_per_m, sorted(policy.hidden),
                policy.updated_at or datetime.now(timezone.utc), policy.updated_by)
