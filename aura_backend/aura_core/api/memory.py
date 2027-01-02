"""The memory routes: a person's long-term memories and the Engineer lessons awaiting review.

    GET    /memory                              list, or recall ranked by ``query``, paged by ``offset``
    POST   /memory                              remember one fact (``corrects_subject`` supersedes)
    DELETE /memory/{id}                         forget one memory
    GET    /memory/lessons                      Engineer lessons waiting for approval (ADR-040)
    POST   /memory/lessons/{id}/approve         promote one into the Engineer's memory, audited
    POST   /memory/lessons/{id}/reject          discard one, audited

Moved out of ``v3.build_router`` without change (architecture evaluation R5, slice 2, after
``api/knowledge.py``): same paths, methods, dependencies, bodies, status codes and errors.
``build_router`` calls :func:`register_memory_ops` where these routes used to be declared, so
route order is unchanged. Memory is a person's (AR-4): every call is scoped by ``caller.user_id``,
and a service key has no lessons to review.

No ``from __future__ import annotations``, like the other API modules: the request model lives in
the register function, and FastAPI resolves handler annotations at runtime.
"""

from typing import Any, Callable

from ..domain.errors import FeatureDisabledError
from ..domain.memory import MemoryKind, MemoryQuery
from ..observability.logging import get_logger
from .request_hygiene import NO_NUL

__all__ = ["register_memory_ops"]

#: The same logger name these routes had in v3.py, so log queries and alerts keep matching.
logger = get_logger("api.v3")


def register_memory_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    audit_admin: Callable,
    parse_enum: Callable,
) -> None:
    from fastapi import HTTPException, Query
    from pydantic import BaseModel, Field

    class MemoryWriteRequest(BaseModel):
        content: str = Field(min_length=1, max_length=2000, pattern=NO_NUL)
        subject: str | None = Field(default=None, max_length=64, pattern=NO_NUL)
        kind: str = "semantic"
        # True when this write corrects what was saved about ``subject``: the earlier records on that
        # subject are superseded (kept for audit, no longer recalled). Needs a subject.
        corrects_subject: bool = False


    @router.get("/memory")
    async def list_memories(
        request: Request,
        caller: Any = Depends(principal),
        query: str = Query(default="", max_length=500),
        limit: int = Query(default=20, ge=1, le=100),
        # The client pages with ``offset`` (INT-043); it used to be dropped, so every page was
        # page one. Bounded so a ranked search cannot be asked to over-fetch without limit.
        offset: int = Query(default=0, ge=0, le=1000),
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            return JSONResponse(content={"memories": [], "enabled": False})
        if query:
            # Recall ranks rather than pages, so take the first ``offset + limit`` by rank and
            # drop the ones already shown: the same ordering as the page before it.
            hits = await container.memory.recall(
                MemoryQuery(owner_id=caller.user_id, text=query, limit=offset + limit)
            )
            records = [h.record for h in hits][offset:offset + limit]
        else:
            records = await container.memory_store.list_for_owner(
                caller.user_id, limit=limit, offset=offset
            )
        return JSONResponse(
            content={
                "enabled": True,
                "memories": [
                    {
                        "id": r.id.value,
                        "kind": str(r.kind),
                        "content": r.content,
                        "subject": r.subject,
                        "confidence": round(r.confidence, 3),
                        "source": r.provenance.source,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in records
                ],
            }
        )

    @router.post("/memory", dependencies=idempotent)
    async def write_memory(
        request: Request, payload: MemoryWriteRequest, caller: Any = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        record = await container.memory.remember(
            owner_id=caller.user_id,
            content=payload.content,
            subject=payload.subject,
            kind=parse_enum(MemoryKind, payload.kind) or MemoryKind.SEMANTIC,
            source=f"api:v3:{caller.user_id.value}",
            corrects_subject=payload.corrects_subject,
        )
        return JSONResponse(content={"id": record.id.value, "content": record.content})

    @router.delete("/memory/{memory_id}", dependencies=idempotent)
    async def delete_memory(
        request: Request, memory_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        from ..domain.identifiers import MemoryId

        try:
            wanted = MemoryId(memory_id)
        except ValueError:  # no memory can have such an id
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        deleted = await container.memory.forget(wanted, owner_id=caller.user_id)
        if not deleted:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        return JSONResponse(content={"deleted": True})

    # -- automatic lessons awaiting review (ADR-040, row 60; ADR-008's human promotion) ------

    def _lessons_engine(caller: Any) -> Any:
        if caller.is_service:
            # Memory is a person's (AR-4): a service key has none, so it has no lessons to review.
            raise HTTPException(status_code=403, detail={"error": "forbidden"})
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        return container.memory

    @router.get("/memory/lessons")
    async def list_pending_lessons(
        request: Request, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """The caller's Engineer lessons waiting for approval, newest first.

        Written by the lesson-extraction job after Engineer turns (``AURA_AUTO_LESSONS_ENABLED``);
        until approved they sit in a scope no persona's recall reads.
        """
        await enforce_rate_limit(request, caller, "read")
        from ..domain.lessons import ENGINEER_SCOPE

        records = await _lessons_engine(caller).list_pending_lessons(caller.user_id, scope=ENGINEER_SCOPE)
        return JSONResponse(content={"lessons": [
            {
                "id": r.id.value,
                "content": r.content,
                "kind": r.metadata.get("lesson_kind"),
                "turn_outcome": r.metadata.get("turn_outcome"),
                "created_at": r.created_at.isoformat(),
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            }
            for r in records
        ]})

    @router.post("/memory/lessons/{memory_id}/approve", dependencies=idempotent)
    async def approve_lesson(
        request: Request, memory_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """Promote one pending lesson into the Engineer's memory. The approval names the caller
        and the time, on the record and in the audit log. Not the caller's lesson: 404."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.identifiers import MemoryId
        from ..domain.lessons import ENGINEER_SCOPE

        engine = _lessons_engine(caller)
        approver = caller.email or caller.user_id.value
        try:
            lesson_id = MemoryId(memory_id)
        except ValueError:
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        record = await engine.approve_lesson(
            lesson_id, owner_id=caller.user_id, scope=ENGINEER_SCOPE, approved_by=approver,
        )
        if record is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        await audit_admin(request, caller, "memory.lesson.approve", f"memory:{record.id.value}", "success")
        return JSONResponse(content={"id": record.id.value, "approved": True, "content": record.content})

    @router.post("/memory/lessons/{memory_id}/reject", dependencies=idempotent)
    async def reject_lesson(
        request: Request, memory_id: str, caller: Any = Depends(principal)
    ) -> JSONResponse:
        """Discard one pending lesson. Not the caller's lesson: 404."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.identifiers import MemoryId
        from ..domain.lessons import ENGINEER_SCOPE

        engine = _lessons_engine(caller)
        try:
            lesson_id = MemoryId(memory_id)
        except ValueError:
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        deleted = await engine.reject_lesson(lesson_id, owner_id=caller.user_id, scope=ENGINEER_SCOPE)
        if not deleted:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        await audit_admin(request, caller, "memory.lesson.reject", f"memory:{memory_id}", "success")
        return JSONResponse(content={"id": memory_id, "rejected": True})
