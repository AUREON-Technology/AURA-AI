"""Consent, monthly hours and capacity for cloud sandboxes (ADR-072 decision 6, WP-05).

The adopted defaults: 20 hours per seat per month, a Team's hours pooled, a platform cap of 200
hours and 20 running, staff with no allowance of their own but counted in the platform cap.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.memory_cloud_limits import (
    InMemoryCloudConsentStore,
    InMemorySandboxUsageStore,
)
from aura_core.adapters.runtime import FrozenClock
from aura_core.domain.cloud_sandbox import (
    CLOUD_CONSENT_NOTICE_VERSION,
    CloudConsentRequiredError,
    SandboxCapacityError,
    SandboxHoursExhaustedError,
    SandboxSpan,
)
from aura_core.domain.identifiers import UserId
from aura_core.ports.cloud_limits import SandboxScope
from aura_core.tools.cloud_limits import CloudAllowance, CloudLimits

START = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
ANA, BEN, STAFF = UserId("ana"), UserId("ben"), UserId("staff")


def _build(limits: CloudLimits | None = None, scopes: dict | None = None):
    clock = FrozenClock(START)
    consent, usage = InMemoryCloudConsentStore(), InMemorySandboxUsageStore()
    table = scopes if scopes is not None else {
        "ana": SandboxScope("ws-team", 3, True), "ben": SandboxScope("ws-team", 3, True),
    }

    async def resolve(user_id: str):
        return table.get(user_id)

    allowance = CloudAllowance(
        consent=consent, usage=usage, limits=limits or CloudLimits(), clock=clock,
        scope_resolver=resolve,
    )
    return allowance, consent, usage, clock


async def _agree(consent, *users: UserId) -> None:
    for user in users:
        await consent.accept(user, CLOUD_CONSENT_NOTICE_VERSION, at=START)


async def _span(usage, key, owner, scope, hours, *, start=START, open_=False):
    await usage.begin(SandboxSpan(
        key=key, sandbox_id=f"box-{key}", owner_id=owner, scope_id=scope, started_at=start,
        ended_at=None if open_ else start + timedelta(hours=hours),
    ))


class TestConsent:
    async def test_refused_without_a_record_then_allowed_then_refused_after_withdrawal(self) -> None:
        allowance, consent, _usage, clock = _build()
        with pytest.raises(CloudConsentRequiredError) as refused:
            await allowance.admit(ANA)
        assert refused.value.kind == "cloud_consent_required"
        assert not await allowance.consent_on_record(ANA)

        await _agree(consent, ANA)
        await allowance.admit(ANA)
        assert await allowance.consent_on_record(ANA)

        await consent.withdraw(ANA, at=clock.now())
        with pytest.raises(CloudConsentRequiredError):
            await allowance.admit(ANA)

    async def test_an_older_notice_version_does_not_count(self) -> None:
        allowance, consent, _u, clock = _build()
        await consent.accept(ANA, "an-older-notice", at=clock.now())
        assert not await allowance.consent_on_record(ANA)

    async def test_agreeing_to_the_placeholder_does_not_count_for_the_real_notice(self) -> None:
        from aura_core.domain import cloud_sandbox as notice

        assert notice.CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER is False
        assert "PLACEHOLDER" not in notice.CLOUD_CONSENT_NOTICE_KEY
        allowance, consent, _u, clock = _build()
        await consent.accept(ANA, "placeholder-0", at=clock.now())
        assert not await allowance.consent_on_record(ANA)

    async def test_the_app_carries_the_text_of_the_version_the_server_asks_for(self) -> None:
        """The app refuses to present a notice whose version it does not carry, so the two constants
        have to move together, and with them the promises the text makes."""
        import re
        from pathlib import Path

        from aura_core.config.settings import CloudRetentionSettings, SandboxSettings
        from aura_core.domain.cloud_sandbox import CLOUD_CONSENT_NOTICE_VERSION

        client = Path(__file__).resolve().parents[3] / "aura_client" / "lib"
        sheet = (client / "features/engineering/presentation/cloud_consent_sheet.dart").read_text("utf-8")
        assert re.search(r"kCloudConsentNoticeVersion = '([^']+)'", sheet)[1] == CLOUD_CONSENT_NOTICE_VERSION
        for arb in ("app_en.arb", "app_ar.arb"):
            text = (client / "l10n" / arb).read_text("utf-8")
            kept = re.search(r'"engineerCloudConsentPointKept": "([^"]+)"', text)[1]
            assert str(int(SandboxSettings().workspace_ttl_hours)) in kept
            assert str(CloudRetentionSettings().retention_days) in kept


class TestHours:
    async def test_a_team_pools_its_seats(self) -> None:
        allowance, consent, usage, _c = _build()
        await _agree(consent, ANA, BEN)
        await _span(usage, "a", "ana", "ws-team", 30)
        await _span(usage, "b", "ben", "ws-team", 20)  # 50 of 3 seats x 20 = 60 hours

        status = await allowance.hours_left(ANA)

        assert (status.allowed_hours, status.used_hours, status.left_hours) == (60.0, 50.0, 10.0)
        await allowance.admit(BEN)  # Ben's own use is small, but the pool is shared: still room

    async def test_the_pool_running_out_refuses_everyone_in_it_with_the_code(self) -> None:
        allowance, consent, usage, _c = _build()
        await _agree(consent, ANA, BEN)
        await _span(usage, "a", "ana", "ws-team", 60)
        for user in (ANA, BEN):
            with pytest.raises(SandboxHoursExhaustedError) as refused:
                await allowance.admit(user)
            assert refused.value.kind == "sandbox_hours_exhausted"
            assert refused.value.details["scope"] == "plan"

    async def test_a_running_sandbox_counts_up_to_now(self) -> None:
        allowance, consent, usage, clock = _build(scopes={"ana": SandboxScope("ws-ana", 1, True)})
        await _agree(consent, ANA)
        await _span(usage, "a", "ana", "ws-ana", 0, open_=True)
        await allowance.admit(ANA)

        clock.advance(20 * 3600)  # the command is still running when the 20 hours pass

        status = await allowance.hours_left(ANA)
        assert status.left_hours == 0.0
        with pytest.raises(SandboxHoursExhaustedError):  # the NEXT call is refused
            await allowance.admit(ANA)

    async def test_only_this_months_time_counts(self) -> None:
        allowance, consent, usage, clock = _build(scopes={"ana": SandboxScope("ws-ana", 1, True)})
        await _agree(consent, ANA)
        await _span(usage, "a", "ana", "ws-ana", 20)  # all of December's 20 hours
        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(ANA)

        clock.advance(25 * 86400)  # into January

        await allowance.admit(ANA)
        assert (await allowance.hours_left(ANA)).used_hours == 0.0

    async def test_a_span_across_midnight_of_the_month_is_split(self) -> None:
        allowance, _consent, usage, clock = _build(scopes={"ana": SandboxScope("ws-ana", 1, True)})
        edge = datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc)
        await _span(usage, "a", "ana", "ws-ana", 5, start=edge)  # 2h December, 3h January
        clock.advance(25 * 86400)
        assert (await allowance.hours_left(ANA)).used_hours == 3.0

    async def test_a_plan_without_the_engineer_has_no_hours_for_a_customer(self) -> None:
        allowance, consent, _u, _c = _build(scopes={"ana": SandboxScope("ws-free", 1, False)})
        await _agree(consent, ANA)
        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(ANA, staff=False)


class TestStaffAndPlatform:
    async def test_staff_have_no_allowance_but_count_to_the_platform_cap(self) -> None:
        allowance, consent, usage, _c = _build(
            CloudLimits(platform_hours=200.0), scopes={})
        await _agree(consent, STAFF)
        await _span(usage, "s", "staff", None, 150)

        await allowance.admit(STAFF, staff=True)  # no allowance of their own, however much used
        status = await allowance.hours_left(STAFF, staff=True)
        assert (status.allowed_hours, status.left_hours) == (None, None)
        assert (status.used_hours, status.platform_used_hours) == (150.0, 150.0)

        await _span(usage, "s2", "staff", None, 50)
        with pytest.raises(SandboxHoursExhaustedError) as refused:
            await allowance.admit(STAFF, staff=True)
        assert refused.value.details["scope"] == "platform"

    async def test_customer_hours_count_towards_the_platform_cap_too(self) -> None:
        allowance, consent, usage, _c = _build(CloudLimits(platform_hours=30.0))
        await _agree(consent, ANA)
        await _span(usage, "a", "ben", "ws-team", 30)
        with pytest.raises(SandboxHoursExhaustedError) as refused:
            await allowance.admit(ANA)
        assert refused.value.details["scope"] == "platform"

    async def test_staff_can_be_named_even_when_they_also_hold_a_plan(self) -> None:
        allowance, consent, usage, _c = _build(scopes={"staff": SandboxScope("ws-s", 1, True)})
        await _agree(consent, STAFF)
        await _span(usage, "s", "staff", "ws-s", 20)
        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(STAFF, staff=False)
        await allowance.admit(STAFF, staff=True)


class TestCapacity:
    async def test_the_platform_running_cap_refuses_with_the_code(self) -> None:
        allowance, consent, usage, _c = _build(CloudLimits(platform_max_running=2))
        await _agree(consent, ANA)
        await _span(usage, "a", "x", "w1", 0, open_=True)
        await allowance.admit(ANA)
        await _span(usage, "b", "y", "w2", 0, open_=True)

        assert not await allowance.capacity_available(ANA)
        with pytest.raises(SandboxCapacityError) as refused:
            await allowance.admit(ANA)
        assert refused.value.kind == "sandbox_capacity"
        assert refused.value.retryable

    async def test_a_destroyed_sandbox_frees_its_slot(self) -> None:
        allowance, consent, usage, clock = _build(CloudLimits(platform_max_running=1))
        await _agree(consent, ANA)
        await _span(usage, "a", "x", "w1", 0, open_=True)
        assert not await allowance.capacity_available(ANA)
        await usage.end("a", None, at=clock.now())
        assert await allowance.capacity_available(ANA)


class TestWhoIsStaff:
    async def test_it_fails_closed_a_person_nobody_vouched_for_is_a_customer(self) -> None:
        allowance, consent, _u, _c = _build(scopes={})  # no workspace of theirs has the Engineer
        await _agree(consent, STAFF)
        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(STAFF)

    async def test_a_downgraded_customer_loses_access_at_once(self) -> None:
        table = {"ana": SandboxScope("ws-ana", 1, True)}
        allowance, consent, _u, _c = _build(scopes=table)
        await _agree(consent, ANA)
        await allowance.admit(ANA)

        table["ana"] = SandboxScope("ws-ana", 1, False)  # the plan no longer includes the Engineer

        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(ANA)

    async def test_the_gate_vouching_for_staff_covers_the_turns_tool_calls_for_a_while(self) -> None:
        allowance, consent, _u, clock = _build(scopes={})
        await _agree(consent, STAFF)
        allowance.vouch(STAFF, staff=True)
        await allowance.admit(STAFF)

        clock.advance(3600)  # a vouch is not a standing exemption

        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(STAFF)

    async def test_vouching_that_someone_is_not_staff_changes_nothing(self) -> None:
        allowance, consent, _u, _c = _build(scopes={})
        await _agree(consent, STAFF)
        allowance.vouch(STAFF, staff=False)
        with pytest.raises(SandboxHoursExhaustedError):
            await allowance.admit(STAFF)
