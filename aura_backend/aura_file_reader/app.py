"""The private web service the gateway sends files to (ADR-096).

    POST   /files?name=&keep_source=&max_chars=&media_s=&kind=   the file as the body; 202 {id, state}
    GET    /files/{id}?wait=20                                   how far it is, and the answer when done
    DELETE /files/{id}                                           stop reading, or collected: forget it
    GET    /health

Every call but ``/health`` needs the secret the gateway holds. It is never on the internet: Railway
gives it a private address only.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .confine import hide_from_others
from .jobs import Busy, Jobs
from .limits import Limits

__all__ = ["build_app", "create_app"]

MAX_WAIT_S = 25.0


def build_app(*, secret: str, root: Path, limits: Limits) -> Starlette:
    if len(secret) < 32:
        raise ValueError("READER_SECRET must be at least 32 characters")
    jobs = Jobs(root, limits)
    expected = f"Bearer {secret}".encode()

    def allowed(request: Request) -> bool:
        return hmac.compare_digest(request.headers.get("authorization", "").encode(), expected)

    def refuse(status: int, error: str) -> JSONResponse:
        return JSONResponse({"error": error}, status_code=status)

    def number(request: Request, name: str, default: int, most: int) -> int:
        value = int(request.query_params.get(name, default))
        if not 0 <= value <= most:
            raise ValueError(name)
        return value

    async def add(request: Request) -> Response:
        if not allowed(request):
            return refuse(401, "unauthorized")
        try:
            max_chars = number(request, "max_chars", 0, 100_000_000)
            media_s = number(request, "media_s", 0, 4 * 3600)
        except ValueError:
            return refuse(422, "bad_number")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limits.max_bytes:
            return refuse(413, "too_large")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > limits.max_bytes:
                return refuse(413, "too_large")
        kind = request.query_params.get("kind", "document")
        if kind not in ("document", "scan", "recording"):
            return refuse(422, "bad_kind")
        try:
            job = jobs.add(bytes(body), {
                "name": request.query_params.get("name", "file")[:300], "keep_source": request.query_params.get("keep_source") == "1",
                "max_chars": max_chars or None, "media_s": media_s,
            }, kind=kind)
        except Busy:
            return refuse(503, "busy")
        return JSONResponse(job.view(), status_code=202)

    async def look(request: Request) -> Response:
        if not allowed(request):
            return refuse(401, "unauthorized")
        job = jobs.get(request.path_params["id"])
        if job is None:
            return refuse(404, "not_found")
        try:
            wait = min(MAX_WAIT_S, max(0.0, float(request.query_params.get("wait", 0))))
        except ValueError:
            return refuse(422, "bad_number")
        if wait and not job.done.is_set():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(job.done.wait(), timeout=wait)
        if job.state != "done":
            return JSONResponse(job.view())
        answer = await asyncio.to_thread(jobs.answer, job)
        head = json.dumps(job.view())[:-1].encode()
        return Response(head + b', "read": ' + answer + b"}", media_type="application/json")

    async def forget(request: Request) -> Response:
        if not allowed(request):
            return refuse(401, "unauthorized")
        return Response(status_code=204 if await jobs.forget(request.path_params["id"]) else 404)

    async def health(request: Request) -> Response:
        """Ready when every program it needs is there."""
        missing = [p for p in ("soffice", "ffmpeg", "ffprobe", "tesseract") if shutil.which(p) is None]
        return JSONResponse({"status": "ok" if not missing else "missing", "missing": missing},
                            status_code=200 if not missing else 503)

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> Any:
        await jobs.start()
        yield
        await jobs.stop()

    app = Starlette(routes=[
        Route("/files", add, methods=["POST"]), Route("/files/{id}", look, methods=["GET"]),
        Route("/files/{id}", forget, methods=["DELETE"]), Route("/health", health, methods=["GET"]),
    ], lifespan=lifespan)
    app.state.jobs = jobs
    return app


def create_app() -> Starlette:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    secret = os.environ.get("READER_SECRET", "")
    app = build_app(secret=secret, root=Path(os.environ.get("READER_FOLDER", "/tmp/aura-files")), limits=Limits.from_env())
    hide_from_others()
    return app
