"""The knowledge routes: one corpus per person (or per team), its documents, CAG pins and graph.

    POST   /knowledge/documents                    ingest text
    POST   /knowledge/documents/upload             ingest a file of any type (ADR-095)
    POST   /knowledge/search                       retrieval over the caller's corpus
    DELETE /knowledge/documents/{id}               delete one document
    DELETE /knowledge/documents?confirm=true       delete every document, BULK_DELETE_LIMIT per call
    GET    /knowledge/documents/{id}               one document (its text with content=true)
    GET    /knowledge                              the corpus at a glance
    POST   /knowledge/documents/{id}/cag-pin       pin into the CAG prefix (ADR-010)
    DELETE /knowledge/documents/{id}/cag-pin       unpin
    GET    /knowledge/cag                          preview the CAG prefix
    GET    /knowledge/documents                    list
    GET    /knowledge/graph                        the caller's entities and relations (Phase 11)
    GET    /knowledge/graph/entities/{key}         one entity, its provenance and neighbourhood

Moved out of ``v3.build_router`` without change (architecture evaluation R5): same paths, methods,
dependencies, bodies, status codes and errors. ``build_router`` calls
:func:`register_knowledge_ops` where these routes used to be declared, so route order is unchanged.

Every store call is scoped by ``caller.knowledge_owner``, never ``caller.user_id`` (ADR-034);
``tests/architecture/test_knowledge_scope_from_principal.py`` walks this module as well as v3.py.
No ``from __future__ import annotations``, like the other API modules: the request models live in
the register function, and FastAPI resolves handler annotations at runtime.
"""

