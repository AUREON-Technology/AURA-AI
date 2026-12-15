"""Billing routes (SaaS P1-D1, spec 5.4).

* Owner: buy a plan (``checkout``: a Fawry reference code to pay, or a Paymob checkout link to
  open), see the subscription, cancel.
* Fawry: ``POST /billing/fawry/notify`` -- public, but nothing happens without a valid
  ``messageSignature`` (403 otherwise, 400 for a malformed body, never a 500 or a state change).
  Acknowledged with 200 when handled *or* ignored, so Fawry stops retrying.
* Paymob: ``POST /billing/paymob/notify`` -- the same contract, with Paymob's HMAC-SHA512 in the
  ``hmac`` query parameter; 503 when Paymob cannot be asked which payment the callback is about,
  so it is delivered again. Only the configured provider's route is served (``AURA_PAYMENT_PROVIDER``);
  the other answers 404.
* In-app (SaaS P1-D2): the Owner of a personal workspace gets a binding token to hand to StoreKit
  / Play Billing (``store-token``). ``/billing/apple/notify`` (App Store Server Notifications V2)
  and ``/billing/google/notify`` (Pub/Sub push of Play RTDN) are public, but nothing happens
  without Apple's pinned signature or Google's push token (403), a malformed body is 400, and a
  store that is not configured is 503 -- never a 500 or a state change.
* SuperAdmin: run the renewal / grace / reconciliation cycle (the Railway cron runs
  ``scripts/run_billing_cycle.py`` instead); the Customers page, extend grace, offline payments,
  and (WP-11) one workspace's payment history and the payments held for review.

Every route answers 503 ``billing_unavailable`` until ``AURA_BILLING_ENABLED`` is set -- the
SuperAdmin routes too, after their role check (WP-12): with billing off the cycle does not run
(``scripts/run_billing_cycle.py`` skips), so a payment recorded or a grace extended then would never
be renewed or expired. A plain user still gets 403, never a hint of it.
"""

# No `from __future__ import annotations`: request models are defined inside the register
# function, and FastAPI must resolve their annotations at decoration time (as in v3.py).
from datetime import date, datetime
from typing import Any, Callable

from ..domain.billing import PER_SEAT_PLANS, BillingUnavailableError
from ..domain.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    DependencyUnavailableError,
    RateLimitedError,
    ValidationError,
)
from ..domain.tenancy import WorkspaceRole

__all__ = ["register_billing_ops"]

MAX_NOTIFICATION_BYTES = 16 * 1024
CHECKOUTS_PER_MINUTE = 5
#: Cancel holds the workspace's billing lock and a pooled connection while it works (F38).
CANCELS_PER_MINUTE = 5
#: Apple's signed payloads carry three certificates twice (notification + transaction).
MAX_STORE_NOTIFICATION_BYTES = 64 * 1024


