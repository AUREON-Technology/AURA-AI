"""In-memory :class:`~aura_core.ports.generated_documents.GeneratedDocumentStore` (ADR-074).

A real implementation, not a stand-in: it applies the same content checks and quota as the Postgres
adapter (both call ``domain.generated_documents``), and the contract test runs against both.
"""

from __future__ import annotations

from ..domain.errors import ConflictError
from ..domain.generated_documents import (
    DocumentCursor,
    DocumentLimits,
    GeneratedDocument,
    OwnerUsage,
    check_content,
    check_quota,
)

__all__ = ["InMemoryGeneratedDocumentStore"]


class InMemoryGeneratedDocumentStore:
    def __init__(self) -> None:
        self._rows: dict[str, tuple[GeneratedDocument, bytes]] = {}

    def _mine(self, owner_id: str) -> list[GeneratedDocument]:
        return [doc for doc, _ in self._rows.values() if doc.owner_id == owner_id]

    async def put(self, document: GeneratedDocument, data: bytes, limits: DocumentLimits) -> GeneratedDocument:
        check_content(document, data)
        if document.id in self._rows:
            raise ConflictError("a document with this id already exists", details={"reason": "id_taken"})
        check_quota(await self.usage(document.owner_id), document.size_bytes, limits)
        self._rows[document.id] = (document, bytes(data))
        return document

    async def get(self, owner_id: str, document_id: str) -> GeneratedDocument | None:
        row = self._rows.get(document_id)
        return row[0] if row is not None and row[0].owner_id == owner_id else None

    async def read(self, owner_id: str, document_id: str) -> tuple[GeneratedDocument, bytes] | None:
        row = self._rows.get(document_id)
        return row if row is not None and row[0].owner_id == owner_id else None

    async def list(
        self, owner_id: str, limit: int, before: DocumentCursor | None = None
    ) -> list[GeneratedDocument]:
        rows = sorted(self._mine(owner_id), key=lambda d: (d.created_at, d.id), reverse=True)
        if before is not None:
            rows = [d for d in rows if (d.created_at, d.id) < before]
        return rows[: max(0, limit)]

    async def delete(self, owner_id: str, document_id: str) -> bool:
        if await self.get(owner_id, document_id) is None:
            return False
        del self._rows[document_id]
        return True

    async def usage(self, owner_id: str) -> OwnerUsage:
        mine = self._mine(owner_id)
        return OwnerUsage(documents=len(mine), total_bytes=sum(d.size_bytes for d in mine))

    async def delete_all_for_owner(self, owner_id: str) -> int:
        doomed = [doc.id for doc in self._mine(owner_id)]
        for document_id in doomed:
            del self._rows[document_id]
        return len(doomed)