import hashlib
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from ..domain.errors import (
    AuthorizationError,
    DependencyUnavailableError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from ..domain.chat_files import shown_details
from ..domain.identifiers import DocumentId
from ..domain.plans import PlanLimitError
from ..domain.tenancy import WorkspaceKind
from ..domain.tenancy import can as can_in_workspace
from ..observability.logging import get_logger
from ..tasks.file_reading import Ticket

__all__ = ["register_knowledge_ops", "library_file", "UPLOAD_TYPES", "BULK_DELETE_LIMIT"]

#: The same logger name these routes had in v3.py, so log queries and alerts keep matching.
logger = get_logger("api.v3")

#: Most documents one ``DELETE /knowledge/documents?confirm=true`` removes: each removal touches the
#: graph, the indexes and the plan, so a corpus of thousands is cleared by calling again.
BULK_DELETE_LIMIT = 100
#: What an app that only knows a short list may offer in its file picker. The upload route takes any
#: type (ADR-095) and goes by a file's content, never by this.
UPLOAD_TYPES = ("pdf", "md", "txt", "html")


def library_file(name: str, nbytes: int, status: str, details: Mapping[str, Any]) -> dict[str, Any]:
    """What the Library remembers about the file a document came from: its name and size, what it
    was and how much of it was read. Kept in the document's metadata, never in what is searched."""
    return {"name": name, "bytes": int(nbytes), "status": status,
            **{k: v for k, v in shown_details(details).items() if k != "members"}}


def register_knowledge_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    notify_plan_limit: Callable,
) -> None:
    from fastapi import File, Form, HTTPException, Query, UploadFile

    from .uploads import daily_listening_s, read_upload
    from pydantic import BaseModel, Field

    settings = container.settings
    plans = getattr(container, "plans", None)

    # -- request models ----------------------------------------------------------------

    class IngestRequest(BaseModel):
        title: str = Field(min_length=1, max_length=500)
        #: INT-112: no more characters than the engine's byte ceiling (a character is at least a
        #: byte of UTF-8), so text no engine would store is refused before it is hashed or
        #: reserved against the plan. The engine still checks the exact UTF-8 size.
        content: str = Field(min_length=1, max_length=settings.knowledge.max_document_bytes)
        document_id: str | None = None
        metadata: dict[str, Any] = Field(default_factory=dict)

    class SearchRequest(BaseModel):
        query: str = Field(min_length=1, max_length=1000)
        limit: int = Field(default=6, ge=1, le=25)

    # -- dependencies ------------------------------------------------------------------

    def require_knowledge_write(caller: Any) -> None:
        """Inside a team only Owners and Admins change the shared corpus (ADR-034); a Member
        reads it. Outside a team this is the caller's own corpus and nothing is checked."""
        workspace = caller.workspace
        if workspace is not None and workspace.kind is WorkspaceKind.TEAM and not can_in_workspace(
            workspace.role, "manage_knowledge"
        ):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("only a workspace owner or admin can change its knowledge").to_dict(),
            )

    async def storage_workspace(caller: Any) -> str | None:
        return None if plans is None else await plans.metered_workspace(caller)

    async def storage_to_reserve(caller: Any, text: str) -> int:
        """Bytes an ingest may add: none when this exact content is already stored for this
        owner (the engine dedupes on the same hash, so a re-upload stores nothing new)."""
        stripped = text.strip()
        digest = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
        if await container.documents.get_by_hash(digest, owner_id=caller.knowledge_owner) is not None:
            return 0
        return len(stripped.encode("utf-8"))

    async def settle_storage(workspace_id: str | None, reserved: int, result: Any) -> None:
        """Correct the reserved estimate to what the store kept: nothing for a duplicate, the
        stored content's length otherwise -- so a delete later gives back exactly this much."""
        if workspace_id is None:
            return
        kept = 0
        if result is not None and getattr(result, "created", False) and result.document is not None:
            kept = len(result.document.content.encode("utf-8"))
            if result.document.version > 1:
                # A new version replaces the previous one: only the difference is new storage,
                # and deleting the document later frees the latest version's size (review C#1).
                previous = await container.documents.get(result.document.id, version=result.document.version - 1)
                if previous is not None:
                    kept -= len(previous.content.encode("utf-8"))
        if kept != reserved:
            await plans.meter.add(workspace_id, "storage_bytes", "all", kept - reserved)

    # -- knowledge ---------------------------------------------------------------------

    async def _index_searchable() -> bool | None:
        """Whether a document written now can be found by search (KB-001).

        False while the published index was built by another embedding model: an upload is then
        stored and embedded into the unpublished index, and stays invisible to every query until
        an admin rebuilds. ``None`` when the index could not be asked.
        """
        try:
            return bool((await container.index_manager.status())["matches_embedder"])
        except Exception:
            return None

    @router.post("/knowledge/documents", dependencies=idempotent)
    async def ingest_document(
        request: Request, payload: IngestRequest, caller: Any = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        storage_ws = await storage_workspace(caller)
        reserved = await storage_to_reserve(caller, payload.content) if storage_ws is not None else 0
        if storage_ws is not None:
            try:
                await plans.admit_storage(storage_ws, reserved)
            except PlanLimitError as exc:
                await notify_plan_limit(caller, exc)
                raise
        result = None
        try:
            result = await container.knowledge.ingest(
                content=payload.content,
                title=payload.title,
                document_id=DocumentId(payload.document_id) if payload.document_id else None,
                owner_id=caller.knowledge_owner,
                metadata=payload.metadata,
            )
        finally:
            await settle_storage(storage_ws, reserved, result)
        if container.cag is not None and result.document is not None:
            await container.cag.on_document_changed(
                result.document.id, owner_id=caller.knowledge_owner
            )
        return JSONResponse(
            content={
                "document_id": result.document.id.value if result.document else None,
                "version": result.document.version if result.document else None,
                "chunks": result.chunks,
                "created": result.created,
                "quarantined_chunks": result.quarantined,
                "skipped_reason": result.skipped_reason,
                "searchable": await _index_searchable(),
            }
        )

    @router.post("/knowledge/documents/upload", dependencies=idempotent)
    async def upload_document(
        request: Request,
        file: UploadFile = File(...),
        title: str = Form(..., min_length=1, max_length=500),
        any_type: bool = Query(default=False, description="Keep a file that cannot be read by its name and details."),
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Accept a file of any type (ADR-095), by what it is and not by its name: PDF (text and
        scanned pages alike, Phase F1), Word, PowerPoint, Excel and OpenDocument, text and data files in
        any alphabet, email, e-books, archives and, with an OCR engine, pictures.

        A file with no text AURA can read is ``422`` with ``details.file`` saying why. With
        ``any_type=true`` it is kept instead, by its name and details, so a question about it gets
        "I have this file but cannot read it" rather than nothing. A file that takes long to read is
        ``202 {reading}``: it shows under ``reading`` in the list until it is a document (ADR-096).

        The one HTTP entry point that was missing to reach `knowledge/documents.py`'s
        page-aware extraction (`extract_pdf` already tells a text page from a scanned one and
        keeps page numbers) and `apply_ocr`: both existed and were tested, but nothing in this
        router ever called them. `keep_images` is only requested when Pillow is actually present
        (`image_extraction_available()`), and OCR only runs when the container built a real
        `OcrEngine`; a deployment with neither still ingests every text page and marks scanned
        ones with the same honest "OCR is not configured" note `extract_pdf` always produces.
        """
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        # Streamed: refused at the first byte past the limit, never held whole (KAN-234). 413, not 422.
        data = await read_upload(file, settings.knowledge.upload_bytes, reason="document_too_large")

        from ..knowledge.documents import apply_ocr, extract_pdf_async, image_extraction_available
        from ..knowledge.file_types import detect_file_type

        name = (file.filename or title).replace("\\", "/").rsplit("/", 1)[-1][:200] or "file"
        if any_type and container.file_reading.reads_media:
            begun = await container.file_reading.begin(
                name, data, owner=caller.user_id.value, daily_listen_s=await daily_listening_s(container, caller))
            if begun.ticket is not None:
                return await keep_reading(caller, name=name, title=title, nbytes=len(data), begun=begun)
            if begun.failed:
                raise DependencyUnavailableError("this file could not be read just now; add it again in a while",
                                                 dependency="file_reader")
            return JSONResponse(content=await store_read(caller, name, title, len(data), begun.read))
        kind, _ = detect_file_type(name, data)
        if kind.code != "pdf":
            read = await container.file_reading.read(name, data)
            if not any_type and not any(b.text.strip() for b in read.as_blocks()):
                raise ValidationError(
                    "no text could be read from this file",
                    details={"reason": "file_unreadable", "filename": file.filename, "notes": list(read.notes),
                             "file": library_file(name, len(data), read.status, read.details)},
                )
            return JSONResponse(content=await store_read(caller, name, title, len(data), read))
        # In a worker thread (F40): parsing a long PDF held this worker's event loop. A PDF over
        # the page cap raises DocumentTooLargeError, which answers 413 naming the limit.
        extraction = await extract_pdf_async(
            data, title=title, keep_images=image_extraction_available()
        )
        if extraction.unreadable_pages and container.ocr_engine is not None:
            extraction = await apply_ocr(extraction, container.ocr_engine)
        unread = len(extraction.unreadable_pages)
        about = library_file(name, len(data), "partly_read" if unread else "read", {
            "type": kind.code, "label": kind.label, "family": kind.family, "pages": extraction.pages,
            **({"unread_pages": unread, "reason": "pages"} if unread else {}),
        })
        return JSONResponse(content=await store_extraction(caller, title, extraction, about, ()))

    async def store_read(caller: Any, name: str, title: str, nbytes: int, read: Any) -> dict[str, Any]:
        """A file that has been read, as a document. One with no text is searchable by its name and
        type, and says itself that nothing else is known."""
        from ..domain.chat_files import ChatFile, file_card
        from ..knowledge.documents import DocumentExtraction, ExtractedBlock

        blocks = tuple(replace(b, text=b.text.replace("\x00", "")) for b in read.as_blocks())
        if not any(b.text.strip() for b in blocks):
            card = ChatFile(id="", owner_id="", session_id="", name=name, kind=read.kind, bytes=nbytes,
                            status=read.status, text="", details=read.details)
            blocks = (ExtractedBlock(text=f"File in the library: {file_card(card)}"),)
        extraction = DocumentExtraction(
            blocks=blocks, pages=int(read.details.get("pages") or 0),
            unreadable_pages=tuple(b.page for b in blocks if b.needs_ocr and b.page is not None),
        )
        return await store_extraction(caller, title, extraction, library_file(name, nbytes, read.status, read.details), read.notes)

    async def store_extraction(caller: Any, title: str, extraction: Any, about: dict[str, Any], notes: Any) -> dict[str, Any]:
        """Keep what was read, count its storage, and say what became of it."""
        storage_ws = await storage_workspace(caller)
        joined = "\n\n".join(block.text for block in extraction.blocks if block.text)
        reserved = await storage_to_reserve(caller, joined) if storage_ws is not None else 0
        if storage_ws is not None:
            try:
                await plans.admit_storage(storage_ws, reserved)
            except PlanLimitError as exc:
                await notify_plan_limit(caller, exc)
                raise
        result = None
        try:
            result = await container.knowledge.ingest(
                title=title, owner_id=caller.knowledge_owner, segments=extraction.blocks,
                metadata={"file": about},
            )
        finally:
            await settle_storage(storage_ws, reserved, result)
        if container.cag is not None and result.document is not None:
            await container.cag.on_document_changed(
                result.document.id, owner_id=caller.knowledge_owner
            )
        return {
            "document_id": result.document.id.value if result.document else None,
            "version": result.document.version if result.document else None,
            "chunks": result.chunks,
            "created": result.created,
            "quarantined_chunks": result.quarantined,
            "skipped_reason": result.skipped_reason,
            "pages": extraction.pages,
            "unreadable_pages": list(extraction.unreadable_pages),
            "blank_pages": list(extraction.blank_pages),
            "ocr_used": container.ocr_engine.name if container.ocr_engine is not None else None,
            "file": about,
            "notes": list(notes),
            "searchable": await _index_searchable(),
        }

    # -- files still being read (ADR-096) ---------------------------------------------------

    def reading_view(entry: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": entry["id"], "name": entry["name"], "bytes": entry["bytes"], "state": entry["state"],
            "details": shown_details(entry["details"]),
            "created_at": datetime.fromtimestamp(float(entry["at"]), timezone.utc).isoformat(),
        }

    async def keep_reading(caller: Any, *, name: str, title: str, nbytes: int, begun: Any) -> JSONResponse:
        owner = caller.knowledge_owner.value if caller.knowledge_owner is not None else caller.user_id.value
        entry = await container.library_reads.add(owner, {
            "name": name, "title": title, "bytes": nbytes, "details": dict(begun.details), "by": caller.user_id.value,
        })
        if entry is None:
            await container.file_reading.close(caller.user_id.value, begun.ticket, None)
            raise RateLimitedError("too many files are still being read; add this one when some are done")

        async def settle(wait_s: float) -> bool:
            held = next((e for e in await container.library_reads.list(owner) if e["id"] == entry["id"]), None)
            return held is None or (await settle_reading(caller, owner, held, wait_s=wait_s)) is None

        container.file_reading.follow(settle)
        return JSONResponse(status_code=202, content={"reading": reading_view(entry)})

    async def settle_reading(caller: Any, owner: str, entry: dict[str, Any], *, wait_s: float = 0.0) -> dict[str, Any] | None:
        """One file that was still being read: ``None`` once it is a document (or was removed), else
        the entry as it stands now. Only the caller that takes the entry out stores the document."""
        ticket = Ticket.of(entry["details"])
        if entry["state"] != "reading":
            return entry
        looked = await container.file_reading.look(entry["name"], entry["details"], ticket, wait_s=wait_s) if ticket else None
        if looked is not None and looked.state == "reading":
            return {**entry, "details": {**entry["details"], **looked.progress}}
        if await container.library_reads.take(owner, entry["id"]) is None:
            return None  # another worker has it, or it was deleted
        try:
            if looked is None or looked.read is None:
                raise ValueError("it was not read")
            await store_read(caller, entry["name"], entry["title"], entry["bytes"], looked.read)
        except Exception as exc:  # noqa: BLE001 - said in the list; the upload itself was answered long ago
            logger.warning("a file could not join the library (%s)", type(exc).__name__)
            details = {k: v for k, v in entry["details"].items() if not k.startswith(("_", "progress_"))}
            failed = {**entry, "state": "failed", "details": details}
            await container.library_reads.add(owner, failed)
            return failed
        finally:
            if ticket is not None:
                await container.file_reading.close(entry["by"], ticket, looked.read if looked else None)
        return None

    async def still_reading(caller: Any) -> list[dict[str, Any]]:
        owner = caller.knowledge_owner.value if caller.knowledge_owner is not None else caller.user_id.value
        found = [await settle_reading(caller, owner, e) for e in await container.library_reads.list(owner)]
        return [reading_view(e) for e in found if e is not None]

    @router.post("/knowledge/search")
    async def search(
        request: Request, payload: SearchRequest, caller: Any = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "search")
        result = await container.knowledge.retrieve(
            payload.query, owner_id=caller.knowledge_owner, limit=payload.limit
        )
        return JSONResponse(
            content={
                "query": payload.query,
                "strategy": result.strategy,
                "candidates_considered": result.candidates_considered,
                "results": [
                    {
                        "content": c.chunk.content,
                        "citation": c.citation(),
                        "score": round(c.score, 4),
                        "document_id": c.chunk.document_id.value,
                        "version": c.chunk.document_version,
                    }
                    for c in result.chunks
                ],
                # An empty result with candidates considered is the honest "I searched and found
                # nothing relevant" signal, and the client should render it as such.
                "searched_but_empty": result.is_empty_but_searched,
            }
        )

    async def remove_document(caller: Any, stored: Any) -> int:
        """Remove one of the caller's own documents everywhere it lives, and give its bytes back to
        the plan. ``stored`` is the document as the store holds it, already checked as the caller's."""
        doc_id = stored.id
        removed = await container.knowledge.delete_document(doc_id, owner_id=caller.knowledge_owner)
        storage_ws = await storage_workspace(caller)
        if removed and storage_ws is not None:
            # Gives back what settle_storage counted for it (spec 5.3); never below 0.
            await plans.free_storage(storage_ws, len(stored.content.encode("utf-8")))
        if container.cag is not None:
            await container.cag.on_document_changed(doc_id, owner_id=caller.knowledge_owner)
        return removed

    @router.delete("/knowledge/documents/{document_id}", dependencies=idempotent)
    async def delete_document(
        request: Request, document_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        doc_id = DocumentId(document_id)
        stored = await container.documents.get(doc_id)
        if stored is None or stored.owner_id != caller.knowledge_owner:
            # INT-111: someone else's, a global or an unknown document is "not found" -- never a
            # 200 "deleted" for a document that is still there. Checked on the stored owner, not
            # on "0 chunks removed", which a fully quarantined document of one's own reports.
            raise NotFoundError(f"document {document_id!r} not found",
                                details={"document_id": document_id})
        removed = await remove_document(caller, stored)
        return JSONResponse(content={"deleted": True, "chunks_removed": removed})

    @router.delete("/knowledge/documents", dependencies=idempotent)
    async def delete_all_documents(
        request: Request,
        caller: Any = Depends(principal),
        confirm: bool = Query(default=False, description="Must be true: this removes every document."),
    ) -> JSONResponse:
        """Delete every document in the caller's own corpus (a team's corpus for a team owner or
        admin), at most ``BULK_DELETE_LIMIT`` per call: ``remaining`` says whether to call again.

        Each document goes through the same removal as ``DELETE /knowledge/documents/{id}`` -- its
        graph facts, tombstone, index entries and plan storage -- one at a time, so one that fails
        is reported in ``failed`` and the rest still go. Never reaches another person's documents
        or the global corpus: the list it works from is the caller's owner scope alone.
        """
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if not confirm:
            raise ValidationError(
                "confirm=true is required: this deletes every document in the corpus",
                details={"field": "confirm"},
            )
        owner = caller.knowledge_owner
        for entry in await container.library_reads.clear(owner.value if owner is not None else caller.user_id.value):
            if (ticket := Ticket.of(entry["details"])) is not None and entry["state"] == "reading":
                await container.file_reading.close(entry["by"], ticket, None)
        mine = await container.documents.list_active(owner_id=owner, limit=BULK_DELETE_LIMIT)
        deleted, chunks_removed, failed = 0, 0, []
        for stored in mine:
            try:
                chunks_removed += await remove_document(caller, stored)
                deleted += 1
            except Exception:  # noqa: BLE001 -- report it and carry on with the rest
                logger.warning("bulk knowledge delete: a document could not be removed", exc_info=True)
                failed.append(stored.id.value)
        stats = await container.documents.owner_stats(owner_id=owner)
        return JSONResponse(content={
            "deleted": deleted, "chunks_removed": chunks_removed, "failed": failed,
            "remaining": stats.documents,
        })

    @router.get("/knowledge/documents/{document_id}")
    async def get_document(
        request: Request,
        document_id: str,
        caller: Any = Depends(principal),
        content: bool = Query(default=False, description="Include the document's full text."),
    ) -> JSONResponse:
        """One of the caller's documents: what it is, its size and how many chunks it was split into.

        Someone else's, a global one and an unknown id all answer the same 404, like the delete.
        The text comes back only when asked for (``content=true``); it is the caller's own upload.
        """
        await enforce_rate_limit(request, caller, "read")
        stored = await container.documents.get(DocumentId(document_id))
        if stored is None or stored.owner_id != caller.knowledge_owner:
            raise NotFoundError(f"document {document_id!r} not found", details={"document_id": document_id})
        chunks = await container.documents.chunks_for(stored.id, stored.version)
        body = {
            "document_id": stored.id.value,
            "title": stored.title,
            "version": stored.version,
            "status": str(stored.status),
            "cag_pinned": stored.cag_pinned,
            "source_type": str(stored.source_type),
            "language": stored.language,
            "size_bytes": len(stored.content.encode("utf-8")),
            "chunks": len(chunks),
            "created_at": stored.created_at.isoformat(),
            "updated_at": stored.updated_at.isoformat(),
            "metadata": dict(stored.metadata),
        }
        if content:
            body["content"] = stored.content
        return JSONResponse(content=body)

    @router.get("/knowledge")
    async def knowledge_summary(
        request: Request, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """The caller's corpus at a glance: how many documents, their size, how many are pinned, what
        a single upload may be and how much of the plan's storage is used (when the workspace is
        metered). There is one corpus per person (or per team), not several named knowledge bases."""
        await enforce_rate_limit(request, caller, "read")
        stats = await container.documents.owner_stats(owner_id=caller.knowledge_owner)
        storage = None
        storage_ws = await storage_workspace(caller)
        if storage_ws is not None:
            usage = await plans.usage(storage_ws)
            storage = {
                "plan": usage["plan"], "used_bytes": usage["storage_used"], "allowed_bytes": usage["storage_allowed"],
            }
        return JSONResponse(content={
            "documents": stats.documents,
            "content_bytes": stats.content_bytes,
            "cag_pinned": stats.pinned,
            "max_document_bytes": settings.knowledge.max_document_bytes,
            "upload_types": list(UPLOAD_TYPES),
            "storage": storage,
        })

    @router.post("/knowledge/documents/{document_id}/cag-pin", dependencies=idempotent)
    async def pin_cag_document(
        request: Request, document_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """Pin a user-owned document into the CAG prefix (ADR-010)."""
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if container.cag is None:
            raise DependencyUnavailableError(
                "CAG is disabled on this deployment",
                dependency="cag",
            )
        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=caller.knowledge_owner, pinned=True
        )
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.delete("/knowledge/documents/{document_id}/cag-pin", dependencies=idempotent)
    async def unpin_cag_document(
        request: Request, document_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """Remove a document from the CAG prefix."""
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if container.cag is None:
            raise DependencyUnavailableError(
                "CAG is disabled on this deployment",
                dependency="cag",
            )
        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=caller.knowledge_owner, pinned=False
        )
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.get("/knowledge/cag")
    async def cag_preview(
        request: Request, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """Preview the caller's current CAG prefix (budget, docs, clipped text)."""
        await enforce_rate_limit(request, caller, "read")
        if container.cag is None:
            return JSONResponse(
                content={
                    "enabled": False,
                    "tokens": 0,
                    "budget": 0,
                    "documents": [],
                }
            )
        prefix = await container.cag.prefix_for(caller.knowledge_owner)
        if prefix is None:
            return JSONResponse(
                content={
                    "enabled": True,
                    "tokens": 0,
                    "budget": container.cag.max_tokens,
                    "global_budget": container.cag.global_tokens,
                    "user_budget": container.cag.user_tokens,
                    "documents": [],
                    "identity": None,
                    "text": "",
                }
            )
        return JSONResponse(content={"enabled": True, **prefix.preview()})

    @router.get("/knowledge/documents")
    async def list_documents(
        request: Request,
        caller: Any = Depends(principal),
        limit: int = Query(default=50, ge=1, le=100),
        # Bounded: an offset past int64 reached the database and came back as an outage.
        offset: int = Query(default=0, ge=0, le=1_000_000_000),
    ) -> JSONResponse:
        """The caller's documents, newest first. The first page also names the files that are still
        being read, or could not be finished (``reading``, ADR-096): they are not documents yet."""
        await enforce_rate_limit(request, caller, "read")
        reading = await still_reading(caller) if offset == 0 else None
        documents = await container.documents.list_active(
            owner_id=caller.knowledge_owner, limit=limit, offset=offset
        )
        return JSONResponse(
            content={
                "documents": [
                    {
                        "document_id": d.id.value,
                        "title": d.title,
                        "version": d.version,
                        "status": str(d.status),
                        "cag_pinned": d.cag_pinned,
                        "created_at": d.created_at.isoformat(),
                        # ADR-095: what the file was and how much of it was read; null for pasted
                        # text and for documents added before this was kept.
                        "file": d.metadata.get("file"),
                    }
                    for d in documents
                ],
                **({"reading": reading} if reading is not None else {}),
            }
        )

    # -- knowledge graph (Phase 11) --------------------------------------------------------

    def _entity_json(entity: Any) -> dict[str, Any]:
        return {
            "key": entity.key,
            "name": entity.name,
            "type": entity.type,
            "aliases": list(entity.aliases),
            "confidence": round(entity.confidence, 4),
            "mention_count": entity.mention_count,
            "sources": list(entity.sources),
            "valid_from": entity.valid_from.isoformat() if entity.valid_from else None,
            "valid_to": entity.valid_to.isoformat() if entity.valid_to else None,
        }

    def _relation_json(relation: Any) -> dict[str, Any]:
        return {
            "subject": relation.subject_key,
            "predicate": relation.predicate,
            "object": relation.object_key,
            "confidence": round(relation.confidence, 4),
            "sources": list(relation.sources),
            "valid_from": relation.valid_from.isoformat() if relation.valid_from else None,
            "valid_to": relation.valid_to.isoformat() if relation.valid_to else None,
        }

    @router.get("/knowledge/graph")
    async def knowledge_graph(
        request: Request,
        caller: Any = Depends(principal),
        query: str = Query(default="", max_length=200),
        type: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=50, ge=1, le=200),
        include_expired: bool = Query(default=False),
    ) -> JSONResponse:
        """The caller's own entities and the relations between them.

        Owner-scoped by construction: every store call takes ``caller.user_id`` and nothing from
        the request can name another owner. Global (``owner_id=None``) facts are not listed --
        this is "what AURA has learned from *my* documents".
        """
        await enforce_rate_limit(request, caller, "read")
        enabled = container.settings.knowledge.graph_enabled
        entities = await container.graph.find_entities(
            owner_id=caller.knowledge_owner, name=query or None, type=type, limit=limit,
            include_expired=include_expired,
        )
        relations = await container.graph.list_relations(
            owner_id=caller.knowledge_owner,
            entity_keys=[e.key for e in entities] if query or type else None,
            limit=limit * 2,
            include_expired=include_expired,
        )
        return JSONResponse(
            content={
                "enabled": enabled,
                "entities": [_entity_json(e) for e in entities],
                "relations": [_relation_json(r) for r in relations],
            }
        )

    @router.get("/knowledge/graph/entities/{entity_key}")
    async def knowledge_graph_entity(
        request: Request,
        entity_key: str,
        caller: Any = Depends(principal),
        depth: int = Query(default=1, ge=1, le=3),
    ) -> JSONResponse:
        """One of the caller's entities, its provenance, and its current neighbourhood.

        Another user's key is reported exactly like an absent one (404).
        """
        await enforce_rate_limit(request, caller, "read")
        entity = await container.graph.get_entity(entity_key, owner_id=caller.knowledge_owner)
        if entity is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        neighbours, relations = await container.graph.neighbours(
            entity_key, owner_id=caller.knowledge_owner, depth=depth, limit=100
        )
        provenance = await container.graph.provenance(
            owner_id=caller.knowledge_owner, entity_key=entity_key
        )
        return JSONResponse(
            content={
                "entity": _entity_json(entity),
                "provenance": [
                    {
                        "source": p.source_id,
                        "document_id": p.document_id,
                        "document_version": p.document_version,
                        "extractor": p.extractor,
                        "confidence": round(p.confidence, 4),
                        "retired_at": p.retired_at.isoformat() if p.retired_at else None,
                    }
                    for p in provenance
                ],
                "neighbours": [_entity_json(e) for e in neighbours if e.key != entity_key],
                "relations": [_relation_json(r) for r in relations],
            }
        )
