"""Ports for cloud sandbox consent and hours metering (ADR-072 decision 6, WP-05)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Sequence, runtime_checkable

from ..domain.cloud_sandbox import CloudConsent, SandboxSpan
from ..domain.identifiers import UserId

__all__ = ["CloudConsentStore", "SandboxUsageStore", "SandboxScope", "SandboxScopeResolver"]


@runtime_checkable
class CloudConsentStore(Protocol):
    """Agreement to the cloud notice, one row per person."""

    async def get(self, user_id: UserId) -> CloudConsent | None: ...

    async def accept(self, user_id: UserId, notice_version: str, *, at: datetime) -> CloudConsent:
        """Record agreement to ``notice_version``, replacing any earlier answer."""
        ...

    async def withdraw(self, user_id: UserId, *, at: datetime) -> CloudConsent | None:
        """Mark the answer withdrawn (kept on record). ``None`` if there was none."""
        ...

    async def delete_for_owner(self, user_id: UserId) -> int:
        """Erase the row (account erasure). Returns rows removed."""
        ...


@runtime_checkable
class SandboxUsageStore(Protocol):
    """Sandbox lifetimes, boot to destroy: the source of the hours a person or a team has used.

    A span is keyed by ``(key, sandbox_id)``, so recording the same boot or the same destroy twice
    changes nothing (workers race, and the sweeper repeats).
    """

    async def begin(self, span: SandboxSpan) -> None: ...

    async def end(self, key: str, sandbox_id: str | None, *, at: datetime) -> int:
        """Close the open span of ``sandbox_id`` (or every open span of ``key`` when ``None``).
        Returns how many were closed."""
        ...

    async def seconds_used(
        self, *, start: datetime, end: datetime, scope_id: str | None = None,
        owner_id: str | None = None, now: datetime,
    ) -> float:
        """Seconds of sandbox time inside ``[start, end)``, a running span counted up to ``now``.
        With neither ``scope_id`` nor ``owner_id`` it is the whole platform."""
        ...

    async def running_count(self) -> int:
        """Spans still open: sandboxes running now, across every worker."""
        ...

    async def running_count_for(self, owner_id: str) -> int: ...

    async def open_spans(self) -> Sequence[SandboxSpan]: ...

    async def delete_for_owner(self, owner_id: str) -> int:
        """Erase one person's spans (account erasure). Returns rows removed."""
        ...


@dataclass(frozen=True, slots=True)
class SandboxScope:
    """Whose allowance a person draws on: ``scope_id`` is a workspace id (a team's hours are
    pooled across its ``seats``), ``engineer`` is whether that workspace's plan lets the person
    use the server sandbox (the Engineer and cloud sessions both)."""

    scope_id: str
    seats: int
    engineer: bool


@runtime_checkable
class SandboxScopeResolver(Protocol):
    async def __call__(self, user_id: str) -> SandboxScope | None:
        """The workspace whose plan covers ``user_id``'s sandbox time, or ``None`` when no
        workspace of theirs has a plan with cloud sessions."""
        ...
