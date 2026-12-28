"""Plans: what a workspace may use (SaaS phase 1, spec §5.3). Stdlib only (ADR-001).

A workspace has exactly one plan (plans follow the workspace, not the person). Every limit is data
in a :data:`PlanLimits`; nothing compares a plan's *name*. The built-in numbers are placeholders
until the owner sets prices and limits (spec §8.1); ``AURA_PLAN_CATALOGUE`` replaces the whole
catalogue with JSON of the same shape, no code change.

Usage is counted per workspace per UTC calendar month (``YYYY-MM``) until billing (Plan D) moves
the period to each subscription's own renewal date. Storage is a running total, not monthly.

Daily and hourly windows (owner decision 2026-12-20, ``docs/plans/context-meter-daily-limits_plan.md``):
a plan may also give a daily allowance of messages and of tokens, refilled at midnight in
``AURA_LIMITS_DAY_TZ`` (UTC by default), and let any one clock hour use at most
``hour_share_percent`` of that day. The month stays as an outer ceiling. The same counters hold all
three, told apart by their period text: ``2026-12`` (month), ``2026-12-20`` (day) and
``2026-12-20T14`` (hour). The month turns in the same zone as the day (2026-12-28), so on the 1st both
open together.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
import math
from datetime import datetime, timedelta, timezone, tzinfo
from types import MappingProxyType
from typing import Any, Mapping

from .errors import AuraError, ConfigurationError
from .tenancy import WorkspaceKind

__all__ = [
    "PlanLimits",
    "Entitlement",
    "TokenLimitOverride",
    "PlanLimitOverride",
    "PLAN_LIMIT_FIELDS",
    "CODING_LIMIT_FIELD",
    "PlanToolCap",
    "PLAN_CAPPABLE_TOOLS",
    "DEFAULT_CATALOGUE",
    "DEFAULT_PLAN",
    "STORAGE_PERIOD",
    "PlanLimitError",
    "load_catalogue",
    "monthly_message_limit",
    "token_metric",
    "coding_token_metric",
    "member_messages_metric",
    "period_for",
    "period_resets_at",
    "GENERATED_KINDS",
    "generated_metric",
    "day_period",
    "hour_period",
    "day_resets_at",
    "hour_resets_at",
    "hour_allowance",
    "daily_message_limit",
    "limits_tz",
]

DEFAULT_PLAN = "free"
#: Storage is a running total; its counter lives under this period, not a month.
STORAGE_PERIOD = "all"
_MIB = 1024 * 1024
_GIB = 1024 * _MIB


@dataclass(frozen=True, slots=True)
class PlanLimits:
    id: str
    messages_per_month: int
    #: True: ``messages_per_month`` is per seat, pooled across the workspace (Team).
    messages_pooled_per_seat: bool
    engineer: bool
    storage_bytes: int
    min_seats: int
    max_seats: int
    #: Which workspaces may hold this plan (Pro is personal, Team is for teams).
    workspace_kinds: frozenset[WorkspaceKind]
    #: Model tokens (prompt + completion) each member may use per month in a workspace on this
    #: plan. Per person, never pooled: one heavy user cannot spend a teammate's share. 0 means no
    #: token limit, which is what a catalogue written before this field existed gets.
    tokens_per_user_per_month: int = 0
    #: Per-person calls per UTC day for named tools (WP-TL-08, FR-TL-02): ``(("web_search", 20), ...)``.
    #: A tool not named here falls back to the operator-wide ``AURA_TOOLS_DAILY_CAPS``; empty (the
    #: default, and what every built-in plan has until the owner sets figures) names no plan cap.
    tool_daily_calls: tuple[tuple[str, int], ...] = ()
    #: ADR-084: what each person may make a month. 0 turns that kind off for the plan. A catalogue
    #: that does not name them gets the Free placeholders (owner decision 2026-12-20).
    files_per_month: int = 20
    images_per_month: int = 10
    videos_per_month: int = 0
    #: How much made files one person keeps, and for how many days (0: until they delete them).
    generated_storage_bytes: int = 50 * _MIB
    generated_retention_days: int = 30
    #: Whether people on this plan may make files by running code in the server sandbox
    #: (``make_files_with_code``). ``None``: a catalogue that does not say -- then a plan with videos
    #: has it, as before (review of #590, 2026-12-21: the gate is its own flag, not the videos figure).
    code_files: bool | None = None
    #: Whether people on this plan may use cloud sessions and their sandbox hours (ADR-072). Its own
    #: flag, not ``engineer``: every plan includes the Engineer on the person's own computer since
    #: 2026-12-15, but the server sandbox costs money by the hour, so it is Pro and Team only
    #: (docs/plans/cloud-sessions-launch_plan.md). A catalogue that does not say gives it to nobody.
    cloud_sessions: bool = False

    def allows_code_files(self) -> bool:
        return self.code_files if self.code_files is not None else self.videos_per_month > 0

    def generated_allowance(self, kind: str) -> int:
        """Per person per month for ``files``, ``images`` or ``videos``."""
        return {"files": self.files_per_month, "images": self.images_per_month,
                "videos": self.videos_per_month}[kind]
    #: Messages a workspace may send per day (pooled per seat like the month on Team). 0: no daily limit.
    messages_per_day: int = 0
    #: Model tokens each member may use per day in a workspace on this plan. 0: no daily limit.
    tokens_per_user_per_day: int = 0
    #: The most of a day's allowance one clock hour may use, in percent (1-99). 0 or 100: no hourly
    #: limit. What an hour leaves unused stays in the day's total.
    hour_share_percent: int = 0
    #: Tokens each member may use a month in Engineer turns, counted apart from chat (2026-12-28,
    #: docs/plans/usable-plan-limits_plan.md). ``None`` (the default, and every built-in plan until the
    #: owner sets a figure): coding counts against the chat tokens, as before. 0: its own count, no limit.
    coding_tokens_per_user_per_month: int | None = None

    def tool_daily_cap(self, tool: str) -> int | None:
        for name, calls in self.tool_daily_calls:
            if name == tool:
                return calls if calls >= 1 else None
        return None


@dataclass(frozen=True, slots=True)
class TokenLimitOverride:
    """A SuperAdmin's monthly token limit for one person, set in the console. It replaces the
    plan's per-member allowance in every workspace they work in; ``0`` means no limit."""

    user_id: str
    tokens_per_month: int
    updated_at: datetime
    updated_by: str


