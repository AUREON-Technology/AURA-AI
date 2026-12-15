"""Postgres :class:`~aura_core.ports.generated_documents.GeneratedDocumentStore` (ADR-074).

Table owned by Alembic revision 0051; no DDL here, and no other module names the table.

``title`` and ``content`` are sealed with ``FieldCipher`` (ADR-073's envelope) and bound to
``owner:id``, so a ciphertext moved to another row or another person's id fails authentication
instead of being served. The columns a query filters or sorts on stay clear.

A listing never selects ``content``: only :meth:`read` does, for one row.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.errors import ConflictError
from ..domain.generated_documents import (
    DocumentCursor,
    DocumentLimits,
    GeneratedDocument,
    OwnerUsage,
    check_content,
    check_quota,
)
from .field_crypto import FieldCipher
from .postgres_store import PostgresPool

__all__ = ["PostgresGeneratedDocumentStore"]

_META = "id, owner_id, title, media_type, language, page_count, size_bytes, source_kind, source_id, created_at"


def encryption_context(owner_id: str, document_id: str, field: str) -> str:
    return f"gendoc:{owner_id}:{document_id}:{field}"


class PostgresGeneratedDocumentStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None, cipher: FieldCipher | None = None) -> None:
        self._pool = pool or PostgresPool(url)
        self._cipher = cipher or FieldCipher.disabled()

    def _document(self, row: Any) -> GeneratedDocument:
        return GeneratedDocument(
            id=row["id"], owner_id=row["owner_id"],
            title=self._cipher.decrypt(row["title"], context=encryption_context(row["owner_id"], row["id"], "title")),
            media_type=row["media_type"], language=row["language"], page_count=row["page_count"],
            size_bytes=row["size_bytes"], source_kind=row["source_kind"], source_id=row["source_id"],
            created_at=row["created_at"],
        )

    async def put(self, document: GeneratedDocument, data: bytes, limits: DocumentLimits) -> GeneratedDocument:
        from asyncpg.exceptions import UniqueViolationError

        check_content(document, data)
        title = self._cipher.encrypt(document.title, context=encryption_context(document.owner_id, document.id, "title"))
        content = self._cipher.encrypt_bytes(
            bytes(data), context=encryption_context(document.owner_id, document.id, "content"))
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                # One create at a time per person, so two concurrent ones cannot both slip under a limit.
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", f"gendoc:{document.owner_id}")
                used = await conn.fetchrow(
                    "SELECT count(*) AS documents, COALESCE(sum(size_bytes), 0)::bigint AS total "
                    "FROM aura_generated_documents WHERE owner_id = $1", document.owner_id,
                )
                check_quota(OwnerUsage(int(used["documents"]), int(used["total"])), document.size_bytes, limits)
                try:
                    await conn.execute(
                        f"INSERT INTO aura_generated_documents ({_META}, content) "
                        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
                        document.id, document.owner_id, title, document.media_type, document.language,
                        document.page_count, document.size_bytes, document.source_kind, document.source_id,
                        document.created_at, content,
                    )
                except UniqueViolationError as exc:
                    raise ConflictError(
                        "a document with this id already exists", details={"reason": "id_taken"}
                    ) from exc
        return document

    async def get(self, owner_id: str, document_id: str) -> GeneratedDocument | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {_META} FROM aura_generated_documents WHERE owner_id = $1 AND id = $2",
                owner_id, document_id,
            )
        return self._document(row) if row is not None else None

    async def read(self, owner_id: str, document_id: str) -> tuple[GeneratedDocument, bytes] | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {_META}, content FROM aura_generated_documents WHERE owner_id = $1 AND id = $2",
                owner_id, document_id,
            )
        if row is None:
            return None
        data = self._cipher.decrypt_bytes(
            bytes(row["content"]), context=encryption_context(row["owner_id"], row["id"], "content"))
        return self._document(row), data

    async def list(
        self, owner_id: str, limit: int, before: DocumentCursor | None = None
    ) -> list[GeneratedDocument]:
        if limit < 1:
            return []
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            if before is None:
                rows = await conn.fetch(
                    f"SELECT {_META} FROM aura_generated_documents WHERE owner_id = $1 "
                    "ORDER BY created_at DESC, id DESC LIMIT $2",
                    owner_id, limit,
                )
            else:
                created_at: datetime = before[0]
                rows = await conn.fetch(
                    f"SELECT {_META} FROM aura_generated_documents WHERE owner_id = $1 "
                    "AND (created_at, id) < ($2, $3) ORDER BY created_at DESC, id DESC LIMIT $4",
                    owner_id, created_at, before[1], limit,
                )
        return [self._document(r) for r in rows]

    async def delete(self, owner_id: str, document_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM aura_generated_documents WHERE owner_id = $1 AND id = $2", owner_id, document_id,
            )
        return status.rsplit(" ", 1)[-1] != "0"

    async def usage(self, owner_id: str) -> OwnerUsage:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT count(*) AS documents, COALESCE(sum(size_bytes), 0)::bigint AS total "
                "FROM aura_generated_documents WHERE owner_id = $1", owner_id,
            )
        return OwnerUsage(documents=int(row["documents"]), total_bytes=int(row["total"]))

    async def delete_all_for_owner(self, owner_id: str) -> int:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_generated_documents WHERE owner_id = $1", owner_id)
        return int(status.rsplit(" ", 1)[-1])
