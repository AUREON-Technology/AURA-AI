"""Where prices, VAT, sales and workspace discounts are kept (WP-17). Stdlib + domain only."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.pricing import PriceVersion, Sale, WorkspaceDiscount

__all__ = ["PricingStore"]


class PricingStore(Protocol):
    async def add_version(self, version: PriceVersion) -> None:
        """Append one price or VAT change. Versions are never edited or deleted: they are the history."""

    async def versions(self) -> list[PriceVersion]:
        """Every version, oldest first. Small: one row per change an operator made."""

    async def put_sale(self, sale: Sale) -> None:
        """Insert or replace (a cancel replaces it with ``canceled_at`` set)."""

    async def get_sale(self, sale_id: str) -> Sale | None: ...

    async def sales(self, *, since: datetime | None = None) -> list[Sale]:
        """Sales ending after ``since`` (all when ``None``), newest start first."""

    async def get_discount(self, workspace_id: str) -> WorkspaceDiscount | None: ...

    async def put_discount(self, discount: WorkspaceDiscount) -> None: ...

    async def delete_discount(self, workspace_id: str) -> bool:
        """``True`` when there was one."""

    async def discounts(self) -> list[WorkspaceDiscount]: ...
