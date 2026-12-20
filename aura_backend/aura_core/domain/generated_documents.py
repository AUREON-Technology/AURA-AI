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
    "DOCX_MEDIA_TYPE",
    "DocumentCursor",
    "DocumentLimits",
    "FILE_KINDS",
    "GeneratedDocument",
    "GeneratedDocumentQuotaError",
    "MAX_TITLE_CHARS",
    "MEDIA_TYPES",
    "OwnerUsage",
    "PDF_MEDIA_TYPE",
    "CSV_MEDIA_TYPE",
    "JPEG_MEDIA_TYPE",
    "MARKDOWN_MEDIA_TYPE",
    "MAX_PREVIEW_BYTES",
    "MP4_MEDIA_TYPE",
    "PNG_MEDIA_TYPE",
    "SOURCE_KINDS",
    "WEBP_MEDIA_TYPE",
    "XLSX_MEDIA_TYPE",
    "check_preview",
    "check_content",
    "check_quota",
    "file_extension",
    "file_name",
    "kind_for",
    "new_document_id",
    "preview_allowed",
]

PDF_MEDIA_TYPE = "application/pdf"
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MARKDOWN_MEDIA_TYPE = "text/markdown"
CSV_MEDIA_TYPE = "text/csv"
PNG_MEDIA_TYPE = "image/png"
JPEG_MEDIA_TYPE = "image/jpeg"
WEBP_MEDIA_TYPE = "image/webp"
MP4_MEDIA_TYPE = "video/mp4"

#: What the library accepts (ADR-074, widened by ADR-084), with the file extension each is saved as.
_EXTENSIONS: dict[str, str] = {
    PDF_MEDIA_TYPE: "pdf",
    DOCX_MEDIA_TYPE: "docx",
    XLSX_MEDIA_TYPE: "xlsx",
    MARKDOWN_MEDIA_TYPE: "md",
    CSV_MEDIA_TYPE: "csv",
    PNG_MEDIA_TYPE: "png",
    JPEG_MEDIA_TYPE: "jpg",
    WEBP_MEDIA_TYPE: "webp",
    MP4_MEDIA_TYPE: "mp4",
}
MEDIA_TYPES = frozenset(_EXTENSIONS)

#: What a made file is, for the person (ADR-084): the card it gets and the filter it falls under.
FILE_KINDS = frozenset({"document", "sheet", "text", "chart", "image", "video"})
_DEFAULT_KIND = {
    PDF_MEDIA_TYPE: "document", DOCX_MEDIA_TYPE: "document", XLSX_MEDIA_TYPE: "sheet",
    CSV_MEDIA_TYPE: "sheet", MARKDOWN_MEDIA_TYPE: "text", PNG_MEDIA_TYPE: "image",
    JPEG_MEDIA_TYPE: "image", WEBP_MEDIA_TYPE: "image", MP4_MEDIA_TYPE: "video",
}
#: Which kinds a media type may be recorded as: a PNG is an image or a chart, everything else one kind.
_ALLOWED_KINDS = {**{m: frozenset({k}) for m, k in _DEFAULT_KIND.items()},
                  PNG_MEDIA_TYPE: frozenset({"image", "chart"})}


def kind_for(media_type: str) -> str:
    """The default kind of a media type (a PNG is an ``image`` unless made as a ``chart``)."""
    return _DEFAULT_KIND.get(media_type, "document")


def file_extension(media_type: str) -> str:
    return _EXTENSIONS.get(media_type, "bin")


_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def file_name(title: str, media_type: str) -> str:
    """A download name: the title with characters no file system takes replaced, and the extension
    of its media type. Arabic and other scripts are kept."""
    stem = _UNSAFE_NAME.sub(" ", title).strip().strip(".") or "file"
    stem = re.sub(r"\s+", " ", stem)[:120]
    ext = file_extension(media_type)
    if stem.lower().endswith("." + ext):
        return stem
    return f"{stem}.{ext}"


def preview_allowed(media_type: str) -> bool:
    return media_type in {PNG_MEDIA_TYPE, JPEG_MEDIA_TYPE, WEBP_MEDIA_TYPE, MP4_MEDIA_TYPE, PDF_MEDIA_TYPE}
