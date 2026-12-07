"""One pass's tool-call records, buffered and written once (KAN-14, problem 7).

A tool call used to await two writes of its own on the turn's path: an audit row
(``ToolRegistry._audit_call``) and a ``ToolInvoked`` publish (``_publish``). A pass of *k* calls
therefore cost about *2k* writes before the run recorder's own. The journal turns that into one:
the registry appends to it without awaiting anything, and the run recorder hands it to the
durable outbox as a single :class:`~aura_core.domain.events.ToolCallsRecorded` when the pass ends.

What stays immediate, on purpose: the ``attempted`` audit row of a side-effecting call. It exists
to say "a call to change the world was let through" *before* the tool runs (KAN-204), so a crash
mid-call still leaves it behind. Buffering it until the end of the pass would defeat that, so the
registry writes it through the same outbox straight away (one entry for that call).

Delivery is the outbox's: at-least-once, and later than the call -- the audit row and the live
``ToolInvoked`` reach their sinks when the drain runs, not when the tool returns.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from ..domain.events import ToolCallsRecorded, ToolInvoked
from ..ports.runtime import AuditEvent

__all__ = ["ToolCallJournal", "audit_to_record", "audit_from_record"]


def audit_to_record(event: AuditEvent) -> dict[str, Any]:
    """An audit event as the JSON-safe dict the outbox stores (``at`` stamped now if unset)."""
    if event.at is None:
        event.at = datetime.now(timezone.utc)
    return event.as_dict()


def audit_from_record(record: Mapping[str, Any]) -> AuditEvent:
    at = record.get("at")
    return AuditEvent(
        action=str(record.get("action", "")),
        actor=str(record.get("actor", "")),
        actor_role=str(record.get("actor_role", "")),
        resource=str(record.get("resource", "")),
        outcome=str(record.get("outcome", "")),
        correlation_id=str(record.get("correlation_id", "")),
        at=datetime.fromisoformat(at) if at else None,
        detail=record.get("detail") or {},
        source_ip=record.get("source_ip"),
    )


class ToolCallJournal:
    """An in-memory buffer; nothing here awaits. One per run, drained at each pass boundary."""

    def __init__(self) -> None:
        self._audit: list[dict[str, Any]] = []
        self._invoked: list[dict[str, Any]] = []

    def add_audit(self, event: AuditEvent) -> None:
        self._audit.append(audit_to_record(event))

    def add_invoked(self, event: ToolInvoked) -> None:
        self._invoked.append(event.as_dict())

    def __len__(self) -> int:
        return len(self._audit) + len(self._invoked)

    def take(self) -> ToolCallsRecorded | None:
        """Everything buffered so far as one event, or ``None`` when nothing is."""
        if not self:
            return None
        audit, invoked = tuple(self._audit), tuple(self._invoked)
        self._audit, self._invoked = [], []
        return ToolCallsRecorded(audit=audit, invoked=invoked)
