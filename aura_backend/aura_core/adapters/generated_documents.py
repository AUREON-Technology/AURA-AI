"""In-memory :class:`~aura_core.ports.generated_documents.GeneratedDocumentStore` (ADR-074).

A real implementation, not a stand-in: it applies the same content checks and quota as the Postgres
adapter (both call ``domain.generated_documents``), and the contract test runs against both.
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
    check_preview,
    check_quota,
)
from ..ports.generated_documents import FileReport

__all__ = ["InMemoryGeneratedDocumentStore"]


class InMemoryGeneratedDocumentStore:
    def __init__(self, clock: Any = None) -> None:
        #: With a clock, expired files read as gone, as in Postgres, before the daily purge removes them.
        self._clock = clock
        self._rows: dict[str, tuple[GeneratedDocument, bytes]] = {}
        self._previews: dict[str, bytes] = {}
        self._reports: list[FileReport] = []

    def _live(self, doc: GeneratedDocument) -> bool:
        if doc.expires_at is None or self._clock is None:
            return True
        return doc.expires_at > self._clock.now()

    def _mine(self, owner_id: str) -> list[GeneratedDocument]:
        return [doc for doc, _ in self._rows.values() if doc.owner_id == owner_id and self._live(doc)]

    async def put(
        self, document: GeneratedDocument, data: bytes, limits: DocumentLimits, preview: bytes | None = None,
    ) -> GeneratedDocument:
        check_content(document, data)
        check_preview(preview)
        if document.id in self._rows:
            raise ConflictError("a document with this id already exists", details={"reason": "id_taken"})
        check_quota(await self.usage(document.owner_id), document.size_bytes, limits)
        if (preview is not None) != document.has_preview:
            from dataclasses import replace
            document = replace(document, has_preview=preview is not None)
        self._rows[document.id] = (document, bytes(data))
        if preview is not None:
            self._previews[document.id] = bytes(preview)
        return document

    async def read_preview(self, owner_id: str, document_id: str) -> bytes | None:
        if await self.get(owner_id, document_id) is None:
            return None
        return self._previews.get(document_id)

    async def get(self, owner_id: str, document_id: str) -> GeneratedDocument | None:
        row = self._rows.get(document_id)
        return row[0] if row is not None and row[0].owner_id == owner_id and self._live(row[0]) else None

    async def read(self, owner_id: str, document_id: str) -> tuple[GeneratedDocument, bytes] | None:
        row = self._rows.get(document_id)
        return row if row is not None and row[0].owner_id == owner_id and self._live(row[0]) else None

    async def list(
        self, owner_id: str, limit: int, before: DocumentCursor | None = None,
        kinds: frozenset[str] | None = None,
    ) -> list[GeneratedDocument]:
        rows = sorted(self._mine(owner_id), key=lambda d: (d.created_at, d.id), reverse=True)
        if kinds:
            rows = [d for d in rows if d.kind in kinds]
        if before is not None:
            rows = [d for d in rows if (d.created_at, d.id) < before]
        return rows[: max(0, limit)]

    async def delete(self, owner_id: str, document_id: str) -> bool:
        row = self._rows.get(document_id)
        if row is None or row[0].owner_id != owner_id:
            return False
        del self._rows[document_id]
        self._previews.pop(document_id, None)
        return True

    async def usage(self, owner_id: str) -> OwnerUsage:
        mine = self._mine(owner_id)
        return OwnerUsage(documents=len(mine), total_bytes=sum(d.size_bytes for d in mine))

    async def delete_all_for_owner(self, owner_id: str) -> int:
        doomed = [doc.id for doc, _ in self._rows.values() if doc.owner_id == owner_id]
        for document_id in doomed:
            del self._rows[document_id]
            self._previews.pop(document_id, None)
        self._reports = [r for r in self._reports if r.owner_id != owner_id]
        return len(doomed)

    async def purge_expired(self, now: datetime, limit: int = 500) -> int:
        doomed = [doc.id for doc, _ in self._rows.values()
                  if doc.expires_at is not None and doc.expires_at <= now][:limit]
        for document_id in doomed:
            del self._rows[document_id]
            self._previews.pop(document_id, None)
        return len(doomed)

    async def count_since(self, since: datetime) -> dict[str, int]:
        counts: dict[str, int] = {}
        for doc, _ in self._rows.values():
            if doc.created_at >= since:
                counts[doc.kind] = counts.get(doc.kind, 0) + 1
        return counts

    async def total_bytes(self) -> int:
        return sum(doc.size_bytes for doc, _ in self._rows.values())

    async def add_report(self, report: FileReport) -> None:
        self._reports.append(report)

    async def list_reports(self, limit: int = 50) -> list[FileReport]:
        return sorted(self._reports, key=lambda r: (r.created_at, r.id), reverse=True)[: max(0, limit)]
