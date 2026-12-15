"""The durable-delivery envelope (Phase E1).

An outbox entry is deliberately *not* a live :class:`~aura_core.domain.events.DomainEvent` --
it is what one looks like after being written down so it can survive the process that published
it dying before any handler ran, or a handler failing for a reason retrying would fix (a
Postgres blip, a timeout). ``payload`` is the event's own ``as_dict()`` -- the same shape
audit/telemetry already render events to -- so decoding it back to a typed event is an explicit,
narrow step (see ``aura_core/triggers/decoders.py``), not a generic, easy-to-get-wrong
deserializer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Collection, Mapping

__all__ = ["OutboxEntry", "scrub_for_erasure"]


def scrub_for_erasure(
    payload: Mapping[str, Any], *, names: Collection[str], pseudonym: str,
) -> tuple[str, Mapping[str, Any] | None]:
    """What account erasure does to one undelivered outbox entry (finding ST-003).

    ``names`` are the ways the erased person appears (their subject, their email). Returns one of:

    * ``("delete", None)`` -- the entry belongs to the person (a document event with their
      ``owner_id``, or any event with their top-level ``user_id``): nothing to keep;
    * ``("rewrite", new)`` -- an audit-bearing entry (a tool-call journal: ``audit`` and
      ``invoked`` lists) naming them: kept, because the audit log is a security record, but with the
      same ``pseudonym`` the audit log's own rows get and no source IP. Without this, an entry
      delivered after erasure would write un-pseudonymised audit rows back (FSA-016);
    * ``("keep", payload)`` -- nothing of the person in it.

    Pure, so both outbox adapters apply exactly the same rule."""
    named = {str(n) for n in names if n}
    if not named:
        return "keep", payload
    if str(payload.get("owner_id") or "") in named or str(payload.get("user_id") or "") in named:
        return "delete", None
    changed = False
    audit: list[Any] = []
    for record in payload.get("audit") or ():
        if isinstance(record, Mapping) and str(record.get("actor") or "") in named:
            record = {**record, "actor": pseudonym, "source_ip": None}
            changed = True
        audit.append(record)
    invoked: list[Any] = []
    for record in payload.get("invoked") or ():
        if isinstance(record, Mapping) and str(record.get("user_id") or "") in named:
            record = {**record, "user_id": pseudonym}
            changed = True
        invoked.append(record)
    if not changed:
        return "keep", payload
    rewritten = dict(payload)
    if "audit" in payload:
        rewritten["audit"] = audit
    if "invoked" in payload:
        rewritten["invoked"] = invoked
    return "rewrite", rewritten


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    id: str
    event_name: str
    payload: Mapping[str, Any]
    created_at: datetime
    attempts: int
