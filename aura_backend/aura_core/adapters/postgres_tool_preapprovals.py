"""Postgres :class:`~aura_core.ports.tool_preapprovals.ToolPreapprovalStore` (WP-TL-03, DATA-TL-02).

Table owned by Alembic revision 0060; no DDL here, and no other module names the table.

At most one *active* row per (owner, agent, tool) is enforced by a partial unique index, so two concurrent
grants cannot both insert; the loser reads the winner's row. The per-agent limit is checked under a
per-(owner, agent) advisory lock inside the transaction, so two concurrent grants cannot both slip under it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.errors import ConflictError
from ..domain.tool_preapprovals import ToolPreapproval
from .postgres_store import PostgresPool

__all__ = ["PostgresToolPreapprovalStore"]

_COLS = "id, owner_id, agent_ref, tool, approved_by, approved_at, revoked_at"


def _row(row: Any) -> ToolPreapproval:
    return ToolPreapproval(
        id=row["id"], owner_id=row["owner_id"], agent_ref=row["agent_ref"], tool=row["tool"],
        approved_by=row["approved_by"], approved_at=row["approved_at"], revoked_at=row["revoked_at"],
    )


class PostgresToolPreapprovalStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def grant(self, preapproval: ToolPreapproval, *, limit: int) -> tuple[ToolPreapproval, bool]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    f"toolpre:{preapproval.owner_id}:{preapproval.agent_ref}",
                )
                existing = await conn.fetchrow(
                    f"SELECT {_COLS} FROM aura_tool_preapprovals "
                    "WHERE owner_id = $1 AND agent_ref = $2 AND tool = $3 AND revoked_at IS NULL",
                    preapproval.owner_id, preapproval.agent_ref, preapproval.tool,
                )
                if existing is not None:
                    return _row(existing), False
                count = await conn.fetchval(
                    "SELECT count(*) FROM aura_tool_preapprovals "
                    "WHERE owner_id = $1 AND agent_ref = $2 AND revoked_at IS NULL",
                    preapproval.owner_id, preapproval.agent_ref,
                )
                if int(count) >= limit:
                    raise ConflictError("this agent already has the most pre-approved tools it may have",
                                        details={"limit": limit})
                await conn.execute(
                    f"INSERT INTO aura_tool_preapprovals ({_COLS}) VALUES ($1,$2,$3,$4,$5,$6,$7)",
                    preapproval.id, preapproval.owner_id, preapproval.agent_ref, preapproval.tool,
                    preapproval.approved_by, preapproval.approved_at, preapproval.revoked_at,
                )
        return preapproval, True

    async def revoke(self, owner_id: str, agent_ref: str, tool: str, *, at: datetime) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "UPDATE aura_tool_preapprovals SET revoked_at = $4 "
                "WHERE owner_id = $1 AND agent_ref = $2 AND tool = $3 AND revoked_at IS NULL",
                owner_id, agent_ref, tool, at,
            )
        return status.endswith(" 1")

    async def active(self, owner_id: str, agent_ref: str, tool: str) -> ToolPreapproval | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {_COLS} FROM aura_tool_preapprovals "
                "WHERE owner_id = $1 AND agent_ref = $2 AND tool = $3 AND revoked_at IS NULL",
                owner_id, agent_ref, tool,
            )
        return _row(row) if row is not None else None

    async def list_for_agent(self, owner_id: str, agent_ref: str, *, include_revoked: bool = False
                             ) -> list[ToolPreapproval]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_COLS} FROM aura_tool_preapprovals WHERE owner_id = $1 AND agent_ref = $2"
                + ("" if include_revoked else " AND revoked_at IS NULL")
                + " ORDER BY approved_at DESC, id DESC",
                owner_id, agent_ref,
            )
        return [_row(r) for r in rows]

    async def list_for_owner(self, owner_id: str) -> list[ToolPreapproval]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_COLS} FROM aura_tool_preapprovals WHERE owner_id = $1 "
                "ORDER BY approved_at DESC, id DESC", owner_id)
        return [_row(r) for r in rows]

    async def delete_all_for_owner(self, owner_id: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_tool_preapprovals WHERE owner_id = $1", owner_id)
        return int(status.rsplit(" ", 1)[-1])
