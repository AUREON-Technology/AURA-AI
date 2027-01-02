"""Storage and sources of system care (ADR-093). Stdlib only (ADR-001)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Protocol, Sequence

from ..domain.care import CareFault, CareRun, CareSchedule, SeenFault, SourceReading

__all__ = ["CareSource", "CareStore"]


class CareSource(Protocol):
    """One place a run reads. It only ever reads."""

    name: str

    async def read(self, since: datetime, until: datetime) -> SourceReading:
        """Raises when it cannot be read; the run goes on without it and says so."""
        ...


class CareStore(Protocol):
    async def schedule(self, job: str) -> CareSchedule | None: ...

    async def save_schedule(self, schedule: CareSchedule, *, expected_updated_at: datetime | None) -> None:
        """``expected_updated_at`` is the version the caller read, ``None`` when there was none. Raises
        ``ConflictError`` when it has changed since, so an edit never undoes another one."""
        ...

    async def advance_schedule(self, job: str, due_at: datetime, next_due_at: datetime | None) -> bool:
        """Move a schedule past ``due_at``. ``True`` for the one caller that moved it."""
        ...

    async def request_run(self, run: CareRun) -> tuple[CareRun, bool]:
        """Queue a run. When one of the same job is already queued or running, that one and ``False``."""
        ...

    async def claim_run(self, now: datetime) -> CareRun | None:
        """The oldest queued run, now running and the caller's alone."""
        ...

    async def finish_run(self, run_id: str, *, state: str, summary: Mapping[str, Any], reason: str | None,
                         now: datetime) -> bool:
        """``False`` when the run was no longer running (another runner had closed it)."""
        ...

    async def close_interrupted(self, started_before: datetime, now: datetime) -> int:
        """Fail every run still marked running that started before then: its runner died."""
        ...

    async def runs(self, *, limit: int) -> list[CareRun]:
        """Newest first."""
        ...

    async def record_faults(self, seen: Sequence[SeenFault], now: datetime) -> Mapping[str, int]:
        """Add to the faults already known, by fingerprint, and create the new ones. A gone fault opens again;
        one set aside keeps its state. Returns ``opened`` and ``came_back``."""
        ...

    async def retire_quiet(self, last_seen_before: datetime, now: datetime) -> int:
        """Open faults not seen since then become ``gone``."""
        ...

    async def retire_others(self, kind: str, keep: Sequence[str], now: datetime) -> int:
        """Open faults of this kind whose fingerprint is not in ``keep`` become ``gone``: the rules changed, and
        these rows are from the old ones."""
        ...

    async def faults(self, *, state: str | None, limit: int) -> list[CareFault]:
        """Most serious first, then the newest sighting."""
        ...

    async def decide_fault(self, fault_id: str, *, state: str, by: str, reason: str | None,
                           now: datetime) -> CareFault | None: ...

    async def unalerted(self, severity: str, *, limit: int) -> list[CareFault]:
        """Open faults of this severity nobody has been told about since they opened."""
        ...

    async def mark_alerted(self, fault_id: str, now: datetime) -> bool:
        """``True`` for the one caller that marked it, so one gateway process sends the alert."""
        ...

    async def value(self, key: str) -> Mapping[str, Any] | None: ...

    async def put_value(self, key: str, value: Mapping[str, Any], now: datetime) -> None: ...

    async def prune(self, *, runs_before: datetime, samples_before: datetime) -> None:
        """Delete old finished runs, and the sample lines of faults not seen since."""
        ...
