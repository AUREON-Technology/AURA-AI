"""What changed so the plans are usable (docs/plans/usable-plan-limits_plan.md, 2026-12-28).

A Team member has their own hour and day of the pool; a person on Free has one allowance in every Free
team and alone; the month turns with the day in ``AURA_LIMITS_DAY_TZ``; coding may have its own monthly
tokens; and the app is told when an allowance is nearly used.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.plans import (
    InMemoryEntitlementStore,
    InMemoryPlanLimitStore,
    InMemoryTokenLimitStore,
    InMemoryUsageMeter,
)
from aura_core.adapters.runtime import FrozenClock, InMemoryAuditSink
from aura_core.adapters.tenancy import InMemoryTenancyStore
from aura_core.config.settings import TenancySettings
from aura_core.container import _TaskReservations
from aura_core.domain.errors import ValidationError
from aura_core.domain.plans import PlanLimitError, load_catalogue, period_resets_at
from aura_core.plans import PlanService
from aura_core.tenancy import TenancyService
from tests.plan_figures import RULES_CATALOGUE

START = datetime(2026, 12, 20, 14, 10, tzinfo=timezone.utc)
FIGURES = {"messages_per_day": 25, "hour_share_percent": 0, "tokens_per_user_per_day": 100_000,
           "messages_per_month": 500, "tokens_per_user_per_month": 1_500_000}


@pytest.fixture
def clock():
    return FrozenClock(START)


def _services(clock, *, catalogue=RULES_CATALOGUE, day_tz="UTC"):
    audit = InMemoryAuditSink(clock=clock)
    tenancy = TenancyService(store=InMemoryTenancyStore(), clock=clock, audit=audit,
                             settings=TenancySettings(default_team_seats=5))
    plans = PlanService(entitlements=InMemoryEntitlementStore(), meter=InMemoryUsageMeter(), tenancy=tenancy,
                        clock=clock, audit=audit, catalogue=catalogue, plan_limits=InMemoryPlanLimitStore(),
                        token_limits=InMemoryTokenLimitStore(), day_tz=day_tz)
    tenancy.seat_limit = plans.seat_limit
    return tenancy, plans


def _with_coding(tokens: int | None) -> dict:
    return {**RULES_CATALOGUE, "pro": replace(RULES_CATALOGUE["pro"], coding_tokens_per_user_per_month=tokens),
            "free": replace(RULES_CATALOGUE["free"], coding_tokens_per_user_per_month=tokens)}


async def _refused(call) -> dict:
    with pytest.raises(PlanLimitError) as error:
        await call
    return error.value.details


# -- Team: the day is each member's, the month is the pool's ---------------------------------------


async def test_one_team_member_cannot_use_up_a_teammates_hour_or_day(clock) -> None:
    tenancy, plans = _services(clock)
    team = (await tenancy.create_team("owner", "Acme")).id
    await plans.set_plan("op", team, "team", 3)
    for hour in range(4):  # 80 a day, 24 in one hour
        clock._now = START + timedelta(hours=hour)
        for _ in range(24 if hour < 3 else 8):
            await plans.admit_message(team, "busy")
    details = await _refused(plans.admit_message(team, "busy"))
    assert (details["window"], details["used"], details["allowed"]) == ("day", 80, 80)
    await plans.admit_message(team, "quiet")
    assert (await plans.windows(team, "quiet"))["day"]["messages"] == {"used": 1, "allowed": 80}
    # The month is everyone's: 1,500 a seat.
    assert (await plans.windows(team, "quiet"))["month"]["messages"] == {"used": 81, "allowed": 4500}


async def test_the_teams_month_still_stops_everyone(clock) -> None:
    catalogue = {**RULES_CATALOGUE, "team": replace(RULES_CATALOGUE["team"], messages_per_month=1)}
    tenancy, plans = _services(clock, catalogue=catalogue)
    team = (await tenancy.create_team("owner", "Acme")).id
    await plans.set_plan("op", team, "team", 2)
    await plans.admit_message(team, "a")
    await plans.admit_message(team, "a")
    assert (await _refused(plans.admit_message(team, "b")))["window"] == "month"
    # The refused message left nothing behind in the member's own hour or day.
    windows = await plans.windows(team, "b")
    assert windows["hour"]["messages"]["used"] == 0 and windows["day"]["messages"]["used"] == 0


async def test_a_team_message_is_given_back_everywhere_even_after_a_restart(clock) -> None:
    tenancy, plans = _services(clock)
    team = (await tenancy.create_team("owner", "Acme")).id
    await plans.set_plan("op", team, "team", 2)
    reservation = await plans.admit_message(team, "a")
    # A queued task keeps its reservation as JSON-shaped data and another process gives it back.
    await plans.release(_TaskReservations.load(_TaskReservations.dump(reservation)))
    windows = await plans.windows(team, "a")
    assert [windows[w]["messages"]["used"] for w in ("hour", "day", "month")] == [0, 0, 0]


def test_a_reservation_stored_before_this_change_still_loads() -> None:
    old = _TaskReservations.load({"workspace_id": "w", "metric": "messages", "period": "2026-12", "amount": 1,
                                  "extra_periods": ["2026-12-20"]})
    assert old.extra_counters == () and old.extra_periods == ("2026-12-20",)


# -- Free: one person, one allowance ----------------------------------------------------------------


async def test_more_free_teams_bring_no_more_messages(clock) -> None:
    tenancy, plans = _services(clock)
    home = (await tenancy.ensure_personal("u")).id
    teams = [(await tenancy.create_team("u", f"T{n}")).id for n in range(3)]
    for place in (home, *teams):
        await plans.admit_message(place, "u")
    for place in (home, *teams):  # 4 an hour, wherever they are sent
        details = await _refused(plans.admit_message(place, "u"))
        assert (details["window"], details["used"]) == ("hour", 4)
    assert [(await plans.usage(t))["messages_used"] for t in teams] == [1, 1, 1]


async def test_a_member_of_a_free_team_never_spends_the_owners_messages(clock) -> None:
    tenancy, plans = _services(clock)
    team = (await tenancy.create_team("owner", "Club")).id
    for _ in range(4):
        await plans.admit_message(team, "guest")
    assert (await _refused(plans.admit_message(team, "guest")))["window"] == "hour"
    for _ in range(4):
        await plans.admit_message(team, "owner")


async def test_free_tokens_are_one_allowance_too(clock) -> None:
    tenancy, plans = _services(clock)
    home = (await tenancy.ensure_personal("u")).id
    team = (await tenancy.create_team("u", "T")).id
    await plans.record_tokens(team, "u", "2026-12", 16_000)  # an hour's share on Free
    assert (await _refused(plans.admit_tokens(home, "u")))["window"] == "hour"
    assert (await plans.member_tokens(team, ["u"]))["u"] == 16_000  # what the team's page shows


async def test_a_pro_person_in_free_teams_shares_one_free_allowance_apart_from_pro(clock) -> None:
    tenancy, plans = _services(clock)
    home = (await tenancy.ensure_personal("u")).id
    await plans.set_plan("op", home, "pro", 1)
    teams = [(await tenancy.create_team("u", f"T{n}")).id for n in range(2)]
    for n in range(4):
        await plans.admit_message(teams[n % 2], "u")
    for team in teams:
        assert (await _refused(plans.admit_message(team, "u")))["plan"] == "free"
    assert (await plans.windows(home, "u"))["day"]["messages"] == {"used": 0, "allowed": 80}


async def test_a_free_team_message_is_given_back_on_the_teams_page_too(clock) -> None:
    tenancy, plans = _services(clock)
    team = (await tenancy.create_team("u", "T")).id
    await plans.release(await plans.admit_message(team, "u"))
    assert (await plans.usage(team))["messages_used"] == 0
    assert (await plans.usage(team, "u"))["messages_used"] == 0


# -- The month turns where the day does -------------------------------------------------------------


async def test_the_month_opens_with_the_day_in_cairo(clock) -> None:
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_month=1)}
    tenancy, plans = _services(clock, catalogue=catalogue, day_tz="Africa/Cairo")
    ws = (await tenancy.ensure_personal("u")).id
    clock._now = datetime(2026, 12, 31, 21, 59, tzinfo=timezone.utc)  # 23:59 in Cairo
    await plans.admit_message(ws, "u")
    details = await _refused(plans.admit_message(ws, "u"))
    assert (details["window"], details["resets_at"]) == ("month", "2026-12-31T22:00:00+00:00")
    clock._now = datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc)  # midnight in Cairo
    await plans.admit_message(ws, "u")
    assert (await plans.windows(ws, "u"))["month"]["period"] == "2027-01"


def test_a_month_ends_at_utc_midnight_without_a_zone() -> None:
    assert period_resets_at("2026-12") == datetime(2027, 1, 1, tzinfo=timezone.utc)


# -- Coding tokens ----------------------------------------------------------------------------------


async def test_coding_shares_the_chat_tokens_until_a_figure_is_set(clock) -> None:
    tenancy, plans = _services(clock)
    ws = (await tenancy.ensure_personal("u")).id
    assert all(p.coding_tokens_per_user_per_month is None for p in plans.catalogue.values())
    await plans.record_tokens(ws, "u", "2026-12", 16_000, coding=True)
    assert (await _refused(plans.admit_tokens(ws, "u")))["window"] == "hour"
    details = await _refused(plans.admit_tokens(ws, "u", coding=True))
    assert details["window"] == "hour" and "scope" not in details
    assert await plans.coding_usage(ws, "u") is None and await plans.coding_left(ws, "u")


async def test_coding_and_chat_never_use_up_each_other(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(100_000))
    ws = (await tenancy.ensure_personal("u")).id
    await plans.record_tokens(ws, "u", "2026-12", 100_000, coding=True)
    details = await _refused(plans.admit_tokens(ws, "u", coding=True))
    assert (details["limit"], details["scope"], details["window"]) == ("tokens", "coding", "month")
    assert details["resets_at"] == "2027-01-01T00:00:00+00:00"
    assert not await plans.coding_left(ws, "u")
    await plans.admit_tokens(ws, "u")  # chat goes on
    assert (await plans.windows(ws, "u"))["month"]["tokens"]["used"] == 0
    assert (await plans.coding_usage(ws, "u"))["used"] == 100_000
    await plans.record_tokens(ws, "other", "2026-12", 40_000)
    await plans.admit_tokens(ws, "other", coding=True)  # and chat used up does not stop coding


async def test_coding_of_zero_is_its_own_count_with_no_limit(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(0))
    ws = (await tenancy.ensure_personal("u")).id
    await plans.record_tokens(ws, "u", "2026-12", 9_000_000, coding=True)
    await plans.admit_tokens(ws, "u", coding=True)
    assert await plans.coding_left(ws, "u")


async def test_a_persons_own_token_limit_covers_chat_and_coding_together(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(1_000))
    ws = (await tenancy.ensure_personal("u")).id
    await plans.set_plan("op", ws, "pro", 1)
    await plans.set_token_limit("op", "u", 50_000)
    await plans.record_tokens(ws, "u", "2026-12", 30_000, coding=True)  # over 1,000, under their own
    await plans.admit_tokens(ws, "u", coding=True)
    await plans.record_tokens(ws, "u", "2026-12", 20_000)
    assert (await _refused(plans.admit_tokens(ws, "u", coding=True)))["window"] == "month"


async def test_free_teams_share_the_coding_tokens_as_well(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(1_000))
    team = (await tenancy.create_team("u", "T")).id
    home = (await tenancy.ensure_personal("u")).id
    await plans.record_tokens(team, "u", "2026-12", 1_000, coding=True)
    assert not await plans.coding_left(home, "u")


async def test_the_console_sets_keeps_and_clears_the_coding_figure(clock) -> None:
    _tenancy, plans = _services(clock)
    key = "coding_tokens_per_user_per_month"

    async def shown():
        return next(r for r in await plans.limit_table() if r["plan"] == "free")["limits"][key]

    await plans.set_plan_limits("op", "free", {**FIGURES, key: 100_000})
    assert await shown() == 100_000
    await plans.set_plan_limits("op", "free", FIGURES)  # a page from before the figure existed
    assert await shown() == 100_000
    await plans.set_plan_limits("op", "free", {**FIGURES, key: None})
    assert await shown() is None
    for bad in (-1, True, "5", 1.5):
        with pytest.raises(ValidationError):
            await plans.set_plan_limits("op", "free", {**FIGURES, key: bad})


def test_the_catalogue_setting_reads_the_coding_figure() -> None:
    spec = '{"free": {"messages_per_month": 1, "engineer": true, "storage_bytes": 1, "min_seats": 1, ' \
           '"max_seats": 1, "workspace_kinds": ["personal"]%s}}'
    assert load_catalogue(spec % "")["free"].coding_tokens_per_user_per_month is None
    assert load_catalogue(spec % ', "coding_tokens_per_user_per_month": 7')["free"].coding_tokens_per_user_per_month == 7
    with pytest.raises(Exception):
        load_catalogue(spec % ', "coding_tokens_per_user_per_month": -7')


# -- Nearly used ------------------------------------------------------------------------------------


async def test_the_notice_starts_at_80_percent_and_names_the_nearest_limit(clock) -> None:
    catalogue = {**RULES_CATALOGUE, "free": replace(RULES_CATALOGUE["free"], messages_per_day=25,
                                                       hour_share_percent=0, messages_per_month=500)}
    tenancy, plans = _services(clock, catalogue=catalogue)
    ws = (await tenancy.ensure_personal("u")).id
    for _ in range(19):
        await plans.admit_message(ws, "u")
    assert await plans.near_limit(ws, "u") is None
    await plans.admit_message(ws, "u")
    assert await plans.near_limit(ws, "u") == {
        "limit": "messages", "window": "day", "used": 20, "allowed": 25, "left": 5,
        "resets_at": "2026-12-21T00:00:00+00:00"}
    await plans.record_tokens(ws, "u", "2026-12", 39_000)  # of 40,000 a day: nearer than the messages
    assert (await plans.near_limit(ws, "u"))["limit"] == "tokens"
    for _ in range(5):
        await plans.admit_message(ws, "u")
    assert (await plans.near_limit(ws, "u"))["limit"] == "tokens"  # none left is the refusal's to say


async def test_work_held_for_approval_can_be_finished_after_the_coding_tokens_run_out(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(100))
    home = (await tenancy.ensure_personal("dev")).id
    period = await plans.admit_tokens(home, "dev", coding=True)
    await plans.record_tokens(home, "dev", period, 150, coding=True)
    assert (await _refused(plans.admit_tokens(home, "dev", coding=True)))["scope"] == "coding"
    assert await plans.admit_tokens(home, "dev", coding=True, resuming=True) == period


async def test_a_free_teams_page_shows_the_reader_what_they_are_held_to_and_others_only_the_team_part(clock) -> None:
    tenancy, plans = _services(clock, catalogue=_with_coding(1000))
    home = (await tenancy.ensure_personal("ann")).id
    team = (await tenancy.create_team("ann", "Acme")).id
    period = plans.month()[0]
    await plans.record_tokens(home, "ann", period, 500)
    await plans.record_tokens(team, "ann", period, 70)
    await plans.record_tokens(team, "ann", period, 900, coding=True)
    assert await plans.member_tokens(team, ["ann"], "ann") == {"ann": 570}
    # A teammate sees neither what she used at home nor, as chat, what she coded.
    assert await plans.member_tokens(team, ["ann"], "bob") == {"ann": 70}


async def test_a_team_deleted_during_a_turn_does_not_make_its_tokens_free(clock, monkeypatch) -> None:
    tenancy, plans = _services(clock)
    home = (await tenancy.ensure_personal("ann")).id
    team = (await tenancy.create_team("ann", "Acme")).id
    add = plans.meter.add

    async def gone(workspace_id, *rest):
        if workspace_id == team:
            raise RuntimeError("no such workspace")
        return await add(workspace_id, *rest)

    monkeypatch.setattr(plans.meter, "add", gone)
    await plans.record_tokens(team, "ann", plans.month()[0], 70)
    assert await plans.member_tokens(home, ["ann"]) == {"ann": 70}
