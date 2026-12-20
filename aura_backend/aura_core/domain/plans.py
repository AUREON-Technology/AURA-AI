"""Plans: what a workspace may use (SaaS phase 1, spec §5.3). Stdlib only (ADR-001).

A workspace has exactly one plan (plans follow the workspace, not the person). Every limit is data
in a :data:`PlanLimits`; nothing compares a plan's *name*. The built-in numbers are placeholders
until the owner sets prices and limits (spec §8.1); ``AURA_PLAN_CATALOGUE`` replaces the whole
catalogue with JSON of the same shape, no code change.

Usage is counted per workspace per UTC calendar month (``YYYY-MM``) until billing (Plan D) moves
the period to each subscription's own renewal date. Storage is a running total, not monthly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Mapping

from .errors import AuraError, ConfigurationError
from .tenancy import WorkspaceKind

__all__ = [
    "PlanLimits",
    "Entitlement",
    "TokenLimitOverride",
    "PlanToolCap",
    "PLAN_CAPPABLE_TOOLS",
    "DEFAULT_CATALOGUE",
    "DEFAULT_PLAN",
    "STORAGE_PERIOD",
    "PlanLimitError",
    "load_catalogue",
    "monthly_message_limit",
    "token_metric",
    "period_for",
    "period_resets_at",
    "GENERATED_KINDS",
    "generated_metric",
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

    def generated_allowance(self, kind: str) -> int:
        """Per person per month for ``files``, ``images`` or ``videos``."""
        return {"files": self.files_per_month, "images": self.images_per_month,
                "videos": self.videos_per_month}[kind]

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
    "free": PlanLimits("free", 50, False, True, 25 * _MIB, 1, 3, _BOTH, 200_000,
                       files_per_month=20, images_per_month=10, videos_per_month=0,
                       generated_storage_bytes=50 * _MIB, generated_retention_days=30),
    "pro": PlanLimits("pro", 1500, False, True, 1 * _GIB, 1, 1, frozenset({WorkspaceKind.PERSONAL}), 3_000_000,
                      files_per_month=300, images_per_month=200, videos_per_month=20,
                      generated_storage_bytes=1 * _GIB, generated_retention_days=0),
    "team": PlanLimits("team", 1500, True, True, 5 * _GIB, 2, 50, frozenset({WorkspaceKind.TEAM}), 3_000_000,
                       files_per_month=300, images_per_month=200, videos_per_month=20,
                       generated_storage_bytes=2 * _GIB, generated_retention_days=0),
})


class PlanLimitError(AuraError):
    """The workspace's plan does not allow this (402). ``details`` say which limit, how much was
    used and allowed, and when a monthly limit resets, so the client can word it."""

    kind = "plan_limit"
    http_status = 402

    def __init__(
        self, message: str, *, limit: str, plan: str, used: int, allowed: int,
        resets_at: datetime | None = None,
    ) -> None:
        super().__init__(message, details={
            "limit": limit, "plan": plan, "used": used, "allowed": allowed,
            "resets_at": resets_at.isoformat() if resets_at else None,
        })


def token_metric(user_id: str) -> str:
    """The usage-counter metric that holds one member's tokens in a workspace for a month."""
    return f"tokens:{user_id}"


#: The kinds of made things a plan counts per person a month (ADR-084).
GENERATED_KINDS = ("files", "images", "videos")


def generated_metric(kind: str, user_id: str) -> str:
    """The usage-counter metric that holds how many ``kind`` one person made in a month."""
    return f"made_{kind}:{user_id}"


def monthly_message_limit(plan: PlanLimits, seats: int) -> int:
    return plan.messages_per_month * max(seats, 1) if plan.messages_pooled_per_seat else plan.messages_per_month


def period_for(at: datetime) -> str:
    at = at.astimezone(timezone.utc) if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return f"{at.year:04d}-{at.month:02d}"


def period_resets_at(period: str) -> datetime:
    year, month = (int(part) for part in period.split("-"))
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime(year, month, 1, tzinfo=timezone.utc)


def _non_negative_int(raw: Any, field: str, plan_id: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ConfigurationError(f"plan {plan_id!r}: {field} must be a non-negative integer")
    return raw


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
        )
    return MappingProxyType(plans)
