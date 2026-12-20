"""Storage for documents the agent wrote and the person keeps (ADR-074). Stdlib only (ADR-001).

Every method takes ``owner_id``: another person's document is "not found" here, never an error
about permission, and no method can be called without saying whose library it reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ..domain.generated_documents import DocumentCursor, DocumentLimits, GeneratedDocument, OwnerUsage

__all__ = ["FileReport", "GeneratedDocumentStore"]


@dataclass(frozen=True, slots=True)
class FileReport:
    """A person reporting a made file, or a safety refusal recorded for the console (ADR-084)."""

    id: str
    owner_id: str
    document_id: str
    #: ``report`` (the owner reported a file) or ``refusal`` (a safety check stopped a request).
    kind: str
    reason: str
    created_at: datetime


class GeneratedDocumentStore(Protocol):
    async def put(
        self, document: GeneratedDocument, data: bytes, limits: DocumentLimits, preview: bytes | None = None,
    ) -> GeneratedDocument:
        """Store the document, its bytes and its optional PNG preview, or raise and store nothing:
        ``ValidationError`` when the bytes are not what the record says,
        ``GeneratedDocumentQuotaError`` when a limit in ``limits`` would pass (checked atomically with
        the insert), ``ConflictError`` when the id is taken."""
        ...

    async def get(self, owner_id: str, document_id: str) -> GeneratedDocument | None:
        """The record without its bytes."""
        ...

    async def read(self, owner_id: str, document_id: str) -> tuple[GeneratedDocument, bytes] | None: ...

    async def read_preview(self, owner_id: str, document_id: str) -> bytes | None:
        """The PNG preview, or ``None`` when the file has none or is not this person's."""
        ...

    async def list(
        self, owner_id: str, limit: int, before: DocumentCursor | None = None,
        kinds: frozenset[str] | None = None,
    ) -> list[GeneratedDocument]:
        """Newest first, without bytes. ``before`` resumes after that ``(created_at, id)``;
        ``kinds`` keeps only those kinds."""
        ...

    async def delete(self, owner_id: str, document_id: str) -> bool: ...

    async def usage(self, owner_id: str) -> OwnerUsage: ...

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Every document this person has (account erasure), and their reports. Returns how many
        documents."""
        ...

    async def purge_expired(self, now: datetime, limit: int = 500) -> int:
        """Delete up to ``limit`` files whose ``expires_at`` has passed. Returns how many."""
        ...

    async def count_since(self, since: datetime) -> dict[str, int]:
        """Files made at or after ``since``, by kind, everyone's (the console's month figures)."""
        ...

    async def total_bytes(self) -> int:
        """Every person's files together, for the console's storage figure."""
        ...

    async def add_report(self, report: FileReport) -> None: ...

    async def list_reports(self, limit: int = 50) -> list[FileReport]:
        """Newest first, across everyone (super admin only)."""
        ...
