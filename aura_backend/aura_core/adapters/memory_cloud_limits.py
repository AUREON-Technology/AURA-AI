"""In-memory cloud consent and sandbox-usage stores: the real substrate for tests and a
single-process run (production: ``postgres_cloud_limits.py``)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Sequence

from ..domain.cloud_sandbox import CloudConsent, SandboxSpan
from ..domain.identifiers import UserId

__all__ = ["InMemoryCloudConsentStore", "InMemorySandboxUsageStore", "clipped_seconds"]


def clipped_seconds(span: SandboxSpan, start: datetime, end: datetime, now: datetime) -> float:
    """The part of ``span`` inside ``[start, end)``; a running span lasts until ``now``."""
    stop = min(span.ended_at or now, end)
    begin = max(span.started_at, start)
    return max(0.0, (stop - begin).total_seconds())


class InMemoryCloudConsentStore:
    def __init__(self) -> None:
        self._rows: dict[str, CloudConsent] = {}

    async def get(self, user_id: UserId) -> CloudConsent | None:
        return self._rows.get(user_id.value)

    async def accept(self, user_id: UserId, notice_version: str, *, at: datetime) -> CloudConsent:
        consent = CloudConsent(user_id=user_id, notice_version=notice_version, accepted_at=at)
        self._rows[user_id.value] = consent
        return consent

    async def withdraw(self, user_id: UserId, *, at: datetime) -> CloudConsent | None:
        current = self._rows.get(user_id.value)
        if current is None:
            return None
        if current.withdrawn_at is None:  # the first withdrawal time is the one on record
            current = replace(current, withdrawn_at=at)
            self._rows[user_id.value] = current
        return current

    async def delete_for_owner(self, user_id: UserId) -> int:
        return 1 if self._rows.pop(user_id.value, None) is not None else 0


class InMemorySandboxUsageStore:
    def __init__(self) -> None:
        self._spans: dict[tuple[str, str], SandboxSpan] = {}

    async def begin(self, span: SandboxSpan) -> None:
        self._spans.setdefault((span.key, span.sandbox_id), span)

    async def end(self, key: str, sandbox_id: str | None, *, at: datetime) -> int:
        closed = 0
        for ident, span in list(self._spans.items()):
            if span.key == key and span.ended_at is None and sandbox_id in (None, span.sandbox_id):
                self._spans[ident] = replace(span, ended_at=max(at, span.started_at))
                closed += 1
        return closed

    async def seconds_used(
        self, *, start: datetime, end: datetime, scope_id: str | None = None,
        owner_id: str | None = None, now: datetime,
    ) -> float:
        total = 0.0
        for span in self._spans.values():
            if scope_id is not None and span.scope_id != scope_id:
                continue
            if owner_id is not None and span.owner_id != owner_id:
                continue
            total += clipped_seconds(span, start, end, now)
        return total

    async def running_count(self) -> int:
        return sum(1 for s in self._spans.values() if s.ended_at is None)

    async def running_count_for(self, owner_id: str) -> int:
        return sum(1 for s in self._spans.values() if s.ended_at is None and s.owner_id == owner_id)

    async def open_spans(self) -> Sequence[SandboxSpan]:
        return [s for s in self._spans.values() if s.ended_at is None]

    async def delete_for_owner(self, owner_id: str) -> int:
        gone = [ident for ident, s in self._spans.items() if s.owner_id == owner_id]
        for ident in gone:
            del self._spans[ident]
        return len(gone)
