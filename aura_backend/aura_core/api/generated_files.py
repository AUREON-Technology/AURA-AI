"""Files a chat made for the caller (ADR-084): list, download, preview, delete, report.

    GET    /files                 newest first, ``?limit&before&kind``; with this month's usage
    GET    /files/{id}            the file itself, as an attachment
    GET    /files/{id}/preview    a PNG of at most 512 px, or 404 when there is none
    DELETE /files/{id}            204
    POST   /files/{id}/report     202; a person flags a made image or file for review
    GET    /admin/generated-media what chats can make here, each plan's rules, this month's
                                  figures and the latest reports (super admin)

Every file is the caller's own: another person's id is a 404, never a 403, so ids cannot be probed.
The bytes stay sealed in Postgres (ADR-080); nothing here hands out a public link.

No ``from __future__ import annotations``, like the other API modules.
"""

import re
from datetime import datetime, timezone
from typing import Any, Callable

from ..domain.errors import NotFoundError, ValidationError
from ..domain.generated_documents import FILE_KINDS
from ..domain.plans import period_for
from ..ports.generated_documents import FileReport

__all__ = ["register_generated_file_ops", "IMAGE_COST_USD"]

#: What one 1024 px FLUX.1 schnell image costs on Cloudflare Workers AI at 4 steps (Dec 2026 list
#: price, $0.011 per 1,000 neurons). An estimate for the console, never a bill.
IMAGE_COST_USD = 0.00063

_CURSOR = re.compile(r"^(?P<at>[0-9T:.\-+Z]+)~(?P<id>[A-Za-z0-9_\-]+)$")


def _cursor_text(at: datetime, ident: str) -> str:
    return f"{at.isoformat().replace('+00:00', 'Z')}~{ident}"


