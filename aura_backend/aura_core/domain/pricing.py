"""Prices, VAT and discounts as data a SuperAdmin edits (WP-17; owner decisions D-BILL-18..25).

Stdlib only (ADR-001). Money is integer piastres; rates and percentages are integers.

* **Prices are net** (before VAT) per month, per seat for per-seat plans (D-BILL-22). The customer
  pays ``net + VAT``, rounded half up to the piastre (D-BILL-23).
* **Every change is a version.** A new checkout uses the newest version. An existing subscriber's
  renewal uses an *increase* only from its ``existing_from`` -- 30 days after it was made -- and a
  decrease at once (D-BILL-21). A VAT change follows the same rule, because it changes what the
  customer pays (D-BILL-22).
* **Discounts** are a plan-wide *sale* (a window) or a *workspace discount* (until removed), each
  1-90% (D-BILL-25). When both apply the larger wins; they never stack (D-BILL-20). They apply to
  every payment they cover, renewals included (D-BILL-19), and to Fawry payments only (D-BILL-24).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Mapping

from .errors import ValidationError

__all__ = [
    "PRICE_INCREASE_NOTICE",
    "MAX_DISCOUNT_PERCENT",
    "PER_SEAT_PLANS",
    "PriceVersion",
    "Sale",
    "WorkspaceDiscount",
    "PriceQuote",
    "gross_of",
    "notice_for",
    "effective_value",
    "best_discount",
    "quote",
    "validate_percent",
]

#: How long existing subscribers keep the old total after an increase (D-BILL-21).
PRICE_INCREASE_NOTICE = timedelta(days=30)
#: Anything larger, free included, is the manual plan set (D-BILL-25).
MAX_DISCOUNT_PERCENT = 90
#: Plans priced per seat; the rest are flat per workspace. Kept equal to ``domain.billing``'s.
PER_SEAT_PLANS = frozenset({"team"})

PLAN = "plan"
VAT = "vat"


@dataclass(frozen=True, slots=True)
class PriceVersion:
    """One change to a plan's net monthly price (``kind="plan"``) or to the VAT rate in basis points
    (``kind="vat"``, ``plan_id=None``; 1400 is 14%)."""

    kind: str
    plan_id: str | None
    value: int
    created_at: datetime
    created_by: str
    #: When existing subscribers start paying it: ``created_at`` for a decrease, +30 days for an increase.
    existing_from: datetime


@dataclass(frozen=True, slots=True)
class Sale:
    id: str
    #: ``None``: every paid plan.
    plan_id: str | None
    percent: int
    starts_at: datetime
    ends_at: datetime
    created_at: datetime
    created_by: str
    canceled_at: datetime | None = None
    canceled_by: str | None = None

    def runs_at(self, at: datetime) -> bool:
        return self.canceled_at is None and self.starts_at <= at < self.ends_at

    def covers(self, plan_id: str) -> bool:
        return self.plan_id is None or self.plan_id == plan_id


@dataclass(frozen=True, slots=True)
class WorkspaceDiscount:
    workspace_id: str
    percent: int
    set_at: datetime
    set_by: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class PriceQuote:
    """What one payment costs and why. Stored with the payment, so a receipt or a refund is exact
    whatever changes later (D-BILL-19)."""

    plan_id: str
    seats: int
    #: Net before any discount, all seats.
    list_net: int
    discount_percent: int
    #: ``sale:<id>``, ``workspace`` or ``""``.
    discount_source: str
    net: int
    vat_rate_bp: int
    vat: int
    #: What is charged: ``net + vat``.
    gross: int

    def as_dict(self) -> dict:
        return {
            "plan": self.plan_id, "seats": self.seats, "list_net_piastres": self.list_net,
            "discount_percent": self.discount_percent, "discount_source": self.discount_source,
            "net_piastres": self.net, "vat_rate_bp": self.vat_rate_bp, "vat_piastres": self.vat,
            "gross_piastres": self.gross,
        }

    @classmethod
    def from_dict(cls, data: Mapping) -> "PriceQuote":
        return cls(
            plan_id=str(data["plan"]), seats=int(data["seats"]), list_net=int(data["list_net_piastres"]),
            discount_percent=int(data["discount_percent"]), discount_source=str(data["discount_source"]),
            net=int(data["net_piastres"]), vat_rate_bp=int(data["vat_rate_bp"]), vat=int(data["vat_piastres"]),
            gross=int(data["gross_piastres"]),
        )


def gross_of(net: int, vat_rate_bp: int) -> int:
    """``net`` plus VAT, rounded half up to the piastre (D-BILL-23). Integers only."""
    return (net * (10_000 + vat_rate_bp) + 5_000) // 10_000


def validate_percent(percent: int) -> int:
    if isinstance(percent, bool) or not isinstance(percent, int) or not 1 <= percent <= MAX_DISCOUNT_PERCENT:
        raise ValidationError(f"a discount is a whole percentage from 1 to {MAX_DISCOUNT_PERCENT}; "
                              "for more, set the plan by hand")
    return percent


def notice_for(created_at: datetime, current_for_existing: int | None, new_value: int) -> datetime:
    """``existing_from`` for a new version: an increase over what existing subscribers pay now waits
    the notice period; a decrease, or a first value, applies at once."""
    if current_for_existing is not None and new_value > current_for_existing:
        return created_at + PRICE_INCREASE_NOTICE
    return created_at


def effective_value(versions: Iterable[PriceVersion], kind: str, plan_id: str | None, at: datetime, *,
                    existing: bool) -> int | None:
    """The value in force at ``at``: the newest version made by then -- for an existing subscriber,
    the newest whose ``existing_from`` has also passed. ``None`` when there is none."""
    best: PriceVersion | None = None
    for v in versions:
        if v.kind != kind or v.plan_id != plan_id or v.created_at > at:
            continue
        if existing and v.existing_from > at:
            continue
        if best is None or v.created_at > best.created_at:
            best = v
    return None if best is None else best.value


def best_discount(plan_id: str, at: datetime, sales: Iterable[Sale],
                  discount: WorkspaceDiscount | None) -> tuple[int, str]:
    """The larger of the running sale and the workspace discount (D-BILL-20). A tie goes to the
    workspace discount, which outlives the sale. ``(0, "")`` when neither applies."""
    percent, source = 0, ""
    for sale in sales:
        if sale.runs_at(at) and sale.covers(plan_id) and sale.percent > percent:
            percent, source = sale.percent, f"sale:{sale.id}"
    if discount is not None and discount.percent >= percent and discount.percent > 0:
        percent, source = discount.percent, "workspace"
    return percent, source


def quote(*, plan_id: str, seats: int, unit_net: int, vat_rate_bp: int, discount_percent: int = 0,
          discount_source: str = "") -> PriceQuote:
    """One payment's price from a unit net price. The discount comes off the net, rounded down to the
    piastre (the customer's favour); VAT is on what is left."""
    if unit_net <= 0:
        raise ValidationError(f"plan {plan_id!r} has no price")
    list_net = unit_net * max(seats, 1) if plan_id in PER_SEAT_PLANS else unit_net
    discount = list_net * discount_percent // 100
    net = list_net - discount
    gross = gross_of(net, vat_rate_bp)
    return PriceQuote(plan_id=plan_id, seats=seats, list_net=list_net, discount_percent=discount_percent,
                      discount_source=discount_source, net=net, vat_rate_bp=vat_rate_bp, vat=gross - net, gross=gross)
