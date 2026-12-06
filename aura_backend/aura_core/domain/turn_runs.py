"""Server-run turns (ADR-072 decision 1): the values a turn's frame log is made of.

A server-run turn is consumed by the server in its own task and every frame it yields is appended
to a log; any number of followers (the device that sent it, or another one later) read that log by
sequence number. Stdlib only, as every ``domain`` module.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

__all__ = ["RUN_STATUSES", "TERMINAL_STATUSES", "RunFrame", "RunMeta", "status_for_done_frame"]

RUN_STATUSES = ("running", "waiting_approval", "done", "failed", "stopped", "interrupted")
#: Every status except ``running``: once a run is in one it never leaves it.
TERMINAL_STATUSES = tuple(s for s in RUN_STATUSES if s != "running")


@dataclass(frozen=True, slots=True)
class RunFrame:
    seq: int
    at: datetime
    type: str
    data: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class RunMeta:
    run_id: str
    owner_id: str
    session_key: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    last_seq: int
    #: The oldest retained frame (1 when nothing was dropped by the cap).
    first_seq: int


def status_for_done_frame(frame: Mapping[str, Any]) -> str:
    """A turn that ends holding calls for approval ends the *run* as ``waiting_approval``;
    resuming is a new request carrying ``approval_ids``, exactly as without server-run."""
    return "waiting_approval" if frame.get("needs_confirmation") else "done"