#: Where a document came from: a chat turn or a project task.
SOURCE_KINDS = frozenset({"chat", "task"})
MAX_TITLE_CHARS = 200

#: Proposed defaults (ADR-074 section 4); the owner sets the real figures.
DEFAULT_MAX_DOCUMENT_BYTES = 10_000_000
#: Raised from 100 by ADR-084: a Pro person may make 300 files a month; the size quota per plan is
#: what really bounds the library now.
DEFAULT_MAX_DOCUMENTS = 1000
DEFAULT_MAX_TOTAL_BYTES = 200_000_000

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
_ID = re.compile(r"^doc_[0-9a-f]{24}$")
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
#: The longest preview kept: a thumbnail, never a second copy of the file.
MAX_PREVIEW_BYTES = 512_000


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
    #: ADR-084. ``""`` means "the media type's default kind" and is filled in on creation.
    kind: str = ""
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    #: Made by an image model (an "AI-made" mark in the file and a badge in the app).
    ai_generated: bool = False
    #: When the file is removed by itself (plans that keep files for a limited time), else ``None``.
    expires_at: datetime | None = None
    has_preview: bool = False

    def __post_init__(self) -> None:
        if not self.kind:
            object.__setattr__(self, "kind", kind_for(self.media_type))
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
        if self.kind not in _ALLOWED_KINDS.get(self.media_type, frozenset()):
            raise ValidationError("this kind does not fit the media type",
                                  details={"kind": self.kind, "media_type": self.media_type})
        for name in ("width", "height", "duration_ms"):
            value = getattr(self, name)
            if value is not None and not (0 < value <= 100_000_000):
                raise ValidationError(f"a document {name} is a positive number", details={"field": name})

    @property
    def name(self) -> str:
        """The download name: the title plus the media type's extension."""
        return file_name(self.title, self.media_type)

    def as_ref(self) -> dict:
        """The ``FileRef`` the stream and the API give the app (ADR-084)."""
        is_document = self.media_type in {PDF_MEDIA_TYPE, DOCX_MEDIA_TYPE}
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "media_type": self.media_type,
            "size_bytes": self.size_bytes,
            "page_count": self.page_count if is_document else None,
            "width": self.width,
            "height": self.height,
            "duration_s": round(self.duration_ms / 1000, 1) if self.duration_ms else None,
            "language": self.language,
            "ai_generated": self.ai_generated,
            "has_preview": self.has_preview,
            "created_at": _iso(self.created_at),
            "expires_at": _iso(self.expires_at) if self.expires_at else None,
        }


def _iso(moment: datetime) -> str:
    text = moment.isoformat()
    return text.replace("+00:00", "Z")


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
    head = bytes(data[:16])
    media = document.media_type
    if media == PDF_MEDIA_TYPE and head[:5] != _PDF_MAGIC:
        raise ValidationError("the content is not a PDF")
    if media in {DOCX_MEDIA_TYPE, XLSX_MEDIA_TYPE} and head[:4] != _ZIP_MAGIC:
        raise ValidationError("the content is not an Office file")
    if media == PNG_MEDIA_TYPE and head[:8] != _PNG_MAGIC:
        raise ValidationError("the content is not a PNG image")
    if media == JPEG_MEDIA_TYPE and head[:3] != _JPEG_MAGIC:
        raise ValidationError("the content is not a JPEG image")
    if media == WEBP_MEDIA_TYPE and not (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        raise ValidationError("the content is not a WebP image")
    if media == MP4_MEDIA_TYPE and head[4:8] != b"ftyp":
        raise ValidationError("the content is not an MP4 video")
    if media in {MARKDOWN_MEDIA_TYPE, CSV_MEDIA_TYPE}:
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("the content is not UTF-8 text") from None
        if "\x00" in text:
            raise ValidationError("the content is not text")


def check_preview(preview: bytes | None) -> None:
    """A preview is a PNG thumbnail no larger than :data:`MAX_PREVIEW_BYTES`."""
    if preview is None:
        return
    if len(preview) > MAX_PREVIEW_BYTES or bytes(preview[:8]) != _PNG_MAGIC:
        raise ValidationError("a preview is a PNG of at most 512 KB")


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
