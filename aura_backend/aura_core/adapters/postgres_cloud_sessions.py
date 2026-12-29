"""Postgres ``CloudSessionStore`` (``aura_cloud_sessions``, migration 0048). Issues no DDL (CB-20).

Every statement filters on ``owner_id``. The one-open-session-per-repository rule is the table's
partial unique index: ``create_or_get`` inserts with ``ON CONFLICT DO NOTHING`` and reads the winner,
so concurrent creates from any number of workers end with one row.

The payload (title, text, output, events) is sealed with the ``FieldCipher`` and bound to
``cloud_session:<owner>:<session id>``, so a payload copied into another row fails authentication.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from ..domain.cloud_sessions import CloudSession, CloudSessionPayload, CloudSessionRef, require_status
from ..domain.errors import DependencyUnavailableError
from .postgres_store import PostgresPool

__all__ = ["PostgresCloudSessionStore"]


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _context(owner_id: str, session_id: str) -> str:
    return f"cloud_session:{owner_id}:{session_id}"


class PostgresCloudSessionStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None, cipher: Any = None) -> None:
        self._pool = pool or PostgresPool(url)
        if cipher is None:
            from .field_crypto import FieldCipher

            cipher = FieldCipher.disabled()
        self._cipher = cipher

    async def _conn_pool(self) -> Any:
        try:
            return await self._pool._get_pool()
        except Exception as exc:  # noqa: BLE001
            raise DependencyUnavailableError(f"cloud session store unavailable: {exc}", dependency="postgres") from exc

    @staticmethod
    def encryption_context(owner_id: str, session_id: str) -> str:
        """What binds a sealed payload to its row; ``scripts/reencrypt_fields.py`` needs it too."""
        return _context(owner_id, session_id)

    def _seal(self, owner_id: str, session_id: str, payload: CloudSessionPayload) -> str:
        sealed = self._cipher.encrypt_mapping(payload.validated().as_mapping(), context=_context(owner_id, session_id))
        return json.dumps(sealed)

    def _row(self, r: Mapping[str, Any]) -> CloudSession:
        raw = r["payload"]
        stored = json.loads(raw) if isinstance(raw, str) else raw
        payload = CloudSessionPayload.from_mapping(
            self._cipher.decrypt_mapping(stored, context=_context(r["owner_id"], r["session_id"])))
        return CloudSession(
            session_id=r["session_id"], owner_id=r["owner_id"], repo=r["repo"], status=r["status"],
            created_at=_utc(r["created_at"]), updated_at=_utc(r["updated_at"]),
            last_activity_at=_utc(r["last_activity_at"]), archived_at=_utc(r["archived_at"]), payload=payload,
        )

    async def create_or_get(self, session: CloudSession) -> tuple[CloudSession, bool]:
        require_status(session.status)
        sealed = self._seal(session.owner_id, session.session_id, session.payload)
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            inserted = await conn.fetchrow(
                "INSERT INTO aura_cloud_sessions (owner_id, session_id, repo, status, payload, created_at, "
                "updated_at, last_activity_at, archived_at) VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, $9) "
                "ON CONFLICT DO NOTHING RETURNING *",
                session.owner_id, session.session_id, session.repo, session.status, sealed,
                session.created_at, session.updated_at, session.last_activity_at, session.archived_at,
            )
            if inserted is not None:
                return self._row(inserted), True
            existing = await conn.fetchrow(
                "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND lower(repo) = lower($2) "
                "AND archived_at IS NULL", session.owner_id, session.repo)
            if existing is None:  # a same-id retry of an archived row: the primary key, not the slot
                existing = await conn.fetchrow(
                    "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND session_id = $2",
                    session.owner_id, session.session_id)
        if existing is None:  # pragma: no cover -- raced with a delete
            raise DependencyUnavailableError("cloud session vanished during create", dependency="postgres")
        return self._row(existing), False

    async def get(self, owner_id: str, session_id: str) -> CloudSession | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow(
                "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND session_id = $2", owner_id, session_id)
        return self._row(r) if r is not None else None

    async def list(self, owner_id: str, *, include_archived: bool = False, limit: int = 100) -> Sequence[CloudSession]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND ($2 OR archived_at IS NULL) "
                "ORDER BY last_activity_at DESC LIMIT $3", owner_id, include_archived, limit)
        return [self._row(r) for r in rows]

    async def update(
        self, owner_id: str, session_id: str, *, at: datetime, status: str | None = None,
        payload: CloudSessionPayload | None = None, if_updated_at: datetime | None = None,
    ) -> CloudSession | None:
        if status is not None:
            require_status(status)
        sealed = self._seal(owner_id, session_id, payload) if payload is not None else None
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow(
                "UPDATE aura_cloud_sessions SET status = COALESCE($3, status), payload = COALESCE($4::jsonb, payload), "
                "updated_at = $5, last_activity_at = $5 WHERE owner_id = $1 AND session_id = $2 "
                "AND ($6::timestamptz IS NULL OR updated_at = $6) RETURNING *",
                owner_id, session_id, status, sealed, at, if_updated_at)
        return self._row(r) if r is not None else None

    async def edit_payload(
        self, owner_id: str, session_id: str, edit: Callable[[CloudSessionPayload], CloudSessionPayload], *,
        at: datetime,
    ) -> CloudSession | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            # The row lock is what makes this safe across workers: a second editor waits here and then
            # reads what the first one wrote.
            found = await conn.fetchrow(
                "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND session_id = $2 FOR UPDATE",
                owner_id, session_id)
            if found is None:
                return None
            sealed = self._seal(owner_id, session_id, edit(self._row(found).payload))
            r = await conn.fetchrow(
                "UPDATE aura_cloud_sessions SET payload = $3::jsonb, updated_at = $4, last_activity_at = $4 "
                "WHERE owner_id = $1 AND session_id = $2 RETURNING *", owner_id, session_id, sealed, at)
        return self._row(r) if r is not None else None

    async def archive(self, owner_id: str, session_id: str, at: datetime) -> CloudSession | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE aura_cloud_sessions SET archived_at = $3, updated_at = $3 "
                "WHERE owner_id = $1 AND session_id = $2 AND archived_at IS NULL", owner_id, session_id, at)
            r = await conn.fetchrow(
                "SELECT * FROM aura_cloud_sessions WHERE owner_id = $1 AND session_id = $2", owner_id, session_id)
        return self._row(r) if r is not None else None

    async def delete(self, owner_id: str, session_id: str) -> bool:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            result = await conn.execute(
                "DELETE FROM aura_cloud_sessions WHERE owner_id = $1 AND session_id = $2", owner_id, session_id)
        return result.endswith(" 1")

    async def list_refs(
        self, *, owner_id: str | None = None, session_id: str | None = None,
        inactive_before: datetime | None = None, limit: int = 100,
    ) -> Sequence[CloudSessionRef]:
        # No payload column is selected, so nothing is decrypted: a row whose key is lost is still found.
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT owner_id, session_id, repo, last_activity_at, archived_at FROM aura_cloud_sessions "
                "WHERE ($1::text IS NULL OR owner_id = $1) AND ($2::text IS NULL OR session_id = $2) "
                "AND ($3::timestamptz IS NULL OR last_activity_at <= $3) "
                "ORDER BY last_activity_at, session_id LIMIT $4", owner_id, session_id, inactive_before, limit)
        return [CloudSessionRef(r["session_id"], r["owner_id"], r["repo"], _utc(r["last_activity_at"]),
                                _utc(r["archived_at"])) for r in rows]
