"""Postgres :class:`~aura_core.ports.sharing.SharedConversationStore` (SaaS P1-F1).

Table owned by Alembic revisions 0028 and 0059 (expiry and revocation); no DDL here.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..domain.errors import ConflictError
from ..domain.sharing import SharedConversation, SharedMessage
from .postgres_store import PostgresPool

__all__ = ["PostgresSharedConversationStore"]

_COLUMNS = "id, workspace_id, shared_by, source_id, title, messages, created_at, expires_at, revoked_at, revoked_reason"
_ACTIVE = "revoked_at IS NULL AND (expires_at IS NULL OR expires_at > {now})"


def _row(row: Any, *, with_messages: bool = True) -> SharedConversation:
    messages: tuple[SharedMessage, ...] = ()
    if with_messages:
        raw = row["messages"]
        data = json.loads(raw) if isinstance(raw, str) else raw
        messages = tuple(SharedMessage(m["role"], m["text"]) for m in data)
    return SharedConversation(
        id=row["id"], workspace_id=row["workspace_id"], shared_by=row["shared_by"],
        source_id=row["source_id"], title=row["title"], messages=messages, created_at=row["created_at"],
        expires_at=row["expires_at"], revoked_at=row["revoked_at"], revoked_reason=row["revoked_reason"],
    )


class PostgresSharedConversationStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    @staticmethod
    def _payload(c: SharedConversation) -> str:
        return json.dumps([{"role": m.role, "text": m.text} for m in c.messages])

    async def put(self, c: SharedConversation) -> SharedConversation:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"INSERT INTO aura_shared_conversations ({_COLUMNS}) VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7,$8,$9,$10) "
                "ON CONFLICT (workspace_id, shared_by, source_id) DO UPDATE SET title = EXCLUDED.title, "
                "messages = EXCLUDED.messages, created_at = EXCLUDED.created_at, expires_at = EXCLUDED.expires_at, "
                "revoked_at = EXCLUDED.revoked_at, revoked_reason = EXCLUDED.revoked_reason "
                f"RETURNING {_COLUMNS}",
                c.id, c.workspace_id, c.shared_by, c.source_id, c.title, self._payload(c), c.created_at,
                c.expires_at, c.revoked_at, c.revoked_reason,
            )
        return _row(row)

    async def share(self, c: SharedConversation, *, max_active: int, now: datetime) -> SharedConversation:
        """One transaction under a per-(workspace, member) advisory lock: two concurrent shares by the same
        member are serialised, so the capacity check and the write cannot interleave."""
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                                   f"share:{c.workspace_id}:{c.shared_by}")
                existing = await conn.fetchrow(
                    f"SELECT id, ({_ACTIVE.format(now='$4')}) AS active FROM aura_shared_conversations "
                    "WHERE workspace_id = $1 AND shared_by = $2 AND source_id = $3 FOR UPDATE",
                    c.workspace_id, c.shared_by, c.source_id, now,
                )
                if existing is None or not existing["active"]:
                    used = int(await conn.fetchval(
                        "SELECT count(*) FROM aura_shared_conversations WHERE workspace_id = $1 AND shared_by = $2 "
                        f"AND {_ACTIVE.format(now='$3')}", c.workspace_id, c.shared_by, now,
                    ))
                    if used >= max_active:
                        raise ConflictError(
                            f"you can share at most {max_active} chats with a team; unshare one first")
                row = await conn.fetchrow(
                    f"INSERT INTO aura_shared_conversations ({_COLUMNS}) VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7,$8,NULL,NULL) "
                    "ON CONFLICT (workspace_id, shared_by, source_id) DO UPDATE SET title = EXCLUDED.title, "
                    "messages = EXCLUDED.messages, created_at = EXCLUDED.created_at, expires_at = EXCLUDED.expires_at, "
                    "revoked_at = NULL, revoked_reason = NULL "
                    f"RETURNING {_COLUMNS}",
                    c.id, c.workspace_id, c.shared_by, c.source_id, c.title, self._payload(c), c.created_at, c.expires_at,
                )
        return _row(row)

    async def get(self, workspace_id: str, conversation_id: str, now: datetime | None = None) -> SharedConversation | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {_COLUMNS} FROM aura_shared_conversations WHERE workspace_id = $1 AND id = $2 "
                f"AND {_ACTIVE.format(now='COALESCE($3::timestamptz, now())')}",
                workspace_id, conversation_id, now,
            )
        return _row(row) if row is not None else None

    async def list(self, workspace_id: str, limit: int, now: datetime | None = None) -> list[SharedConversation]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, workspace_id, shared_by, source_id, title, NULL AS messages, created_at, "
                "expires_at, revoked_at, revoked_reason FROM aura_shared_conversations "
                f"WHERE workspace_id = $1 AND {_ACTIVE.format(now='COALESCE($3::timestamptz, now())')} "
                "ORDER BY created_at DESC, id LIMIT $2",
                workspace_id, limit, now,
            )
        return [_row(r, with_messages=False) for r in rows]

    async def find_source(self, workspace_id: str, shared_by: str, source_id: str) -> str | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT id FROM aura_shared_conversations WHERE workspace_id = $1 AND shared_by = $2 AND source_id = $3",
                workspace_id, shared_by, source_id,
            )

    async def count_by(self, workspace_id: str, shared_by: str, now: datetime | None = None) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            return int(await conn.fetchval(
                "SELECT count(*) FROM aura_shared_conversations WHERE workspace_id = $1 AND shared_by = $2 "
                f"AND {_ACTIVE.format(now='COALESCE($3::timestamptz, now())')}",
                workspace_id, shared_by, now,
            ))

    async def _revoke(self, where: str, args: tuple, reason: str, now: datetime) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "UPDATE aura_shared_conversations SET revoked_at = $1, revoked_reason = $2 "
                f"WHERE {where} AND {_ACTIVE.format(now='$1')}", now, reason, *args,
            )
        return int(status.rsplit(" ", 1)[-1])

    async def revoke(self, workspace_id: str, conversation_id: str, *, reason: str, now: datetime) -> bool:
        return await self._revoke("workspace_id = $3 AND id = $4", (workspace_id, conversation_id), reason, now) > 0

    async def revoke_by_sharer(self, shared_by: str, *, reason: str, now: datetime) -> int:
        return await self._revoke("shared_by = $3", (shared_by,), reason, now)

    async def revoke_in_workspace(self, workspace_id: str, *, reason: str, now: datetime) -> int:
        return await self._revoke("workspace_id = $3", (workspace_id,), reason, now)

    async def reinstate_revoked(self, *, reason: str, shared_by: str | None = None, workspace_id: str | None = None) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "UPDATE aura_shared_conversations SET revoked_at = NULL, revoked_reason = NULL "
                "WHERE revoked_reason = $1 AND ($2::text IS NULL OR shared_by = $2) "
                "AND ($3::text IS NULL OR workspace_id = $3)", reason, shared_by, workspace_id,
            )
        return int(status.rsplit(" ", 1)[-1])

    async def list_by_sharer(self, shared_by: str, *, limit: int, offset: int = 0) -> list[SharedConversation]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, workspace_id, shared_by, source_id, title, messages, created_at "
                "FROM aura_shared_conversations WHERE shared_by = $1 ORDER BY created_at, id "
                "LIMIT $2 OFFSET $3", shared_by, limit, offset,
            )
        return [_row(r) for r in rows]

    async def delete_by_sharer(self, shared_by: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_shared_conversations WHERE shared_by = $1", shared_by)
        return int(status.rsplit(" ", 1)[-1])

    async def delete(self, workspace_id: str, conversation_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM aura_shared_conversations WHERE workspace_id = $1 AND id = $2",
                workspace_id, conversation_id,
            )
        return status.rsplit(" ", 1)[-1] != "0"
