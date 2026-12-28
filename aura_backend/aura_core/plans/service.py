"""What a workspace's plan allows, and what it has used (SaaS P1-C, spec §5.3).

The gateway asks this service before work that a plan limits:

* a chat turn reserves one ``messages`` unit (:meth:`admit_message`) and gives it back if the turn
  fails (:meth:`release`), so a failed turn never uses up the month;
* each message is counted in this clock hour, this day and this month (2026-12-20): a plan's
  ``messages_per_day`` refills daily and one hour may use only ``hour_share_percent`` of it, and the
  month stays as a ceiling. A refusal names the window that is full (``hour``, ``day``, ``month``);
* a turn is refused once its person has used the plan's hourly, daily or monthly tokens in this workspace
  (:meth:`admit_tokens`); what each turn used is added afterwards (:meth:`record_tokens`), so a
  person can go over by at most the turn that crossed the line;
* an Engineer turn needs a plan with ``engineer`` (:meth:`require_engineer`);
* an ingest reserves its bytes against ``storage_bytes`` (:meth:`admit_storage`), a delete gives
  them back (:meth:`free_storage`);
* a team's seats come from :meth:`seat_limit` (``TenancyService`` asks it at invite and accept).

Operators (platform role Developer and above) and service keys are unmetered: they are not
customers, and service keys have their own budget (ADR-029).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import timedelta
import logging
from typing import Any, Awaitable, Callable, Mapping

from ..domain.errors import ValidationError
from ..domain.plans import (
    DEFAULT_PLAN,
    GENERATED_KINDS,
    PLAN_CAPPABLE_TOOLS,
    PLAN_LIMIT_FIELDS,
    STORAGE_PERIOD,
    Entitlement,
    PlanLimitError,
    PlanLimitOverride,
    PlanLimits,
    PlanToolCap,
    TokenLimitOverride,
    generated_metric,
    daily_message_limit,
    day_period,
    day_resets_at,
    hour_allowance,
    hour_period,
    hour_resets_at,
    limits_tz,
    monthly_message_limit,
    period_for,
    period_resets_at,
    token_metric,
)
from ..domain.tenancy import WorkspaceKind
from ..ports.runtime import AuditEvent

logger = logging.getLogger(__name__)

__all__ = ["PlanService", "Reservation"]

#: Platform roles that are never metered: the people who run AURA, not its customers. Mirrors
#: ``services.rbac`` at and above ``CONSOLE_MIN_ROLE`` (which aura_core may not import).
UNMETERED_ROLES = frozenset({"Developer", "Admin", "SuperAdmin"})
MESSAGES = "messages"
STORAGE = "storage_bytes"
#: A window with no limit is still counted (the usage page shows it), against this ceiling.
UNLIMITED = 2**62
_WINDOW_WORDS = {"hour": "this hour's", "day": "today's", "month": "this month's"}


@dataclass
class Reservation:
    workspace_id: str
    metric: str
    period: str
    amount: int
    released: bool = field(default=False)
    #: The hour and day periods the same unit was also counted in (2026-12-20); given back with it.
    extra_periods: tuple[str, ...] = ()


@dataclass
class PlanService:
    entitlements: Any
    meter: Any
    tenancy: Any
    clock: Any
    audit: Any
    catalogue: Mapping[str, PlanLimits]
    #: Per-person monthly token limits a SuperAdmin set in the console; ``None``: plans only.
    token_limits: Any = None
    #: Daily tool caps a SuperAdmin set per plan in the console (WP-TL-08); ``None``: the catalogue only.
    tool_caps: Any = None
    #: How long a worker keeps the caps it read. A change made on another worker reaches this one within
    #: this many seconds; the worker that took the change drops its copy at once.
    tool_caps_ttl_s: float = 15.0
    _cap_cache: tuple[float, dict[tuple[str, str], int]] | None = field(default=None, init=False, repr=False)
    #: Each plan's daily, hourly and monthly limits a SuperAdmin set in the console; ``None``: the catalogue
    #: only. Cached for ``tool_caps_ttl_s`` like the tool caps.
    plan_limits: Any = None
    #: ``AURA_LIMITS_DAY_TZ``: the zone days and hours refill in.
    day_tz: str = "UTC"
    _limit_cache: tuple[float, dict[str, PlanLimitOverride]] | None = field(default=None, init=False, repr=False)

    def _tz(self) -> Any:
        return limits_tz(self.day_tz)

    async def _console_limits(self) -> dict[str, PlanLimitOverride]:
        if self.plan_limits is None:
            return {}
        now = self.clock.now().timestamp()
        if self._limit_cache is not None and now - self._limit_cache[0] < self.tool_caps_ttl_s:
            return self._limit_cache[1]
        rows = await self.plan_limits.list_all()
        found = {row.plan_id: row for row in rows}
        self._limit_cache = (now, found)
        return found

    async def effective_plan(self, plan: PlanLimits) -> PlanLimits:
        """``plan`` with the console's limits for it, if a SuperAdmin set any."""
        override = (await self._console_limits()).get(plan.id)
        return plan if override is None else replace(plan, **override.figures())

    async def effective_catalogue(self) -> list[PlanLimits]:
        return [await self.effective_plan(plan) for plan in self.catalogue.values()]

    async def limit_table(self) -> list[dict]:
        """For the console: each plan's limits in force, the catalogue's figures and where they come from."""
        console = await self._console_limits()
        rows = []
        for plan in self.catalogue.values():
            override = console.get(plan.id)
            catalogue = {name: int(getattr(plan, name)) for name in PLAN_LIMIT_FIELDS}
            rows.append({
                "plan": plan.id,
                "messages_pooled_per_seat": plan.messages_pooled_per_seat,
                "limits": override.figures() if override is not None else catalogue,
                "catalogue": catalogue,
                "source": "console" if override is not None else "catalogue",
                "updated_at": override.updated_at.isoformat() if override is not None else None,
                "updated_by": override.updated_by if override is not None else None,
            })
        return rows

    async def set_plan_limits(self, actor: str, plan_id: str, figures: Mapping[str, Any] | None) -> PlanLimitOverride | None:
        """A SuperAdmin setting a plan's daily, hourly and monthly limits, or ``None`` to go back to the
        catalogue's. Every field in ``PLAN_LIMIT_FIELDS`` is required. Audited (``plan.limits``)."""
        if self.plan_limits is None:
            raise ValidationError("plan limits are not stored on this deployment")
        if plan_id not in self.catalogue:
            raise ValidationError(f"unknown plan {plan_id!r}")
        before = (await self._console_limits()).get(plan_id)
        if figures is None:
            await self.plan_limits.delete(plan_id)
            override = None
        else:
            values: dict[str, int] = {}
            for name in PLAN_LIMIT_FIELDS:
                raw = figures.get(name)
                if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 1_000_000_000_000:
                    raise ValidationError(f"{name} must be a whole number of 0 or more (0 means no limit)")
                values[name] = raw
            if values["hour_share_percent"] > 100:
                raise ValidationError("hour_share_percent must be 0 to 100")
            override = PlanLimitOverride(plan_id=plan_id, updated_at=self.clock.now(), updated_by=actor, **values)
            await self.plan_limits.put(override)
        self._limit_cache = None
        await self.audit.record(AuditEvent(
            action="plan.limits", actor=actor, outcome="ok", resource=f"plan:{plan_id}",
            at=self.clock.now(),
            detail={"from": before.figures() if before else None, "to": override.figures() if override else None},
        ))
        return override

    async def _console_caps(self) -> dict[tuple[str, str], int]:
        if self.tool_caps is None:
            return {}
        now = self.clock.now().timestamp()
        if self._cap_cache is not None and now - self._cap_cache[0] < self.tool_caps_ttl_s:
            return self._cap_cache[1]
        rows = await self.tool_caps.list_all()
        caps = {(row.plan_id, row.tool): row.calls for row in rows}
        self._cap_cache = (now, caps)
        return caps

    async def effective_tool_cap(self, plan: PlanLimits, tool: str) -> int | None:
        """The per-person daily cap for ``tool`` on ``plan``: the console's figure if one is set (0 there
        means "no cap on this plan" and is returned as ``0``, which lifts the operator-wide cap too), else
        the catalogue's, else ``None`` (the operator-wide cap, if any, applies)."""
        console = (await self._console_caps()).get((plan.id, tool))
        if console is not None:
            return console
        return plan.tool_daily_cap(tool)

    async def tool_cap_table(self) -> list[dict]:
        """For the console: every plan x cappable tool with the figure in force and where it came from."""
        console = await self._console_caps()
        rows = []
        for plan in self.catalogue.values():
            for tool in PLAN_CAPPABLE_TOOLS:
                catalogue = plan.tool_daily_cap(tool)
                set_here = console.get((plan.id, tool))
                rows.append({
                    "plan": plan.id, "tool": tool,
                    "calls": set_here if set_here is not None else catalogue,
                    "source": "console" if set_here is not None else "catalogue" if catalogue is not None else "none",
                    "catalogue_calls": catalogue,
                })
        return rows

    async def set_tool_cap(self, actor: str, plan_id: str, tool: str, calls: int | None) -> PlanToolCap | None:
        """A SuperAdmin setting a plan's per-person daily cap for one tool (0: no cap on this plan), or
        ``None`` to go back to the catalogue's figure. Audited (``plan.tool_cap``); effective on this worker
        at once and on the others within ``tool_caps_ttl_s``."""
        if self.tool_caps is None:
            raise ValidationError("per-plan tool caps are not stored on this deployment")
        if plan_id not in self.catalogue:
            raise ValidationError(f"unknown plan {plan_id!r}")
        if tool not in PLAN_CAPPABLE_TOOLS:
            raise ValidationError(f"a plan can cap only: {', '.join(PLAN_CAPPABLE_TOOLS)}")
        before = (await self._console_caps()).get((plan_id, tool))
        if calls is None:
            await self.tool_caps.delete(plan_id, tool)
            cap = None
        else:
            if isinstance(calls, bool) or not isinstance(calls, int) or not 0 <= calls <= 1_000_000:
                raise ValidationError("calls must be an integer from 0 (no cap) to 1,000,000")
            cap = PlanToolCap(plan_id, tool, calls, self.clock.now(), actor)
            await self.tool_caps.put(cap)
        self._cap_cache = None
        await self.audit.record(AuditEvent(
            action="plan.tool_cap", actor=actor, outcome="ok", resource=f"plan:{plan_id}:{tool}",
            at=self.clock.now(), detail={"from": before, "to": calls},
        ))
        return cap

    async def entitlement(self, workspace_id: str) -> tuple[PlanLimits, int]:
        row = await self.entitlements.get(workspace_id)
        if row is None or row.plan_id not in self.catalogue:
            return await self.effective_plan(self.catalogue[DEFAULT_PLAN]), 1
        return await self.effective_plan(self.catalogue[row.plan_id]), row.seats

    def _message_windows(self, plan: PlanLimits, seats: int) -> list[tuple[str, str, int, Any]]:
        """``(window, period, allowed, resets_at)`` for messages, hour first. ``allowed`` 0: not limited."""
        now, tz = self.clock.now(), self._tz()
        month = period_for(now)
        day_allowed = daily_message_limit(plan, seats)
        month_allowed = monthly_message_limit(plan, seats)
        return [
            ("hour", hour_period(now, tz), hour_allowance(day_allowed, plan.hour_share_percent), hour_resets_at(now, tz)),
            ("day", day_period(now, tz), day_allowed, day_resets_at(now, tz)),
            ("month", month, month_allowed, period_resets_at(month)),
        ]

    async def _token_windows(self, workspace_id: str, user_id: str, plan: PlanLimits) -> list[tuple[str, str, int, Any]]:
        now, tz = self.clock.now(), self._tz()
        month = period_for(now)
        month_allowed, _source = await self.token_allowance(workspace_id, user_id)
        day_allowed = plan.tokens_per_user_per_day
        return [
            ("hour", hour_period(now, tz), hour_allowance(day_allowed, plan.hour_share_percent), hour_resets_at(now, tz)),
            ("day", day_period(now, tz), day_allowed, day_resets_at(now, tz)),
            ("month", month, month_allowed, period_resets_at(month)),
        ]

    async def plan_id(self, workspace_id: str) -> str:
        return (await self.entitlement(workspace_id))[0].id

    async def seat_limit(self, workspace_id: str) -> int:
        plan, seats = await self.entitlement(workspace_id)
        if plan.min_seats == plan.max_seats or plan.id == DEFAULT_PLAN:
            return plan.max_seats
        return min(max(seats, plan.min_seats), plan.max_seats)

    async def metered_workspace(self, caller: Any) -> str | None:
        if getattr(caller, "is_service", False) or getattr(caller, "role", "") in UNMETERED_ROLES:
            return None
        workspace = getattr(caller, "workspace", None)
        if workspace is not None:
            return workspace.workspace_id
        return (await self.tenancy.ensure_personal(str(caller.user_id))).id

    async def over_limits(self, workspace_id: str) -> dict:
        """Which of the plan's standing limits the workspace is over right now (owner decisions
        D-BILL-5/6): ``{"seats": (members, limit)}`` and/or ``{"storage": (bytes, limit)}``. Empty
        when within both. Derived from the members and the storage counter on every call, never
        stored, so paying, removing someone or deleting a document ends it at once."""
        plan, _ = await self.entitlement(workspace_id)
        over: dict = {}
        members = len(await self.tenancy.store.list_members(workspace_id))
        seat_limit = await self.seat_limit(workspace_id)
        if members > seat_limit:
            over["seats"] = (members, seat_limit)
        stored = await self.meter.get(workspace_id, STORAGE, STORAGE_PERIOD)
        if stored > plan.storage_bytes:
            over["storage"] = (stored, plan.storage_bytes)
        return over

    async def require_within_limits(self, workspace_id: str) -> None:
        """The read-only state (D-BILL-5/6): a workspace over its seats or its storage may be read,
        but runs no turn, takes no upload and pairs no Engineer until the Owner pays, removes
        members or deletes documents -- which never pass through here, so the way out stays open.
        Raises PlanLimitError (402) with ``limit`` ``over_seats`` or ``over_storage``."""
        over = await self.over_limits(workspace_id)
        if not over:
            return
        plan, _ = await self.entitlement(workspace_id)
        if "seats" in over:
            used, allowed = over["seats"]
            raise PlanLimitError(
                "this workspace has more members than its plan allows; it is read-only until the owner "
                "upgrades or removes members", limit="over_seats", plan=plan.id, used=used, allowed=allowed,
            )
        used, allowed = over["storage"]
        raise PlanLimitError(
            "this workspace stores more than its plan allows; it is read-only until the owner upgrades "
            "or deletes documents", limit="over_storage", plan=plan.id, used=used, allowed=allowed,
        )

    async def admit_message(self, workspace_id: str, *, month_only: bool = False) -> Reservation:
        """Reserve one message in this hour, this day and this month together. If any is full, the
        others are given back and the refusal names that window and when it refills.

        ``month_only``: a background helper a turn starts counts against the month alone, not the
        hour or the day, so one message that starts helpers does not use up a small hourly limit
        (review of #588, 2026-12-21). Windows are tried month, then day, then hour, so a refusal
        names the window that refills last."""
        plan, seats = await self.entitlement(workspace_id)
        windows = self._message_windows(plan, seats)
        # A catalogue month of 0 meant "no messages at all" before daily limits; with a daily limit
        # it means "no monthly ceiling". Limits a SuperAdmin set in the console always read 0 as
        # "no limit", as the console page says. Every other window of 0 is not limited.
        from_console = plan.id in await self._console_limits()
        no_messages = not from_console and windows[-1][2] == 0 and windows[1][2] == 0
        if month_only:
            windows = windows[-1:]
        taken: list[str] = []
        for window, period, allowed, resets_at in reversed(windows):
            limit = allowed if allowed > 0 else (0 if (window == "month" and no_messages) else UNLIMITED)
            admitted, used = await self.meter.try_consume(workspace_id, MESSAGES, period, 1, limit)
            if not admitted:
                for done in taken:
                    try:
                        await self.meter.release(workspace_id, MESSAGES, done, 1)
                    except Exception:  # noqa: BLE001 -- a failed refund must not hide the refusal
                        logger.warning("could not give back a message reserved in %s", done, exc_info=True)
                raise PlanLimitError(
                    f"this workspace has used {_WINDOW_WORDS[window]} messages", limit=MESSAGES, plan=plan.id,
                    used=used, allowed=allowed, resets_at=resets_at, window=window,
                )
            taken.append(period)
        month = windows[-1][1]
        return Reservation(workspace_id, MESSAGES, month, 1, extra_periods=tuple(p for p in taken if p != month))

    async def admit_tokens(self, workspace_id: str, user_id: str) -> str:
        """Refuse a turn when ``user_id`` has used this plan's monthly tokens in this workspace.
        Returns the month the turn's tokens are counted in (the hour and day are taken from the clock
        when they are recorded). Checked month, then day, then hour; a window with no limit admits."""
        plan, _seats = await self.entitlement(workspace_id)
        windows = await self._token_windows(workspace_id, user_id, plan)
        # Month, day, then hour: when several are full the refusal names the one that refills last.
        for window, period, allowed, resets_at in reversed(windows):
            if allowed <= 0:
                continue
            used = await self.meter.get(workspace_id, token_metric(user_id), period)
            if used >= allowed:
                raise PlanLimitError(
                    f"you have used {_WINDOW_WORDS[window]} tokens in this workspace", limit="tokens",
                    plan=plan.id, used=used, allowed=allowed, resets_at=resets_at, window=window,
                )
        return windows[-1][1]

    async def token_allowance(self, workspace_id: str, user_id: str) -> tuple[int, str]:
        """``(tokens a month, source)`` for ``user_id`` in this workspace: a SuperAdmin's limit for
        the person (``"override"``) or else the plan's per-member allowance (``"plan"``). 0: none."""
        if self.token_limits is not None:
            override = await self.token_limits.get(user_id)
            if override is not None:
                return override.tokens_per_month, "override"
        plan, _seats = await self.entitlement(workspace_id)
        return plan.tokens_per_user_per_month, "plan"

    async def set_token_limit(self, actor: str, user_id: str, tokens_per_month: int | None) -> TokenLimitOverride | None:
        """A SuperAdmin setting one person's monthly tokens in every workspace (0: no limit), or
        ``None`` to go back to each plan's allowance. Audited (``plan.token_limit``)."""
        if self.token_limits is None:
            raise ValidationError("per-person token limits are not stored on this deployment")
        if not user_id.strip():
            raise ValidationError("a user is needed")
        before = await self.token_limits.get(user_id)
        if tokens_per_month is None:
            await self.token_limits.delete(user_id)
            override = None
        else:
            if isinstance(tokens_per_month, bool) or not isinstance(tokens_per_month, int) or tokens_per_month < 0:
                raise ValidationError("tokens_per_month must be a non-negative integer (0 means no limit)")
            override = TokenLimitOverride(user_id, tokens_per_month, self.clock.now(), actor)
            await self.token_limits.put(override)
        await self.audit.record(AuditEvent(
            action="plan.token_limit", actor=actor, outcome="ok", resource=f"user:{user_id}",
            at=self.clock.now(),
            detail={"from": before.tokens_per_month if before else None, "to": tokens_per_month},
        ))
        return override

    async def record_tokens(self, workspace_id: str, user_id: str, period: str, tokens: int) -> None:
        """Add what a finished turn used. Counted on every plan, limited or not, so the usage page
        can show it either way."""
        if tokens > 0:
            metric = token_metric(user_id)
            now, tz = self.clock.now(), self._tz()
            await self.meter.add(workspace_id, metric, period, tokens)
            # The hour and day the tokens were spent in, from the clock: a queued task that reserved
            # its month hours ago still spends today's allowance.
            await self.meter.add(workspace_id, metric, day_period(now, tz), tokens)
            await self.meter.add(workspace_id, metric, hour_period(now, tz), tokens)

    async def windows(self, workspace_id: str, user_id: str | None = None) -> dict:
        """This hour, today and this month for the usage page: ``{hour|day|month: {period, resets_at,
        messages: {used, allowed}, tokens: {used, allowed} | None}}``. ``allowed`` 0: no limit."""
        plan, seats = await self.entitlement(workspace_id)
        out: dict = {}
        for window, period, allowed, resets_at in self._message_windows(plan, seats):
            out[window] = {
                "period": period, "resets_at": resets_at.isoformat(),
                "messages": {"used": await self.meter.get(workspace_id, MESSAGES, period), "allowed": allowed},
                "tokens": None,
            }
        if user_id is not None:
            for window, period, allowed, _resets in await self._token_windows(workspace_id, user_id, plan):
                out[window]["tokens"] = {
                    "used": await self.meter.get(workspace_id, token_metric(user_id), period), "allowed": allowed,
                }
        out["hour_share_percent"] = plan.hour_share_percent
        return out

    async def purge_old_windows(self, *, hours_kept: int = 48, days_kept: int = 40) -> int:
        """Delete hour counters older than ``hours_kept`` and day counters older than ``days_kept``
        (review of #588, 2026-12-21: about 25 rows a day per workspace and per person, never
        removed). Run daily; a meter without the method has nothing to purge."""
        purge = getattr(self.meter, "purge_short_windows", None)
        if purge is None:
            return 0
        now, tz = self.clock.now(), self._tz()
        return await purge(hour_period(now - timedelta(hours=hours_kept), tz),
                           day_period(now - timedelta(days=days_kept), tz))

    async def member_tokens(self, workspace_id: str, user_ids: list[str]) -> dict[str, int]:
        """This month's tokens for each of ``user_ids`` in this workspace."""
        period = period_for(self.clock.now())
        return {uid: await self.meter.get(workspace_id, token_metric(uid), period) for uid in user_ids}

    def charge_hooks(
        self, workspace_id: str, user_id: str, period: str,
        on_limit: Callable[[PlanLimitError], Awaitable[None]] | None = None,
    ) -> tuple[Callable[[int], Awaitable[None]], Callable[[], Awaitable[Callable[[], Awaitable[None]]]]]:
        """The two callables a turn carries so what it does is charged to ``user_id``'s plan:
        ``(on_tokens, admit_child)`` (``TurnRequest.on_tokens`` / ``.admit_child``).

        Built from plain values, so a queued task can rebuild them when it runs, hours after the
        request that reserved its message (KAN-197): the submitting request's closures cannot be
        stored. ``on_limit`` is told of a refusal (the gateway leaves an inbox note); a task that
        runs with no caller passes none.
        """
        async def on_tokens(tokens: int) -> None:
            await self.record_tokens(workspace_id, user_id, period, tokens)

        async def admit_child() -> Callable[[], Awaitable[None]]:
            """KAN-193: a background child outlives its turn, so it is one more message of the same
            plan (refused to a person already over their tokens), reserved when it starts."""
            try:
                await self.require_within_limits(workspace_id)
                await self.admit_tokens(workspace_id, user_id)
                child = await self.admit_message(workspace_id, month_only=True)
            except PlanLimitError as exc:
                if on_limit is not None:
                    await on_limit(exc)
                raise

            async def give_back() -> None:
                try:
                    await self.release(child)
                except Exception:  # noqa: BLE001 -- a failed refund must not fail the caller
                    logger.warning("could not give back a reserved message", exc_info=True)

            return give_back

        return on_tokens, admit_child

    async def release(self, reservation: Reservation) -> None:
        if reservation.released:
            return
        reservation.released = True
        await self.meter.release(reservation.workspace_id, reservation.metric, reservation.period, reservation.amount)
        for period in reservation.extra_periods:
            await self.meter.release(reservation.workspace_id, reservation.metric, period, reservation.amount)

    async def engineer_entitled(self, subject: str) -> bool:
        """Whether ``subject`` belongs to any workspace whose plan includes the Engineer (SaaS
        P1-E): the gate on a customer's desktop sign-in, pairing, refresh and daemon socket."""
        return bool(await self.engineer_workspaces(subject))

    async def engineer_workspaces(self, subject: str) -> list:
        """``subject``'s workspaces, with their memberships, whose plan includes the Engineer.

        Sign-in and pairing accept any of them, but a turn uses the *active* workspace; the app
        lists these so a team member whose own workspace has no Engineer can switch to one that
        does, instead of finding it locked with no way forward."""
        found = []
        for workspace, membership in await self.tenancy.list_for(subject):
            plan, _seats = await self.entitlement(workspace.id)
            # A read-only workspace pairs no Engineer either (D-BILL-5/6).
            if plan.engineer and not await self.over_limits(workspace.id):
                found.append((workspace, membership))
        return found

    async def cloud_workspaces(self, subject: str) -> list:
        """Those of :meth:`engineer_workspaces` whose plan also includes cloud sessions (Pro and Team):
        whose sandbox hours ``subject`` may use. A Free workspace has the Engineer but not these."""
        found = []
        for workspace, membership in await self.engineer_workspaces(subject):
            plan, _seats = await self.entitlement(workspace.id)
            if plan.cloud_sessions:
                found.append((workspace, membership))
        return found

    async def require_engineer(self, workspace_id: str) -> None:
        plan, _ = await self.entitlement(workspace_id)
        if not plan.engineer:
            raise PlanLimitError(
                "the Engineer agent is not part of this workspace's plan", limit="engineer",
                plan=plan.id, used=0, allowed=0,
            )

    async def generated_workspace(self, user_id: str, workspace_id: str | None = None) -> str:
        """The workspace whose plan governs what ``user_id`` makes (ADR-084): the turn's workspace
        when the caller knows it, else the person's personal workspace."""
        if workspace_id:
            return workspace_id
        return (await self.tenancy.ensure_personal(str(user_id))).id

    async def admit_generated(self, workspace_id: str, user_id: str, kind: str) -> Reservation:
        """Count one made ``kind`` (``files``, ``images``, ``videos``) for ``user_id`` this month, or
        raise PlanLimitError (402) with ``limit`` = kind. Give it back with :meth:`release` when the
        file was not made."""
        await self.require_within_limits(workspace_id)
        plan, _ = await self.entitlement(workspace_id)
        period = period_for(self.clock.now())
        allowed = plan.generated_allowance(kind)
        metric = generated_metric(kind, user_id)
        admitted, used = await self.meter.try_consume(workspace_id, metric, period, 1, allowed)
        if not admitted:
            raise PlanLimitError(
                f"you have made this month's {kind} on your plan" if allowed else
                f"your plan does not include making {kind}",
                limit=kind, plan=plan.id, used=used, allowed=allowed,
                resets_at=period_resets_at(period) if allowed else None,
            )
        return Reservation(workspace_id, metric, period, 1)

    async def generated_usage(self, workspace_id: str, user_id: str) -> dict:
        """This month's made counts for one person against the plan, and the plan's storage rules."""
        plan, _ = await self.entitlement(workspace_id)
        period = period_for(self.clock.now())
        month = {}
        for kind in GENERATED_KINDS:
            month[kind] = {"used": await self.meter.get(workspace_id, generated_metric(kind, user_id), period),
                           "allowed": plan.generated_allowance(kind)}
        return {"plan": plan.id, "period": period, "month": month,
                "allowed_bytes": plan.generated_storage_bytes,
                "retention_days": plan.generated_retention_days or None}

    async def admit_storage(self, workspace_id: str, nbytes: int) -> None:
        if nbytes <= 0:
            return
        await self.require_within_limits(workspace_id)
        plan, _ = await self.entitlement(workspace_id)
        admitted, used = await self.meter.try_consume(workspace_id, STORAGE, STORAGE_PERIOD, nbytes, plan.storage_bytes)
        if not admitted:
            raise PlanLimitError(
                "this workspace's knowledge storage is full", limit="storage", plan=plan.id,
                used=used, allowed=plan.storage_bytes,
            )

    async def free_storage(self, workspace_id: str, nbytes: int) -> None:
        if nbytes > 0:
            await self.meter.release(workspace_id, STORAGE, STORAGE_PERIOD, nbytes)

    async def usage(self, workspace_id: str) -> dict:
        plan, seats = await self.entitlement(workspace_id)
        period = period_for(self.clock.now())
        return {
            "plan": plan.id,
            "seats": seats,
            "period": period,
            "resets_at": period_resets_at(period).isoformat(),
            "messages_used": await self.meter.get(workspace_id, MESSAGES, period),
            "messages_allowed": monthly_message_limit(plan, seats),
            "storage_used": await self.meter.get(workspace_id, STORAGE, STORAGE_PERIOD),
            "storage_allowed": plan.storage_bytes,
            "engineer": plan.engineer,
            "seat_limit": await self.seat_limit(workspace_id),
            # Per member, never pooled; 0 means this plan sets no token limit.
            "tokens_per_user_allowed": plan.tokens_per_user_per_month,
            # 2026-12-20: daily allowances (0: none) and the share one hour may use of a day.
            "messages_per_day_allowed": daily_message_limit(plan, seats),
            "tokens_per_user_per_day_allowed": plan.tokens_per_user_per_day,
            "hour_share_percent": plan.hour_share_percent,
            # D-BILL-5/6: non-empty means read-only; the client's banner names which and by how much.
            "over_limits": {k: {"used": u, "allowed": a} for k, (u, a) in (await self.over_limits(workspace_id)).items()},
        }

    async def set_plan(self, actor: str, workspace_id: str, plan_id: str, seats: int) -> Entitlement:
        """An operator setting a plan by hand (``source="manual"``)."""
        return await self.set_entitlement(actor, workspace_id, plan_id, seats, source="manual")

    async def validate_plan(self, workspace_id: str, plan_id: str, seats: int) -> PlanLimits:
        """Whether ``plan_id`` with ``seats`` fits this workspace; ValidationError otherwise."""
        plan = self.catalogue.get(plan_id)
        if plan is None:
            raise ValidationError(f"unknown plan {plan_id!r}", details={"plans": sorted(self.catalogue)})
        workspace = await self.tenancy.store.get_workspace(workspace_id)
        if workspace is None:
            raise ValidationError("no such workspace")
        if WorkspaceKind(workspace.kind) not in plan.workspace_kinds:
            raise ValidationError(f"plan {plan_id!r} is not for a {workspace.kind.value} workspace")
        if not plan.min_seats <= seats <= plan.max_seats:
            raise ValidationError(f"plan {plan_id!r} takes {plan.min_seats}-{plan.max_seats} seats")
        return plan

    async def set_entitlement(
        self, actor: str, workspace_id: str, plan_id: str, seats: int, *, source: str
    ) -> Entitlement:
        await self.validate_plan(workspace_id, plan_id, seats)
        entitlement = Entitlement(workspace_id, plan_id, seats, source, self.clock.now(), actor)
        await self.entitlements.put(entitlement)
        await self.audit.record(AuditEvent(
            action="plan.set", actor=actor, outcome="ok", resource=f"workspace:{workspace_id}",
            at=self.clock.now(), detail={"plan": plan_id, "seats": seats, "source": source},
        ))
        return entitlement
