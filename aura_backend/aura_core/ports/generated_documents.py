"""Storage for documents the agent wrote and the person keeps (ADR-074). Stdlib only (ADR-001).

Every method takes ``owner_id``: another person's document is "not found" here, never an error
about permission, and no method can be called without saying whose library it reads.
"""

from __future__ import annotations

from typing import Protocol

from ..domain.generated_documents import DocumentCursor, DocumentLimits, GeneratedDocument, OwnerUsage

__all__ = ["GeneratedDocumentStore"]


class GeneratedDocumentStore(Protocol):
    async def put(self, document: GeneratedDocument, data: bytes, limits: DocumentLimits) -> GeneratedDocument:
        """Store the document and its bytes, or raise and store nothing:
        ``ValidationError`` when the bytes are not what the record says,
        ``GeneratedDocumentQuotaError`` when a limit in ``limits`` would pass (checked atomically with
        the insert), ``ConflictError`` when the id is taken."""
        ...

    async def get(self, owner_id: str, document_id: str) -> GeneratedDocument | None:
        """The record without its bytes."""
        ...

    async def read(self, owner_id: str, document_id: str) -> tuple[GeneratedDocument, bytes] | None: ...

    async def list(
        self, owner_id: str, limit: int, before: DocumentCursor | None = None
    ) -> list[GeneratedDocument]:
        """Newest first, without bytes. ``before`` resumes after that ``(created_at, id)``."""
        ...

    async def delete(self, owner_id: str, document_id: str) -> bool: ...

    async def usage(self, owner_id: str) -> OwnerUsage: ...

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Every document this person has (account erasure). Returns how many."""
        ...
