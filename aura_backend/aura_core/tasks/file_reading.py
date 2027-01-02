"""Reading an uploaded file, here or in the file reader service (ADR-095, ADR-096).

The one object the chat, Library and project upload routes share. Without the service, or when it
cannot be reached, a file is read in this process, off the event loop and a few at a time: parsing a
big document holds memory and a processor while it runs. A picture then goes to the deployment's OCR
engine when there is one.

With the service, every file but plain text is opened there. Most come back while the upload waits;
a recording or a long scan does not, so the upload answers with the file as *still being read* and a
:class:`Ticket` to ask after it with. Whoever looks next, the person's app or the next turn of the
chat, collects it. :meth:`FileReading.follow` also does, so a file is finished with nobody looking.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Mapping

from ..knowledge.file_types import FAMILY_ARCHIVE, detect_file_type
from ..observability.logging import get_logger
from ..ports.file_reader import FileReaderService, FileReaderUnavailable
from .intake import (
    MAX_TEXT_CHARS, AttachmentRead, is_image, ocr_image_attachment, read_attachment, read_from_dict, reader_kind,
    unread_file,
)

__all__ = ["Begun", "FileReading", "ListeningAllowance", "Looked", "READS_AT_ONCE", "TICKET", "Ticket"]

logger = get_logger("aura.file_reading")

READS_AT_ONCE = 2
#: Where a file's ticket is kept among its details. The leading ``_`` keeps it from every client.
TICKET = "_reader"
#: A file still being read after this long is given up: no reading takes as long.
GIVE_UP_S = 3 * 3600


@dataclass(frozen=True, slots=True)
class Ticket:
    """A file in the service: its id there, the listening time set aside for it and the day that
    time was taken from."""

    job: str
    at: float
    listen_s: int = 0
    day: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"job": self.job, "at": self.at, "listen_s": self.listen_s, "day": self.day}

    @classmethod
    def of(cls, details: Mapping[str, Any]) -> "Ticket | None":
        raw = details.get(TICKET)
        if not isinstance(raw, Mapping) or not raw.get("job"):
            return None
        return cls(job=str(raw["job"]), at=float(raw.get("at") or 0), listen_s=int(raw.get("listen_s") or 0),
                   day=str(raw.get("day") or ""))


@dataclass(frozen=True, slots=True)
class Begun:
    """An upload's first answer. ``read`` is set when the file was read at once; otherwise
    ``ticket``, with what is known of the file so far in ``details``. ``failed`` says that only the
    service could have read more, and it could not be reached: worth trying again."""

    read: AttachmentRead | None = None
    ticket: Ticket | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    failed: bool = False


@dataclass(frozen=True, slots=True)
class Looked:
    """``state``: ``reading`` (``progress`` as details), ``done`` (``read``) or ``failed``."""

    state: str
    read: AttachmentRead | None = None
    progress: Mapping[str, Any] = field(default_factory=dict)


class ListeningAllowance:
    """How much of people's recordings has been listened to today (UTC), in the shared cache.

    The time a recording may take is set aside before it is sent and what it did not use is given
    back, so several uploads at once cannot all spend the same minutes."""

    def __init__(self, cache: Any, *, per_file_s: int, clock: Callable[[], float] = time.time) -> None:
        self._cache, self._per_file_s, self._clock = cache, int(per_file_s), clock

    def _key(self, owner: str, day: str) -> str:
        digest = hashlib.sha256(f"listening\x00{owner}".encode()).hexdigest()[:32]
        return f"aura:listening:v1:{day}:{digest}"

    async def take(self, owner: str, daily_s: int) -> tuple[int, str]:
        """``(seconds set aside, day)``: one file's worth, or what is left of the day."""
        day = datetime.fromtimestamp(self._clock(), timezone.utc).strftime("%Y%m%d")
        key, want = self._key(owner, day), min(self._per_file_s, int(daily_s))
        if want <= 0:
            return 0, day
        used = await self._cache.incr(key, ttl_s=2 * 86_400, amount=want)
        over = min(want, max(0, used - int(daily_s)))
        if over:
            await self._cache.incr(key, ttl_s=2 * 86_400, amount=-over)
        return want - over, day

    async def give_back(self, owner: str, ticket: Ticket, used_s: float) -> None:
        unused = ticket.listen_s - min(ticket.listen_s, math.ceil(max(0.0, used_s)))
        if unused > 0 and ticket.day:
            await self._cache.incr(self._key(owner, ticket.day), ttl_s=2 * 86_400, amount=-unused)


def _listened(read: AttachmentRead | None) -> float:
    """Seconds of sound a finished file used: its own, or its members' together."""
    value = (read.details.get("read_seconds") if read is not None else 0) or 0
    return float(value) if isinstance(value, (int, float)) else 0.0


