"""The file reader service, as the gateway sees it (ADR-096)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

__all__ = ["FileReaderService", "FileReaderUnavailable", "ReaderLook"]


class FileReaderUnavailable(Exception):
    """It cannot be reached, is full, or answered something that is not an answer."""


@dataclass(frozen=True, slots=True)
class ReaderLook:
    """How far one file is. ``state``: ``reading``, ``done`` (``read`` holds it), ``failed``
    (``reason``: ``time``, ``memory`` or ``crashed``) or ``gone`` (the service does not know it: it
    was restarted, or the answer waited too long)."""

    state: str
    reason: str = ""
    #: ``(done, total, unit)``, the unit being ``pages`` or ``minutes``.
    progress: tuple[int, int, str] | None = None
    #: The answer as it came, for ``tasks/intake.read_from_dict`` to check.
    read: Any = None


@runtime_checkable
class FileReaderService(Protocol):
    async def submit(self, name: str, data: bytes, *, kind: str, keep_source: bool, max_chars: int | None,
                     media_s: int) -> str:
        """Hand over one file; its id there. Raises :class:`FileReaderUnavailable`."""
        ...

    async def look(self, job_id: str, *, wait_s: float = 0.0) -> ReaderLook:
        """How far it is, waiting up to ``wait_s`` for it to be done. Raises
        :class:`FileReaderUnavailable`."""
        ...

    async def forget(self, job_id: str) -> None:
        """Stop reading it, or delete what was read. Never raises: the service drops it by itself in
        the end."""
        ...
