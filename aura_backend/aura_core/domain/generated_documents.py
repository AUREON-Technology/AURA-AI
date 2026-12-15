"""A document the agent wrote and the person keeps (ADR-074). Stdlib only (ADR-001).

The library holds files an agent produced for one person: PDFs first. Everything here is the rule
that does not depend on where the bytes live, so the in-memory and the Postgres adapter apply the
same quota and the same content checks.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from .errors import ConflictError, ValidationError

__all__ = [
    "DEFAULT_MAX_DOCUMENTS",
    "DEFAULT_MAX_DOCUMENT_BYTES",
    "DEFAULT_MAX_TOTAL_BYTES",
    "DocumentCursor",
    "DocumentLimits",
    "GeneratedDocument",
    "GeneratedDocumentQuotaError",
    "MAX_TITLE_CHARS",
    "MEDIA_TYPES",
    "OwnerUsage",
    "PDF_MEDIA_TYPE",
    "SOURCE_KINDS",
    "check_content",
    "check_quota",
    "new_document_id",
]

PDF_MEDIA_TYPE = "application/pdf"
#: What the library accepts. One entry today; the column is not PDF-specific.
MEDIA_TYPES = frozenset({PDF_MEDIA_TYPE})
#: Where a document came from: a chat turn or a project task.
SOURCE_KINDS = frozenset({"chat", "task"})
MAX_TITLE_CHARS = 200

#: Proposed defaults (ADR-074 section 4); the owner sets the real figures.
DEFAULT_MAX_DOCUMENT_BYTES = 10_000_000
DEFAULT_MAX_DOCUMENTS = 100
DEFAULT_MAX_TOTAL_BYTES = 200_000_000

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
_ID = re.compile(r"^doc_[0-9a-f]{24}$")
_PDF_MAGIC = b"%PDF-"


def new_document_id() -> str:
    return "doc_" + secrets.token_hex(12)


class GeneratedDocumentQuotaError(ConflictError):
    """409: storing this would pass a limit. ``details["limit"]`` says which and ``details["max"]``
    what it is; nothing was stored."""

    kind = "generated_document_quota"


@dataclass(frozen=True, slots=True)
class GeneratedDocument:
    """What a listing shows. The bytes are fetched separately, and the title is the only free text."""

    id: str
    owner_id: str
    title: str
    media_type: str
    language: str
    page_count: int
    #: The plaintext size in bytes (the stored value is larger once sealed).
    size_bytes: int
    #: ``chat`` or ``task``, and the turn or task id it came from.
    source_kind: str
    source_id: str
    created_at: datetime

    def __post_init__(self) -> None:
        if not _ID.match(self.id):
            raise ValidationError("a document id is doc_ and 24 hex characters")
        if not self.owner_id:
            raise ValidationError("a document needs an owner")
        title = self.title
        if not title.strip() or len(title) > MAX_TITLE_CHARS or "\x00" in title:
            raise ValidationError(f"a document title is 1 to {MAX_TITLE_CHARS} characters, without NUL")
        if self.media_type not in MEDIA_TYPES:
            raise ValidationError("this media type is not supported", details={"media_type": self.media_type})
        if not _LANGUAGE.match(self.language):
            raise ValidationError("a document language is a lower-case ISO 639 code such as ar or en")
        if self.page_count < 1:
            raise ValidationError("a document has at least one page")
        if self.size_bytes < 1:
            raise ValidationError("a document is not empty")
        if self.source_kind not in SOURCE_KINDS:
            raise ValidationError("a document comes from a chat turn or a task", details={"source_kind": self.source_kind})
        if len(self.source_id) > 200 or "\x00" in self.source_id:
            raise ValidationError("a document source id is at most 200 characters, without NUL")


#: Where a listing resumes: the ``(created_at, id)`` of the last row seen. Newest first.
DocumentCursor = tuple[datetime, str]


@dataclass(frozen=True, slots=True)
class OwnerUsage:
    documents: int
    total_bytes: int


@dataclass(frozen=True, slots=True)
class DocumentLimits:
    max_document_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES
    max_documents: int = DEFAULT_MAX_DOCUMENTS
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES

    def __post_init__(self) -> None:
        if min(self.max_document_bytes, self.max_documents, self.max_total_bytes) < 1:
            raise ValidationError("document limits are positive")


def check_content(document: GeneratedDocument, data: bytes) -> None:
    """The bytes are what the record says they are. Refuses before anything is stored."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValidationError("a document is not empty")
    if len(data) != document.size_bytes:
        raise ValidationError(
            "the document's recorded size does not match its content",
            details={"recorded": document.size_bytes, "actual": len(data)},
        )
    if document.media_type == PDF_MEDIA_TYPE and bytes(data[:5]) != _PDF_MAGIC:
        raise ValidationError("the content is not a PDF")


def check_quota(usage: OwnerUsage, size_bytes: int, limits: DocumentLimits) -> None:
    """Raise :class:`GeneratedDocumentQuotaError` when adding ``size_bytes`` would pass a limit.
    Shared by every adapter so the rule is one rule."""
    if size_bytes > limits.max_document_bytes:
        raise GeneratedDocumentQuotaError(
            "this document is larger than one document may be",
            details={"limit": "document_bytes", "max": limits.max_document_bytes, "size": size_bytes},
        )
    if usage.documents + 1 > limits.max_documents:
        raise GeneratedDocumentQuotaError(
            "the document library is full; delete a document to make room",
            details={"limit": "documents", "max": limits.max_documents},
        )
    if usage.total_bytes + size_bytes > limits.max_total_bytes:
        raise GeneratedDocumentQuotaError(
            "this document would take the library past its size limit; delete a document to make room",
            details={"limit": "total_bytes", "max": limits.max_total_bytes, "used": usage.total_bytes},
        )
