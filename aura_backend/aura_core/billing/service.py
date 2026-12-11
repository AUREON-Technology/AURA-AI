"""AURA's side of billing (SaaS P1-D1, spec §5.4): AURA owns the subscription; the payment
provider only collects each payment.

Money rules this module keeps (several were review findings, D1#1-#8):

* **A payment is recorded before the provider is asked to charge it.** A card charge that times
  out stays ``pending`` and is *asked about* (reconcile), never charged again; only a definitive
  refusal marks it failed.
* **Settling is serialised per workspace** (``BillingLocks``) and the subscription is re-read inside
  the lock, so neither a concurrent notification nor the cycle can overwrite a payment with a stale
  snapshot. **One cycle at a time** across every worker and the cron.
* **Money received is never dropped.** A payment goes ``pending -> received -> paid``: ``received``
  is set once (the idempotency lock), the subscription is updated (re-applying the same payment is a
  no-op via ``last_payment_id``), then ``paid``. A crash in between is re-driven by the cycle. A PAID
  for a reference that had expired is applied and audited; a PAID for a voided renewal is recorded
  for a person to review; a refund of the payment that bought the current period ends it.
* **One payable checkout per workspace.** A checkout voids every earlier reference (renewals and
  older checkouts) and issues its own inside the workspace lock (F-01/F-02). A superseded reference
  paid anyway never changes the plan: it buys value-equivalent days on the current one, or its own
  plan when nothing is running (owner decisions D-BILL-1/2). A renewal paid after a cancel is credit
  too, so it never undoes the cancel (F-10).
* **Expiry leaves an operator's later hand-set plan alone.**
"""

from __future__ import annotations

import json
import logging
import secrets
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Mapping

from ..domain.billing import (
    DIRECT_PROVIDERS,
    LINK_METHODS,
    MANUAL_PROVIDER,
    OFFLINE_MAX_BACKDATE_DAYS,
    OFFLINE_METHODS,
    OFFLINE_PREFIX,
    Payment,
    PaymentStatus,
    SubscriptionStatus,
    advance,
    apply_payment,
    credit_days,
    is_offline,
    price_for,
    proration_for,
)
from ..domain.errors import AuthorizationError, ConflictError, ValidationError
from ..domain.tenancy import WorkspaceRole
from ..ports.runtime import AuditEvent

__all__ = ["BillingService"]

logger = logging.getLogger("aura.billing")
RECONCILE_AFTER = timedelta(minutes=10)
#: Where the cycle leaves its heartbeat for the gateway's scrape gauges (SaaS P1-H).
BILLING_HEARTBEAT_KEY = "billing:cycle:heartbeat"
#: Kept a week: long enough that "stale" is read from its age, not from a vanished key.
HEARTBEAT_TTL_S = 7 * 24 * 3600
FREE_PLAN = "free"
#: Subscriptions only the store can stop, and the states in which it is still renewing them.
STORE_PROVIDERS = ("apple", "google")
LIVE_STATUSES = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE)
#: The audit events that mean money a person must look at (WP-11, FR-052), and what the console
#: calls each: an amount that did not match, a payment held instead of applied, and a payment that
#: arrived late and was turned into extra days.
HELD_EVENTS = {
    "billing.mismatch": "mismatch",
    "billing.needs_review": "needs_review",
    "billing.late_payment_credited": "credited",
}
#: Detail keys of those events the console may show. Anything else in an event stays in the audit log.
_HELD_DETAIL = ("reason", "expected", "paid", "amount_piastres", "days", "bought_plan", "bought_seats",
                "plan", "seats", "period_end")


def _plausible_address(value: str) -> bool:
    """One address, no list or header tricks; the notifier checks it again before sending."""
    if len(value) > 320 or any(c in value for c in "\r\n,;<> \t"):
        return False
    local, _, domain = value.partition("@")
    return bool(local) and "." in domain and not domain.startswith(".") and not domain.endswith(".") and "@" not in domain


