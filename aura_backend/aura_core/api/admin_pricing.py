"""SuperAdmin: prices, VAT, sales and workspace discounts (WP-17; owner decisions D-BILL-18..25).

The console's Pricing page and the discount control on Customers use these. Every write is
idempotency-keyed and audited (``pricing.*``). A change that raises what existing subscribers pay
reaches them only after 30 days, and they are told now, by email and in their inbox (D-BILL-21/22).
Store (Apple, Google) prices are set in the stores' own consoles: the response says so, so the
console can remind the operator (D-BILL-11, D-BILL-24).

    GET    /admin/pricing                               current prices, VAT, sales, discounts, history
    PUT    /admin/pricing/plans/{plan_id}               {"net_piastres": n}
    PUT    /admin/pricing/vat                           {"rate_bp": n}     (1400 is 14%)
    POST   /admin/pricing/sales                         {"plan": id|null, "percent", "starts_at", "ends_at"}
    POST   /admin/pricing/sales/{sale_id}/cancel
    PUT    /admin/workspaces/{workspace_id}/discount    {"percent", "note"}
    DELETE /admin/workspaces/{workspace_id}/discount
"""

# No `from __future__ import annotations`: the request models are defined inside the register
# function, and FastAPI must resolve their annotations at decoration time (as in admin_plans.py).
from datetime import datetime, timezone
from typing import Any, Callable

__all__ = ["register_pricing_ops"]

STORE_REMINDER = ("App Store and Google Play prices are set in their own consoles; update them to match "
                  "(a sale or a workspace discount reduces web and desktop payments only).")


def register_pricing_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    idempotent: list, Depends: Any, JSONResponse: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    from ..domain.errors import NotFoundError

    def actor(caller: Any) -> str:
        return caller.email or str(caller.user_id)

    async def view(**extra: Any) -> Any:
        body = await container.billing.pricing.view()
        body["store_reminder"] = STORE_REMINDER
        return JSONResponse(content={**body, **extra})

    async def after_version(version: Any, plan_id: Any) -> dict:
        told = 0
        if version.existing_from > version.created_at:  # an increase for existing subscribers
            told = await container.billing.notify_price_change(plan_id, version.existing_from)
        return {"change": {"existing_from": version.existing_from.isoformat(), "subscribers_told": told}}

    class PricingView(BaseModel):
        """What every pricing route answers: the Pricing page's whole state."""

        plans: list[dict]
        vat: dict
        sales: list[dict]
        discounts: list[dict]
        history: list[dict]
        store_reminder: str
        #: After a price or VAT change: when existing subscribers pay it, and how many were told.
        change: dict | None = None

    class PriceRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Net (before VAT) per month, per seat for per-seat plans. Piastres: 15000 is 150 EGP.
        net_piastres: int = Field(ge=1, le=100_000_000)

    class VatRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        rate_bp: int = Field(ge=0, le=10_000)

    class SaleRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        plan: str | None = Field(default=None, max_length=40)
        percent: int = Field(ge=1, le=90)
        starts_at: datetime
        ends_at: datetime

    class DiscountRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        percent: int = Field(ge=1, le=90)
        note: str = Field(default="", max_length=500)

    @router.get("/admin/pricing", response_model=PricingView)
    async def pricing_view(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return await view()

    @router.put("/admin/pricing/plans/{plan_id}", dependencies=idempotent, response_model=PricingView)
    async def pricing_set_plan(plan_id: str, payload: PriceRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        version = await container.billing.pricing.set_price(actor(caller), plan_id, payload.net_piastres)
        return await view(**await after_version(version, plan_id))

    @router.put("/admin/pricing/vat", dependencies=idempotent, response_model=PricingView)
    async def pricing_set_vat(payload: VatRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        version = await container.billing.pricing.set_vat(actor(caller), payload.rate_bp)
        return await view(**await after_version(version, None))

    @router.post("/admin/pricing/sales", dependencies=idempotent, response_model=PricingView)
    async def pricing_create_sale(payload: SaleRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        await container.billing.pricing.create_sale(actor(caller), payload.plan, payload.percent,
                                                    _aware(payload.starts_at), _aware(payload.ends_at))
        return await view()

    @router.post("/admin/pricing/sales/{sale_id}/cancel", dependencies=idempotent, response_model=PricingView)
    async def pricing_cancel_sale(sale_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        await container.billing.pricing.cancel_sale(actor(caller), sale_id)
        return await view()

    @router.put("/admin/workspaces/{workspace_id}/discount", dependencies=idempotent, response_model=PricingView)
    async def workspace_set_discount(workspace_id: str, payload: DiscountRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        if await container.tenancy.store.get_workspace(workspace_id) is None:
            raise NotFoundError("no such workspace")
        await container.billing.pricing.set_discount(actor(caller), workspace_id, payload.percent, payload.note)
        return await view()

    @router.delete("/admin/workspaces/{workspace_id}/discount", dependencies=idempotent, response_model=PricingView)
    async def workspace_clear_discount(workspace_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        await container.billing.pricing.clear_discount(actor(caller), workspace_id)
        return await view()


def _aware(value: datetime) -> datetime:
    """A sale's instants without a zone are taken as UTC, so the window is never shifted silently."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