class FileReading:
    def __init__(self, *, ocr: Callable[[], Any] = lambda: None, at_once: int = READS_AT_ONCE,
                 service: FileReaderService | None = None, allowance: ListeningAllowance | None = None,
                 inline_wait_s: float = 12.0, clock: Callable[[], float] = time.time) -> None:
        # Asked at each read, not kept: the engine is built after this object on some paths.
        self._ocr = ocr
        self._at_once = max(1, int(at_once))
        self._slots: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._service = service
        self._allowance = allowance
        self._inline_wait_s = float(inline_wait_s)
        self._clock = clock
        self._following: set[asyncio.Task[None]] = set()

    @property
    def reads_media(self) -> bool:
        """Whether recordings, film and older Office files are read here, for an app to say so."""
        return self._service is not None

    def _gate(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._slots is None or self._loop is not loop:
            self._slots, self._loop = asyncio.Semaphore(self._at_once), loop
        return self._slots

    async def read(self, name: str, data: bytes, *, keep_source: bool = False,
                   max_chars: int | None = MAX_TEXT_CHARS) -> AttachmentRead:
        """Read here, and now: :func:`~aura_core.tasks.intake.read_attachment`, and OCR for a picture.
        Never raises for a bad file."""
        async with self._gate():
            read = await asyncio.to_thread(
                read_attachment, name, data, keep_source=keep_source, max_chars=max_chars,
            )
            engine = self._ocr()
            if read.status == "unreadable" and engine is not None and is_image(data):
                read = await ocr_image_attachment(name, data, engine)
            return read

    async def begin(self, name: str, data: bytes, *, owner: str, daily_listen_s: int, keep_source: bool = False,
                    max_chars: int | None = MAX_TEXT_CHARS) -> Begun:
        """Start reading a file, wherever that is best, and wait a little for it."""
        kind, decoded = await asyncio.to_thread(detect_file_type, name, data)
        how = reader_kind(kind, decoded) if self._service is not None else None
        if how is None:
            return Begun(read=await self.read(name, data, keep_source=keep_source, max_chars=max_chars))
        details = {"type": kind.code, "label": kind.label, "family": kind.family,
                   **({"claimed": kind.claimed} if kind.claimed else {})}
        listen_s, day = 0, ""
        if self._allowance is not None and (how == "recording" or kind.family in (FAMILY_ARCHIVE, "email")):
            listen_s, day = await self._allowance.take(owner, daily_listen_s)
        if how == "recording" and not listen_s:
            return Begun(read=unread_file(name, details, "allowance",
                                          "attached, but today's listening time is used up; attach it again tomorrow"))
        ticket = Ticket(job="", at=self._clock(), listen_s=listen_s, day=day)
        try:
            job = await self._service.submit(name, data, kind=how, keep_source=keep_source, max_chars=max_chars,
                                             media_s=listen_s)
        except FileReaderUnavailable as exc:
            logger.warning("the file reader could not take a file (%s); reading what can be read here", exc)
            await self.close(owner, ticket, None)
            read = await self.read(name, data, keep_source=keep_source, max_chars=max_chars)
            return Begun(read=read, failed=read.details.get("reason") == "needs_converter")
        ticket = Ticket(job=job, at=ticket.at, listen_s=listen_s, day=day)
        looked = await self.look(name, details, ticket, wait_s=self._inline_wait_s)
        if looked.state == "reading":
            return Begun(ticket=ticket, details={**details, **looked.progress, TICKET: ticket.as_dict()})
        await self.close(owner, ticket, looked.read)
        if looked.read is None:
            return Begun(read=unread_file(name, details, "damaged", "attached, but reading it did not finish"), failed=True)
        return Begun(read=looked.read)

    async def look(self, name: str, details: Mapping[str, Any], ticket: Ticket, *, wait_s: float = 0.0) -> Looked:
        """How far a file is. Changes nothing: whoever finishes it calls :meth:`close` after the
        answer is safely kept."""
        if self._service is None:
            return Looked("failed")
        try:
            found = await self._service.look(ticket.job, wait_s=wait_s)
        except FileReaderUnavailable:
            return Looked("reading" if self._clock() - ticket.at < GIVE_UP_S else "failed")
        if found.state == "done":
            try:
                return Looked("done", read=await asyncio.to_thread(read_from_dict, found.read))
            except ValueError:
                logger.warning("the file reader gave an answer that is not a read file")
                return Looked("failed")
        if found.state == "failed" and found.reason in ("time", "memory"):
            reason, why = (("time", "attached, but reading it took too long") if found.reason == "time"
                           else ("too_large", "attached, but it needs more memory than a file may use"))
            return Looked("done", read=unread_file(name, details, reason, why))
        if found.state != "reading" or self._clock() - ticket.at > GIVE_UP_S:
            return Looked("failed")
        if found.progress is None:
            return Looked("reading")
        done, total, unit = found.progress
        return Looked("reading", progress={"progress_done": done, "progress_total": total, "progress_unit": unit})

    async def close(self, owner: str, ticket: Ticket, read: AttachmentRead | None) -> None:
        """The answer is kept, or the file was removed: delete it there and give back the listening
        time it did not use. Call it once for a file."""
        if self._allowance is not None and ticket.listen_s:
            try:
                await self._allowance.give_back(owner, ticket, _listened(read))
            except Exception:  # noqa: BLE001 - the file is read; a day's count off by one file is not worth losing it
                logger.warning("listening time could not be given back", exc_info=True)
        if self._service is not None and ticket.job:
            await self._service.forget(ticket.job)

    def follow(self, settle: Callable[[float], Awaitable[bool]], *, every_s: float = 2.0) -> None:
        """Call ``settle(wait_s)`` until it says the file is finished, in the background."""
        async def go() -> None:
            until = self._clock() + GIVE_UP_S + 60
            while self._clock() < until:
                try:
                    if await settle(20.0):
                        return
                except Exception:  # noqa: BLE001 - looked at again; the app looking also finishes it
                    logger.warning("a file being read could not be finished yet", exc_info=True)
                    await asyncio.sleep(10)
                await asyncio.sleep(every_s)

        task = asyncio.create_task(go())
        self._following.add(task)
        task.add_done_callback(self._following.discard)

    async def aclose(self) -> None:
        """Stop following. The files themselves go on, and are collected by whoever looks next."""
        for task in list(self._following):
            task.cancel()
        await asyncio.gather(*self._following, return_exceptions=True)
        closer = getattr(self._service, "close", None)
        if closer is not None:
            await closer()