#: Tools whose per-person daily calls a plan may cap from the console (WP-TL-08). Fixed, not read from the
#: registry, so every worker asks the plan about exactly these tools and a cap set on one worker holds on
#: all of them. These are the two that spend the operator's search quota and outbound bandwidth.
PLAN_CAPPABLE_TOOLS: tuple[str, ...] = ("fetch_url", "web_search")


#: The figures a SuperAdmin may set per plan in the console (``PlanLimitOverride``), in the order the
#: console shows them. Each is a non-negative integer; 0 means "no limit" for that window.
PLAN_LIMIT_FIELDS: tuple[str, ...] = (
    "messages_per_day", "hour_share_percent", "tokens_per_user_per_day",
    "messages_per_month", "tokens_per_user_per_month",
)

#: The one figure that may also be "not set": ``None`` means coding shares the chat tokens.
CODING_LIMIT_FIELD = "coding_tokens_per_user_per_month"


@dataclass(frozen=True, slots=True)
class PlanLimitOverride:
    """A SuperAdmin's limits for one plan, set in the console. Every field in ``PLAN_LIMIT_FIELDS``
    replaces the catalogue's figure for that plan; deleting the row returns to the catalogue."""

    plan_id: str
    messages_per_day: int
    hour_share_percent: int
    tokens_per_user_per_day: int
    messages_per_month: int
    tokens_per_user_per_month: int
    updated_at: datetime
    updated_by: str
    #: ``None``: coding shares the chat tokens (``PlanLimits.coding_tokens_per_user_per_month``).
    coding_tokens_per_user_per_month: int | None = None

    def figures(self) -> dict[str, int | None]:
        return {**{name: int(getattr(self, name)) for name in PLAN_LIMIT_FIELDS},
                CODING_LIMIT_FIELD: self.coding_tokens_per_user_per_month}


@dataclass(frozen=True, slots=True)
class PlanToolCap:
    """A SuperAdmin's daily per-person cap for one tool on one plan, set in the console. It wins over the
    catalogue's ``tool_daily_calls`` and the operator-wide ``AURA_TOOLS_DAILY_CAPS``; ``calls == 0`` means
    no cap on that plan (it lifts the other two). Deleting the row returns to the catalogue."""

    plan_id: str
    tool: str
    calls: int
    updated_at: datetime
    updated_by: str


