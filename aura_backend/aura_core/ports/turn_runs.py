"""Port for a server-run turn's frame log (ADR-072 decision 1)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from ..domain.turn_runs import RunFrame, RunMeta

__all__ = ["TurnRunLog"]


@runtime_checkable
class TurnRunLog(Protocol):
    async def open(self, run_id: str, owner_id: str, session_key: str | None) -> RunMeta: ...

    async def append(self, run_id: str, frame_type: str, data: Mapping[str, object]) -> int:
        """Add a frame; returns its sequence number (from 1, strictly increasing)."""
        ...

    async def read(self, run_id: str, *, after: int = 0, limit: int = 500) -> tuple[RunMeta, list[RunFrame], bool]:
        """Frames with ``seq > after``, oldest first. The bool is ``gap``: frames between ``after``
        and the oldest retained one were dropped by the cap."""
        ...

    async def meta(self, run_id: str) -> RunMeta | None: ...

    async def finish(self, run_id: str, status: str) -> RunMeta:
        """Idempotent: the first terminal status wins."""
        ...

    async def touch(self, run_id: str) -> None:
        """Heartbeat: refreshes ``updated_at`` and the TTLs."""
        ...

    async def claim_session(self, session_key: str, run_id: str, *, ttl_s: int) -> bool: ...

    async def release_session(self, session_key: str, run_id: str) -> None: ...

    async def session_holder(self, session_key: str) -> str | None:
        """The run id holding the session's claim, if any."""
        ...

    async def purge_session(self, owner_id: str, session_id: str) -> int:
        """Delete every run logged for the owner's session (retention, deletion, erasure). Returns
        the number removed; raises when one could not be."""
        ...