def _parse_cursor(text: str | None) -> tuple[datetime, str] | None:
    if not text:
        return None
    match = _CURSOR.match(text)
    if match is None:
        raise ValidationError("before is not a cursor this list gave")
    try:
        at = datetime.fromisoformat(match["at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError("before is not a cursor this list gave") from exc
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at, match["id"]


def _attachment(name: str) -> str:
    """A ``Content-Disposition`` that survives any title: an ASCII fallback plus RFC 5987 UTF-8."""
    from urllib.parse import quote

    ascii_name = re.sub(r"[^A-Za-z0-9._\- ]", "_", name).strip() or "file"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def register_generated_file_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    Depends: Any, JSONResponse: Any, Response: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class FileRef(BaseModel):
        id: str
        name: str
        kind: str
        media_type: str
        size_bytes: int
        page_count: int | None = None
        width: int | None = None
        height: int | None = None
        duration_s: float | None = None
        language: str
        ai_generated: bool
        has_preview: bool
        created_at: str
        expires_at: str | None = None

    class KindCount(BaseModel):
        used: int
        allowed: int | None = None

    class MonthCounts(BaseModel):
        files: KindCount
        images: KindCount
        videos: KindCount

    class FileUsage(BaseModel):
        used_bytes: int
        files: int
        allowed_bytes: int | None = None
        retention_days: int | None = None
        month: MonthCounts | None = None

    class FileList(BaseModel):
        files: list[FileRef]
        next_cursor: str | None = None
        usage: FileUsage

    class ReportReceipt(BaseModel):
        report_id: str

    class MediaSwitch(BaseModel):
        on: bool
        reason: str | None = None

    class MediaSwitches(BaseModel):
        files: MediaSwitch
        images: MediaSwitch
        code_files: MediaSwitch
        videos: MediaSwitch
        ai_video: str

    class PlanMedia(BaseModel):
        files: int | None = None
        images: int | None = None
        videos: int | None = None
        storage_bytes: int | None = None
        retention_days: int | None = None

    class MediaMonth(BaseModel):
        period: str
        files: int
        images: int
        videos: int
        image_cost_usd: float
        stored_bytes: int

    class MediaReport(BaseModel):
        id: str
        file_id: str | None = None
        kind: str
        reason: str
        created_at: str

    class GeneratedMediaOverview(BaseModel):
        switches: MediaSwitches
        render_mode: str
        image_credentials: str | None = None
        plans: dict[str, PlanMedia]
        month: MediaMonth
        reports: list[MediaReport]

    binary = {200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
                    "description": "The file's bytes, with its own media type."}}
    png = {200: {"content": {"image/png": {"schema": {"type": "string", "format": "binary"}}},
                 "description": "A PNG of at most 512 px."}}

    def store() -> Any:
        found = getattr(container, "generated_documents", None)
        if found is None:
            raise NotFoundError("made files are not available here")
        return found

    async def usage_for(caller: Any) -> dict:
        owner = str(caller.user_id)
        made = await store().usage(owner)
        body: dict = {"used_bytes": made.total_bytes, "files": made.documents, "allowed_bytes": None,
                      "retention_days": None, "month": None}
        plans = getattr(container, "plans", None)
        if plans is None:
            return body
        workspace = await plans.generated_workspace(owner)
        figures = await plans.generated_usage(workspace, owner)
        body.update(allowed_bytes=figures["allowed_bytes"], retention_days=figures["retention_days"],
                    month=figures["month"])
        return body

    @router.get("/files", response_model=FileList)
    async def list_files(limit: int = 30, before: str | None = None, kind: str | None = None,
                         caller=Depends(principal)) -> JSONResponse:
        limit = max(1, min(int(limit), 100))
        kinds = None
        if kind:
            wanted = frozenset(k.strip() for k in kind.split(",") if k.strip())
            unknown = wanted - FILE_KINDS
            if unknown:
                raise ValidationError(f"unknown kind {sorted(unknown)[0]!r}",
                                      details={"kinds": sorted(FILE_KINDS)})
            kinds = wanted
        page = list(await store().list(str(caller.user_id), limit + 1, _parse_cursor(before), kinds))
        more = len(page) > limit
        page = page[:limit]
        return JSONResponse(content={
            "files": [d.as_ref() for d in page],
            "next_cursor": _cursor_text(page[-1].created_at, page[-1].id) if more and page else None,
            "usage": await usage_for(caller),
        })

    @router.get("/files/{file_id}", response_class=Response, responses=binary)
    async def download_file(file_id: str, caller=Depends(principal)):
        found = await store().read(str(caller.user_id), file_id)
        if found is None:
            raise NotFoundError("no such file")
        doc, data = found
        return Response(content=data, media_type=doc.media_type, headers={
            "Content-Disposition": _attachment(doc.name),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })

    @router.get("/files/{file_id}/preview", response_class=Response, responses=png)
    async def file_preview(file_id: str, caller=Depends(principal)):
        data = await store().read_preview(str(caller.user_id), file_id)
        if not data:
            raise NotFoundError("this file has no preview")
        return Response(content=data, media_type="image/png", headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        })

    @router.delete("/files/{file_id}", status_code=204)
    async def delete_file(file_id: str, caller=Depends(principal)) -> None:
        if not await store().delete(str(caller.user_id), file_id):
            raise NotFoundError("no such file")
        return Response(status_code=204)

    class ReportRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        reason: str = Field(default="", max_length=500)

    @router.post("/files/{file_id}/report", status_code=202, response_model=ReportReceipt)
    async def report_file(file_id: str, payload: ReportRequest, caller=Depends(principal)) -> JSONResponse:
        owner = str(caller.user_id)
        doc = await store().get(owner, file_id)
        if doc is None:
            raise NotFoundError("no such file")
        from ..domain.generated_documents import new_document_id

        report_id = new_document_id().replace("doc_", "rep_")
        await store().add_report(FileReport(
            id=report_id, owner_id=owner, document_id=doc.id, kind="report",
            reason=payload.reason.strip(), created_at=container.clock.now(),
        ))
        return JSONResponse(status_code=202, content={"report_id": report_id})

    @router.get("/admin/generated-media", response_model=GeneratedMediaOverview)
    async def generated_media_admin(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        status = container.generated_media_status()
        switches = {k: status[k] for k in ("files", "images", "code_files", "videos", "ai_video")}
        ready, why = await container.images_ready()
        switches["images"] = {"on": ready, "reason": None if ready else why}
        plans: dict = {}
        catalogue = getattr(getattr(container, "plans", None), "catalogue", None)
        for plan in (catalogue.values() if catalogue is not None else ()):
            plans[plan.id] = {
                "files": plan.files_per_month, "images": plan.images_per_month,
                "videos": plan.videos_per_month, "storage_bytes": plan.generated_storage_bytes,
                "retention_days": plan.generated_retention_days or None,
            }
        now = container.clock.now()
        files = store()
        counts = await files.count_since(_month_start(now))
        images = counts.get("image", 0)
        reports = await files.list_reports(50)
        return JSONResponse(content={
            "switches": switches,
            "render_mode": status["render_mode"],
            "image_credentials": status.get("image_credentials"),
            "plans": plans,
            "month": {
                "period": period_for(now),
                "files": sum(n for k, n in counts.items() if k not in ("image", "video")),
                "images": images,
                "videos": counts.get("video", 0),
                "image_cost_usd": round(images * IMAGE_COST_USD, 4),
                "stored_bytes": await files.total_bytes(),
            },
            # Opened (unsealed) only here, for the super admin who reviews the report.
            "reports": [{"id": r.id, "file_id": r.document_id, "kind": r.kind,
                         "reason": r.reason, "created_at": r.created_at.isoformat()}
                        for r in reports],
        })
