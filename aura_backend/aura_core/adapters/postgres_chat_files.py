"""Postgres :class:`~aura_core.ports.chat_files.ChatFileStore` (ADR-082).

Reads and writes ``aura_chat_files``, which Alembic revisions 0063 and 0076 create; the adapter issues no
DDL (one schema authority, CB-20). Shares the container's ``PostgresPool``.

Every statement carries the owner and the chat. The per-chat limit is checked inside the insert's
transaction, under an advisory lock keyed on the owner and chat, so two uploads racing for the
last place serialise and only one wins.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from ..domain.chat_files import ChatFile, ChatFileLimit
from .postgres_store import PostgresPool

__all__ = ["PostgresChatFileStore"]

_COLUMNS = (
    "id, owner_id, session_id, name, kind, size_bytes, status, text, notes, "
    "knowledge_document_id, created_at, storage_workspace, state, details"
)
_LIST = (
    f"SELECT {_COLUMNS} FROM aura_chat_files WHERE owner_id = $1 AND session_id = $2 "
    "ORDER BY created_at, id"
)
_GET = f"SELECT {_COLUMNS} FROM aura_chat_files WHERE owner_id = $1 AND session_id = $2 AND id = $3"
_COUNT = "SELECT count(*) FROM aura_chat_files WHERE owner_id = $1 AND session_id = $2"
_LOCK = "SELECT pg_advisory_xact_lock(hashtext($1))"
_INSERT = (
    "INSERT INTO aura_chat_files (id, owner_id, session_id, name, kind, size_bytes, status, text, "
    "notes, storage_workspace, state, details, created_at) "
    "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10, $11, $12::jsonb, now()) "
    f"RETURNING {_COLUMNS}"
)
_DELETE = (
    "DELETE FROM aura_chat_files WHERE owner_id = $1 AND session_id = $2 AND id = $3 "
    f"RETURNING {_COLUMNS}"
)
_DELETE_SESSION = (
    f"DELETE FROM aura_chat_files WHERE owner_id = $1 AND session_id = $2 RETURNING {_COLUMNS}"
)
_DELETE_OWNER = "DELETE FROM aura_chat_files WHERE owner_id = $1"
_FINISH = (
    "UPDATE aura_chat_files SET kind = $4, status = $5, text = $6, notes = $7::jsonb, state = $8, details = $9::jsonb "
    f"WHERE owner_id = $1 AND session_id = $2 AND id = $3 AND state = 'reading' RETURNING {_COLUMNS}"
)
_SET_DOC = (
    "UPDATE aura_chat_files SET knowledge_document_id = $4 "
    f"WHERE owner_id = $1 AND session_id = $2 AND id = $3 RETURNING {_COLUMNS}"
)


def _row(row: Any) -> ChatFile:
    notes = row["notes"]
    if isinstance(notes, str):
        notes = json.loads(notes)
    details = row["details"]
    if isinstance(details, str):
        details = json.loads(details)
    return ChatFile(
        id=str(row["id"]),
        owner_id=row["owner_id"],
        session_id=row["session_id"],
        name=row["name"],
        kind=row["kind"],
        bytes=int(row["size_bytes"]),
        status=row["status"],
        text=row["text"],
        notes=tuple(notes or ()),
        knowledge_document_id=row["knowledge_document_id"],
        created_at=row["created_at"],
        storage_workspace=row["storage_workspace"],
        state=row["state"],
        details=dict(details or {}),
    )


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        return None


def _count(status: str) -> int:
    return int(str(status).rsplit(" ", 1)[-1] or 0)


class PostgresChatFileStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def _conn(self) -> Any:
        return await self._pool._get_pool()

    async def add(self, file: ChatFile, *, limit: int) -> ChatFile:
        pool = await self._conn()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(_LOCK, f"chat-files:{file.owner_id}:{file.session_id}")
                if await conn.fetchval(_COUNT, file.owner_id, file.session_id) >= limit:
                    raise ChatFileLimit(limit)
                row = await conn.fetchrow(
                    _INSERT, uuid.UUID(file.id), file.owner_id, file.session_id, file.name, file.kind,
                    int(file.bytes), file.status, file.text, json.dumps(list(file.notes)), file.storage_workspace,
                    file.state, json.dumps(dict(file.details)),
                )
        return _row(row)

    async def list_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        pool = await self._conn()
        async with pool.acquire() as conn:
            return [_row(r) for r in await conn.fetch(_LIST, owner_id, session_id)]

    async def get(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        ident = _uuid(file_id)
        if ident is None:
            return None
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_GET, owner_id, session_id, ident)
        return _row(row) if row is not None else None

    async def delete(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        ident = _uuid(file_id)
        if ident is None:
            return None
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_DELETE, owner_id, session_id, ident)
        return _row(row) if row is not None else None

    async def delete_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        pool = await self._conn()
        async with pool.acquire() as conn:
            return [_row(r) for r in await conn.fetch(_DELETE_SESSION, owner_id, session_id)]

    async def delete_for_owner(self, owner_id: str) -> int:
        pool = await self._conn()
        async with pool.acquire() as conn:
            return _count(await conn.execute(_DELETE_OWNER, owner_id))

    async def finish_reading(self, file: ChatFile) -> ChatFile | None:
        ident = _uuid(file.id)
        if ident is None:
            return None
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                _FINISH, file.owner_id, file.session_id, ident, file.kind, file.status, file.text,
                json.dumps(list(file.notes)), file.state, json.dumps(dict(file.details)),
            )
        return _row(row) if row is not None else None

    async def set_knowledge_document(
        self, owner_id: str, session_id: str, file_id: str, document_id: str | None,
    ) -> ChatFile | None:
        ident = _uuid(file_id)
        if ident is None:
            return None
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_SET_DOC, owner_id, session_id, ident, document_id)
        return _row(row) if row is not None else None
