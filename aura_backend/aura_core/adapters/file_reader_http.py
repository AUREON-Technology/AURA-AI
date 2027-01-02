"""The file reader service over Railway's private network (``aura_file_reader/app.py``, ADR-096)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from ..observability.logging import get_logger
from ..ports.file_reader import FileReaderUnavailable, ReaderLook

__all__ = ["HttpFileReader"]

logger = get_logger("aura.file_reader")

_JOB_ID = re.compile(r"[0-9a-f]{32}")
#: The most an answer may hold: 2 million characters of text, kept twice (text and pieces), and the
#: files of a repository that a project attached.
MAX_ANSWER_BYTES = 200 * 1024 * 1024


class HttpFileReader:
    def __init__(self, *, url: str, secret: str, transport: Any = None, timeout_s: float = 60.0) -> None:
        self._url = url.rstrip("/")
        self._secret = secret
        self._transport = transport
        self._timeout_s = timeout_s
        self._client: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def __repr__(self) -> str:  # the secret must never reach a log through the object
        return f"HttpFileReader(url={self._url!r})"

    def _http(self) -> Any:
        loop = asyncio.get_running_loop()
        if self._client is None or self._loop is not loop:
            import httpx

            self._client = httpx.AsyncClient(
                base_url=self._url, headers={"authorization": f"Bearer {self._secret}"}, transport=self._transport,
                # A person's file goes to this service and nowhere else: no proxy, no redirect.
                trust_env=False, follow_redirects=False, timeout=httpx.Timeout(self._timeout_s, connect=5.0),
            )
            self._loop = loop
        return self._client

    async def _send(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        import httpx

        try:
            async with self._http().stream(method, path, **kwargs) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_ANSWER_BYTES:
                        raise FileReaderUnavailable("the answer is too large")
                status = response.status_code
        except httpx.HTTPError as exc:
            raise FileReaderUnavailable(type(exc).__name__) from exc
        if status in (204, 404):
            return status, None
        if status not in (200, 202):
            raise FileReaderUnavailable(f"it answered {status}")
        import json

        try:
            found = await asyncio.to_thread(json.loads, bytes(body))
        except ValueError as exc:
            raise FileReaderUnavailable("its answer is not JSON") from exc
        if not isinstance(found, dict):
            raise FileReaderUnavailable("its answer is not an object")
        return status, found

    async def submit(self, name: str, data: bytes, *, kind: str, keep_source: bool, max_chars: int | None,
                     media_s: int) -> str:
        _, found = await self._send("POST", "/files", content=data, params={
            "name": name, "kind": kind, "keep_source": int(keep_source), "max_chars": max_chars or 0, "media_s": media_s,
        })
        job_id = str((found or {}).get("id") or "")
        if not _JOB_ID.fullmatch(job_id):
            raise FileReaderUnavailable("it gave no id")
        return job_id

    async def look(self, job_id: str, *, wait_s: float = 0.0) -> ReaderLook:
        if not _JOB_ID.fullmatch(job_id):
            return ReaderLook("gone")
        status, found = await self._send("GET", f"/files/{job_id}", params={"wait": wait_s})
        if status == 404:
            return ReaderLook("gone")
        state = found.get("state")
        if state == "done":
            return ReaderLook("done", read=found.get("read"))
        if state == "failed":
            return ReaderLook("failed", reason=str(found.get("reason") or "crashed"))
        progress = found.get("progress")
        if isinstance(progress, dict) and all(isinstance(progress.get(k), int) for k in ("done", "total")) \
                and progress.get("unit") in ("pages", "minutes"):
            return ReaderLook("reading", progress=(progress["done"], progress["total"], progress["unit"]))
        return ReaderLook("reading")

    async def forget(self, job_id: str) -> None:
        if not _JOB_ID.fullmatch(job_id):
            return
        try:
            await self._send("DELETE", f"/files/{job_id}")
        except FileReaderUnavailable:
            logger.info("a collected file could not be deleted from the file reader; it drops it by itself")

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()
