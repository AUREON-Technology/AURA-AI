"""Daily and hourly plan limits (owner decision 2026-12-20, docs/plans/context-meter-daily-limits_plan.md).

A plan's day refills at midnight in ``AURA_LIMITS_DAY_TZ``; any one clock hour may use at most
``hour_share_percent`` of that day; the month stays as a ceiling. Messages are reserved in all three
windows at once and given back together; tokens are checked against all three and added to all three.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.plans import InMemoryEntitlementStore, InMemoryPlanLimitStore, InMemoryUsageMeter
from aura_core.adapters.runtime import FrozenClock, InMemoryAuditSink
from aura_core.adapters.tenancy import InMemoryTenancyStore
from aura_core.config.settings import TenancySettings
from aura_core.domain.errors import ValidationError
from aura_core.domain.plans import (
    PlanLimitError,
    day_period,
    day_resets_at,
    hour_allowance,
    hour_period,
    hour_resets_at,
    limits_tz,
    load_catalogue,
)
from aura_core.plans import PlanService
from aura_core.tenancy import TenancyService
from tests.plan_figures import RULES_CATALOGUE

START = datetime(2026, 12, 20, 14, 10, tzinfo=timezone.utc)


@pytest.fixture
def clock():
    return FrozenClock(START)


@pytest.fixture
def audit(clock):
    return InMemoryAuditSink(clock=clock)


def _services(clock, audit, *, catalogue=RULES_CATALOGUE, day_tz="UTC"):
    tenancy = TenancyService(store=InMemoryTenancyStore(), clock=clock, audit=audit,
                             settings=TenancySettings(default_team_seats=5))
    plans = PlanService(entitlements=InMemoryEntitlementStore(), meter=InMemoryUsageMeter(), tenancy=tenancy,
                        clock=clock, audit=audit, catalogue=catalogue, plan_limits=InMemoryPlanLimitStore(),
                        day_tz=day_tz)
    tenancy.seat_limit = plans.seat_limit
    return tenancy, plans


def _move(clock: FrozenClock, to: datetime) -> None:
    clock._now = to


def test_period_text_and_refill_times() -> None:
    assert day_period(START) == "2026-12-20" and hour_period(START) == "2026-12-20T14"
    assert hour_resets_at(START) == datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
    assert day_resets_at(START) == datetime(2026, 12, 21, tzinfo=timezone.utc)
    cairo = limits_tz("Africa/Cairo")
    late = datetime(2026, 12, 20, 22, 30, tzinfo=timezone.utc)  # 00:30 on the 21st in Cairo
    assert day_period(late, cairo) == "2026-12-21"
    assert day_resets_at(late, cairo) == datetime(2026, 12, 21, 22, tzinfo=timezone.utc)
    assert limits_tz("Nowhere/Typo") is timezone.utc


def test_hour_allowance_rounds_up_and_zero_means_no_hourly_limit() -> None:
    assert hour_allowance(10, 40) == 4
    assert hour_allowance(80, 30) == 24
    assert hour_allowance(3, 10) == 1
    assert hour_allowance(10, 0) == 0 and hour_allowance(10, 100) == 0 and hour_allowance(0, 40) == 0


def test_catalogue_reads_the_new_fields_and_old_catalogues_have_no_windows() -> None:
    old = load_catalogue('{"free": {"messages_per_month": 50, "engineer": true, "storage_bytes": 1, '
                         '"min_seats": 1, "max_seats": 1, "workspace_kinds": ["personal"]}}')
    assert (old["free"].messages_per_day, old["free"].hour_share_percent) == (0, 0)
    new = load_catalogue('{"free": {"messages_per_month": 0, "engineer": true, "storage_bytes": 1, "min_seats": 1, '
                         '"max_seats": 1, "workspace_kinds": ["personal"], "messages_per_day": 12, '
                         '"tokens_per_user_per_day": 9000, "hour_share_percent": 25}}')
    assert (new["free"].messages_per_day, new["free"].tokens_per_user_per_day, new["free"].hour_share_percent) == (12, 9000, 25)
    with pytest.raises(Exception):
        load_catalogue('{"free": {"messages_per_month": 1, "engineer": true, "storage_bytes": 1, "min_seats": 1, '
                       '"max_seats": 1, "workspace_kinds": ["personal"], "hour_share_percent": 101}}')


async def test_an_hour_takes_its_share_then_refills_on_the_hour(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    for _ in range(4):  # Free: 10 a day, 40% in one hour
        await plans.admit_message(ws)
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    details = refused.value.details
    assert details["limit"] == "messages" and details["window"] == "hour"
    assert (details["used"], details["allowed"]) == (4, 4)
    assert details["resets_at"] == "2026-12-20T15:00:00+00:00"
    # The refused message was given back in the day and the month too.
    windows = await plans.windows(ws, "u1")
    assert windows["day"]["messages"] == {"used": 4, "allowed": 10}
    assert windows["month"]["messages"]["used"] == 4
    _move(clock, START + timedelta(hours=1))
    await plans.admit_message(ws)
    assert (await plans.windows(ws))["hour"]["messages"]["used"] == 1


async def test_the_day_runs_out_before_the_month_and_refills_at_midnight(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    for hour in range(3):
        _move(clock, START + timedelta(hours=hour))
        for _ in range(4 if hour < 2 else 2):
            await plans.admit_message(ws)
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    assert refused.value.details["window"] == "day"
    assert refused.value.details["resets_at"] == "2026-12-21T00:00:00+00:00"
    _move(clock, datetime(2026, 12, 21, 0, 5, tzinfo=timezone.utc))
    await plans.admit_message(ws)
    assert (await plans.windows(ws))["month"]["messages"]["used"] == 11


async def test_the_month_stays_a_ceiling(clock, audit) -> None:
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_month=3)}
    tenancy, plans = _services(clock, audit, catalogue=catalogue)
    ws = (await tenancy.ensure_personal("u1")).id
    for _ in range(3):
        await plans.admit_message(ws)
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    assert refused.value.details["window"] == "month"
    assert refused.value.details["resets_at"] == "2027-01-01T00:00:00+00:00"
    windows = await plans.windows(ws)
    assert windows["hour"]["messages"]["used"] == 3 and windows["day"]["messages"]["used"] == 3


async def test_a_month_of_zero_with_a_daily_limit_has_no_ceiling(clock, audit) -> None:
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_month=0,
                                                       hour_share_percent=0)}
    tenancy, plans = _services(clock, audit, catalogue=catalogue)
    ws = (await tenancy.ensure_personal("u1")).id
    for _ in range(10):
        await plans.admit_message(ws)
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    assert refused.value.details["window"] == "day"


async def test_release_gives_back_hour_day_and_month(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    reservation = await plans.admit_message(ws)
    assert reservation.period == "2026-12" and set(reservation.extra_periods) == {"2026-12-20T14", "2026-12-20"}
    await plans.release(reservation)
    windows = await plans.windows(ws)
    assert all(windows[w]["messages"]["used"] == 0 for w in ("hour", "day", "month"))


async def test_tokens_are_checked_and_counted_in_every_window(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    period = await plans.admit_tokens(ws, "u1")
    assert period == "2026-12"
    await plans.record_tokens(ws, "u1", period, 16_000)  # Free: 40k a day, 16k in an hour
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_tokens(ws, "u1")
    assert (refused.value.details["limit"], refused.value.details["window"]) == ("tokens", "hour")
    windows = await plans.windows(ws, "u1")
    assert windows["day"]["tokens"] == {"used": 16_000, "allowed": 40_000}
    assert windows["month"]["tokens"]["used"] == 16_000
    _move(clock, START + timedelta(hours=1))
    await plans.admit_tokens(ws, "u1")
    await plans.admit_tokens(ws, "u2")  # per person, never pooled


async def test_team_days_are_pooled_per_seat(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    team = await tenancy.create_team("owner", "Acme")
    await plans.set_plan("op", team.id, "team", 3)
    windows = await plans.windows(team.id)
    assert windows["day"]["messages"]["allowed"] == 240
    assert windows["hour"]["messages"]["allowed"] == 72


async def test_console_limits_replace_the_catalogue_and_are_audited(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    figures = {"messages_per_day": 2, "hour_share_percent": 0, "tokens_per_user_per_day": 0,
               "messages_per_month": 0, "tokens_per_user_per_month": 0, "coding_tokens_per_user_per_month": 5000}
    await plans.set_plan_limits("op@example.com", "free", figures)
    table = {row["plan"]: row for row in await plans.limit_table()}
    assert table["free"]["source"] == "console" and table["free"]["limits"] == figures
    assert table["free"]["catalogue"]["messages_per_day"] == 10
    await plans.admit_message(ws)
    await plans.admit_message(ws)
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    assert refused.value.details["window"] == "day"
    effective = {p.id: p for p in await plans.effective_catalogue()}
    assert effective["free"].messages_per_day == 2
    await plans.set_plan_limits("op@example.com", "free", None)
    assert {row["plan"]: row for row in await plans.limit_table()}["free"]["source"] == "catalogue"
    events = list(reversed(await audit.query(action="plan.limits")))
    assert [e.detail["to"] for e in events] == [figures, None]


async def test_console_limits_are_validated(clock, audit) -> None:
    _tenancy, plans = _services(clock, audit)
    good = {"messages_per_day": 1, "hour_share_percent": 50, "tokens_per_user_per_day": 1,
            "messages_per_month": 1, "tokens_per_user_per_month": 1}
    with pytest.raises(ValidationError):
        await plans.set_plan_limits("op", "nope", good)
    with pytest.raises(ValidationError):
        await plans.set_plan_limits("op", "free", {**good, "hour_share_percent": 101})
    with pytest.raises(ValidationError):
        await plans.set_plan_limits("op", "free", {**good, "messages_per_day": -1})
    with pytest.raises(ValidationError):
        await plans.set_plan_limits("op", "free", {k: v for k, v in good.items() if k != "messages_per_day"})


async def test_days_follow_the_configured_zone(audit) -> None:
    clock = FrozenClock(datetime(2026, 12, 20, 21, 30, tzinfo=timezone.utc))  # 23:30 in Cairo
    tenancy, plans = _services(clock, audit, day_tz="Africa/Cairo")
    ws = (await tenancy.ensure_personal("u1")).id
    windows = await plans.windows(ws)
    assert windows["day"]["period"] == "2026-12-20"
    assert windows["day"]["resets_at"] == "2026-12-20T22:00:00+00:00"
    assert windows["hour"]["period"] == "2026-12-20T23"


async def test_console_zeros_mean_no_limit_even_for_both_message_fields(clock, audit) -> None:
    """Review of #588 (2026-12-21): the console says 0 is "no limit"; setting both message fields
    to 0 there must not block every message on the plan."""
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    zeros = {"messages_per_day": 0, "hour_share_percent": 0, "tokens_per_user_per_day": 0,
             "messages_per_month": 0, "tokens_per_user_per_month": 0}
    await plans.set_plan_limits("op", "free", zeros)
    for _ in range(25):
        await plans.admit_message(ws)
    windows = await plans.windows(ws)
    assert windows["day"]["messages"] == {"used": 25, "allowed": 0}


async def test_a_catalogue_with_no_messages_still_admits_none(clock, audit) -> None:
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_month=0,
                                                       messages_per_day=0)}
    tenancy, plans = _services(clock, audit, catalogue=catalogue)
    ws = (await tenancy.ensure_personal("u1")).id
    with pytest.raises(PlanLimitError):
        await plans.admit_message(ws)


async def test_a_full_day_is_named_over_a_full_hour(clock, audit) -> None:
    """When the message that fills the day also fills the hour, the refusal names the day: the
    hour refilling would not let the person send again."""
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_day=2,
                                                       hour_share_percent=50)}
    tenancy, plans = _services(clock, audit, catalogue=catalogue)
    ws = (await tenancy.ensure_personal("u1")).id
    await plans.admit_message(ws)
    _move(clock, START + timedelta(hours=1))
    await plans.admit_message(ws)  # fills both the day and this hour
    with pytest.raises(PlanLimitError) as refused:
        await plans.admit_message(ws)
    assert refused.value.details["window"] == "day"


async def test_background_helpers_count_against_the_month_only(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    await plans.admit_message(ws)
    _on_tokens, admit_child = plans.charge_hooks(ws, "u1", "2026-12")
    for _ in range(5):  # more helpers than Free's 4 an hour
        await admit_child()
    windows = await plans.windows(ws)
    assert windows["hour"]["messages"]["used"] == 1 and windows["day"]["messages"]["used"] == 1
    assert windows["month"]["messages"]["used"] == 6


async def test_old_hour_and_day_counters_are_purged_months_kept(clock, audit) -> None:
    tenancy, plans = _services(clock, audit)
    ws = (await tenancy.ensure_personal("u1")).id
    await plans.admit_message(ws)
    await plans.record_tokens(ws, "u1", "2026-12", 100)
    _move(clock, START + timedelta(days=45))
    deleted = await plans.purge_old_windows()
    assert deleted == 4  # messages and tokens, one hour and one day each
    _move(clock, START)
    windows = await plans.windows(ws, "u1")
    assert windows["hour"]["messages"]["used"] == 0 and windows["day"]["tokens"]["used"] == 0
    assert windows["month"]["messages"]["used"] == 1 and windows["month"]["tokens"]["used"] == 100
