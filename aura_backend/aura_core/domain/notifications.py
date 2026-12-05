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
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import ValidationError
from .identifiers import UserId

__all__ = [
    "KINDS", "MAX_PARAMS_BYTES", "NotificationKind", "Notification", "NotificationSettings", "QuietHours", "format_clock", "parse_clock",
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
    #: The plan's message or storage allowance is used up. params: limit, plan, resets_at.
    USAGE_LIMIT_REACHED = "usage_limit_reached"
    #: An analyst's project plan waits for the person's review (ADR-065). params: task_id.
    PLAN_READY = "plan_ready"
    #: A project's Engineer task ended. params: task_id, status (succeeded/failed/cancelled).
    TASK_FINISHED = "task_finished"
    #: An Engineer session's turn ended. params: session_id. Phone Engineer tab "Session finished".
    SESSION_FINISHED = "session_finished"
    #: An Engineer session's turn ended failing, or its last command or test failed. params: session_id.
    SESSION_FAILED = "session_failed"
    #: A chat reply arrived for a device that was not watching. params: session_id.
    CHAT_REPLY = "chat_reply"


#: Every kind a notification may have; the settings route accepts only these.
KINDS = (
    NotificationKind.APPROVAL_PENDING, NotificationKind.RUN_FAILED, NotificationKind.PAYMENT_RECEIVED,
    NotificationKind.RENEWAL_DUE, NotificationKind.PAYMENT_PAST_DUE, NotificationKind.USAGE_LIMIT_REACHED,
    NotificationKind.PLAN_READY, NotificationKind.TASK_FINISHED, NotificationKind.SESSION_FINISHED,
    NotificationKind.SESSION_FAILED, NotificationKind.CHAT_REPLY,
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


def format_clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def parse_clock(text: str) -> int:
    """``HH:MM`` (24-hour) to minutes after midnight."""
    try:
        hours, minutes = text.split(":")
        value = int(hours) * 60 + int(minutes)
        if len(hours) == 2 and len(minutes) == 2 and 0 <= int(hours) <= 23 and 0 <= int(minutes) <= 59:
            return value
    except (ValueError, AttributeError):
        pass
    raise ValidationError("time must be HH:MM, 00:00 to 23:59", details={"field": "start/end"})


@dataclass(frozen=True, slots=True)
class QuietHours:
    """A daily window in which no push is sent (the inbox still gets the item). ``start_minute`` and
    ``end_minute`` are minutes after local midnight in ``timezone`` (an IANA name); the window may
    cross midnight (22:00 to 07:00), and equal bounds mean an empty window, not a whole day."""

    enabled: bool = False
    start_minute: int = 22 * 60
    end_minute: int = 7 * 60
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        for name in ("start_minute", "end_minute"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1439:
                raise ValidationError(f"{name} must be a minute of the day, 0 to 1439", details={"field": name})
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValidationError("timezone must be an IANA time zone name", details={"field": "timezone"}) from exc

    def contains(self, moment: datetime) -> bool:
        """Whether ``moment`` (timezone-aware, any zone) falls inside the window. Always False when off."""
        if not self.enabled or self.start_minute == self.end_minute:
            return False
        local = moment.astimezone(ZoneInfo(self.timezone))
        minute = local.hour * 60 + local.minute
        if self.start_minute < self.end_minute:
            return self.start_minute <= minute < self.end_minute
        return minute >= self.start_minute or minute < self.end_minute

    def as_dict(self) -> dict[str, Any]:
        """The wire shape the IDE backend contract names: ``start`` and ``end`` as ``HH:MM``."""
        return {
            "enabled": self.enabled, "start": format_clock(self.start_minute),
            "end": format_clock(self.end_minute), "timezone": self.timezone,
        }


@dataclass(frozen=True, slots=True)
class NotificationSettings:
    """Which kinds the person does not want in their inbox. Everything is on by default, so a new
    kind reaches people until they turn it off."""

    disabled_kinds: frozenset[str] = frozenset()
    updated_at: datetime | None = None
    quiet_hours: QuietHours = QuietHours()
    #: False stops every push and keeps the inbox (IDE backend contract, section 6).
    push_enabled: bool = True

    def __post_init__(self) -> None:
        unknown = sorted(set(self.disabled_kinds) - set(KINDS))
        if unknown:
            raise ValidationError(
                f"unknown notification kind(s): {', '.join(unknown)}", details={"field": "disabled_kinds"},
            )

    def enabled(self, kind: str) -> bool:
        return kind not in self.disabled_kinds

    def as_dict(self) -> dict[str, Any]:
        return {
            "kinds": {kind: self.enabled(kind) for kind in KINDS},
            "push_enabled": self.push_enabled,
            "quiet_hours": self.quiet_hours.as_dict(),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