@dataclass(frozen=True, slots=True)
class Entitlement:
    workspace_id: str
    plan_id: str
    seats: int
    #: ``manual`` (an operator set it) or ``subscription`` (billing set it, Plan D).
    source: str
    updated_at: datetime
    updated_by: str


_BOTH = frozenset({WorkspaceKind.PERSONAL, WorkspaceKind.TEAM})

DEFAULT_CATALOGUE: Mapping[str, PlanLimits] = MappingProxyType({
    # Token allowances are placeholders sized from the message limits (a turn is ~1-3k tokens).
    # Every plan includes the Engineer, so every customer can use the desktop IDE (owner decision
    # 2026-12-15, docs/plans/desktop-ide-all-plans_plan.md). Free still has its own message and
    # token limits. ``AURA_PLAN_CATALOGUE`` can still turn it off for a plan.
    # Made files, images and videos per person a month, their storage and retention: the owner's
    # placeholders of 2026-12-20 (ADR-084).
    # Placeholders until the owner sets prices and limits (spec §8.1); the console's Plan limits page
    # or ``AURA_PLAN_CATALOGUE`` replace them. Every plan includes the Engineer, so every customer can
    # use the desktop IDE (owner decision 2026-12-15, docs/plans/desktop-ide-all-plans_plan.md).
    # The day is the main allowance and the month a ceiling (owner decision 2026-12-20).
    "free": PlanLimits(
        "free", 150, False, True, 25 * _MIB, 1, 3, _BOTH, 600_000,
        messages_per_day=10, tokens_per_user_per_day=40_000, hour_share_percent=40,
        # Made files, images and videos per person a month, their storage and retention: the
        # owner's placeholders of 2026-12-20 (ADR-084).
        files_per_month=20, images_per_month=10, videos_per_month=0,
        generated_storage_bytes=50 * _MIB, generated_retention_days=30, code_files=False,
    ),
    "pro": PlanLimits(
        "pro", 1500, False, True, 1 * _GIB, 1, 1, frozenset({WorkspaceKind.PERSONAL}), 3_000_000,
        messages_per_day=80, tokens_per_user_per_day=200_000, hour_share_percent=30,
        files_per_month=300, images_per_month=200, videos_per_month=20,
        generated_storage_bytes=1 * _GIB, generated_retention_days=0, code_files=True,
        cloud_sessions=True,
    ),
    "team": PlanLimits(
        "team", 1500, True, True, 5 * _GIB, 2, 50, frozenset({WorkspaceKind.TEAM}), 3_000_000,
        messages_per_day=80, tokens_per_user_per_day=200_000, hour_share_percent=30,
        files_per_month=300, images_per_month=200, videos_per_month=20,
        generated_storage_bytes=2 * _GIB, generated_retention_days=0, code_files=True,
        cloud_sessions=True,
    ),
})


class PlanLimitError(AuraError):
    """The workspace's plan does not allow this (402). ``details`` say which limit, how much was
    used and allowed, and when a monthly limit resets, so the client can word it."""

    kind = "plan_limit"
    http_status = 402

    def __init__(
        self, message: str, *, limit: str, plan: str, used: int, allowed: int,
        resets_at: datetime | None = None, window: str | None = None, scope: str | None = None,
        upgrade: Mapping[str, Any] | None = None,
    ) -> None:
        details: dict[str, Any] = {
            "limit": limit, "plan": plan, "used": used, "allowed": allowed,
            "resets_at": resets_at.isoformat() if resets_at else None,
        }
        # ``hour``, ``day`` or ``month`` for a messages or tokens limit (2026-12-20). Older apps
        # ignore it and still read ``resets_at``, which is always that window's own refill time.
        if window is not None:
            details["window"] = window
        # ``coding`` on a tokens limit that is the coding allowance's own (2026-12-28): chat goes on.
        # An older app reads it as this month's tokens, with the right refill date.
        if scope is not None:
            details["scope"] = scope
        # What a day of the next plan gives, for a person on the default plan whose day is used up.
        if upgrade is not None:
            details["upgrade"] = dict(upgrade)
        super().__init__(message, details=details)


def token_metric(user_id: str) -> str:
    """The usage-counter metric that holds one member's tokens in a workspace for a month."""
    return f"tokens:{user_id}"


