"""Reading an uploaded file off the event loop, a few at a time (ADR-095).

The one call the chat, Library and project upload routes share. Parsing a big document holds memory
and a processor while it runs, so each server process reads at most ``at_once`` files at the same
time; the others wait their turn instead of all starting together. A picture goes to the
deployment's OCR engine when there is one.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from .intake import MAX_TEXT_CHARS, AttachmentRead, is_image, ocr_image_attachment, read_attachment

__all__ = ["FileReading", "READS_AT_ONCE"]

READS_AT_ONCE = 2


class FileReading:
    def __init__(self, *, ocr: Callable[[], Any] = lambda: None, at_once: int = READS_AT_ONCE) -> None:
        # Asked at each read, not kept: the engine is built after this object on some paths.
        self._ocr = ocr
        self._at_once = max(1, int(at_once))
        self._slots: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _gate(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._slots is None or self._loop is not loop:
            self._slots, self._loop = asyncio.Semaphore(self._at_once), loop
        return self._slots

    async def read(self, name: str, data: bytes, *, keep_source: bool = False,
                   max_chars: int | None = MAX_TEXT_CHARS) -> AttachmentRead:
        """:func:`~aura_core.tasks.intake.read_attachment`, and OCR for a picture. Never raises for
        a bad file."""
        async with self._gate():
            read = await asyncio.to_thread(
                read_attachment, name, data, keep_source=keep_source, max_chars=max_chars,
            )
            engine = self._ocr()
            if read.status == "unreadable" and engine is not None and is_image(data):
                read = await ocr_image_attachment(name, data, engine)
            return read
