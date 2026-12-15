"""Concrete triggers (Phase E2) and the durable-event decode registry (Phase E1).

One real trigger ships here, not a framework's worth of examples: ``DocumentIngested`` with
``quarantined=True`` is genuinely published today (``aura_core/knowledge/engine.py``, both the
fully- and partially-quarantined paths) and genuinely never consumed by anything -- a document a
user uploaded can be silently short of the content they expect, with no record anywhere that
tells them so. That is exactly the "reaction that must not be lost" this phase exists for.

``DURABLE_EVENT_TYPES`` and the decoders below are kept in lockstep deliberately (see
``tests/unit/test_triggers.py``'s fitness check): a durable event type with no decoder would
enqueue into the outbox and then fail every drain attempt forever.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Mapping

from ..domain.events import DocumentIngested, DomainEvent, ToolCallsRecorded, ToolInvoked
from ..domain.identifiers import CorrelationId, DocumentId, TurnId, UserId, deterministic_uuid
from ..domain.outbox import OutboxEntry
from ..tools.journal import audit_from_record
from .engine import TriggerContext, TriggerSpec

__all__ = ["DEFAULT_TRIGGER_SPECS", "DURABLE_EVENT_TYPES", "decode_durable_event"]


async def _surface_quarantine_insight(event: DomainEvent, context: TriggerContext) -> None:
    assert isinstance(event, DocumentIngested)
    if event.owner_id is None:
        return  # a global (no-owner) ingestion has no user's Today screen to surface on
    doc_key = event.document_id.value if event.document_id else "unknown"
    insight_id = str(
        deterministic_uuid("insight", "document_quarantined", doc_key, str(event.version))
    )
    if event.chunks == 0:
        message = "A document you added was fully excluded from your knowledge base."
    else:
        message = "Part of a document you added was excluded from your knowledge base."
    await context.insight_sink.surface(
        event.owner_id,
        insight_id=insight_id,
        kind="document_quarantined",
        message=message,
        explanation=(
            f"{event.chunks} chunk(s) from this upload (version {event.version}) passed AURA's "
            "safety review and were indexed; the rest looked like embedded instructions rather "
            "than your own content and were left out."
        ),
    )


async def _replay_tool_call_records(event: DomainEvent, context: TriggerContext) -> None:
    """Write a pass's buffered tool-call records where per-call writes used to put them
    (KAN-14, problem 7): audit rows into the audit sink, ``ToolInvoked`` onto the live bus.

    Delivery is at-least-once, so a retry after a partial failure replays rows already written;
    an audit row can then appear twice, never zero times.
    """
    assert isinstance(event, ToolCallsRecorded)
    if event.audit:
        if context.audit is None:
            raise RuntimeError("tool-call audit rows cannot be replayed: no audit sink in context")
        for record in event.audit:
            await context.audit.record(audit_from_record(record))
    if event.invoked:
        if context.live_events is None:
            raise RuntimeError("tool events cannot be replayed: no live bus in context")
        for record in event.invoked:
            await context.live_events.publish(_decode_tool_invoked(record))


DEFAULT_TRIGGER_SPECS: tuple[TriggerSpec, ...] = (
    TriggerSpec(
        name="document_quarantined",
        event_types=(DocumentIngested,),
        predicate=lambda e: bool(e.quarantined),
        action=_surface_quarantine_insight,
    ),
    TriggerSpec(
        name="tool_call_records",
        event_types=(ToolCallsRecorded,),
        predicate=lambda e: True,
        action=_replay_tool_call_records,
    ),
)


def _decode_document_ingested(payload: Mapping[str, Any]) -> DocumentIngested:
    return DocumentIngested(
        correlation_id=CorrelationId(payload["correlation_id"]) if payload.get("correlation_id") else None,
        occurred_at=datetime.fromisoformat(payload["occurred_at"]),
        document_id=DocumentId(payload["document_id"]) if payload.get("document_id") else None,
        version=payload.get("version", 1),
        chunks=payload.get("chunks", 0),
        source_type=payload.get("source_type", "upload"),
        owner_id=UserId(payload["owner_id"]) if payload.get("owner_id") else None,
        quarantined=bool(payload.get("quarantined", False)),
    )


def _decode_tool_invoked(payload: Mapping[str, Any]) -> ToolInvoked:
    return ToolInvoked(
        correlation_id=CorrelationId(payload["correlation_id"]) if payload.get("correlation_id") else None,
        occurred_at=datetime.fromisoformat(payload["occurred_at"]),
        tool=payload.get("tool", ""),
        allowed=bool(payload.get("allowed", True)),
        ok=bool(payload.get("ok", True)),
        duration_ms=float(payload.get("duration_ms", 0.0)),
        error_kind=payload.get("error_kind"),
        user_id=UserId(payload["user_id"]) if payload.get("user_id") else None,
        turn_id=TurnId(payload["turn_id"]) if payload.get("turn_id") else None,
        tainted_context=bool(payload.get("tainted_context", False)),
    )


def _decode_tool_calls_recorded(payload: Mapping[str, Any]) -> ToolCallsRecorded:
    return ToolCallsRecorded(
        correlation_id=CorrelationId(payload["correlation_id"]) if payload.get("correlation_id") else None,
        occurred_at=datetime.fromisoformat(payload["occurred_at"]),
        audit=tuple(payload.get("audit") or ()),
        invoked=tuple(payload.get("invoked") or ()),
    )


_DECODERS: dict[str, Callable[[Mapping[str, Any]], DomainEvent]] = {
    "DocumentIngested": _decode_document_ingested,
    "ToolCallsRecorded": _decode_tool_calls_recorded,
}

DURABLE_EVENT_TYPES: frozenset[type[DomainEvent]] = frozenset({DocumentIngested, ToolCallsRecorded})


def decode_durable_event(entry: OutboxEntry) -> DomainEvent:
    decoder = _DECODERS.get(entry.event_name)
    if decoder is None:
        raise ValueError(f"no decoder registered for durable event {entry.event_name!r}")
    return decoder(entry.payload)
