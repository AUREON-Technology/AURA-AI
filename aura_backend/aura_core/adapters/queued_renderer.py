"""``make_file``/``make_chart``/``make_diagram`` renders sent to the ``render`` Celery queue (ADR-084,
``AURA_GENERATED_MEDIA_RENDER_MODE=queue``).

The gateway's process stays small: it sends the structured request (title, Markdown or rows, a chart
spec) by task *name* and waits for the bytes. The ``aura-render`` worker
(``celery -A celery_app worker -Q render -c 1``) renders with the same built-in renderers
(``tasks.render_generated_file_task``) and answers in the result backend. Only plain JSON crosses the
queue; nothing the model wrote is run on either side.

Turn this on only once the ``aura-render`` service is running: with no worker on the queue every
render waits its whole timeout and fails.
"""

from __future__ import annotations

import asyncio
import base64
from typing import Any, Sequence

from ..domain.errors import ToolExecutionError, ValidationError
from ..domain.media import ChartSpec, DiagramSpec, RenderedFile, SheetSpec

__all__ = ["QueuedFileRenderer", "RENDER_TASK", "RENDER_QUEUE", "rendered_from_wire", "rendered_to_wire"]

RENDER_TASK = "tasks.render_generated_file_task"
RENDER_QUEUE = "render"


def rendered_to_wire(rendered: RenderedFile) -> dict[str, Any]:
    return {
        "data": base64.b64encode(rendered.data).decode("ascii"),
        "media_type": rendered.media_type, "page_count": rendered.page_count,
        "width": rendered.width, "height": rendered.height, "duration_ms": rendered.duration_ms,
        "preview": base64.b64encode(rendered.preview).decode("ascii") if rendered.preview else None,
        "language": rendered.language,
    }


def rendered_from_wire(payload: Any) -> RenderedFile:
    if not isinstance(payload, dict):
        raise ToolExecutionError("the render worker answered with nothing", tool="make_file")
    if payload.get("error"):
        if payload.get("kind") == "validation_error":
            raise ValidationError(str(payload["error"])[:300])
        raise ToolExecutionError(f"the render failed: {str(payload['error'])[:300]}", tool="make_file")
    return RenderedFile(
        data=base64.b64decode(payload["data"]), media_type=str(payload["media_type"]),
        page_count=int(payload.get("page_count") or 1), width=payload.get("width"),
        height=payload.get("height"), duration_ms=payload.get("duration_ms"),
        preview=base64.b64decode(payload["preview"]) if payload.get("preview") else None,
        language=str(payload.get("language") or "en"),
    )


class QueuedFileRenderer:
    """:class:`~aura_core.ports.media.FileRenderer` over the ``render`` queue. ``broker_url`` is the
    Redis URL Celery uses as broker and result backend."""

    def __init__(self, *, broker_url: str, timeout_s: float = 60.0, thumbnailer: Any = None) -> None:
        self._broker_url = broker_url
        self._timeout_s = float(timeout_s)
        self._thumbnailer = thumbnailer
        self._app: Any = None

    def _celery(self) -> Any:
        if self._app is None:
            from celery import Celery

            self._app = Celery("aura_tasks", broker=self._broker_url, backend=self._broker_url)
        return self._app

    async def _call(self, request: dict[str, Any]) -> RenderedFile:
        def run() -> Any:
            result = self._celery().send_task(RENDER_TASK, args=[request], queue=RENDER_QUEUE)
            try:
                return result.get(timeout=self._timeout_s, propagate=False)
            finally:
                result.forget()

        try:
            payload = await asyncio.to_thread(run)
        except Exception as exc:  # noqa: BLE001 -- celery's timeout and broker errors vary
            raise ToolExecutionError(
                f"the render worker did not answer in time ({type(exc).__name__})", tool="make_file",
            ) from None
        return rendered_from_wire(payload)

    async def render_document(self, fmt: str, title: str, markdown: str, language: str) -> RenderedFile:
        return await self._call({"op": "document", "format": fmt, "title": title, "markdown": markdown,
                                 "language": language})

    async def render_sheets(self, fmt: str, title: str, sheets: Sequence[SheetSpec], language: str) -> RenderedFile:
        return await self._call({
            "op": "sheets", "format": fmt, "title": title, "language": language,
            "sheets": [{"name": s.name, "rows": [list(r) for r in s.rows]} for s in sheets],
        })

    async def render_chart(self, spec: ChartSpec) -> RenderedFile:
        return await self._call({"op": "chart", "chart": spec.as_dict()})

    async def render_diagram(self, spec: DiagramSpec) -> RenderedFile:
        return await self._call({"op": "diagram", "diagram": spec.as_dict()})

    async def thumbnail(self, data: bytes, media_type: str) -> bytes | None:
        # Small and bounded: done here rather than shipping image bytes through Redis.
        from .media_renderers import make_thumbnail

        return await asyncio.to_thread(make_thumbnail, data, media_type)


async def render_request(renderer: Any, request: dict[str, Any]) -> dict[str, Any]:
    """The worker side: one request through the in-process renderer, as JSON."""
    from ..domain.media import parse_chart, parse_diagram, parse_sheets

    try:
        op = request.get("op")
        if op == "document":
            rendered = await renderer.render_document(request["format"], request["title"], request["markdown"],
                                                      request["language"])
        elif op == "sheets":
            rendered = await renderer.render_sheets(request["format"], request["title"],
                                                    parse_sheets(request["sheets"]), request["language"])
        elif op == "chart":
            chart = request["chart"]
            rendered = await renderer.render_chart(parse_chart(chart, language=chart.get("language", "en")))
        elif op == "diagram":
            diagram = request["diagram"]
            rendered = await renderer.render_diagram(parse_diagram(diagram, language=diagram.get("language", "en")))
        else:
            return {"error": "unknown render request", "kind": "validation_error"}
    except ValidationError as exc:
        return {"error": exc.message, "kind": "validation_error"}
    except Exception as exc:  # noqa: BLE001 -- reported, never raised across the queue
        return {"error": type(exc).__name__, "kind": "render_error"}
    return rendered_to_wire(rendered)
