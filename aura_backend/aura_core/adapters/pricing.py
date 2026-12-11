"""In-memory ``PricingStore`` (WP-17): the real substrate for the default test suite."""

from __future__ import annotations

import asyncio
from datetime import datetime

from ..domain.pricing import PriceVersion, Sale, WorkspaceDiscount

__all__ = ["InMemoryPricingStore"]


class InMemoryPricingStore:
    def __init__(self) -> None:
        self._versions: list[PriceVersion] = []
        self._sales: dict[str, Sale] = {}
        self._discounts: dict[str, WorkspaceDiscount] = {}
        self._lock = asyncio.Lock()

    async def add_version(self, version: PriceVersion) -> None:
        async with self._lock:
            self._versions.append(version)

    async def versions(self) -> list[PriceVersion]:
        return sorted(self._versions, key=lambda v: v.created_at)

    async def put_sale(self, sale: Sale) -> None:
        async with self._lock:
            self._sales[sale.id] = sale

    async def get_sale(self, sale_id: str) -> Sale | None:
        return self._sales.get(sale_id)

    async def sales(self, *, since: datetime | None = None) -> list[Sale]:
        rows = [s for s in self._sales.values() if since is None or s.ends_at > since]
        return sorted(rows, key=lambda s: (s.starts_at, s.id), reverse=True)

    async def get_discount(self, workspace_id: str) -> WorkspaceDiscount | None:
        return self._discounts.get(workspace_id)

    async def put_discount(self, discount: WorkspaceDiscount) -> None:
        async with self._lock:
            self._discounts[discount.workspace_id] = discount

    async def delete_discount(self, workspace_id: str) -> bool:
        async with self._lock:
            return self._discounts.pop(workspace_id, None) is not None

    async def discounts(self) -> list[WorkspaceDiscount]:
        return sorted(self._discounts.values(), key=lambda d: d.workspace_id)