def register_billing_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    Depends: Any, JSONResponse: Any, Request: Any, Response: Any, idempotent: Any = (),
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    from ..security.rate_limit import SlidingWindowRateLimiter

    billing = container.billing
    stores = container.store_billing
    limiter = SlidingWindowRateLimiter(container.cache_backend, policies=(), metrics=getattr(container, "metrics", None))

    class CheckoutRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        plan: str = Field(min_length=1, max_length=40)
        seats: int = Field(default=1, ge=1, le=10_000)

    import functools
    import json as _json

    from ..domain.errors import AuraError

    def _count(source: str, result: str) -> None:
        try:
            container.metrics.billing_notifications_total.labels(source=source, result=result).inc()
        except Exception:  # a metric never changes the answer to Fawry or a store
            pass

    _BY_STATUS = {403: "invalid_signature", 400: "malformed", 413: "too_large", 503: "store_unavailable"}

    def counted(source: str):
        """Counts each notification's outcome (SaaS P1-H, readiness item 5), from the response
        the route already gives. The response itself is untouched."""

        def wrap(handler):
            @functools.wraps(handler)
            async def run(*args, **kwargs):
                try:
                    response = await handler(*args, **kwargs)
                except BillingUnavailableError:
                    _count(source, "not_configured")
                    raise
                except AuraError:
                    _count(source, "refused")
                    raise
                except Exception as exc:
                    # A provider hanging up mid-body is not a crash of ours (review H#5).
                    _count(source, "client_disconnect" if type(exc).__name__ == "ClientDisconnect" else "error")
                    raise
                result = _BY_STATUS.get(response.status_code, "other")
                if response.status_code == 200:
                    try:
                        result = str(_json.loads(response.body).get("result") or "ok")[:20]
                    except Exception:
                        result = "ok"
                _count(source, result)
                return response

            return run

        return wrap

    def require_enabled() -> None:
        if not billing.settings.enabled:
            raise BillingUnavailableError("billing is not enabled on this deployment")

    @router.get("/workspaces/{workspace_id}/billing")
    async def billing_status(workspace_id: str, caller=Depends(principal)) -> JSONResponse:
        require_enabled()
        _ws, membership = await container.tenancy.resolve(str(caller.user_id), workspace_id)
        if membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN):
            raise AuthorizationError("only the workspace owner or an admin can see billing")
        body = await billing.status(workspace_id)
        # Which store product sells Pro, so the app reads it from AURA_STORE_PRODUCTS rather than
        # from its build (SaaS P1-F2b). A store with none is left out.
        body["store_products"] = {
            store: sorted(pid for pid, plan in (stores.products.get(store) or {}).items() if plan == "pro")
            for store in ("apple", "google") if any(plan == "pro" for plan in (stores.products.get(store) or {}).values())
        }
        return JSONResponse(content=body)

    # Not idempotency-keyed: each checkout is a new reference code, and a replay would hand back a
    # stale one.
    @router.post("/workspaces/{workspace_id}/billing/checkout")
    async def billing_checkout(workspace_id: str, payload: CheckoutRequest, caller=Depends(principal)) -> JSONResponse:
        require_enabled()
        if not getattr(caller, "email_verified", False):
            raise AuthorizationError("verify your email address before buying a plan")
        decision = await limiter.check_limit(key=str(caller.user_id), scope="billing_checkout", limit=CHECKOUTS_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many checkout requests", retry_after=decision.retry_after_s)
        result = await billing.checkout(str(caller.user_id), workspace_id, payload.plan, payload.seats,
                                        email=caller.email or None)
        return JSONResponse(status_code=201, content=result, headers={"Cache-Control": "no-store"})

    @router.post("/workspaces/{workspace_id}/billing/cancel")
    async def billing_cancel(workspace_id: str, caller=Depends(principal)) -> Response:
        require_enabled()
        decision = await limiter.check_limit(key=str(caller.user_id), scope="billing_cancel", limit=CANCELS_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many cancel requests", retry_after=decision.retry_after_s)
        await billing.cancel(str(caller.user_id), workspace_id)
        return Response(status_code=204)

    @router.post("/workspaces/{workspace_id}/billing/resume", status_code=204, response_class=Response)
    async def billing_resume(workspace_id: str, caller=Depends(principal)) -> Response:
        """Undo a cancel before the paid period ends (D-BILL-4). 409 when there is nothing to resume."""
        require_enabled()
        decision = await limiter.check_limit(key=str(caller.user_id), scope="billing_resume", limit=CANCELS_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many resume requests", retry_after=decision.retry_after_s)
        await billing.resume(str(caller.user_id), workspace_id)
        return Response(status_code=204)

    def _direct_provider() -> str:
        return getattr(billing.provider, "subscription_provider", "fawry")

    @router.post("/billing/fawry/notify")
    @counted("fawry")
    async def fawry_notify(request: Request) -> JSONResponse:
        require_enabled()
        if _direct_provider() != "fawry":
            return JSONResponse(status_code=404, content={"error": "not_found"})
        body = await request.body()
        if len(body) > MAX_NOTIFICATION_BYTES:
            return JSONResponse(status_code=413, content={"error": "payload_too_large"})
        try:
            result = await billing.handle_notification(body)
        except AuthenticationError:
            return JSONResponse(status_code=403, content={"error": "invalid_signature"})
        except ValidationError:
            return JSONResponse(status_code=400, content={"error": "malformed_notification"})
        return JSONResponse(content={"ok": True, "result": result})

    class NotificationAck(BaseModel):
        ok: bool
        #: What the callback did: e.g. ``applied``, ``duplicate``, ``ignored``.
        result: str

    @router.post("/billing/paymob/notify", response_model=NotificationAck)
    @counted("paymob")
    async def paymob_notify(request: Request) -> JSONResponse:
        """Paymob's transaction-processed and card-token callbacks (``docs/deployment/billing-paymob.md``)."""
        require_enabled()
        if _direct_provider() != "paymob":
            return JSONResponse(status_code=404, content={"error": "not_found"})
        body = await request.body()
        if len(body) > MAX_NOTIFICATION_BYTES:
            return JSONResponse(status_code=413, content={"error": "payload_too_large"})
        signature = request.query_params.get("hmac") or ""
        try:
            result = await billing.handle_notification(body, signature=signature)
        except AuthenticationError:
            return JSONResponse(status_code=403, content={"error": "invalid_signature"})
        except ValidationError:
            return JSONResponse(status_code=400, content={"error": "malformed_notification"})
        except DependencyUnavailableError:
            # Paymob could not be asked which payment this is: not handled, so let it come again.
            return JSONResponse(status_code=503, content={"error": "provider_unavailable"})
        return JSONResponse(content={"ok": True, "result": result})

    @router.post("/workspaces/{workspace_id}/billing/store-token")
    async def billing_store_token(workspace_id: str, caller=Depends(principal)) -> JSONResponse:
        require_enabled()
        if not getattr(caller, "email_verified", False):
            raise AuthorizationError("verify your email address before buying a plan")
        decision = await limiter.check_limit(key=str(caller.user_id), scope="billing_checkout", limit=CHECKOUTS_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many checkout requests", retry_after=decision.retry_after_s)
        # Who is asking first: a stranger must not learn from 409-vs-403 that a payment is
        # waiting in someone else's workspace (F57).
        _ws, membership = await container.tenancy.resolve(str(caller.user_id), workspace_id)
        if membership.role is not WorkspaceRole.OWNER:
            raise AuthorizationError("only the workspace owner can buy a plan")
        # A Fawry reference that can still be paid would, once paid, turn the store subscription
        # into a Fawry one while the store kept charging (SaaS P1-F2b review #2).
        # Every one, not the newest few: an older reference outlives later ones that expired (F-21).
        if await billing.payments.payable(workspace_id, now=billing.clock.now()):
            raise ConflictError("a payment is waiting for this workspace; try again once it is paid or has expired")
        token = await stores.issue_token(str(caller.user_id), workspace_id)
        if caller.email and billing.contacts is not None:
            await billing.contacts.put(workspace_id, caller.email, billing.clock.now(), set_by=str(caller.user_id))
        return JSONResponse(status_code=201, content={"token": token}, headers={"Cache-Control": "no-store"})

    async def _store_answer(handle) -> JSONResponse:
        try:
            result = await handle()
        except AuthenticationError:
            return JSONResponse(status_code=403, content={"error": "invalid_signature"})
        except ValidationError:
            return JSONResponse(status_code=400, content={"error": "malformed_notification"})
        except DependencyUnavailableError:
            # Google Play did not answer: 503 so Pub/Sub delivers the message again.
            return JSONResponse(status_code=503, content={"error": "store_unavailable"})
        return JSONResponse(content={"ok": True, "result": result})

    @router.post("/billing/apple/notify")
    @counted("apple")
    async def apple_notify(request: Request) -> JSONResponse:
        require_enabled()
        if stores.apple is None:
            raise BillingUnavailableError("the App Store is not configured on this deployment")
        body = await request.body()
        if len(body) > MAX_STORE_NOTIFICATION_BYTES:
            return JSONResponse(status_code=413, content={"error": "payload_too_large"})
        try:
            import json

            signed = json.loads(body).get("signedPayload")
        except (ValueError, UnicodeDecodeError, RecursionError, AttributeError):
            signed = None
        if not isinstance(signed, str) or not signed:
            return JSONResponse(status_code=400, content={"error": "malformed_notification"})
        return await _store_answer(lambda: stores.handle_apple(signed))

    @router.post("/billing/google/notify")
    @counted("google")
    async def google_notify(request: Request) -> JSONResponse:
        require_enabled()
        if stores.google_push is None or stores.google_play is None:
            raise BillingUnavailableError("Google Play is not configured on this deployment")
        body = await request.body()
        if len(body) > MAX_STORE_NOTIFICATION_BYTES:
            return JSONResponse(status_code=413, content={"error": "payload_too_large"})
        authorization = request.headers.get("authorization")
        return await _store_answer(lambda: stores.handle_google(authorization, body))

    class GraceRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        days: int = Field(ge=1, le=30)

    class OfflinePaymentRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        plan: str = Field(min_length=1, max_length=40)
        seats: int = Field(default=1, ge=1, le=10_000)
        amount_piastres: int = Field(gt=0, le=10**10)
        #: cash | bank_transfer | instapay | vodafone_cash | other (the service says which are valid)
        method: str = Field(min_length=1, max_length=30)
        reference: str = Field(min_length=1, max_length=200)
        paid_on: date
        note: str = Field(default="", max_length=500)
        #: Where the receipt, and later notices, go. Optional: without it nothing is emailed.
        email: str | None = Field(default=None, max_length=320)

    class VoidPaymentRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        payment_id: str = Field(min_length=1, max_length=80)
        reason: str = Field(min_length=1, max_length=500)

    async def require_step_up(request: Request, caller=Depends(principal)) -> None:
        """Recording money received is as weighty as a control-center change (ADR-037): it needs a
        fresh sign-in. Checked *before* the idempotency guard, so a refusal for a missing grant is
        never stored under the key and replayed to the retry that carries one."""
        require_super_admin(caller)
        await container.step_up.require(subject=caller.user_id.value, grant=request.headers.get("x-aura-step-up"))

    @router.get("/admin/customers")
    async def list_customers(limit: int = 50, after: str | None = None, caller=Depends(principal)) -> JSONResponse:
        """The console's read-only Customers page (SaaS P1-F1)."""
        require_super_admin(caller)
        require_enabled()
        body = await billing.customers(max(1, min(limit, 200)), after)
        # What an operator can sell, with its list price, so "record a payment" can offer the plans
        # that fit a workspace and prefill the amount (even before there is a first customer).
        body["plans"] = [
            {
                "id": plan.id, "workspace_kinds": sorted(k.value for k in plan.workspace_kinds),
                "min_seats": plan.min_seats, "max_seats": plan.max_seats,
                "price_piastres": billing.prices[plan.id], "per_seat": plan.id in PER_SEAT_PLANS,
            }
            for plan in container.plans.catalogue.values() if plan.id in billing.prices
        ]
        return JSONResponse(content=body)

    class PaymentView(BaseModel):
        """One payment as the console shows it (``BillingService._payment_view``)."""

        id: str
        workspace_id: str | None
        plan: str
        seats: int
        amount_piastres: int
        #: ``PAYATFAWRY``, ``CARD``, a store, or ``OFFLINE:<kind>`` for a payment recorded by hand.
        method: str
        #: ``initial`` or ``renewal``.
        purpose: str
        status: str
        #: Status ``mismatch``: the money is held, activating nothing, until a person acts.
        held: bool
        #: Fawry's reference code, or the receipt / transfer number of an offline payment.
        reference: str | None
        created_at: str
        expires_at: str | None
        paid_at: str | None
        #: How the amount was made (WP-17); absent for older and offline payments.
        pricing: dict | None

    class PaymentHistory(BaseModel):
        workspace_id: str
        workspace_name: str | None
        payments: list[PaymentView]
        #: The id to pass as ``before`` for the next page; null on the last one.
        next: str | None

    class HeldPayment(BaseModel):
        #: ``mismatch`` (amount differed), ``needs_review`` (held for a person) or ``credited``
        #: (arrived late, turned into extra days on the current plan).
        kind: str
        at: str
        workspace_id: str | None
        workspace_name: str | None
        payment_id: str | None
        #: Why, from the audit event: reason, amounts, days credited, plans.
        detail: dict
        payment: PaymentView | None

    class HeldPayments(BaseModel):
        held: list[HeldPayment]
        #: The time to pass as ``before`` for the next page; null on the last one.
        next: str | None

    @router.get("/admin/customers/{workspace_id}/payments", response_model=PaymentHistory)
    async def customer_payments(workspace_id: str, limit: int = 50, before: str | None = None,
                                caller=Depends(principal)) -> JSONResponse:
        """WP-11 (FR-052): one workspace's payment history, newest first. Read-only."""
        require_super_admin(caller)
        require_enabled()
        if before is not None and not 1 <= len(before) <= 80:
            raise ValidationError("before must name a payment")
        return JSONResponse(content=await billing.payment_history(workspace_id, max(1, min(limit, 200)), before))

    @router.get("/admin/billing/held", response_model=HeldPayments)
    async def held_payments(limit: int = 50, before: datetime | None = None, caller=Depends(principal)) -> JSONResponse:
        """WP-11 (FR-052): payments held or credited for a person to look at, across workspaces."""
        require_super_admin(caller)
        require_enabled()
        return JSONResponse(content=await billing.held_payments(max(1, min(limit, 200)), before))

    # Keyed (audit AUD-12): extending grace moves `grace_until` forward from `max(grace_until, now)`
    # on every call, so a resend after a lost answer would extend it twice.
    @router.post("/admin/customers/{workspace_id}/extend-grace", dependencies=idempotent)
    async def extend_grace(workspace_id: str, payload: GraceRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        require_enabled()
        return JSONResponse(content=await billing.extend_grace(str(caller.user_id), workspace_id, payload.days))

    @router.post("/admin/customers/{workspace_id}/record-payment", dependencies=[Depends(require_step_up), *idempotent])
    async def record_offline_payment(workspace_id: str, payload: OfflinePaymentRequest, caller=Depends(principal)) -> JSONResponse:
        """SaaS P1-G: the operator records a payment received outside the system. Audited."""
        require_super_admin(caller)
        require_enabled()
        return JSONResponse(content=await billing.record_offline_payment(
            caller.email or str(caller.user_id), workspace_id, plan_id=payload.plan, seats=payload.seats,
            amount_piastres=payload.amount_piastres, method=payload.method, reference=payload.reference,
            paid_on=payload.paid_on, note=payload.note, email=payload.email,
        ))

    @router.post("/admin/customers/{workspace_id}/void-payment", dependencies=[Depends(require_step_up), *idempotent])
    async def void_offline_payment(workspace_id: str, payload: VoidPaymentRequest, caller=Depends(principal)) -> JSONResponse:
        """SaaS P1-G: undo an offline payment entered by mistake. Audited; the plan returns to Free."""
        require_super_admin(caller)
        require_enabled()
        return JSONResponse(content=await billing.void_offline_payment(
            caller.email or str(caller.user_id), workspace_id, payload.payment_id, payload.reason))

    @router.post("/admin/billing/run-cycle", dependencies=idempotent)
    async def run_billing_cycle(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        require_enabled()
        return JSONResponse(content=await billing.run_cycle())
