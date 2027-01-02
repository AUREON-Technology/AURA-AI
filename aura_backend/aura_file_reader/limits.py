"""Every limit of the file reader, read once from the environment at start-up."""

from __future__ import annotations

import os
from dataclasses import dataclass

__all__ = ["Limits"]


def _int(name: str, default: int, low: int, high: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    value = int(raw)
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True, slots=True)
class Limits:
    #: The largest file taken, and a little more than the gateway's own 25 MB.
    max_bytes: int = 26 * 1024 * 1024
    #: Memory one file's processes may use together.
    memory_bytes: int = 1536 * 1024 * 1024
    #: How long one file may take, in seconds: an office file or a picture; a PDF, an archive or an
    #: email, which can hold scans; a recording or a film, which keeps what it has heard by then.
    document_s: int = 60
    scan_s: int = 600
    recording_s: int = 1200
    #: Files read at the same time. Recordings have places of their own, so one never keeps a Word
    #: file waiting.
    documents_at_once: int = 2
    recordings_at_once: int = 1
    #: Files waiting for their turn. Past it the service says it is busy.
    max_waiting: int = 40
    #: How long a finished text waits to be collected.
    keep_s: int = 6 * 3600

    @classmethod
    def from_env(cls) -> "Limits":
        d = cls()
        return cls(
            max_bytes=_int("READER_MAX_BYTES", d.max_bytes, 1024, 200 * 1024 * 1024),
            memory_bytes=_int("READER_MEMORY_BYTES", d.memory_bytes, 256 * 1024 * 1024, 16 * 1024**3),
            document_s=_int("READER_DOCUMENT_S", d.document_s, 5, 600),
            scan_s=_int("READER_SCAN_S", d.scan_s, 30, 3600),
            recording_s=_int("READER_RECORDING_S", d.recording_s, 30, 7200),
            documents_at_once=_int("READER_DOCUMENTS_AT_ONCE", d.documents_at_once, 1, 16),
            recordings_at_once=_int("READER_RECORDINGS_AT_ONCE", d.recordings_at_once, 1, 8),
            max_waiting=_int("READER_MAX_WAITING", d.max_waiting, 1, 1000),
            keep_s=_int("READER_KEEP_S", d.keep_s, 60, 86_400),
        )

    def seconds_for(self, kind: str) -> int:
        """``kind``: ``document``, ``scan`` or ``recording``."""
        return {"scan": self.scan_s, "recording": self.recording_s}.get(kind, self.document_s)
