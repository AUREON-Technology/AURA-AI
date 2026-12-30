"""In-app notifications: a person's inbox of things the system wants them to see.

**A notification is a kind and its parameters, never prose.** The client renders and translates it
(``kind`` plus ``params``), so the server holds no user-visible text, and a notification can
never carry a person's own content: only identifiers, counts, plan names and dates that the server
already knows. In particular no credential travels in one -- an approval notification names the tool
and the conversation, not the ``approval_id`` that would release the call (read ``GET /approvals``
for that).

A notification may carry a ``dedupe_key``: the same key for the same person is stored once, so an
event that is reported twice (a retried billing cycle, a turn held twice) is one notification.

Stdlib only (ADR-001).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import ValidationError
from .identifiers import UserId

__all__ = [
    "KINDS", "MAX_PARAMS_BYTES", "NotificationKind", "Notification", "NotificationSettings", "QuietHours",
]


class NotificationKind:
    #: A side-effecting call is waiting for the person's approval. params: tool, tools, count, session_id.
    APPROVAL_PENDING = "approval_pending"
    #: An agent run ended without finishing. params: run_id, agent_id, status.
    RUN_FAILED = "run_failed"
    #: A subscription payment was applied. params: workspace_id, plan_id, amount_piastres, period_end.
    PAYMENT_RECEIVED = "payment_received"
    #: A renewal is coming up. params: workspace_id, amount_piastres, expires_at.
    RENEWAL_DUE = "renewal_due"
    #: A payment was missed. params: workspace_id, grace_until.
    PAYMENT_PAST_DUE = "payment_past_due"
    #: A price or VAT increase reaches this subscription's renewals (WP-17, D-BILL-21).
    #: params: workspace_id, plan_id, amount_piastres, effective_from.
    PRICE_CHANGE = "price_change"
    #: The plan's message or storage allowance is used up. params: limit, plan, resets_at.
    USAGE_LIMIT_REACHED = "usage_limit_reached"
    #: An analyst's project plan waits for the person's review (ADR-065). params: task_id.
    PLAN_READY = "plan_ready"
    #: A project's Engineer task ended. params: task_id, status (succeeded/failed/cancelled).
    TASK_FINISHED = "task_finished"
    #: The assistant answered in a phone-linked IDE session, or a background chat finished -- never
    #: an interactive reply the person is watching. params: session_id, link_id.
    CHAT_REPLY = "chat_reply"
    #: A phone-linked IDE code session ended. params: session_id, link_id.
    SESSION_FINISHED = "session_finished"
    SESSION_FAILED = "session_failed"
    #: The person's membership of a team ended (removed, left, or the team was deleted) and their
    #: pending tasks that read the team were cancelled (FR-AG-04). params: workspace_id, tasks_cancelled.
    MEMBERSHIP_ENDED = "membership_ended"
    #: The time the person asked to be reminded of a task (ADR-091). params: task_id, at.
    TASK_REMINDER = "task_reminder"


#: Every kind a notification may have; the settings route accepts only these.
KINDS = (
    NotificationKind.APPROVAL_PENDING, NotificationKind.RUN_FAILED, NotificationKind.PAYMENT_RECEIVED,
    NotificationKind.RENEWAL_DUE, NotificationKind.PAYMENT_PAST_DUE, NotificationKind.PRICE_CHANGE,
    NotificationKind.USAGE_LIMIT_REACHED,
    NotificationKind.PLAN_READY, NotificationKind.TASK_FINISHED, NotificationKind.CHAT_REPLY,
    NotificationKind.SESSION_FINISHED, NotificationKind.SESSION_FAILED, NotificationKind.MEMBERSHIP_ENDED,
    NotificationKind.TASK_REMINDER,
)
#: A notification's parameters are identifiers and short values; this is a generous ceiling.
MAX_PARAMS_BYTES = 2048


@dataclass(frozen=True, slots=True)
class Notification:
    id: str
    owner_id: UserId
    kind: str
    created_at: datetime
    params: Mapping[str, Any] = field(default_factory=dict)
    read_at: datetime | None = None
    dedupe_key: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValidationError(f"unknown notification kind {self.kind!r}", details={"field": "kind"})
        try:
            size = len(json.dumps(dict(self.params), sort_keys=True).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise ValidationError("notification params must be JSON values") from exc
        if size > MAX_PARAMS_BYTES:
            raise ValidationError("notification params are too large", details={"limit_bytes": MAX_PARAMS_BYTES})

    @property
    def is_read(self) -> bool:
        return self.read_at is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "params": dict(self.params),
            "read": self.is_read,
            "created_at": self.created_at.isoformat(),
            "read_at": self.read_at.isoformat() if self.read_at else None,
        }


_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _minutes(value: str, name: str) -> int:
    match = _HHMM.match(str(value or ""))
    if match is None:
        raise ValidationError(f"{name} must be HH:MM (24-hour)", details={"field": name})
    return int(match.group(1)) * 60 + int(match.group(2))


@dataclass(frozen=True, slots=True)
class QuietHours:
    """A daily window in which pushes are held back. The inbox still records everything; only the
    nudge to a locked phone is silenced. A window may cross midnight (``22:00`` -> ``07:00``)."""

    enabled: bool = False
    start: str = "22:00"
    end: str = "07:00"
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        _minutes(self.start, "quiet_hours.start")
        _minutes(self.end, "quiet_hours.end")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValidationError(
                "quiet_hours.timezone must be an IANA timezone name", details={"field": "quiet_hours.timezone"},
            ) from exc

    def active(self, now: datetime) -> bool:
        if not self.enabled:
            return False
        moment = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        local = moment.astimezone(ZoneInfo(self.timezone))
        minute = local.hour * 60 + local.minute
        start, end = _minutes(self.start, "start"), _minutes(self.end, "end")
        if start == end:
            return False
        return start <= minute < end if start < end else (minute >= start or minute < end)

    def as_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "start": self.start, "end": self.end, "timezone": self.timezone}


@dataclass(frozen=True, slots=True)
class NotificationSettings:
    """Which kinds the person does not want in their inbox. Everything is on by default, so a new
    kind reaches people until they turn it off."""

    disabled_kinds: frozenset[str] = frozenset()
    updated_at: datetime | None = None
    #: ``False`` stops every push and keeps the inbox.
    push_enabled: bool = True
    quiet_hours: QuietHours = QuietHours()

    def __post_init__(self) -> None:
        unknown = sorted(set(self.disabled_kinds) - set(KINDS))
        if unknown:
            raise ValidationError(
                f"unknown notification kind(s): {', '.join(unknown)}", details={"field": "disabled_kinds"},
            )

    def enabled(self, kind: str) -> bool:
        return kind not in self.disabled_kinds

    def push_allowed(self, kind: str, now: datetime) -> bool:
        """Whether a push of ``kind`` may be sent now: the kind is on, pushes are on, and it is not
        quiet hours."""
        return self.enabled(kind) and self.push_enabled and not self.quiet_hours.active(now)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kinds": {kind: self.enabled(kind) for kind in KINDS},
            "push_enabled": self.push_enabled,
            "quiet_hours": self.quiet_hours.as_dict(),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
