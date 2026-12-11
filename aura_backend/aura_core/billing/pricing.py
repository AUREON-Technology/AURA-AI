"""Prices, VAT and discounts a SuperAdmin edits (WP-17; owner decisions D-BILL-18..25).

``BillingService`` asks this for every amount it charges; the console edits it through
``api/admin_pricing.py``. Nothing is edited in place: each price or VAT change is a new version, so
the history is the audit trail as well as the input to the 30-day rule (D-BILL-21/22).

Defaults when nothing was ever set: a plan's net price is ``AURA_PLAN_PRICES`` (the old setting,
now read as net), and VAT is 0 -- Alembic revision 0052 seeds 14% in the database, so a deployed
system starts at 14%; an in-memory run starts at 0 unless a test sets it.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Mapping

from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.pricing import (
    PER_SEAT_PLANS,
    PriceQuote,
    PriceVersion,
    Sale,
    WorkspaceDiscount,
    best_discount,
    effective_value,
    gross_of,
    notice_for,
    quote,
    validate_percent,
)
from ..ports.runtime import AuditEvent

__all__ = ["PricingService", "PLAN", "VAT"]

PLAN = "plan"
VAT = "vat"
MAX_VAT_BP = 10_000
MAX_NET_PIASTRES = 100_000_000  # 1,000,000 EGP a month: a typo guard, not a business rule


@dataclass
class PricingService:
    store: Any
    clock: Any
    audit: Any
    #: ``AURA_PLAN_PRICES``: the net fallback for a plan no version prices yet.
    fallback_prices: Mapping[str, int]

    # -- reading --------------------------------------------------------------------------

    async def unit_net(self, plan_id: str, at: datetime, *, existing: bool,
                       versions: list[PriceVersion] | None = None) -> int | None:
        versions = await self.store.versions() if versions is None else versions
        value = effective_value(versions, PLAN, plan_id, at, existing=existing)
        return value if value is not None else self.fallback_prices.get(plan_id)

    async def vat_bp(self, at: datetime, *, existing: bool, versions: list[PriceVersion] | None = None) -> int:
        versions = await self.store.versions() if versions is None else versions
        value = effective_value(versions, VAT, None, at, existing=existing)
        return 0 if value is None else value

    async def priced_plans(self) -> list[str]:
        versions = await self.store.versions()
        return sorted(set(self.fallback_prices) | {v.plan_id for v in versions if v.kind == PLAN and v.plan_id})

    async def quote(self, plan_id: str, seats: int, *, workspace_id: str | None, existing: bool,
                    at: datetime | None = None) -> PriceQuote:
        """What one Fawry payment for ``plan_id`` x ``seats`` costs now: the price in force (for an
        existing subscriber, after the notice), less the larger of the running sale and the
        workspace's discount, plus VAT."""
        at = at or self.clock.now()
        versions = await self.store.versions()
        unit = await self.unit_net(plan_id, at, existing=existing, versions=versions)
        if unit is None:
            raise ValidationError(f"plan {plan_id!r} cannot be bought", details={"plans": await self.priced_plans()})
        discount = await self.store.get_discount(workspace_id) if workspace_id else None
        percent, source = best_discount(plan_id, at, await self.store.sales(since=at), discount)
        return quote(plan_id=plan_id, seats=seats, unit_net=unit,
                     vat_rate_bp=await self.vat_bp(at, existing=existing, versions=versions),
                     discount_percent=percent, discount_source=source)

    async def gross_table(self, *, existing: bool, at: datetime | None = None) -> dict[str, int]:
        """Undiscounted VAT-inclusive price per plan (per seat for per-seat plans), for proration and
        late-payment credit, which compare plans rather than charge anyone."""
        at = at or self.clock.now()
        versions = await self.store.versions()
        vat = await self.vat_bp(at, existing=existing, versions=versions)
        table = {}
        for plan_id in await self.priced_plans():
            unit = await self.unit_net(plan_id, at, existing=existing, versions=versions)
            if unit:
                table[plan_id] = gross_of(unit, vat)
        return table

    async def view(self) -> dict:
        """The console's Pricing page: what new checkouts pay now, what existing subscribers pay
        now, pending increases, sales, discounts and the history."""
        now = self.clock.now()
        versions = await self.store.versions()
        plans = []
        for plan_id in await self.priced_plans():
            new = await self.unit_net(plan_id, now, existing=False, versions=versions)
            old = await self.unit_net(plan_id, now, existing=True, versions=versions)
            pending = [v for v in versions if v.kind == PLAN and v.plan_id == plan_id and v.existing_from > now]
            plans.append({
                "plan": plan_id, "per_seat": plan_id in PER_SEAT_PLANS,
                "net_piastres": new, "existing_net_piastres": old,
                "existing_from": max((v.existing_from for v in pending), default=None),
                "source": "console" if effective_value(versions, PLAN, plan_id, now, existing=False) is not None else "setting",
            })
        pending_vat = [v for v in versions if v.kind == VAT and v.existing_from > now]
        return {
            "plans": [{**p, "existing_from": p["existing_from"].isoformat() if p["existing_from"] else None} for p in plans],
            "vat": {
                "rate_bp": await self.vat_bp(now, existing=False, versions=versions),
                "existing_rate_bp": await self.vat_bp(now, existing=True, versions=versions),
                "existing_from": max((v.existing_from for v in pending_vat), default=None).isoformat() if pending_vat else None,
            },
            "sales": [_sale_view(s, now) for s in await self.store.sales()],
            "discounts": [_discount_view(d) for d in await self.store.discounts()],
            "history": [_version_view(v) for v in reversed(versions)][:100],
        }

    # -- writing (SuperAdmin; the route checks the role) ----------------------------------

    async def set_price(self, actor: str, plan_id: str, net_piastres: int) -> PriceVersion:
        _amount(net_piastres)
        if plan_id not in await self.priced_plans():
            raise ValidationError(f"plan {plan_id!r} is not a paid plan", details={"plans": await self.priced_plans()})
        return await self._version(actor, PLAN, plan_id, net_piastres)

    async def set_vat(self, actor: str, rate_bp: int) -> PriceVersion:
        if isinstance(rate_bp, bool) or not isinstance(rate_bp, int) or not 0 <= rate_bp <= MAX_VAT_BP:
            raise ValidationError("the VAT rate is in basis points, 0 to 10000 (1400 is 14%)")
        return await self._version(actor, VAT, None, rate_bp)

    async def create_sale(self, actor: str, plan_id: str | None, percent: int, starts_at: datetime,
                          ends_at: datetime) -> Sale:
        validate_percent(percent)
        if plan_id is not None and plan_id not in await self.priced_plans():
            raise ValidationError(f"plan {plan_id!r} is not a paid plan")
        now = self.clock.now()
        if ends_at <= starts_at:
            raise ValidationError("a sale must end after it starts")
        if ends_at <= now:
            raise ValidationError("a sale must end in the future")
        sale = Sale(id=secrets.token_hex(8), plan_id=plan_id, percent=percent, starts_at=starts_at, ends_at=ends_at,
                    created_at=now, created_by=actor)
        await self.store.put_sale(sale)
        await self._audit("pricing.sale_created", actor, {"sale_id": sale.id, "plan": plan_id, "percent": percent,
                                                          "starts_at": starts_at.isoformat(), "ends_at": ends_at.isoformat()})
        return sale

    async def cancel_sale(self, actor: str, sale_id: str) -> Sale:
        sale = await self.store.get_sale(sale_id)
        if sale is None:
            raise NotFoundError("no such sale")
        if sale.canceled_at is not None:
            raise ConflictError("this sale is already canceled")
        canceled = replace(sale, canceled_at=self.clock.now(), canceled_by=actor)
        await self.store.put_sale(canceled)
        await self._audit("pricing.sale_canceled", actor, {"sale_id": sale_id})
        return canceled

    async def set_discount(self, actor: str, workspace_id: str, percent: int, note: str = "") -> WorkspaceDiscount:
        validate_percent(percent)
        note = (note or "").strip()
        if len(note) > 500:
            raise ValidationError("the note is at most 500 characters")
        discount = WorkspaceDiscount(workspace_id=workspace_id, percent=percent, set_at=self.clock.now(),
                                     set_by=actor, note=note)
        await self.store.put_discount(discount)
        await self._audit("pricing.discount_set", actor, {"workspace_id": workspace_id, "percent": percent})
        return discount

    async def clear_discount(self, actor: str, workspace_id: str) -> None:
        if not await self.store.delete_discount(workspace_id):
            raise NotFoundError("this workspace has no discount")
        await self._audit("pricing.discount_cleared", actor, {"workspace_id": workspace_id})

    async def _version(self, actor: str, kind: str, plan_id: str | None, value: int) -> PriceVersion:
        now = self.clock.now()
        versions = await self.store.versions()
        if kind == PLAN:
            current = await self.unit_net(plan_id, now, existing=True, versions=versions)
        else:
            current = await self.vat_bp(now, existing=True, versions=versions)
        version = PriceVersion(kind=kind, plan_id=plan_id, value=value, created_at=now, created_by=actor,
                               existing_from=notice_for(now, current, value))
        await self.store.add_version(version)
        await self._audit(f"pricing.{kind}_set", actor, {
            "plan": plan_id, "value": value, "previous_for_existing": current,
            "existing_from": version.existing_from.isoformat(),
        })
        return version

    async def _audit(self, action: str, actor: str, detail: dict) -> None:
        await self.audit.record(AuditEvent(action=action, actor=actor, outcome="ok", at=self.clock.now(),
                                           resource="pricing", detail=detail))


def _amount(net: int) -> None:
    if isinstance(net, bool) or not isinstance(net, int) or not 1 <= net <= MAX_NET_PIASTRES:
        raise ValidationError("a price is a whole number of piastres, more than zero")


def _sale_view(s: Sale, now: datetime) -> dict:
    state = "canceled" if s.canceled_at else "running" if s.runs_at(now) else "scheduled" if s.starts_at > now else "ended"
    return {"id": s.id, "plan": s.plan_id, "percent": s.percent, "starts_at": s.starts_at.isoformat(),
            "ends_at": s.ends_at.isoformat(), "state": state, "created_by": s.created_by,
            "canceled_at": s.canceled_at.isoformat() if s.canceled_at else None}


def _discount_view(d: WorkspaceDiscount) -> dict:
    return {"workspace_id": d.workspace_id, "percent": d.percent, "set_at": d.set_at.isoformat(),
            "set_by": d.set_by, "note": d.note}


def _version_view(v: PriceVersion) -> dict:
    return {"kind": v.kind, "plan": v.plan_id, "value": v.value, "created_at": v.created_at.isoformat(),
            "created_by": v.created_by, "existing_from": v.existing_from.isoformat()}