@dataclass
class BillingService:
    subscriptions: Any
    payments: Any
    provider: Any
    plans: Any
    tenancy: Any
    clock: Any
    audit: Any
    settings: Any
    prices: Mapping[str, int]
    #: ``BillingLocks``: per-workspace settle lock and the single-cycle lock (review D1#2/#6).
    locks: Any
    #: ``BillingContactStore`` and ``Notifier`` (SaaS P1-F1): receipts, renewal reminders and
    #: past-due notices go to the Owner's address stored at checkout. Either unset: no email.
    contacts: Any = None
    notifier: Any = None
    #: The in-app ``Inbox`` (``notifications/inbox.py``): the same events as the emails, for the
    #: workspace's owners. Unset: none. Never raises.
    inbox: Any = None
    #: A Cache shared with the gateway (Redis on Railway). After each cycle that ran, a small JSON
    #: heartbeat goes to ``BILLING_HEARTBEAT_KEY`` for the gateway's scrape gauges (SaaS P1-H):
    #: the cycle is a cron process nothing scrapes.
    heartbeat: Any = None
    #: Editable prices, VAT and discounts (WP-17). ``None``: the fixed ``prices`` are the gross amount
    #: charged, as before -- the in-memory unit tests build the service that way.
    pricing: Any = None

    # -- buying ---------------------------------------------------------------------------

    async def checkout(self, actor: str, workspace_id: str, plan_id: str, seats: int, *, email: str | None) -> dict:
        _ws, membership = await self.tenancy.resolve(actor, workspace_id)
        if membership.role is not WorkspaceRole.OWNER:
            raise AuthorizationError("only the workspace owner can buy a plan")
        await self.plans.validate_plan(workspace_id, plan_id, seats)
        price, priced = await self._charge(workspace_id, plan_id, seats, existing=False)
        if email and self.contacts is not None:
            await self.contacts.put(workspace_id, email, self.clock.now(), set_by=actor)
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            current = await self.subscriptions.get(workspace_id)
            if (current is not None and current.status is SubscriptionStatus.ACTIVE
                    and (current.plan_id, current.seats) == (plan_id, seats)):
                raise ConflictError("this workspace already has this plan")
            if current is not None and current.provider in ("apple", "google") and current.status in (
                    SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE):
                # The store would keep renewing too: cancel there first (D2 review #7).
                raise ConflictError("cancel the subscription in the app store before paying here")
            # The new plan applies as soon as this is paid, the month it buys after the current one:
            # the rest of the current period at the higher price is owed now (F42).
            proration = proration_for(await self._table(existing=False), current, plan_id, seats, self.clock.now())
            # One payable checkout per workspace (BR-001/BR-003, F-01/F-02): every earlier reference
            # is voided, and the new one is issued *inside* the lock, so two concurrent checkouts
            # cannot both leave a reference behind. One paid anyway becomes credit (D-BILL-1).
            await self._void_pending(workspace_id, include_initial=True)
            snapshot = None if priced is None else {**priced.as_dict(), "proration_piastres": proration}
            payment = await self._issue(workspace_id, plan_id, seats, price + proration, "initial",
                                        email=email, card_token=None, pricing=snapshot)
        finally:
            await lock.release()
        await self._audit("billing.checkout", actor, workspace_id,
                          {"payment_id": payment.id, "plan": plan_id, "seats": seats, "proration_piastres": proration})
        return {
            "payment_id": payment.id,
            "provider": self._direct,
            # A Fawry reference code to pay at an outlet, or a link to Paymob's hosted checkout.
            "reference_number": None if payment.method == "PAYMOB" else payment.reference_number,
            "checkout_url": payment.reference_number if payment.method == "PAYMOB" else None,
            "amount_piastres": payment.amount_piastres,
            "proration_piastres": proration,
            "expires_at": payment.expires_at.isoformat() if payment.expires_at else None,
            "pricing": payment.pricing,
        }

    async def cancel(self, actor: str, workspace_id: str) -> None:
        _ws, membership = await self.tenancy.resolve(actor, workspace_id)
        if membership.role is not WorkspaceRole.OWNER:
            raise AuthorizationError("only the workspace owner can cancel the plan")
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            sub = await self.subscriptions.get(workspace_id)
            if sub is None or sub.status in (SubscriptionStatus.EXPIRED, SubscriptionStatus.CANCELED):
                raise ConflictError("there is no subscription to cancel")
            if sub.provider not in (*DIRECT_PROVIDERS, MANUAL_PROVIDER):
                # Only the store can stop its own renewals: marking it canceled here would leave
                # the person charged while AURA said otherwise (SaaS P1-F2b).
                raise ConflictError("this subscription is managed in the App Store or Google Play; cancel it there")
            # A renewal reference still out there would otherwise reactivate it when paid (F-10). A
            # card renewal in flight may already have moved money, so it stays; if it lands it is
            # credit on the canceled period, never a reactivation (FR-001). The card itself is kept
            # until the period ends, so the Owner can resume (D-BILL-4).
            await self._void_pending(workspace_id, include_initial=False)
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.CANCELED, updated_at=self.clock.now()))
        finally:
            await lock.release()
        await self._audit("billing.cancel", actor, workspace_id, {})

    async def resume(self, actor: str, workspace_id: str) -> None:
        """Undo a cancel before the paid period ends (D-BILL-4, FR-003): back to active, and renewals
        charge the kept card (or issue a reference) as before. After the period ended there is
        nothing to resume -- the Owner buys again."""
        _ws, membership = await self.tenancy.resolve(actor, workspace_id)
        if membership.role is not WorkspaceRole.OWNER:
            raise AuthorizationError("only the workspace owner can resume the plan")
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            sub = await self.subscriptions.get(workspace_id)
            now = self.clock.now()
            if sub is None or sub.status is not SubscriptionStatus.CANCELED or sub.period_end <= now:
                raise ConflictError("there is no canceled subscription to resume; buy a plan instead")
            if sub.provider not in DIRECT_PROVIDERS:
                # A store's cancel is its own: marking it active here would promise renewals the
                # store will not make (the same gate as cancel).
                raise ConflictError("this subscription is managed in the App Store or Google Play; resume it there")
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.ACTIVE, updated_at=now))
        finally:
            await lock.release()
        await self._audit("billing.resume", actor, workspace_id, {"period_end": sub.period_end.isoformat()})

    async def forget_card(self, workspace_id: str) -> None:
        """The workspace's Owner is about to change: stop charging the saved card, which is the
        outgoing Owner's (F41). Renewals fall back to a reference code until the new Owner pays
        and saves a card of their own. Wired as ``TenancyService.owner_changing``; it runs before
        the transfer, so a failure here stops the transfer rather than leaving the card charged."""
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            sub = await self.subscriptions.get(workspace_id)
            if sub is None or sub.card_token is None:
                return
            await self.subscriptions.put(replace(sub, card_token=None, updated_at=self.clock.now()))
        finally:
            await lock.release()
        await self._audit("billing.card_forgotten", "billing", workspace_id, {"reason": "owner_transfer"})

    async def live_store_subscription(self, workspace_id: str) -> str | None:
        """``"apple"`` or ``"google"`` when the workspace has a store subscription the store is still
        renewing (active, past_due or grace), else None. AURA cannot stop those renewals, so deleting
        the workspace warns first (D-BILL-3, FR-030)."""
        sub = await self.subscriptions.get(workspace_id)
        if sub is None or sub.provider not in STORE_PROVIDERS or sub.status not in LIVE_STATUSES:
            return None
        return sub.provider

    async def workspace_deleting(self, workspace_id: str) -> dict:
        """The workspace is about to be deleted (wired as ``TenancyService.deleting``). With a live
        store subscription the billing contact is told the store keeps charging and where to cancel
        -- now, while ``aura_billing_contacts`` still has the row the delete cascades away (FR-031).
        Returns the delete's audit detail. A failure reading the subscription raises, which stops
        the delete; the email itself never raises."""
        store = await self.live_store_subscription(workspace_id)
        if store is None:
            return {"store_subscription_live": False}
        emailed = await self._email(workspace_id, lambda to, name: self.notifier.store_subscription_on_delete(
            to, name, store))
        return {"store_subscription_live": True, "store": store, "warning_emailed": emailed}

    async def status(self, workspace_id: str) -> dict:
        sub = await self.subscriptions.get(workspace_id)
        recent = await self.payments.for_workspace(workspace_id, limit=10)
        return {
            "subscription": None if sub is None else {
                "plan": sub.plan_id, "seats": sub.seats, "status": sub.status.value,
                "period_start": sub.period_start.isoformat(), "period_end": sub.period_end.isoformat(),
                "grace_until": sub.grace_until.isoformat() if sub.grace_until else None,
                "card_on_file": sub.card_token is not None,
                "provider": sub.provider,
            },
            "payments": [{
                "id": p.id, "plan": p.plan_id, "seats": p.seats, "amount_piastres": p.amount_piastres,
                "purpose": p.purpose, "status": p.status.value,
                "reference_number": None if p.method == "PAYMOB" else p.reference_number,
                # A Paymob checkout still open for this payment: the Owner can go back to it.
                "checkout_url": p.reference_number if p.method == "PAYMOB" and p.status is PaymentStatus.PENDING else None,
                "created_at": p.created_at.isoformat(),
                "expires_at": p.expires_at.isoformat() if p.expires_at else None,
                "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            } for p in recent],
        }

    # -- operator tooling (SaaS P1-F1, spec 5.4 "Owner tooling") ----------------------------

    async def customers(self, limit: int, after: str | None) -> dict:
        """Read-only: every subscribed workspace, its plan and state, and its last payment."""
        rows = []
        page = await self.subscriptions.list_page(limit, after)
        for sub in page:
            workspace = await self.tenancy.store.get_workspace(sub.workspace_id)
            # The payment that bought the current period (``last_payment_id``), not whatever was
            # created last: a pending renewal reference is not money received (audit CUS-01).
            last = await self.payments.get(sub.last_payment_id) if sub.last_payment_id else None
            if last is None:
                last = (await self.payments.for_workspace(sub.workspace_id, limit=1) or [None])[0]
            rows.append({
                "workspace_id": sub.workspace_id,
                "workspace_name": workspace.name if workspace else None,
                "kind": workspace.kind.value if workspace else None,
                "plan": sub.plan_id, "seats": sub.seats, "status": sub.status.value, "provider": sub.provider,
                "period_end": sub.period_end.isoformat(),
                "grace_until": sub.grace_until.isoformat() if sub.grace_until else None,
                "last_payment": None if last is None else {
                    "id": last.id, "status": last.status.value, "amount_piastres": last.amount_piastres,
                    "method": last.method, "reference": last.reference_number if last.method.startswith(OFFLINE_PREFIX) else None,
                    "at": (last.paid_at or last.created_at).isoformat(),
                },
            })
        return {"customers": rows, "next": page[-1].workspace_id if len(page) == limit else None}

    @staticmethod
    def _payment_view(p: Payment) -> dict:
        return {
            "id": p.id, "workspace_id": p.workspace_id, "plan": p.plan_id, "seats": p.seats,
            "amount_piastres": p.amount_piastres, "method": p.method, "purpose": p.purpose,
            "status": p.status.value, "held": p.status is PaymentStatus.MISMATCH,
            # Fawry's reference code, or the receipt / transfer number of a payment recorded offline.
            # A Paymob checkout link is the payer's to open, not a reference: not shown.
            "reference": None if p.method == "PAYMOB" else p.reference_number,
            "created_at": p.created_at.isoformat(),
            "expires_at": p.expires_at.isoformat() if p.expires_at else None,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            "pricing": None if p.pricing is None else dict(p.pricing),
        }

    async def payment_history(self, workspace_id: str, limit: int, before: str | None) -> dict:
        """Read-only (WP-11): one workspace's payments, newest first, every status. ``before`` is
        the id of the last payment of the page the caller holds; an id from another workspace is
        refused rather than paging somebody else's history."""
        cursor = None
        if before:
            cursor = await self.payments.get(before)
            if cursor is None or cursor.workspace_id != workspace_id:
                raise ValidationError("before must name a payment of this workspace")
        rows = await self.payments.for_workspace(workspace_id, limit=limit, before=cursor)
        workspace = await self.tenancy.store.get_workspace(workspace_id)
        return {
            "workspace_id": workspace_id,
            "workspace_name": workspace.name if workspace else None,
            "payments": [self._payment_view(p) for p in rows],
            "next": rows[-1].id if len(rows) == limit else None,
        }

    async def held_payments(self, limit: int, before: datetime | None) -> dict:
        """Read-only (WP-11): payments a person must look at, newest first, across workspaces --
        from the audit events that hold or credit them (``HELD_EVENTS``), each with the payment as
        it stands now. Pages back by time: ``next`` is the oldest event's time, passed as ``before``.

        Read from the audit log, so it reaches back as far as audit retention does; a held
        payment's own row (status ``mismatch``) stays in its workspace's history regardless."""
        events, maybe_more = [], False
        for action in HELD_EVENTS:
            page = await self.audit.query(action=action, before=before, limit=limit)
            maybe_more = maybe_more or len(page) >= limit
            events.extend(e for e in page if e.action == action and e.at is not None)
        events.sort(key=lambda e: e.at, reverse=True)
        page = events[:limit]
        if len(events) > limit and page and events[limit].at == page[-1].at:
            # ``before`` is exclusive: end the page before a tie that would otherwise be skipped.
            trimmed = [e for e in page if e.at > page[-1].at]
            page = trimmed or page
        names: dict[str, str | None] = {}
        rows = []
        for event in page:
            workspace_id = event.resource[len("workspace:"):] if event.resource.startswith("workspace:") else None
            if workspace_id and workspace_id not in names:
                workspace = await self.tenancy.store.get_workspace(workspace_id)
                names[workspace_id] = workspace.name if workspace else None
            detail = event.detail or {}
            payment_id = detail.get("payment_id")
            payment = await self.payments.get(payment_id) if isinstance(payment_id, str) else None
            rows.append({
                "kind": HELD_EVENTS[event.action], "at": event.at.isoformat(),
                "workspace_id": workspace_id, "workspace_name": names.get(workspace_id) if workspace_id else None,
                "payment_id": payment_id if isinstance(payment_id, str) else None,
                "detail": {key: detail[key] for key in _HELD_DETAIL if key in detail},
                "payment": None if payment is None else self._payment_view(payment),
            })
        more = maybe_more or len(events) > len(page)
        return {"held": rows, "next": page[-1].at.isoformat() if page and more else None}

    async def extend_grace(self, actor: str, workspace_id: str, days: int) -> dict:
        """More grace for a Fawry or recorded-offline subscription that is behind on payment -- or
        already expired, which brings its plan back. A store owns its own subscriptions, so theirs
        are refused. Audited."""
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 30:
            raise ValidationError("days must be between 1 and 30")
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            sub = await self.subscriptions.get(workspace_id)
            behind = (SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE, SubscriptionStatus.EXPIRED)
            if sub is None or sub.provider not in (*DIRECT_PROVIDERS, MANUAL_PROVIDER) or sub.status not in behind:
                raise ConflictError("only a Fawry, Paymob or offline subscription that is past due, in grace or expired can get more grace")
            last = await self.payments.get(sub.last_payment_id) if sub.last_payment_id else None
            if last is not None and last.status is PaymentStatus.REFUNDED:
                raise ConflictError("this subscription's last payment was refunded")
            now = self.clock.now()
            automatic = sub.grace_until or (sub.period_end + timedelta(days=self.settings.grace_days))
            until = max(automatic, now) + timedelta(days=days)  # never shorter than automatic (F1#8)
            # The plan first, so a failure leaves nothing a retry cannot repair (F1#2); and on
            # every call, not only from EXPIRED, unless an operator set it by hand.
            current = await self.plans.entitlements.get(workspace_id)
            if current is None or (current.source != "manual" and (current.plan_id, current.seats) != (sub.plan_id, sub.seats)):
                await self.plans.set_entitlement(actor, workspace_id, sub.plan_id, sub.seats, source="subscription")
            restored = replace(sub, status=SubscriptionStatus.GRACE, grace_until=until, updated_at=now)
            if sub.status is SubscriptionStatus.EXPIRED:
                # Brought back by a person, not by a payment: never charge a saved card for it
                # (the customer may have cancelled). Renewal falls back to a reference code (F1#1).
                restored = replace(restored, card_token=None)
            await self.subscriptions.put(restored)
        finally:
            await lock.release()
        await self._audit("billing.grace_extended", actor, workspace_id,
                          {"days": days, "was": sub.status.value, "grace_until": until.isoformat()})
        return {"status": "grace", "grace_until": until.isoformat()}

    async def void_offline_payment(self, actor: str, workspace_id: str, payment_id: str, reason: str) -> dict:
        """Undo a recorded offline payment entered by mistake: the payment becomes ``refunded``, the
        period it bought ends and the plan returns to Free (unless an operator set one by hand).
        Only the payment that holds the current period can be voided, so an older one cannot leave a
        later period standing on money that was taken back. Audited; a replay finishes the ending."""
        reason = (reason or "").strip()
        if not 1 <= len(reason) <= 500:
            raise ValidationError("a reason of 1 to 500 characters is needed")
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            payment = await self.payments.get(payment_id)
            if payment is None or payment.workspace_id != workspace_id or not is_offline(payment):
                raise ConflictError("that is not an offline payment recorded for this workspace")
            sub = await self.subscriptions.get(workspace_id)
            if sub is None or sub.provider != MANUAL_PROVIDER or sub.last_payment_id != payment.id:
                raise ConflictError("only the payment that holds the current period can be voided; void the newer one first")
            now = self.clock.now()
            marked = await self.payments.mark(payment.id, PaymentStatus.REFUNDED, provider_ref=None, paid_at=None,
                                              expected=(PaymentStatus.PAID, PaymentStatus.RECEIVED))
            if marked is None and payment.status is not PaymentStatus.REFUNDED:
                raise ConflictError("this payment cannot be voided in its current state")
            # Free first, then the status, so a failure in between is finished by a retry (as F8).
            await self._downgrade(workspace_id)
            if sub.status is not SubscriptionStatus.EXPIRED:
                await self.subscriptions.put(replace(sub, status=SubscriptionStatus.EXPIRED, updated_at=now))
        finally:
            await lock.release()
        if marked is not None:
            await self._audit("billing.offline_payment_voided", actor, workspace_id,
                              {"payment_id": payment_id, "amount_piastres": payment.amount_piastres,
                               "method": payment.method, "reference": payment.reference_number, "reason": reason})
        return {"payment_id": payment_id, "status": "refunded", "subscription": "expired"}

    async def record_offline_payment(
        self, actor: str, workspace_id: str, *, plan_id: str, seats: int, amount_piastres: int,
        method: str, reference: str, paid_on: date, note: str = "", email: str | None = None,
    ) -> dict:
        """The operator records money received outside the system (cash, bank transfer, InstaPay,
        Vodafone Cash). It goes through the same ``_apply`` a Fawry notification does, so the period,
        the plan and the receipt follow one set of rules; the subscription it makes is ``manual``,
        which the cycle moves along but never bills. Audited."""
        if method not in OFFLINE_METHODS:
            raise ValidationError("unknown payment method", details={"methods": list(OFFLINE_METHODS)})
        if isinstance(amount_piastres, bool) or not isinstance(amount_piastres, int) or amount_piastres <= 0:
            raise ValidationError("the amount must be more than zero")
        reference = (reference or "").strip()
        note = (note or "").strip()
        if not 1 <= len(reference) <= 200:
            raise ValidationError("a reference of 1 to 200 characters is needed (a receipt or transfer number)")
        if len(note) > 500:
            raise ValidationError("the note is at most 500 characters")
        email = (email or "").strip() or None
        if email is not None and not _plausible_address(email):
            raise ValidationError("the receipt address is not a valid email address")
        now = self.clock.now()
        today = now.date()
        if paid_on > today:
            raise ValidationError("the payment date cannot be in the future")
        if paid_on < today - timedelta(days=OFFLINE_MAX_BACKDATE_DAYS):
            raise ValidationError(f"the payment date cannot be more than {OFFLINE_MAX_BACKDATE_DAYS} days ago")
        await self.plans.validate_plan(workspace_id, plan_id, seats)
        list_price = price_for(await self._table(existing=False), plan_id, seats)
        owner = next((m for m in await self.tenancy.store.list_members(workspace_id) if m.role is WorkspaceRole.OWNER), None)
        if email is not None and self.contacts is not None:
            await self.contacts.put(workspace_id, email, now, set_by=owner.user_id if owner is not None else None)
        lock = await self.locks.lock_workspace(workspace_id)
        try:
            current = await self.subscriptions.get(workspace_id)
            if current is not None and current.provider in ("apple", "google") and current.status in (
                    SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE):
                raise ConflictError("this workspace is subscribed through an app store; cancel it there first")
            # They paid us directly, so a Fawry reference still waiting must not be paid twice; one
            # paid anyway becomes credit (D-BILL-1).
            await self._void_pending(workspace_id, include_initial=True)
            running = current is not None and current.status in (
                SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE, SubscriptionStatus.CANCELED)
            paid_at = min(datetime.combine(paid_on, time(12), tzinfo=timezone.utc), now)
            payment = Payment(
                id=secrets.token_hex(12), workspace_id=workspace_id, plan_id=plan_id, seats=seats,
                amount_piastres=amount_piastres, method=f"{OFFLINE_PREFIX}{method}",
                purpose="renewal" if running else "initial", status=PaymentStatus.RECEIVED,
                provider_ref=None, reference_number=reference, created_at=now, expires_at=None, paid_at=paid_at,
            )
            await self.payments.put(payment)
            if self.notifier is None or self.contacts is None:
                receipt = "email_off"
            else:
                receipt = "sent" if await self.contacts.get(workspace_id) else "no_address"
            await self._apply(payment, None)
            sub = await self.subscriptions.get(workspace_id)
        finally:
            await lock.release()
        await self._audit("billing.offline_payment_recorded", actor, workspace_id, {
            "payment_id": payment.id, "plan": plan_id, "seats": seats, "method": method, "reference": reference,
            "amount_piastres": amount_piastres, "list_price_piastres": list_price,
            "differs_from_list": amount_piastres != list_price, "paid_on": paid_on.isoformat(), "note": note,
        })
        return {
            "payment_id": payment.id, "status": "paid", "provider": MANUAL_PROVIDER, "plan": plan_id, "seats": seats,
            "period_end": sub.period_end.isoformat(),
            "receipt": receipt,
        }

    # -- the provider's answer ------------------------------------------------------------

    async def handle_notification(self, body: bytes, *, signature: str | None = None) -> str:
        """``signature``: for a provider that signs outside the body (Paymob's ``hmac`` query
        parameter). Fawry signs inside it."""
        if signature is None:
            note = await self.provider.parse_notification(body)
        else:
            note = await self.provider.parse_notification(body, signature=signature)
        payment = await self.payments.get(note.payment_id)
        if payment is None:
            logger.warning("payment notification for an unknown payment", extra={"payment_id": note.payment_id[:64]})
            await self._audit("billing.unknown_payment", "provider", "", {"payment_id": note.payment_id[:64]})
            return "ignored"
        if payment.workspace_id is None:
            # Its workspace was erased after the payment was created (revision 0030 keeps the row
            # with ``workspace_id`` NULL, F34). There is nothing to apply it to: hold it for a person.
            logger.warning("payment notification for an erased workspace", extra={"payment_id": payment.id})
            await self._audit("billing.needs_review", "provider", "",
                              {"payment_id": payment.id, "reason": "workspace erased"})
            return "needs_review"
        card_token = await self._confirmed_card(payment.workspace_id, note.card_token)
        lock = await self.locks.lock_workspace(payment.workspace_id)
        try:
            outcome = await self._settle(payment.id, note.status, note.amount_piastres, note.provider_ref, card_token)
            if outcome == "duplicate" and card_token:
                # Paymob sends the saved card in its own callback, which can come after the payment
                # was already applied: the card still belongs with the period it paid for.
                await self._attach_card(payment.id, payment.workspace_id, card_token)
            return outcome
        finally:
            await lock.release()

    async def _attach_card(self, payment_id: str, workspace_id: str, card_token: str) -> None:
        """Caller holds the workspace lock. Only to the subscription that payment bought, only while it
        is still this provider's and live, and never over a canceled one (it is not renewing)."""
        sub = await self.subscriptions.get(workspace_id)
        if (sub is None or sub.last_payment_id != payment_id or sub.provider != self._direct
                or sub.status not in LIVE_STATUSES or sub.card_token == card_token):
            return
        await self.subscriptions.put(replace(sub, card_token=card_token, customer_profile_id=workspace_id,
                                             updated_at=self.clock.now()))
        await self._audit("billing.card_saved", "provider", workspace_id, {"payment_id": payment_id})

    @property
    def _direct(self) -> str:
        """The provider a subscription paid through this service records (``fawry`` or ``paymob``)."""
        return getattr(self.provider, "subscription_provider", "fawry")

    async def _confirmed_card(self, workspace_id: str, card_token: str | None) -> str | None:
        """A card token is kept only if the provider vouches for it (F58). Fawry's notification
        signature does not cover ``cardToken``, so its adapter offers ``confirm_card_token``: the
        token must be one Fawry lists for this workspace's customer profile. A provider without
        it signs the whole notification (the fake). Any doubt drops the token -- the payment still
        applies, and renewals fall back to a reference code."""
        if not card_token:
            return None
        confirm = getattr(self.provider, "confirm_card_token", None)
        if confirm is None:
            return card_token
        try:
            if await confirm(workspace_id, card_token):
                return card_token
        except Exception:
            logger.warning("card token could not be confirmed", exc_info=True)
        await self._audit("billing.card_unconfirmed", "provider", workspace_id, {})
        return None

    async def _settle(self, payment_id: str, status: PaymentStatus, amount: int | None,
                      provider_ref: str | None, card_token: str | None) -> str:
        """Caller holds the workspace lock."""
        now = self.clock.now()
        payment = await self.payments.get(payment_id)
        if payment is None:
            return "ignored"
        if status is PaymentStatus.PAID:
            if amount is None:
                return "pending"  # no amount to check yet: ask again later (review D1#5)
            if amount != payment.amount_piastres:
                marked = await self.payments.mark(
                    payment.id, PaymentStatus.MISMATCH, provider_ref=provider_ref, paid_at=now,
                    expected=(PaymentStatus.PENDING, PaymentStatus.EXPIRED, PaymentStatus.FAILED),
                )
                if marked is not None:
                    await self._audit("billing.mismatch", "provider", payment.workspace_id,
                                      {"payment_id": payment.id, "expected": payment.amount_piastres, "paid": amount})
                return "mismatch" if marked is not None else "duplicate"
            if payment.status in (PaymentStatus.PAID, PaymentStatus.MISMATCH, PaymentStatus.REFUNDED):
                return "duplicate"
            route, superseded = await self._route(payment, now)
            if route == "hold":
                return await self._hold(payment, provider_ref, now)
            if (route == "apply" and not superseded and payment.status is PaymentStatus.FAILED
                    and payment.purpose == "renewal"):
                # A renewal the provider refused outright, paid anyway with nothing newer to explain
                # it: money a person must look at.
                await self._audit("billing.needs_review", "provider", payment.workspace_id,
                                  {"payment_id": payment.id, "reason": "refused renewal paid"})
                return "needs_review"
            received = await self.payments.mark(payment.id, PaymentStatus.RECEIVED, provider_ref=provider_ref, paid_at=now)
            if received is None:
                if payment.status is PaymentStatus.RECEIVED:
                    received = payment  # a retry of an application that did not finish
                elif payment.status in (PaymentStatus.EXPIRED, PaymentStatus.FAILED):
                    received = await self.payments.mark(
                        payment.id, PaymentStatus.RECEIVED, provider_ref=provider_ref, paid_at=now,
                        expected=(PaymentStatus.EXPIRED, PaymentStatus.FAILED),
                    )
                    await self._audit("billing.late_payment", "provider", payment.workspace_id,
                                      {"payment_id": payment.id, "was": payment.status.value})
                else:
                    return "duplicate"
                if received is None:
                    return "duplicate"
            if route == "credit":
                return await self._credit(received, card_token)
            return await self._apply(received, card_token)
        if status is PaymentStatus.REFUNDED:
            refunded = await self.payments.mark(payment.id, PaymentStatus.REFUNDED, provider_ref=provider_ref,
                                                paid_at=None, expected=(PaymentStatus.PAID, PaymentStatus.RECEIVED))
            if refunded is None and payment.status is not PaymentStatus.REFUNDED:
                return "duplicate"
            # On a replay too (the mark is already there): a refund whose downgrade failed
            # half-way is finished by the provider's retry, not left on the paid plan (F8).
            sub = await self.subscriptions.get(payment.workspace_id)
            await self._end_refunded(sub, payment.id, now)
            if refunded is None:
                return "duplicate"
            await self._audit("billing.refund", "provider", payment.workspace_id, {"payment_id": payment.id})
            if sub is not None and sub.last_payment_id != payment.id and payment.status is PaymentStatus.PAID:
                # The refund leaves the current period standing: the payment was credited as extra
                # days, or bought a period a later payment has replaced. Whatever it added to the
                # period is still there, so a person decides whether to take it back.
                await self._audit("billing.needs_review", "provider", payment.workspace_id, {
                    "payment_id": payment.id, "reason": "refund of a payment that does not hold the current period",
                    "period_end": sub.period_end.isoformat(),
                })
            return "refunded"
        if status in (PaymentStatus.EXPIRED, PaymentStatus.FAILED):
            marked = await self.payments.mark(payment.id, status, provider_ref=provider_ref, paid_at=None)
            return "recorded" if marked is not None else "duplicate"
        return "pending"

    async def _end_refunded(self, sub, payment_id: str, now) -> None:
        """End the period a refunded payment bought, if it still holds it. Idempotent: Free first,
        then the status, so a failure in between leaves nothing a retry cannot finish (F8). A
        store that took the workspace over since keeps it."""
        if sub is None or sub.last_payment_id != payment_id or sub.provider not in DIRECT_PROVIDERS:
            return
        await self._downgrade(sub.workspace_id)
        if sub.status is not SubscriptionStatus.EXPIRED:
            await self.subscriptions.put(replace(sub, status=SubscriptionStatus.EXPIRED, updated_at=now))

    async def _apply(self, payment: Payment, card_token: str | None) -> str:
        """Apply received money to the subscription, then mark it paid. Re-applying the same
        payment is a no-op (``last_payment_id``), so a retry after a crash extends once."""
        now = self.clock.now()
        sub = apply_payment(await self.subscriptions.get(payment.workspace_id), payment, now, provider=self._direct)
        if card_token and sub.provider == self._direct:
            sub = replace(sub, card_token=card_token, customer_profile_id=payment.workspace_id)
        await self.subscriptions.put(sub)
        await self.plans.set_entitlement("billing", payment.workspace_id, payment.plan_id, payment.seats, source="subscription")
        await self.payments.mark(payment.id, PaymentStatus.PAID, provider_ref=None, paid_at=None,
                                 expected=(PaymentStatus.RECEIVED,))
        await self._audit("billing.paid", "provider", payment.workspace_id,
                          {"payment_id": payment.id, "period_end": sub.period_end.isoformat()})
        tax = payment.pricing or {}
        await self._email(payment.workspace_id, lambda to, name: self.notifier.receipt(
            to, name, payment.plan_id, payment.amount_piastres, now, sub.period_end, payment.id,
            vat_rate_bp=tax.get("vat_rate_bp"), discount_percent=tax.get("discount_percent", 0)))
        await self._inbox(payment.workspace_id, "payment_received", {
            "workspace_id": payment.workspace_id, "plan_id": payment.plan_id,
            "amount_piastres": payment.amount_piastres, "period_end": sub.period_end.isoformat(),
        }, f"payment:{payment.id}")
        return "applied"

    async def _route(self, payment: Payment, now) -> tuple[str, bool]:
        """Where a paid payment goes: ``apply`` (activate or extend with its own plan), ``credit``
        (extra days on the current plan, which it must not change) or ``hold`` (a person decides).
        Also returns whether a newer payment superseded it. Caller holds the workspace lock.

        A payment is *superseded* when the workspace has a newer one: the customer moved on (a newer
        checkout voided it, or a renewal was reissued), so applying it would roll the plan back to
        what it was bought for (F-01). A renewal landing on a canceled subscription is credit too,
        so paying it never undoes the cancel (F-10). Owner decisions D-BILL-1, D-BILL-2.
        """
        # Newest first: any payment newer than this one is enough, so a short page always holds one
        # if it exists. A tie on ``created_at`` (a coarse clock, two quick checkouts) is resolved by
        # state: a voided or expired payment is the older one, a live one is not superseded by a tie.
        recent = await self.payments.for_workspace(payment.workspace_id, limit=20)
        voided = payment.status in (PaymentStatus.FAILED, PaymentStatus.EXPIRED)
        superseded = any(
            q.id != payment.id and (q.created_at > payment.created_at or (voided and q.created_at == payment.created_at))
            for q in recent
        )
        sub = await self.subscriptions.get(payment.workspace_id)
        on_canceled = payment.purpose == "renewal" and sub is not None and sub.status is SubscriptionStatus.CANCELED
        if not (superseded or on_canceled):
            return "apply", superseded
        running = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE)
        live = sub is not None and (sub.status in running or (sub.status is SubscriptionStatus.CANCELED and sub.period_end > now))
        if not live:
            return "apply", superseded  # nothing running: the money buys what it was for (D-BILL-2)
        start = sub.period_end if sub.period_end > now else now
        if sub.provider in ("apple", "google") or credit_days(
                await self._table(existing=True), sub, payment.amount_piastres, start) <= 0:
            return "hold", superseded
        return "credit", superseded

    async def _hold(self, payment: Payment, provider_ref: str | None, now) -> str:
        """Money that can be neither applied nor credited -- paid over a store's period, or too small
        to buy a day: kept as ``mismatch`` (held, activates nothing) for a person to refund or apply."""
        sub = await self.subscriptions.get(payment.workspace_id)
        reason = ("paid while an app store subscription runs" if sub is not None and sub.provider in ("apple", "google")
                  else "too small to credit a day")
        marked = await self.payments.mark(
            payment.id, PaymentStatus.MISMATCH, provider_ref=provider_ref, paid_at=now,
            expected=(PaymentStatus.PENDING, PaymentStatus.EXPIRED, PaymentStatus.FAILED, PaymentStatus.RECEIVED),
        )
        if marked is None:
            return "duplicate"
        await self._audit("billing.needs_review", "provider", payment.workspace_id,
                          {"payment_id": payment.id, "reason": reason, "amount_piastres": payment.amount_piastres})
        return "needs_review"

    async def _credit(self, payment: Payment, card_token: str | None) -> str:
        """Turn a superseded payment into extra days on the current plan (D-BILL-2). The plan, the
        seats and ``last_payment_id`` stay: the period still belongs to the payment that bought it,
        so its refund still ends it. A lapsed period (past due, grace) restarts from now; a canceled
        one stays canceled. Caller holds the workspace lock and has marked the payment ``received``.

        Not idempotent across a crash between the subscription write and ``paid``: a re-drive would
        credit again. That errs towards the customer, and both credits are audited.
        """
        now = self.clock.now()
        sub = await self.subscriptions.get(payment.workspace_id)
        start = sub.period_end if sub.period_end > now else now
        days = credit_days(await self._table(existing=True), sub, payment.amount_piastres, start)
        status = SubscriptionStatus.CANCELED if sub.status is SubscriptionStatus.CANCELED else SubscriptionStatus.ACTIVE
        credited = replace(sub, status=status, period_end=start + timedelta(days=days), grace_until=None, updated_at=now)
        if card_token and sub.provider == self._direct:
            credited = replace(credited, card_token=card_token, customer_profile_id=payment.workspace_id)
        await self.subscriptions.put(credited)
        await self.payments.mark(payment.id, PaymentStatus.PAID, provider_ref=None, paid_at=None,
                                 expected=(PaymentStatus.RECEIVED,))
        await self._audit("billing.late_payment_credited", "provider", payment.workspace_id, {
            "payment_id": payment.id, "days": days, "amount_piastres": payment.amount_piastres,
            "bought_plan": payment.plan_id, "bought_seats": payment.seats,
            "plan": sub.plan_id, "seats": sub.seats, "period_end": credited.period_end.isoformat(),
        })
        await self._email(payment.workspace_id, lambda to, name: self.notifier.receipt(
            to, name, sub.plan_id, payment.amount_piastres, now, credited.period_end, payment.id, credit_days=days,
            vat_rate_bp=(payment.pricing or {}).get("vat_rate_bp")))
        await self._inbox(payment.workspace_id, "payment_received", {
            "workspace_id": payment.workspace_id, "plan_id": sub.plan_id,
            "amount_piastres": payment.amount_piastres, "period_end": credited.period_end.isoformat(),
        }, f"payment:{payment.id}")
        return "credited"

    async def notify_price_change(self, plan_id: str | None, effective_from) -> int:
        """Tell each Owner whose renewal an increase reaches (D-BILL-21/22): every live Fawry or
        manual subscription on ``plan_id`` (every plan, for a VAT change). The stores price their own
        subscriptions. Returns how many were told. Never raises for one workspace."""
        if self.pricing is None:
            return 0
        running = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE)
        told, after = 0, None
        while True:
            page = await self.subscriptions.list_page(200, after)
            for sub in page:
                if sub.status not in running or sub.provider in ("apple", "google"):
                    continue
                if plan_id is not None and sub.plan_id != plan_id:
                    continue
                try:
                    priced = await self.pricing.quote(sub.plan_id, sub.seats, workspace_id=sub.workspace_id,
                                                      existing=True, at=effective_from)
                except Exception:
                    logger.warning("price change could not be quoted", exc_info=True,
                                   extra={"workspace_id": sub.workspace_id})
                    continue
                await self._email(sub.workspace_id, lambda to, name, s=sub, p=priced: self.notifier.price_change(
                    to, name, s.plan_id, p.gross, effective_from))
                await self._inbox(sub.workspace_id, "price_change", {
                    "workspace_id": sub.workspace_id, "plan_id": sub.plan_id, "amount_piastres": priced.gross,
                    "effective_from": effective_from.isoformat(),
                }, f"price_change:{sub.workspace_id}:{effective_from.isoformat()}")
                told += 1
            if len(page) < 200:
                return told
            after = page[-1].workspace_id

    # -- the scheduled cycle --------------------------------------------------------------

    async def run_cycle(self) -> dict:
        counts = {"renewals": 0, "advanced": 0, "expired": 0, "reconciled": 0, "errors": 0}
        cycle_lock = await self.locks.try_lock_cycle()
        if cycle_lock is None:
            return {**counts, "skipped": True}
        failures_before = getattr(self.notifier, "failures", 0)
        try:
            await self._run_cycle(counts)
        except Exception:
            # An aborted cycle is still a cycle that ran with an error: the heartbeat says so, so
            # AuraBillingCycleErrors sees it rather than only a stale cycle hours later (review H#4).
            counts["errors"] += 1
            await self._beat(counts, getattr(self.notifier, "failures", 0) - failures_before)
            raise
        finally:
            await cycle_lock.release()
        await self._beat(counts, getattr(self.notifier, "failures", 0) - failures_before)
        return counts

    async def _beat(self, counts: dict, email_failures: int) -> None:
        """Best-effort: a cache outage is logged, never a failed cycle."""
        if self.heartbeat is None:
            return
        beat = {"at": self.clock.now().timestamp(), "errors": counts["errors"], "email_failures": email_failures}
        try:
            await self.heartbeat.set(BILLING_HEARTBEAT_KEY, json.dumps(beat).encode(), ttl_s=HEARTBEAT_TTL_S)
        except Exception:
            logger.warning("billing heartbeat not written", exc_info=True)

    async def _run_cycle(self, counts: dict) -> None:
        """The cycle itself. The caller holds the cycle lock."""
        now = self.clock.now()
        lead = timedelta(days=self.settings.renewal_lead_days)
        for due in await self.subscriptions.due(now + lead):
            try:
                lock = await self.locks.lock_workspace(due.workspace_id)
            except Exception:
                counts["errors"] += 1
                logger.warning("workspace billing lock not taken", exc_info=True, extra={"workspace_id": due.workspace_id})
                continue
            try:
                await self._cycle_one(due.workspace_id, counts)
            except Exception:
                # One workspace that cannot be moved must not stop the rest (F8); its state is
                # left for the next cycle, which repeats the step.
                counts["errors"] += 1
                logger.warning("subscription could not be advanced", exc_info=True, extra={"workspace_id": due.workspace_id})
            finally:
                await lock.release()
        for payment in await self.payments.received():
            try:
                lock = await self.locks.lock_workspace(payment.workspace_id)
            except Exception:
                counts["errors"] += 1
                logger.warning("workspace billing lock not taken", exc_info=True, extra={"payment_id": payment.id})
                continue
            try:
                if await self._settle(payment.id, PaymentStatus.PAID, payment.amount_piastres, None, None) == "applied":
                    counts["reconciled"] += 1
            except Exception:
                counts["errors"] += 1
                logger.warning("received payment could not be applied", exc_info=True, extra={"payment_id": payment.id})
            finally:
                await lock.release()
        for payment in await self.payments.pending(before=now - RECONCILE_AFTER):
            try:
                answer = await self.provider.status(payment.id)
            except Exception:
                counts["errors"] += 1
                logger.warning("payment status could not be read", exc_info=True, extra={"payment_id": payment.id})
                continue
            try:
                lock = await self.locks.lock_workspace(payment.workspace_id)
            except Exception:
                counts["errors"] += 1
                logger.warning("workspace billing lock not taken", exc_info=True, extra={"payment_id": payment.id})
                continue
            status = answer.status
            if (status is PaymentStatus.PENDING and getattr(self.provider, "expires_links_locally", False)
                    and payment.method in LINK_METHODS and payment.expires_at is not None
                    and payment.expires_at + RECONCILE_AFTER < now):
                # A Paymob link past its expiry can no longer be paid, but Paymob keeps answering
                # "nothing yet": expire it here, or it would be asked about every hour for ever.
                # One paid in the last moments still lands later as a late payment.
                status = PaymentStatus.EXPIRED
            try:
                outcome = await self._settle(payment.id, status, answer.amount_piastres, answer.provider_ref, None)
            except Exception:
                # One payment that cannot be settled must not stop the rest of the cycle (review H#4).
                counts["errors"] += 1
                logger.warning("pending payment could not be settled", exc_info=True, extra={"payment_id": payment.id})
                continue
            finally:
                await lock.release()
            if outcome == "applied":
                counts["reconciled"] += 1

    async def _cycle_one(self, workspace_id: str, counts: dict) -> None:
        """Caller holds the workspace lock. Works on a fresh read, never the ``due`` snapshot."""
        now = self.clock.now()
        sub = await self.subscriptions.get(workspace_id)
        if sub is None:
            return
        if sub.provider in DIRECT_PROVIDERS and sub.last_payment_id and sub.status is not SubscriptionStatus.EXPIRED:
            # A refund whose ending failed and was never replayed: finish it, renew nothing (F8).
            last = await self.payments.get(sub.last_payment_id)
            if last is not None and last.status is PaymentStatus.REFUNDED:
                await self._end_refunded(sub, last.id, now)
                await self._audit("billing.refund_repaired", "billing", workspace_id, {"payment_id": last.id})
                counts["expired"] += 1
                return
        lead = timedelta(days=self.settings.renewal_lead_days)
        if (sub.status is not SubscriptionStatus.CANCELED and sub.status is not SubscriptionStatus.EXPIRED
                and sub.period_end - lead <= now and sub.provider not in ("apple", "google", MANUAL_PROVIDER)
                and not await self._renewal_pending(workspace_id, now)):
            try:
                # An existing subscriber: an increase applies only after its notice (D-BILL-21/22);
                # a running sale or the workspace's discount still applies (D-BILL-19).
                amount, priced = await self._charge(workspace_id, sub.plan_id, sub.seats, existing=True)
                # A card saved with another provider (billing moved from Fawry to Paymob, say)
                # cannot be charged here: that renewal is a link the payer completes instead.
                card = sub.card_token if sub.provider == self._direct else None
                renewal = await self._issue(workspace_id, sub.plan_id, sub.seats, amount, "renewal",
                                            email=await self._contact_address(workspace_id) if card is None else None,
                                            card_token=card,
                                            pricing=None if priced is None else priced.as_dict())
                counts["renewals"] += 1
                if renewal.method == "PAYMOB":
                    await self._email(workspace_id, lambda to, name: self.notifier.renewal_due_link(
                        to, name, renewal.amount_piastres, renewal.reference_number, renewal.expires_at))
                if renewal.method == "PAYATFAWRY":  # a card renewal needs nothing from the payer
                    await self._email(workspace_id, lambda to, name: self.notifier.renewal_due(
                        to, name, renewal.amount_piastres, renewal.reference_number, renewal.expires_at))
                if renewal.method in LINK_METHODS:
                    await self._inbox(workspace_id, "renewal_due", {
                        "workspace_id": workspace_id, "amount_piastres": renewal.amount_piastres,
                        "expires_at": renewal.expires_at.isoformat() if renewal.expires_at else None,
                    }, f"renewal:{renewal.id}")
            except Exception:
                counts["errors"] += 1
                logger.warning("renewal payment could not be issued", exc_info=True, extra={"workspace_id": workspace_id})
        moved = sub
        grace = timedelta(days=self.settings.grace_days)
        for _ in range(3):  # past due -> grace -> expired can all be due in one run
            step = advance(moved, now, grace)
            if step is moved:
                break
            moved = step
        forgot_card = False
        if moved is not sub:
            if moved.status is SubscriptionStatus.EXPIRED:
                # Free before the status: if this fails the subscription is still live, so the
                # next cycle repeats the step instead of skipping an expired one (F8).
                await self._downgrade(workspace_id)
                if sub.status is SubscriptionStatus.CANCELED and moved.card_token is not None:
                    # Kept through the paid period so the Owner could resume; no longer (D-BILL-4).
                    moved = replace(moved, card_token=None)
                    forgot_card = True
            await self.subscriptions.put(moved)
            if forgot_card:
                await self._audit("billing.card_forgotten", "billing", workspace_id, {"reason": "canceled_expired"})
            counts["advanced"] += 1
            unpaid = (SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE)
            if moved.status in unpaid and sub.status not in unpaid and sub.provider not in ("apple", "google"):
                # Once, when it first falls behind; the stores tell their own customers.
                until = moved.grace_until or (moved.period_end + grace)
                if sub.provider == MANUAL_PROVIDER:  # nothing was asked of them by reference code
                    await self._email(workspace_id, lambda to, name: self.notifier.past_due_offline(to, name, until))
                else:
                    await self._email(workspace_id, lambda to, name: self.notifier.past_due(to, name, until))
                await self._inbox(workspace_id, "payment_past_due", {
                    "workspace_id": workspace_id,
                    "grace_until": (moved.grace_until or (moved.period_end + grace)).isoformat(),
                }, f"past_due:{workspace_id}:{moved.period_end.isoformat()}")
            if moved.status is SubscriptionStatus.EXPIRED:
                await self._audit("billing.expired", "billing", workspace_id, {"plan": sub.plan_id})
                counts["expired"] += 1

    # -- helpers --------------------------------------------------------------------------

    async def _downgrade(self, workspace_id: str) -> None:
        """Back to Free -- unless an operator set a plan by hand since (review D1#8). Idempotent:
        already Free is left alone, so a replay can call it again (F8)."""
        current = await self.plans.entitlements.get(workspace_id)
        if current is not None and (current.source == "manual" or current.plan_id == FREE_PLAN):
            return
        await self.plans.set_entitlement("billing", workspace_id, FREE_PLAN, 1, source="subscription")

    async def _renewal_pending(self, workspace_id: str, now) -> bool:
        return any(
            p.workspace_id == workspace_id and p.purpose == "renewal" and (p.expires_at is None or p.expires_at > now)
            for p in await self.payments.pending(before=None)
        )

    async def _void_pending(self, workspace_id: str, *, include_initial: bool) -> None:
        """Void the workspace's payable references (review D1#7; BR-001 / FR-001). A checkout or an
        offline payment voids every one, earlier checkouts included; a cancel voids renewals only. A
        card charge in flight is left alone: it may already have moved money. Voided means
        ``failed``; one paid anyway is routed by ``_route`` (credit, never a plan change)."""
        for p in await self.payments.pending(before=None):
            if p.workspace_id != workspace_id or p.method not in LINK_METHODS:
                continue
            if p.purpose == "renewal" or (include_initial and p.purpose == "initial"):
                if await self.payments.mark(p.id, PaymentStatus.FAILED, provider_ref=None, paid_at=None) is not None:
                    await self._audit("billing.payment_voided", "billing", workspace_id,
                                      {"payment_id": p.id, "purpose": p.purpose})

    async def _charge(self, workspace_id: str, plan_id: str, seats: int, *, existing: bool):
        """The amount one Fawry payment charges, and how it was made (WP-17): the editable price,
        less the larger of the sale and the workspace's discount, plus VAT. Without a pricing
        service, the fixed ``prices`` (no VAT, no discount) -- as before WP-17."""
        if self.pricing is None:
            return price_for(self.prices, plan_id, seats), None
        priced = await self.pricing.quote(plan_id, seats, workspace_id=workspace_id, existing=existing)
        return priced.gross, priced

    async def _table(self, *, existing: bool) -> Mapping[str, int]:
        """Undiscounted gross price per plan, for proration and late-payment credit."""
        if self.pricing is None:
            return self.prices
        return await self.pricing.gross_table(existing=existing)

    async def _issue(self, workspace_id: str, plan_id: str, seats: int, amount: int, purpose: str, *,
                     email: str | None, card_token: str | None, pricing: Mapping | None = None) -> Payment:
        now = self.clock.now()
        method = "CARD" if card_token else getattr(self.provider, "reference_method", "PAYATFAWRY")
        payment = Payment(
            id=secrets.token_hex(12), workspace_id=workspace_id, plan_id=plan_id, seats=seats,
            amount_piastres=amount, method=method, purpose=purpose, status=PaymentStatus.PENDING,
            provider_ref=None, reference_number=None, created_at=now,
            expires_at=None if card_token else now + timedelta(hours=self.settings.reference_expiry_hours),
            pricing=pricing,
        )
        # Recorded *before* the provider is asked (review D1#1): if the answer never arrives, the
        # payment stays pending and reconcile asks the provider about it -- a card is never charged
        # twice for one renewal.
        await self.payments.put(payment)
        try:
            if card_token:
                charge = await self.provider.charge_card(payment, customer_profile_id=workspace_id, card_token=card_token)
            else:
                charge = await self.provider.create_reference(payment, customer_profile_id=workspace_id, email=email)
        except Exception as exc:
            if getattr(exc, "details", {}).get("refused"):
                await self.payments.mark(payment.id, PaymentStatus.FAILED, provider_ref=None, paid_at=None)
            raise
        payment = replace(payment, reference_number=charge.reference_number, provider_ref=charge.provider_ref)
        await self.payments.put(payment)
        return payment

    async def _email(self, workspace_id: str, send) -> bool:
        """Send one customer email to the workspace's billing contact. Never raises. True when it
        was handed to the notifier (which logs and audits its own send failures)."""
        if self.notifier is None or self.contacts is None:
            return False
        try:
            contact = await self.contacts.get(workspace_id)
            if not contact:
                return False
            to, set_by = contact
            workspace = await self.tenancy.store.get_workspace(workspace_id)
            if set_by:
                # Only while whoever gave the address still owns the workspace: after a
                # transfer, no billing email rather than the former Owner's (review F1#4).
                membership = await self.tenancy.store.get_membership(workspace_id, set_by)
                if membership is None or membership.role.value != "owner":
                    return False
            await send(to, workspace.name if workspace is not None else "your workspace")
            return True
        except Exception:
            logger.warning("billing email could not be prepared", exc_info=True)
            return False

    async def _contact_address(self, workspace_id: str) -> str | None:
        """The billing contact's address while whoever gave it still owns the workspace (the same
        rule as ``_email``), for a renewal link the provider files under the payer. Never raises."""
        if self.contacts is None or self._direct != "paymob":
            return None
        try:
            contact = await self.contacts.get(workspace_id)
            if not contact:
                return None
            to, set_by = contact
            if set_by:
                membership = await self.tenancy.store.get_membership(workspace_id, set_by)
                if membership is None or membership.role.value != "owner":
                    return None
            return to
        except Exception:
            logger.warning("billing contact could not be read", exc_info=True)
            return None

    async def _inbox(self, workspace_id: str, kind: str, params: dict, dedupe_key: str) -> None:
        """Tell the workspace's owners in their in-app inbox. Never raises."""
        if self.inbox is None:
            return
        try:
            for member in await self.tenancy.store.list_members(workspace_id):
                if member.role is WorkspaceRole.OWNER:
                    await self.inbox.notify(member.user_id, kind, params, dedupe_key=dedupe_key)
        except Exception:
            logger.warning("billing notification could not be prepared", exc_info=True)

    async def _audit(self, action: str, actor: str, workspace_id: str, detail: dict) -> None:
        await self.audit.record(AuditEvent(
            action=action, actor=actor, outcome="ok", at=self.clock.now(),
            resource=f"workspace:{workspace_id}" if workspace_id else "billing", detail=detail,
        ))
