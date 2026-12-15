"""Billing readiness WP-7 (FR-030, FR-031; owner decision D-BILL-3).

Deleting a team whose Apple or Google subscription is still renewing (active, past_due, grace) is
allowed, but the client is told first (a pre-flight read), the billing contact is emailed the same
warning *before* the cascade removes the contact, and the deletion is audited with
``store_subscription_live``. Fawry, manual and no subscription: no warning.

The container's own wiring is exercised: its BillingService, its contact store (which mirrors
migration 0027's ON DELETE CASCADE) and the tenancy hooks it sets.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from aura_core.adapters.email import InMemoryEmailSender
from aura_core.config.settings import EmailSettings
from aura_core.domain.billing import MANUAL_PROVIDER, Subscription, SubscriptionStatus
from aura_core.domain.errors import AuthorizationError
from aura_core.notifications import Notifier

OWNER, MEMBER = "olivia", "mo"


@pytest.fixture
def outbox():
    return InMemoryEmailSender()


@pytest.fixture
def wired(container, clock, outbox):
    container.plans.clock = container.tenancy.clock = container.clock = clock
    container.billing.clock = clock
    notifier = Notifier(sender=outbox, settings=EmailSettings(enabled=True, app_base_url="https://app.example"),
                        audit=container.audit, clock=clock)
    container.billing.notifier = notifier
    return container


async def _team_with(container, provider: str | None, status=SubscriptionStatus.ACTIVE, *, contact=True) -> str:
    ws = (await container.tenancy.create_team(OWNER, "Acme")).id
    now = container.clock.now()
    if contact:
        await container.billing.contacts.put(ws, "billing@acme.example", now, set_by=OWNER)
    if provider is not None:
        await container.billing.subscriptions.put(Subscription(
            workspace_id=ws, plan_id="pro", seats=1, status=status, provider=provider,
            period_start=now, period_end=now + timedelta(days=30), updated_at=now))
    return ws


def _without_archive_id(detail: dict) -> dict:
    """Deleting a team archives it, and the audit entry names the archive; the rest is the billing warning."""
    return {k: v for k, v in detail.items() if k != "archive_id"}


async def _delete_audit(container):
    rows = await container.audit.query(action="workspace.delete")
    assert rows, "the delete was not audited"
    return rows[-1]


@pytest.mark.parametrize("store", ["apple", "google"])
@pytest.mark.parametrize("status", [SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE])
async def test_a_live_store_subscription_is_reported_before_deleting(wired, store, status) -> None:
    ws = await _team_with(wired, store, status)
    assert await wired.tenancy.deletion_check(OWNER, ws) == {"store_subscription_live": True, "store": store}


@pytest.mark.parametrize("provider", [None, "fawry", MANUAL_PROVIDER])
async def test_no_store_subscription_means_no_warning(wired, provider, outbox) -> None:
    ws = await _team_with(wired, provider)
    assert await wired.tenancy.deletion_check(OWNER, ws) == {"store_subscription_live": False, "store": None}

    await wired.tenancy.delete_team(OWNER, ws)

    assert outbox.outbox == []
    assert _without_archive_id((await _delete_audit(wired)).detail) == {"store_subscription_live": False}


@pytest.mark.parametrize("status", [SubscriptionStatus.CANCELED, SubscriptionStatus.EXPIRED])
async def test_a_store_subscription_that_no_longer_renews_needs_no_warning(wired, status, outbox) -> None:
    ws = await _team_with(wired, "apple", status)
    assert (await wired.tenancy.deletion_check(OWNER, ws))["store_subscription_live"] is False
    await wired.tenancy.delete_team(OWNER, ws)
    assert outbox.outbox == []


@pytest.mark.parametrize("store, where", [("apple", "Settings"), ("google", "Google Play app")])
async def test_deleting_emails_the_contact_audits_and_archives_the_team(wired, outbox, store, where) -> None:
    ws = await _team_with(wired, store)

    await wired.tenancy.delete_team(OWNER, ws)

    # FR-031: the warning went to the billing contact...
    assert [m.to for m in outbox.outbox] == ["billing@acme.example"]
    mail = outbox.outbox[0]
    assert mail.tag == "store_sub_on_delete"
    assert "keeps charging" in mail.text and where in mail.text and "Acme" in mail.text
    # ...the deletion is audited with the flag support needs for a later chargeback...
    detail = _without_archive_id((await _delete_audit(wired)).detail)
    assert detail == {"store_subscription_live": True, "store": store, "warning_emailed": True}
    # ...and the team is archived, not erased: nobody can resolve it (so nothing reaches its billing
    # contact either), while the archived row is still there to be restored.
    assert await wired.tenancy.store.get_workspace(ws) is None
    assert await wired.tenancy.store.get_workspace_including_archived(ws) is not None
    assert await wired.billing.contacts.get(ws) is None


async def test_the_email_is_sent_while_the_contact_still_exists(wired, outbox) -> None:
    """Order matters: the warning goes out before the team is archived, while the contact is read."""
    ws = await _team_with(wired, "google")
    seen: list[bool] = []
    original = wired.tenancy.store.archive_workspace

    async def archive_workspace(workspace_id, **kwargs):
        seen.append(bool(outbox.outbox))
        return await original(workspace_id, **kwargs)

    wired.tenancy.store.archive_workspace = archive_workspace
    await wired.tenancy.delete_team(OWNER, ws)
    assert seen == [True]


async def test_without_a_contact_the_delete_still_happens_and_says_no_email_went(wired, outbox) -> None:
    ws = await _team_with(wired, "apple", contact=False)
    await wired.tenancy.delete_team(OWNER, ws)
    assert outbox.outbox == []
    assert _without_archive_id((await _delete_audit(wired)).detail) == {
        "store_subscription_live": True, "store": "apple", "warning_emailed": False}


async def test_a_failure_reading_the_subscription_stops_the_delete(wired) -> None:
    ws = await _team_with(wired, "apple")

    async def broken(workspace_id):
        raise OSError("database down")

    wired.billing.subscriptions.get = broken
    with pytest.raises(OSError):
        await wired.tenancy.delete_team(OWNER, ws)
    assert await wired.tenancy.store.get_workspace(ws) is not None


async def test_only_someone_who_may_delete_can_ask(wired) -> None:
    ws = await _team_with(wired, "apple")
    _ws, token = await wired.tenancy.invite(OWNER, ws, "mo@example.com", "admin")
    await wired.tenancy.accept(MEMBER, token)
    with pytest.raises(AuthorizationError):
        await wired.tenancy.deletion_check(MEMBER, ws)
    with pytest.raises(AuthorizationError):
        await wired.tenancy.deletion_check("stranger", ws)


def test_the_route_returns_the_pre_flight(wired) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.identifiers import UserId

    async def authenticator(request):
        who = request.headers.get("authorization", "")[7:]
        return Principal(user_id=UserId(who), email=f"{who}@example.com", email_verified=True)

    ws = asyncio.run(_team_with(wired, "google"))
    with TestClient(build_app(wired, authenticator=authenticator)) as client:
        ok = client.get(f"/api/v3/workspaces/{ws}/deletion-check", headers={"Authorization": f"Bearer {OWNER}"})
        assert ok.status_code == 200, ok.text
        assert ok.json() == {"store_subscription_live": True, "store": "google"}
        assert client.get(f"/api/v3/workspaces/{ws}/deletion-check",
                          headers={"Authorization": "Bearer stranger"}).status_code == 403
