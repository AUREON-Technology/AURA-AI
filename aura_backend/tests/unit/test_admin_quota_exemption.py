"""Admins are not held to the per-user daily Claude allowance (owner decision, 2026-12-01).

``USER_TPD`` caps what one person may spend on a provider per UTC day (WP2), so one heavy user
cannot lock everyone out. The owner chose to give Admin accounts full access to the Engineer: a
large project can spend more than one person's allowance in a day and stop mid-build. An Admin's
turn (``admin.act``, from ``AURA_ADMIN_ROLES``: Admin and SuperAdmin) is now exempt from that one
limit. Everything else still applies to them: the provider-wide daily budget (``TPD``), rates
(``RPM``/``TPM``), per-user fair queueing (the hint keeps its ``user_key``), consent and every
confirmation.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.domain.errors import AllProvidersFailedError, UserQuotaExhaustedError
from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import WorkloadClass
from aura_core.kernel import TurnRequest
from aura_core.llm import QuotaLimits
from aura_core.llm.workload import hint_for, workload_for_turn, workload_scope
from tests.unit.test_user_quota import CAP, _claude, _request, _router

_START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _admin(user: str):
    return workload_scope(replace(hint_for(WorkloadClass.ENGINEER, user_key=user), user_quota_exempt=True))


def _user(user: str):
    return workload_scope(hint_for(WorkloadClass.ENGINEER, user_key=user))


def test_the_hint_carries_the_exemption() -> None:
    assert workload_for_turn(route="chat", agent="engineer", user_key="a",
                             user_quota_exempt=True).user_quota_exempt
    assert not workload_for_turn(route="chat", agent="engineer", user_key="a").user_quota_exempt


async def test_an_admin_is_served_past_the_per_user_cap_and_a_user_is_not() -> None:
    """Each call settles to the provider's reported usage, so the allowance is pre-spent on the
    router's own tracker, as ``test_user_quota.TestRouting`` does."""
    clock = FrozenClock(_START)
    claude = _claude()
    router = _router(clock, claude)
    router._quota.try_reserve("claude1", 900, user_key="root")
    router._quota.try_reserve("claude1", 900, user_key="alice")
    with _admin("root"):
        await router.complete(_request(max_output_tokens=600))  # 900 + 600 > CAP: still served
    assert claude.call_count == 1
    with _user("alice"), pytest.raises(UserQuotaExhaustedError):  # the ordinary user stops
        await router.complete(_request(max_output_tokens=600))
    assert claude.call_count == 1, "nothing is sent past an ordinary user's allowance"


async def test_the_provider_wide_budget_still_binds_an_admin() -> None:
    clock = FrozenClock(_START)
    claude = _claude()
    router = _router(clock, claude, limits={"claude1": QuotaLimits(user_tpd=CAP, tpd=CAP)})
    router._quota.try_reserve("claude1", 900, user_key="someone")
    with _admin("root"), pytest.raises(AllProvidersFailedError) as excinfo:
        await router.complete(_request(max_output_tokens=600))
    assert not isinstance(excinfo.value, UserQuotaExhaustedError), "it is the shared budget, not theirs"
    assert claude.call_count == 0


def test_an_admin_turn_is_exempt_and_an_ordinary_turn_is_not(container) -> None:
    kernel = container.kernel
    admin = TurnRequest(message="Build it", user_id=UserId("root"), agent="engineer",
                        capabilities=("engineer_agent", "admin.act"))
    user = TurnRequest(message="Build it", user_id=UserId("dev"), agent="engineer",
                       capabilities=("engineer_agent",))
    assert kernel._compute_workload_hint(admin).user_quota_exempt
    assert kernel._compute_workload_hint(admin).user_key == "root", "fair queueing keeps the user"
    assert not kernel._compute_workload_hint(user).user_quota_exempt