def coding_token_metric(user_id: str) -> str:
    """The metric that holds one member's Engineer tokens for a month, when the plan counts them apart."""
    return f"coding_tokens:{user_id}"


def member_messages_metric(user_id: str) -> str:
    """The metric that holds one member's messages in an hour or a day of a pooled (Team) plan: the
    month is the pool, but nobody can use up a teammate's day (2026-12-28)."""
    return f"messages:{user_id}"


#: The kinds of made things a plan counts per person a month (ADR-084).
GENERATED_KINDS = ("files", "images", "videos")


def generated_metric(kind: str, user_id: str) -> str:
    """The usage-counter metric that holds how many ``kind`` one person made in a month."""
    return f"made_{kind}:{user_id}"


def monthly_message_limit(plan: PlanLimits, seats: int) -> int:
    return plan.messages_per_month * max(seats, 1) if plan.messages_pooled_per_seat else plan.messages_per_month


def daily_message_limit(plan: PlanLimits, seats: int) -> int:
    return plan.messages_per_day * max(seats, 1) if plan.messages_pooled_per_seat else plan.messages_per_day


def hour_allowance(day_allowed: int, share_percent: int) -> int:
    """The most one clock hour may use of a day's ``day_allowed``: 0 (no hourly limit) when there is
    no daily limit or the share is 0 or 100, else ``share_percent`` of the day rounded up, at least 1."""
    if day_allowed <= 0 or share_percent <= 0 or share_percent >= 100:
        return 0
    return max(1, math.ceil(day_allowed * share_percent / 100))


def limits_tz(name: str) -> tzinfo:
    """The time zone days and hours refill in, from ``AURA_LIMITS_DAY_TZ``. UTC when unset or unknown:
    a typo must not stop the gateway admitting anyone."""
    if not name or name.strip().upper() == "UTC":
        return timezone.utc
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name.strip())
    except Exception:  # noqa: BLE001 -- unknown zone or no tz database: fall back, never fail a turn
        return timezone.utc


def _local(at: datetime, tz: tzinfo) -> datetime:
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return at.astimezone(tz)


def day_period(at: datetime, tz: tzinfo = timezone.utc) -> str:
    local = _local(at, tz)
    return f"{local.year:04d}-{local.month:02d}-{local.day:02d}"


def hour_period(at: datetime, tz: tzinfo = timezone.utc) -> str:
    local = _local(at, tz)
    return f"{local.year:04d}-{local.month:02d}-{local.day:02d}T{local.hour:02d}"


def day_resets_at(at: datetime, tz: tzinfo = timezone.utc) -> datetime:
    local = _local(at, tz)
    start = datetime(local.year, local.month, local.day, tzinfo=tz)
    return (start + timedelta(days=1)).astimezone(timezone.utc)


def hour_resets_at(at: datetime, tz: tzinfo = timezone.utc) -> datetime:
    local = _local(at, tz)
    start = local.replace(minute=0, second=0, microsecond=0)
    return (start + timedelta(hours=1)).astimezone(timezone.utc)


def period_for(at: datetime, tz: tzinfo = timezone.utc) -> str:
    local = _local(at, tz)
    return f"{local.year:04d}-{local.month:02d}"


def period_resets_at(period: str, tz: tzinfo = timezone.utc) -> datetime:
    year, month = (int(part) for part in period.split("-"))
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime(year, month, 1, tzinfo=tz).astimezone(timezone.utc)


