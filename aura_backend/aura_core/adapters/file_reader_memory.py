"""In-memory :class:`~aura_core.ports.file_reader.FileReaderService`.

The real substrate for tests and a single-process local run: it reads each file here, with whatever
:class:`~aura_core.tasks.intake.Opener` it is given. ``hold`` keeps a file *being read* until
:meth:`release`, which is what a long recording looks like from outside.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from ..ports.file_reader import FileReaderUnavailable, ReaderLook

__all__ = ["InMemoryFileReader"]


class InMemoryFileReader:
    def __init__(self, *, opener: Any = None, hold: bool = False) -> None:
        self.opener = opener
        self.hold = hold
        #: Set to answer as a service that cannot be reached.
        self.down = False
        self.progress: tuple[int, int, str] | None = None
        #: What each file was sent with, by id, and the ids that were deleted again.
        self.asked: dict[str, dict[str, Any]] = {}
        self.forgotten: list[str] = []
        self._files: dict[str, tuple[str, bytes]] = {}
        self._failed: dict[str, str] = {}

    def _reachable(self) -> None:
        if self.down:
            raise FileReaderUnavailable("it is down")

    def release(self, *, failed: str = "") -> None:
        """Every file held is done, or ``failed`` for this reason."""
        self.hold = False
        if failed:
            self._failed = dict.fromkeys(self._files, failed)

    def lose(self) -> None:
        """It was restarted."""
        self._files.clear()

    async def submit(self, name: str, data: bytes, *, kind: str, keep_source: bool, max_chars: int | None,
                     media_s: int) -> str:
        self._reachable()
        job_id = uuid.uuid4().hex
        self._files[job_id] = (name, data)
        self.asked[job_id] = {"name": name, "kind": kind, "keep_source": keep_source, "max_chars": max_chars, "media_s": media_s}
        return job_id

    async def look(self, job_id: str, *, wait_s: float = 0.0) -> ReaderLook:
        from ..tasks.intake import read_attachment, read_to_dict

        self._reachable()
        if job_id not in self._files:
            return ReaderLook("gone")
        if self.hold:
            await asyncio.sleep(min(wait_s, 0.01))
            return ReaderLook("reading", progress=self.progress)
        if job_id in self._failed:
            return ReaderLook("failed", reason=self._failed[job_id])
        name, data = self._files[job_id]
        asked = self.asked[job_id]
        read = await asyncio.to_thread(read_attachment, name, data, keep_source=asked["keep_source"],
                                       max_chars=asked["max_chars"], opener=self.opener)
        return ReaderLook("done", read=read_to_dict(read))

    async def forget(self, job_id: str) -> None:
        self.forgotten.append(job_id)
        self._files.pop(job_id, None)
