"""``create_pdf``: a document the agent writes, kept in the person's own library (ADR-074).

The agent writes Markdown; the tool lays it out as a PDF and files it under the caller in the
durable "My documents" library, where the person reads, downloads and deletes it. It is for every
persona and for both chat turns and project tasks.

What it deliberately does not do: take an owner (always the caller), a file name, fonts, colours or
a page size (one house style), read a file, call the network, or run anything in the content. The
effect is bounded and visible (per-file, per-count and total limits; the person sees every document
and can delete it), which is why it is not ``side_effecting`` and so never asks for confirmation,
including in a turn whose context was quarantined (decision OD-6).

Every refusal says which limit was hit and stores nothing. No message, log line or audit field
carries the title or the content.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from typing import Any

from ..domain.documents import RenderLimits
from ..domain.errors import ToolExecutionError, ValidationError
from ..domain.generated_documents import (
    MAX_TITLE_CHARS,
    PDF_MEDIA_TYPE,
    DocumentLimits,
    GeneratedDocument,
    GeneratedDocumentQuotaError,
    new_document_id,
)
from ..domain.tools import ToolCategory, ToolSensitivity
from ..observability.logging import get_logger
from ..ports.document_rendering import DocumentRenderer, DocumentRenderError, DocumentTooLongError
from ..ports.generated_documents import GeneratedDocumentStore
from ..ports.runtime import Clock, Tool, ToolContext
from ..text.language import normalize_language
from ..text.markdown_blocks import UnsupportedElementError, detect_language, parse_markdown
from .base import param, tool

__all__ = ["CREATE_PDF_TOOL_NAME", "build_document_tools"]

CREATE_PDF_TOOL_NAME = "create_pdf"

logger = get_logger("tools.documents")

_DESCRIPTION = (
    "Create a PDF from text you write and save it to the person's \"My documents\" library, where "
    "they can read, download and delete it. Use it when they ask for a document, report, letter "
    "or plan as a file, or a project task's delivery calls for one; not for code or project "
    "files, and not for an answer that belongs in the chat (write that in your reply). Content is "
    "Markdown: headings, bold, italic, lists, pipe tables, quotes, code blocks; no images, HTML "
    "or page settings. Arabic and English both work, mixed too: write in the person's "
    "language and never reverse, reorder or space out Arabic letters yourself. If the library is full "
    "or the content too large, nothing is saved and the error names the limit: tell the person and "
    "offer to shorten it or let them delete older documents."
)

#: How many (turn, document) fingerprints are remembered to stop a repeated call from filing the
#: same document twice. Memory only, never logged: the fingerprint is a hash of the plaintext, which
#: ADR-074 decided not to store.
_SEEN_MAX = 512

_LANGUAGE_NAME = {"ar": "Arabic", "en": "English"}


def _refuse(message: str, **details: Any) -> ToolExecutionError:
    return ToolExecutionError(message, tool=CREATE_PDF_TOOL_NAME, retryable=False, details=details or None)


def _size(size_bytes: int) -> str:
    if size_bytes >= 1_000_000:
        return f"{size_bytes / 1_000_000:.1f} MB"
    return f"{max(1, round(size_bytes / 1000))} KB"


def _quota_message(exc: GeneratedDocumentQuotaError, limits: DocumentLimits) -> str:
    which = (exc.details or {}).get("limit")
    if which == "document_bytes":
        return (f"the PDF would be larger than {limits.max_document_bytes // 1_000_000} MB; "
                "shorten it (limit document_bytes)")
    if which == "documents":
        return (f"the person's library is full ({limits.max_documents} documents); ask them to "
                "delete some (limit documents)")
    return (f"the person's library has no room left ({limits.max_total_bytes // 1_000_000} MB); "
            "ask them to delete some (limit total_bytes)")


def build_document_tools(
    *,
    store: GeneratedDocumentStore,
    renderer: DocumentRenderer,
    clock: Clock,
    limits: DocumentLimits,
    max_content_chars: int = 200_000,
    render_limits: RenderLimits | None = None,
    on_made: Any = None,
) -> list[Tool]:
    render_limits = render_limits or RenderLimits()
    seen: OrderedDict[tuple[str, str], str] = OrderedDict()

    @tool(
        CREATE_PDF_TOOL_NAME,
        _DESCRIPTION,
        param(
            "title", "string",
            "Short title of the document. It is shown in the person's library and printed at the top "
            "of the first page.",
        ),
        param(
            "content", "string",
            "The document body in Markdown. Do not repeat the title as a heading unless you want it twice.",
        ),
        param(
            "language", "string",
            "Main language of the document. Leave as auto unless the text is too short to tell. "
            "Sets the page direction: Arabic runs right to left.",
            required=False, enum=("auto", "ar", "en"), default="auto",
        ),
        # `documents` does not exist as a category; adding one is a wider change than this tool.
        category=ToolCategory.DATA,
        # It stores the person's own content, like package_workspace; PERSONAL, not PUBLIC.
        sensitivity=ToolSensitivity.PERSONAL,
        # Writes only to the caller's own library, bounded by quota, visible and deletable by the
        # owner (decision OD-6). Not workspace_local: it does reach something that outlives a task,
        # and tests/architecture/test_workspace_local_tools.py pins the exact set that may say so.
        side_effecting=False,
        timeout_s=60.0,
        # A render of a long document is memory-heavy CPU work in a worker thread.
        max_concurrency=2,
    )
    async def create_pdf(title: str, content: str, context: ToolContext, language: str = "auto") -> str:
        owner = str(context.user_id or "")
        if not owner:
            raise _refuse("a document needs a person to keep it for")

        title = (title or "").strip()
        if not title or not (content or "").strip():
            raise _refuse("the title and the content must not be empty")
        if "\x00" in title or "\x00" in content:
            raise _refuse("the title and the content must be text")
        if len(title) > MAX_TITLE_CHARS:
            raise _refuse(f"the title is longer than {MAX_TITLE_CHARS} characters; shorten it")
        # Before any parsing or rendering: a huge input never reaches the renderer.
        if len(content) > max_content_chars:
            raise _refuse(
                f"the content is longer than {max_content_chars} characters; split it into several "
                "documents or shorten it",
                limit="content_chars",
            )

        turn = str(context.correlation_id or "")
        fingerprint = hashlib.sha256(title.encode() + b"\x00" + content.encode()).hexdigest()
        key = (turn, fingerprint)
        if turn and key in seen:
            raise _refuse(
                f"this document was already created in this turn (id {seen[key]}); do not create it again"
            )

        try:
            blocks = parse_markdown(content)
        except UnsupportedElementError:
            raise _refuse("images and HTML are not supported; describe them in text") from None
        except ValidationError:
            raise _refuse("the content could not be read as a document") from None
        if not blocks:
            raise _refuse("the title and the content must not be empty")

        chosen = normalize_language(language) if language != "auto" else None
        resolved = chosen or detect_language(f"{title}\n{content}")

        try:
            rendered = await renderer.render(title, blocks, resolved, render_limits)
        except DocumentTooLongError:
            raise _refuse(
                f"the document would be more than {render_limits.max_pages} pages; split it"
            ) from None
        except DocumentRenderError:
            logger.warning("pdf render failed", extra={"user": owner})
            raise _refuse("the PDF could not be produced; try shorter or simpler content") from None

        task_id = (getattr(context, "metadata", None) or {}).get("task_id")
        source_kind, source_id = ("task", str(task_id)) if task_id else ("chat", turn)
        document = GeneratedDocument(
            id=new_document_id(), owner_id=owner, title=title, media_type=PDF_MEDIA_TYPE,
            language=rendered.language, page_count=rendered.page_count, size_bytes=len(rendered.data),
            source_kind=source_kind, source_id=source_id[:200], created_at=clock.now(),
        )
        try:
            stored = await store.put(document, rendered.data, limits)
        except GeneratedDocumentQuotaError as exc:
            raise _refuse(_quota_message(exc, limits), **{"limit": (exc.details or {}).get("limit")}) from None

        if turn:
            seen[key] = stored.id
            while len(seen) > _SEEN_MAX:
                seen.popitem(last=False)
        if on_made is not None:
            # ADR-084: the app draws a card for it in this reply.
            on_made(stored.as_ref())
        logger.info(
            "pdf created",
            extra={"id": stored.id, "pages": stored.page_count, "bytes": stored.size_bytes,
                   "language": stored.language, "source": stored.source_kind},
        )
        sentence = (
            f'Created the PDF "{stored.title}" (id {stored.id}, {stored.page_count} '
            f'page{"" if stored.page_count == 1 else "s"}, {_size(stored.size_bytes)}, '
            f'{_LANGUAGE_NAME.get(stored.language, stored.language)}). '
            "The person sees it as a card in the chat and in My files."
        )
        if rendered.unsupported_chars:
            sentence += (
                f" {rendered.unsupported_chars} character"
                f'{"" if rendered.unsupported_chars == 1 else "s"} could not be shown and appear as "?".'
            )
        return sentence

    return [create_pdf]