def _non_negative_int(raw: Any, field: str, plan_id: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ConfigurationError(f"plan {plan_id!r}: {field} must be a non-negative integer")
    return raw


def _optional_bool(raw: Any, field: str, plan_id: str) -> bool | None:
    if raw is None or isinstance(raw, bool):
        return raw
    raise ConfigurationError(f"plan {plan_id!r}: {field} must be true or false")


def _share(raw: Any, plan_id: str) -> int:
    value = _non_negative_int(raw, "hour_share_percent", plan_id)
    if value > 100:
        raise ConfigurationError(f"plan {plan_id!r}: hour_share_percent must be 0 to 100")
    return value


def _tool_daily_calls(raw: Any, plan_id: str) -> tuple[tuple[str, int], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise ConfigurationError(f"plan {plan_id!r}: tool_daily_calls must be an object of tool name to calls")
    out: list[tuple[str, int]] = []
    for tool, calls in raw.items():
        if not isinstance(tool, str) or not tool.strip():
            raise ConfigurationError(f"plan {plan_id!r}: tool_daily_calls names must be non-empty strings")
        out.append((tool.strip(), _non_negative_int(calls, f"tool_daily_calls[{tool}]", plan_id)))
    return tuple(sorted(out))


def load_catalogue(raw_json: str) -> Mapping[str, PlanLimits]:
    """``AURA_PLAN_CATALOGUE``: empty means the built-in placeholders."""
    if not raw_json.strip():
        return DEFAULT_CATALOGUE
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ConfigurationError("AURA_PLAN_CATALOGUE is not valid JSON") from exc
    if not isinstance(data, dict) or DEFAULT_PLAN not in data:
        raise ConfigurationError(f"AURA_PLAN_CATALOGUE must be an object that defines {DEFAULT_PLAN!r}")
    plans: dict[str, PlanLimits] = {}
    for plan_id, spec in data.items():
        if not isinstance(spec, dict):
            raise ConfigurationError(f"plan {plan_id!r} must be an object")
        try:
            kinds = frozenset(WorkspaceKind(k) for k in spec.get("workspace_kinds", []))
        except (ValueError, TypeError) as exc:
            raise ConfigurationError(f"plan {plan_id!r}: unknown workspace kind") from exc
        if not kinds:
            raise ConfigurationError(f"plan {plan_id!r}: workspace_kinds must not be empty")
        min_seats = _non_negative_int(spec.get("min_seats"), "min_seats", plan_id)
        max_seats = _non_negative_int(spec.get("max_seats"), "max_seats", plan_id)
        if not 1 <= min_seats <= max_seats:
            raise ConfigurationError(f"plan {plan_id!r}: need 1 <= min_seats <= max_seats")
        plans[plan_id] = PlanLimits(
            id=plan_id,
            messages_per_month=_non_negative_int(spec.get("messages_per_month"), "messages_per_month", plan_id),
            messages_pooled_per_seat=bool(spec.get("messages_pooled_per_seat", False)),
            engineer=bool(spec.get("engineer", False)),
            storage_bytes=_non_negative_int(spec.get("storage_bytes"), "storage_bytes", plan_id),
            min_seats=min_seats,
            max_seats=max_seats,
            workspace_kinds=kinds,
            # Optional: a catalogue that does not name it sets no token limit.
            tokens_per_user_per_month=_non_negative_int(
                spec.get("tokens_per_user_per_month", 0), "tokens_per_user_per_month", plan_id,
            ),
            tool_daily_calls=_tool_daily_calls(spec.get("tool_daily_calls"), plan_id),
            files_per_month=_non_negative_int(spec.get("files_per_month", 20), "files_per_month", plan_id),
            images_per_month=_non_negative_int(spec.get("images_per_month", 10), "images_per_month", plan_id),
            videos_per_month=_non_negative_int(spec.get("videos_per_month", 0), "videos_per_month", plan_id),
            generated_storage_bytes=_non_negative_int(
                spec.get("generated_storage_bytes", 50 * _MIB), "generated_storage_bytes", plan_id),
            generated_retention_days=_non_negative_int(
                spec.get("generated_retention_days", 30), "generated_retention_days", plan_id),
            code_files=_optional_bool(spec.get("code_files"), "code_files", plan_id),
            cloud_sessions=bool(_optional_bool(spec.get("cloud_sessions"), "cloud_sessions", plan_id)),
            # Optional (2026-12-20): a catalogue that names none has no daily or hourly limits.
            messages_per_day=_non_negative_int(spec.get("messages_per_day", 0), "messages_per_day", plan_id),
            tokens_per_user_per_day=_non_negative_int(
                spec.get("tokens_per_user_per_day", 0), "tokens_per_user_per_day", plan_id,
            ),
            hour_share_percent=_share(spec.get("hour_share_percent", 0), plan_id),
            # Optional (2026-12-28): a catalogue that does not name it counts coding with chat.
            coding_tokens_per_user_per_month=None if spec.get(CODING_LIMIT_FIELD) is None else _non_negative_int(
                spec[CODING_LIMIT_FIELD], CODING_LIMIT_FIELD, plan_id),
        )
    return MappingProxyType(plans)
