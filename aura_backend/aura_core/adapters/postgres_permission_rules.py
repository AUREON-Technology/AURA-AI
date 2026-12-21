"""Postgres :class:`~aura_core.ports.permission_rules.PermissionRuleStore` (ADR-085).

Tables owned by Alembic revision 0065; no DDL here, and no other module names them. The per-scope limit is
checked under a per-owner advisory lock inside the transaction, so two concurrent saves cannot both slip
under it, and the duplicate check runs under the same lock.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.errors import ConflictError
from ..domain.permissions import PermissionRule
from .postgres_store import PostgresPool

__all__ = ["PostgresPermissionRuleStore"]

_COLS = ("id, owner_id, effect, tool, pattern, scope, session_id, agent_ref, runs, source, "
         "created_at, expires_at, revoked_at")


def _row(row: Any) -> PermissionRule:
    return PermissionRule(
        id=row["id"], owner_id=row["owner_id"], effect=row["effect"], tool=row["tool"], pattern=row["pattern"],
        scope=row["scope"], session_id=row["session_id"], agent_ref=row["agent_ref"], runs=row["runs"],
        source=row["source"], created_at=row["created_at"], expires_at=row["expires_at"],
        revoked_at=row["revoked_at"],
    )


class PostgresPermissionRuleStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def add(self, rule: PermissionRule, *, limit: int) -> tuple[PermissionRule, bool]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                                   f"permrule:{rule.owner_id}")
                live = "revoked_at IS NULL AND (expires_at IS NULL OR expires_at > $2)"
                existing = await conn.fetchrow(
                    f"SELECT {_COLS} FROM aura_permission_rules WHERE owner_id = $1 AND {live} "
                    "AND effect = $3 AND tool = $4 AND pattern IS NOT DISTINCT FROM $5 AND scope = $6 "
                    "AND session_id IS NOT DISTINCT FROM $7 AND agent_ref IS NOT DISTINCT FROM $8 AND runs = $9",
                    rule.owner_id, rule.created_at, rule.effect, rule.tool, rule.pattern, rule.scope,
                    rule.session_id, rule.agent_ref, rule.runs,
                )
                if existing is not None:
                    return _row(existing), False
                count = await conn.fetchval(
                    f"SELECT count(*) FROM aura_permission_rules WHERE owner_id = $1 AND {live} AND scope = $3 "
                    "AND ($3 <> 'chat' OR session_id = $4)",
                    rule.owner_id, rule.created_at, rule.scope, rule.session_id,
                )
                if int(count) >= limit:
                    raise ConflictError("you already have the most rules allowed here", details={"limit": limit})
                await conn.execute(
                    f"INSERT INTO aura_permission_rules ({_COLS}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)",
                    rule.id, rule.owner_id, rule.effect, rule.tool, rule.pattern, rule.scope, rule.session_id,
                    rule.agent_ref, rule.runs, rule.source, rule.created_at, rule.expires_at, rule.revoked_at,
                )
        return rule, True

    async def revoke(self, owner_id: str, rule_id: str, *, at: datetime) -> PermissionRule | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"UPDATE aura_permission_rules SET revoked_at = $3 WHERE owner_id = $1 AND id = $2 "
                f"AND revoked_at IS NULL RETURNING {_COLS}", owner_id, rule_id, at)
        return _row(row) if row is not None else None

    async def active_for(self, owner_id: str, *, session_id: str | None, at: datetime) -> list[PermissionRule]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_COLS} FROM aura_permission_rules WHERE owner_id = $1 AND revoked_at IS NULL "
                "AND (expires_at IS NULL OR expires_at > $2) "
                "AND (scope = 'always' OR ($3::text IS NOT NULL AND session_id = $3)) "
                "ORDER BY created_at DESC, id DESC", owner_id, at, session_id)
        return [_row(r) for r in rows]

    async def list_for_owner(self, owner_id: str, *, include_revoked: bool = False) -> list[PermissionRule]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_COLS} FROM aura_permission_rules WHERE owner_id = $1"
                + ("" if include_revoked else " AND revoked_at IS NULL")
                + " ORDER BY created_at DESC, id DESC", owner_id)
        return [_row(r) for r in rows]

    async def default_mode(self, owner_id: str) -> str | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT default_mode FROM aura_permission_settings WHERE owner_id = $1", owner_id)

    async def set_default_mode(self, owner_id: str, mode: str, *, at: datetime) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_permission_settings (owner_id, default_mode, updated_at) VALUES ($1, $2, $3) "
                "ON CONFLICT (owner_id) DO UPDATE SET default_mode = EXCLUDED.default_mode, "
                "updated_at = EXCLUDED.updated_at", owner_id, mode, at)

    async def delete_all_for_owner(self, owner_id: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                status = await conn.execute("DELETE FROM aura_permission_rules WHERE owner_id = $1", owner_id)
                await conn.execute("DELETE FROM aura_permission_settings WHERE owner_id = $1", owner_id)
        return int(status.rsplit(" ", 1)[-1])
