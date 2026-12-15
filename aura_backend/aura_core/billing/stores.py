"""In-app subscriptions from the App Store and Google Play (SaaS P1-D2, spec §5.4).

A store purchase reaches the same ``Subscription`` record a Fawry payment does. It is tied to a
workspace only through a binding token AURA issued to that workspace's owner before the purchase
(Apple ``appAccountToken``, Google ``obfuscatedExternalAccountId``).

Rules this module keeps:

* **Nothing unverified changes state.** Apple's payload is checked against the pinned root; a
  Google push only names a purchase, whose state is then read from the Play API.
* **Applied once.** Under the workspace lock: an event already recorded is a ``duplicate``; it is
  recorded only *after* it was applied, so a crash in between is retried by the store, not lost.
* **The period never moves backwards** (``max`` of expiries), and a stale event changes nothing:
  for Apple, one about a transaction that expired before the current period ends; for Google, one
  about any purchase other than the one that holds the period (``Subscription.store_purchase_ref``,
  INT-050) -- an older order, or a purchase a newer one replaced (``linkedPurchaseToken``).
* **Refund or revoke: Free at once**, whatever the expiry says.
* **One active provider:** a store event for a workspace on another provider is ignored unless it
  activates, and an activation over a live Fawry subscription is audited as a provider switch.
* Expiry leaves an operator's hand-set (``manual``) plan alone, as the Fawry path does.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Mapping

from ..domain.billing import BillingUnavailableError, StoreBinding, Subscription, SubscriptionStatus
from ..domain.errors import AuthorizationError, ValidationError
from ..domain.tenancy import WorkspaceKind, WorkspaceRole
from ..ports.runtime import AuditEvent

__all__ = ["StoreBillingService"]

logger = logging.getLogger("aura.billing.stores")
FREE_PLAN = "free"

ACTIVATE = "activate"
GRACE = "grace"
PAST_DUE = "past_due"
CANCEL = "cancel"
RESUME = "resume"
EXPIRE = "expire"
REVOKE = "revoke"

_APPLE_ACTIVATE = frozenset({"SUBSCRIBED", "DID_RENEW", "OFFER_REDEEMED"})
_APPLE_EXPIRE = frozenset({"EXPIRED", "GRACE_PERIOD_EXPIRED"})
_APPLE_REVOKE = frozenset({"REVOKE", "REFUND"})
_GOOGLE = {"active": ACTIVATE, "grace": GRACE, "on_hold": PAST_DUE, "paused": PAST_DUE,
           "canceled": CANCEL, "expired": EXPIRE}
_LIVE = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE, SubscriptionStatus.CANCELED)


@dataclass(frozen=True, slots=True)
class _Change:
    provider: str
    event_id: str
    token: str | None
    product_id: str | None
    action: str
    expires_at: datetime | None
    #: Apple only: an event about a transaction that ended before the current period is stale.
    stale_check: bool = False
    #: Apple only: when Apple signed it. An activation signed before the subscription last ended
    #: (a redelivered DID_RENEW after a REFUND) is stale (D2 review #3).
    signed_at: datetime | None = None
    #: Google only: :func:`_purchase_ref` of the purchase the event is about, and of the purchase it
    #: replaced (``linkedPurchaseToken``), for the INT-050 staleness rule.
    purchase_ref: str | None = None
    linked_ref: str | None = None
    #: Google only: the event voids an order other than the purchase's latest successful one.
    older_order: bool = False


def _purchase_ref(token: str | None) -> str | None:
    """What identifies a Play purchase in storage: a hash, since the token is a Play API credential."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest() if token else None


