"""Renders and sends the customer email AURA owns (SaaS P1-F1, spec §5.5): team invites, payment
receipts, renewal reminders and past-due notices. Sign-in verification stays Firebase's.

Every method returns ``None`` and never raises: an email that cannot go must not fail the invite
or the payment that triggered it. A failure is logged and audited ``email.failed`` with the
message's ``tag`` -- never its body, which for an invite holds a single-use token.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from email.utils import parseaddr
from typing import Any

from ..ports.email import EmailMessage
from ..ports.runtime import AuditEvent

__all__ = ["Notifier"]

logger = logging.getLogger("aura.notifications")
#: An email is sent from inside billing locks: a slow or silent SMTP host must not hold them
#: (review F1#3). The thread finishes on its own; nobody waits for it.
SEND_TIMEOUT_S = 10.0
#: Where a store subscription is cancelled (D-BILL-3): the store, never AURA, stops its renewals.
STORE_NAMES = {"apple": "the App Store", "google": "Google Play"}
STORE_CANCEL_STEPS = {
    "apple": "on your iPhone or iPad open Settings, tap your name, then Subscriptions, choose AURA "
             "and tap Cancel Subscription.",
    "google": "open the Google Play app, tap your profile picture, then Payments & subscriptions, "
              "Subscriptions, choose AURA and tap Cancel subscription.",
}


def _egp(piastres: int) -> str:
    return f"EGP {piastres // 100}.{piastres % 100:02d}"


def _one_line(text: str, limit: int = 120) -> str:
    return " ".join(str(text).split())[:limit]


def _date(at: datetime | None) -> str:
    return at.strftime("%d %b %Y") if at else "-"


def _valid_address(to: str) -> bool:
    if not isinstance(to, str) or any(c in to for c in "\r\n,;"):
        return False
    _name, address = parseaddr(to)
    return address == to and "@" in address and "." in address.rsplit("@", 1)[-1]


@dataclass
class Notifier:
    sender: Any
    settings: Any
    audit: Any
    clock: Any
    #: The metrics catalogue (``email_sends_total``), or None.
    metrics: Any = None
    #: Sends that failed in this process, so a billing cycle can report its own (SaaS P1-H).
    failures: int = 0

    async def invite(self, to: str, workspace_name: str, inviter_email: str | None, role: str, token: str) -> None:
        name = _one_line(workspace_name, 60)
        link = f"{self.settings.app_base_url.rstrip('/')}/invite?token={token}"
        by = f"{_one_line(inviter_email, 80)} has invited you" if inviter_email else "You have been invited"
        await self._send(to, f"You're invited to {name} on AURA", "invite", (
            f"{by} to join the team \"{name}\" on AURA as {_one_line(role, 20)}.\n\n"
            f"Accept the invitation:\n{link}\n\n"
            "The link works once and expires. If you did not expect this, ignore this email."
        ))

    async def receipt(self, to: str, workspace_name: str, plan_id: str, amount_piastres: int,
                      paid_at: datetime | None, period_end: datetime | None, payment_id: str,
                      *, credit_days: int | None = None, vat_rate_bp: int | None = None,
                      discount_percent: int = 0) -> None:
        """``credit_days``: the payment was for a reference a newer one replaced, so it did not
        change the plan; it was applied as that many extra days (owner decision D-BILL-2).
        ``vat_rate_bp``: the VAT the amount includes (WP-17, BR-040). The split is worked out from the
        amount paid, so net + VAT is always exactly that amount."""
        name = _one_line(workspace_name, 60)
        applied = (f"Applied as: {credit_days} extra day{'s' if credit_days != 1 else ''} on your current plan "
                   "(this reference had been replaced by a newer one)\n") if credit_days is not None else ""
        tax = ""
        if vat_rate_bp:
            net = (amount_piastres * 10_000 * 2 + (10_000 + vat_rate_bp)) // (2 * (10_000 + vat_rate_bp))
            rate = f"{vat_rate_bp / 100:g}%"
            tax = f"Net: {_egp(net)}\nVAT {rate}: {_egp(amount_piastres - net)}\n"
        discount = f"Discount: {discount_percent}%\n" if discount_percent else ""
        await self._send(to, f"Your AURA receipt: {_egp(amount_piastres)}", "receipt", (
            f"Thank you. We received your payment for {name}.\n\n"
            f"Plan: {_one_line(plan_id, 20)}\n{discount}{tax}Amount: {_egp(amount_piastres)}\n{applied}"
            f"Paid: {_date(paid_at)}\nPaid through: {_date(period_end)}\nReference: {payment_id}\n"
        ))

    async def price_change(self, to: str, workspace_name: str, plan_id: str, new_amount_piastres: int,
                           effective_from: datetime) -> None:
        """An increase existing subscribers pay from ``effective_from``, at least 30 days away (D-BILL-21)."""
        name = _one_line(workspace_name, 60)
        await self._send(to, f"A price change for {name} on AURA", "price_change", (
            f"The price of your AURA {_one_line(plan_id, 20)} plan for {name} is changing.\n\n"
            f"From your first renewal on or after {_date(effective_from)}, it will be "
            f"{_egp(new_amount_piastres)} a month, VAT included. Until then nothing changes.\n"
            "You can cancel at any time before that renewal and keep access to the end of your paid period.\n"
        ))

    async def renewal_due(self, to: str, workspace_name: str, amount_piastres: int,
                          reference_number: str | None, expires_at: datetime | None) -> None:
        name = _one_line(workspace_name, 60)
        await self._send(to, f"Renew {name} on AURA", "renewal_due", (
            f"Your AURA plan for {name} renews soon.\n\n"
            f"Pay {_egp(amount_piastres)} with Fawry reference {reference_number or '-'} at any Fawry "
            f"outlet, from a wallet, or in myFawry before {_date(expires_at)}.\n"
        ))

    async def renewal_due_link(self, to: str, workspace_name: str, amount_piastres: int,
                               checkout_url: str | None, expires_at: datetime | None) -> None:
        """A renewal paid on Paymob's hosted checkout: the link to pay it."""
        name = _one_line(workspace_name, 60)
        await self._send(to, f"Renew {name} on AURA", "renewal_due", (
            f"Your AURA plan for {name} renews soon.\n\n"
            f"Pay {_egp(amount_piastres)} by card or wallet before {_date(expires_at)}:\n"
            f"{checkout_url or '-'}\n"
        ))

    async def past_due(self, to: str, workspace_name: str, grace_until: datetime | None) -> None:
        name = _one_line(workspace_name, 60)
        await self._send(to, f"Payment needed for {name} on AURA", "past_due", (
            f"We have not received the payment for {name}. You keep full access until "
            f"{_date(grace_until)}; after that the workspace returns to the Free plan. Nothing is "
            "deleted.\n"
        ))

    async def past_due_offline(self, to: str, workspace_name: str, grace_until: datetime | None) -> None:
        """For a plan paid outside the system: there is no reference code to pay, so say who to tell."""
        name = _one_line(workspace_name, 60)
        await self._send(to, f"Payment needed for {name} on AURA", "past_due_offline", (
            f"We have not recorded a new payment for {name}. You keep full access until "
            f"{_date(grace_until)}; after that the workspace returns to the Free plan. Nothing is "
            "deleted.\n\nTo keep your plan, pay the way you did before and send the receipt to AURA "
            "support, who will record it.\n"
        ))

    async def store_subscription_on_delete(self, to: str, workspace_name: str, store: str) -> None:
        """The workspace is being deleted while an App Store / Google Play subscription still runs
        (owner decision D-BILL-3, FR-031): the store keeps charging until it is cancelled there."""
        name = _one_line(workspace_name, 60)
        store_name = STORE_NAMES.get(store, "your app store")
        where = STORE_CANCEL_STEPS.get(store, "cancel it in the store where you bought it.")
        await self._send(to, f"Cancel your subscription for {name} in {store_name}", "store_sub_on_delete", (
            f"The team \"{name}\" is being deleted on AURA, but its subscription was bought through "
            f"{store_name}. Deleting the team does not cancel it: the store keeps charging you until "
            "you cancel it there.\n\n"
            f"To cancel: {where}\n\n"
            "Refunds for charges made by the store go through the store's own process.\n"
        ))

    async def sign_in_invite(self, to: str, inviter_email: str | None) -> None:
        """For someone with no account yet: an operator wants to set up their plan, which needs them
        to sign in once. The link is the app's address; it carries no token."""
        link = self.settings.app_base_url.rstrip("/")
        by = f"{_one_line(inviter_email, 80)} asked" if inviter_email else "We were asked"
        await self._send(to, "Sign in to start using AURA", "signin_invite", (
            f"{by} us to set up your AURA plan, but you have not signed in yet.\n\n"
            f"Sign in once to start using AURA:\n{link}\n\n"
            "If you did not expect this, ignore this email.\n"
        ))

    async def _send(self, to: str, subject: str, tag: str, text: str) -> None:
        subject = _one_line(subject, 150)
        try:
            if not _valid_address(to):
                raise ValueError("not a single valid address")
            await asyncio.wait_for(self.sender.send(EmailMessage(to=to, subject=subject, text=text, tag=tag)),
                                   timeout=SEND_TIMEOUT_S)
            self._count(tag, "ok")
        except Exception as exc:
            self.failures += 1
            self._count(tag, "failed")
            logger.warning("email could not be sent", extra={"tag": tag, "error": type(exc).__name__})
            try:
                await self.audit.record(AuditEvent(
                    action="email.failed", actor="notifier", outcome="error", at=self.clock.now(),
                    resource="email", detail={"tag": tag, "error": type(exc).__name__},
                ))
            except Exception:
                logger.warning("could not audit an email failure", exc_info=True)

    def _count(self, tag: str, result: str) -> None:
        if self.metrics is None:
            return
        try:
            self.metrics.email_sends_total.labels(tag=tag, result=result).inc()
        except Exception:
            logger.debug("email metric not recorded", exc_info=True)