@dataclass
class StoreBillingService:
    bindings: Any
    events: Any
    subscriptions: Any
    plans: Any
    tenancy: Any
    clock: Any
    audit: Any
    locks: Any
    settings: Any
    #: ``{"apple": {productId: plan}, "google": {...}}`` (``load_store_products``).
    products: Mapping[str, Mapping[str, str]]
    apple: Any = None
    google_push: Any = None
    google_play: Any = None

    # -- before the purchase --------------------------------------------------------------

    async def issue_token(self, actor: str, workspace_id: str) -> str:
        workspace, membership = await self.tenancy.resolve(actor, workspace_id)
        if membership.role is not WorkspaceRole.OWNER:
            raise AuthorizationError("only the workspace owner can buy a plan")
        if workspace.kind is not WorkspaceKind.PERSONAL:
            raise ValidationError("team plans are sold on the web, not in the apps")
        token = str(uuid.uuid4())
        await self.bindings.put(StoreBinding(token, workspace_id, actor, self.clock.now()))
        await self._audit("billing.store_token", actor, workspace_id, {})
        return token

    # -- Apple ----------------------------------------------------------------------------

    async def handle_apple(self, signed_payload: str) -> str:
        if self.apple is None:
            raise BillingUnavailableError("the App Store is not configured on this deployment")
        event = await self.apple.verify(signed_payload)
        tx = event.transaction
        if tx is None:
            return "ignored"  # e.g. TEST, or a summary with no transaction
        action = self._apple_action(event.type, event.subtype)
        if action is None:
            return "ignored"
        return await self._apply(_Change(
            "apple", event.event_id, tx.app_account_token, tx.product_id,
            REVOKE if tx.revoked else action, tx.expires_at,
            # A refund of an older renewal leaves the current period alone (D2 review #6); the
            # transaction that holds the period ends with it, so its refund is never stale.
            stale_check=action != ACTIVATE or tx.revoked, signed_at=event.signed_at,
        ))

    @staticmethod
    def _apple_action(kind: str, subtype: str | None) -> str | None:
        if kind in _APPLE_ACTIVATE:
            return ACTIVATE
        if kind == "DID_FAIL_TO_RENEW":
            return GRACE if subtype == "GRACE_PERIOD" else PAST_DUE
        if kind == "DID_CHANGE_RENEWAL_STATUS":
            return {"AUTO_RENEW_DISABLED": CANCEL, "AUTO_RENEW_ENABLED": RESUME}.get(subtype or "")
        if kind in _APPLE_EXPIRE:
            return EXPIRE
        if kind in _APPLE_REVOKE:
            return REVOKE
        return None

    # -- Google ---------------------------------------------------------------------------

    async def handle_google(self, authorization: str | None, body: bytes) -> str:
        if self.google_push is None or self.google_play is None:
            raise BillingUnavailableError("Google Play is not configured on this deployment")
        await self.google_push.verify(authorization)
        try:
            push = self.google_push.parse(body)
        except ValidationError:
            # Permanently bad: a 4xx would make Pub/Sub redeliver it for a week (D2 review #1).
            await self._audit("billing.store_ignored", "google", "", {"reason": "malformed push"})
            return "ignored"
        if push is None:
            return "ignored"
        if push.package_name != self.google_play.package_name:
            await self._audit("billing.store_ignored", "google", "", {"reason": "another package"})
            return "ignored"
        try:
            state = await self.google_play.subscription(push.purchase_token)
        except ValidationError:
            await self._audit("billing.store_ignored", "google", "", {"reason": "purchase unknown to Play"})
            return "ignored"
        action = REVOKE if push.voided else _GOOGLE.get(state.state)
        if action is None:
            return "ignored"
        latest = getattr(state, "latest_order_ids", ())
        result = await self._apply(_Change(
            "google", push.message_id, state.external_account_id, state.product_id, action, state.expires_at,
            purchase_ref=_purchase_ref(push.purchase_token),
            linked_ref=_purchase_ref(getattr(state, "linked_purchase_token", None)),
            # A refund of an older renewal of this purchase: the order paying for the current
            # period stands, as for Apple (D2 review #6, INT-050).
            older_order=bool(push.voided and push.order_id and latest and push.order_id not in latest),
        ))
        if result in ("applied", "duplicate") and action == ACTIVATE and not state.acknowledged and state.product_id:
            # A failure propagates (503), so Pub/Sub redelivers and the duplicate acknowledges again:
            # Play refunds a purchase nobody acknowledged within three days (D2 review #8).
            await self.google_play.acknowledge(state.product_id, push.purchase_token)
        return result

    # -- shared ---------------------------------------------------------------------------

    async def _apply(self, change: _Change) -> str:
        binding = await self.bindings.get(change.token) if change.token else None
        if binding is None:
            await self._audit("billing.store_ignored", change.provider, "", {"reason": "unbound purchase"})
            return "ignored"
        ws = binding.workspace_id
        try:
            _w, membership = await self.tenancy.resolve(binding.created_by, ws)
        except AuthorizationError:
            membership = None
        if membership is None or membership.role is not WorkspaceRole.OWNER:
            await self._audit("billing.store_ignored", change.provider, ws, {"reason": "binder is not the owner"})
            return "ignored"
        plan_id = self.products.get(change.provider, {}).get(change.product_id or "")
        if plan_id is None:
            await self._audit("billing.store_ignored", change.provider, ws,
                              {"reason": "unknown product", "product": (change.product_id or "")[:100]})
            return "ignored"
        lock = await self.locks.lock_workspace(ws)
        try:
            if await self.events.seen(change.provider, change.event_id):
                return "duplicate"
            result = await self._transition(ws, plan_id, change)
            await self.events.record(change.provider, change.event_id, self.clock.now())
            return result
        finally:
            await lock.release()

    async def _transition(self, ws: str, plan_id: str, change: _Change) -> str:
        """Caller holds the workspace lock."""
        now = self.clock.now()
        sub = await self.subscriptions.get(ws)
        if change.action == ACTIVATE:
            if change.expires_at is None or change.expires_at <= now:
                return "ignored"  # nothing left to grant
            if (sub is not None and sub.provider == change.provider and sub.status is SubscriptionStatus.EXPIRED
                    and change.signed_at is not None and change.signed_at <= sub.updated_at):
                return "stale"  # signed before the subscription ended: a redelivery, not a new purchase
            live_elsewhere = (sub is not None and sub.provider != change.provider and sub.status in _LIVE
                              and sub.period_end > now)
            if live_elsewhere:
                await self._audit("billing.provider_switch", change.provider, ws, {"from": sub.provider})
            keep = sub is not None and sub.status is not SubscriptionStatus.EXPIRED
            period_end = max(change.expires_at, sub.period_end) if keep else change.expires_at
            holder = self._holder(sub, change, keep)
            await self.subscriptions.put(Subscription(
                workspace_id=ws, plan_id=plan_id, seats=1, status=SubscriptionStatus.ACTIVE,
                provider=change.provider,
                period_start=sub.period_start if keep and sub.provider == change.provider else now,
                period_end=period_end, updated_at=now, grace_until=None,
                last_payment_id=sub.last_payment_id if sub is not None else None,
                store_purchase_ref=holder,
            ))
            await self.plans.set_entitlement("billing", ws, plan_id, 1, source="subscription")
            await self._audit("billing.store_active", change.provider, ws,
                              {"plan": plan_id, "period_end": period_end.isoformat()})
            return "applied"
        if sub is None or sub.provider != change.provider:
            return "ignored"  # this store does not own the workspace's subscription
        if change.stale_check and change.expires_at is not None and change.expires_at < sub.period_end:
            return "stale"  # about a transaction that ended before the period we already hold
        if change.older_order:
            return "stale"  # a refund of an older renewal of the purchase (INT-050)
        if (change.provider == "google" and sub.store_purchase_ref is not None
                and change.purchase_ref != sub.store_purchase_ref):
            return "stale"  # about a purchase that does not hold the period: older, or replaced (INT-050)
        if change.action == REVOKE:
            # Free before the status throughout: the event is recorded only once this returns, so
            # a failure half-way is retried by the store and finished, never skipped (F8).
            await self._downgrade(ws)
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.EXPIRED, updated_at=now))
            await self._audit("billing.store_revoked", change.provider, ws, {})
            return "applied"
        if sub.status is SubscriptionStatus.EXPIRED and change.action != EXPIRE:
            return "ignored"
        if change.action == EXPIRE:
            # Also when already expired: a retry after a downgrade that failed finishes it (F8).
            await self._downgrade(ws)
            if sub.status is not SubscriptionStatus.EXPIRED:
                await self.subscriptions.put(replace(sub, status=SubscriptionStatus.EXPIRED, updated_at=now))
                await self._audit("billing.expired", change.provider, ws, {"plan": sub.plan_id})
            return "applied"
        if change.action == GRACE:
            until = change.expires_at if change.provider == "google" and change.expires_at else \
                max(change.expires_at or now, now) + timedelta(days=self.settings.grace_days)
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.GRACE, grace_until=until, updated_at=now))
        elif change.action == PAST_DUE:
            # The store suspended access (Play on hold or paused, Apple billing failure without a
            # grace period): so does AURA; the store's recovery re-activates (D2 review #2).
            await self._downgrade(ws)
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.PAST_DUE, updated_at=now))
        elif change.action == CANCEL:
            end = max(sub.period_end, change.expires_at) if change.expires_at else sub.period_end
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.CANCELED, period_end=end, updated_at=now))
        elif change.action == RESUME:
            if sub.status is SubscriptionStatus.CANCELED and sub.period_end > now:
                await self.subscriptions.put(replace(sub, status=SubscriptionStatus.ACTIVE, updated_at=now))
        await self._audit(f"billing.store_{change.action}", change.provider, ws, {})
        return "applied"

    @staticmethod
    def _holder(sub: Subscription | None, change: _Change, keep: bool) -> str | None:
        """Which Google purchase holds the period after an activation (INT-050). The activating
        purchase does when it starts a period, replaces the holder (its ``linkedPurchaseToken`` is
        the holder's token), or reaches at least as far; otherwise the holder stays."""
        if change.provider != "google":
            return None
        if not keep or sub is None or sub.provider != "google" or sub.store_purchase_ref is None:
            return change.purchase_ref
        if change.purchase_ref == sub.store_purchase_ref or change.linked_ref == sub.store_purchase_ref:
            return change.purchase_ref
        if change.expires_at is not None and change.expires_at >= sub.period_end:
            return change.purchase_ref
        return sub.store_purchase_ref

    async def _downgrade(self, workspace_id: str) -> None:
        """Free, unless an operator set the plan by hand. Idempotent: already Free is left alone."""
        current = await self.plans.entitlements.get(workspace_id)
        if current is not None and (current.source == "manual" or current.plan_id == FREE_PLAN):
            return
        await self.plans.set_entitlement("billing", workspace_id, FREE_PLAN, 1, source="subscription")

    async def _audit(self, action: str, actor: str, workspace_id: str, detail: dict) -> None:
        await self.audit.record(AuditEvent(
            action=action, actor=actor, outcome="ok", at=self.clock.now(),
            resource=f"workspace:{workspace_id}" if workspace_id else "billing", detail=detail,
        ))
