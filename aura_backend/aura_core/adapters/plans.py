"""In-memory plan stores (SaaS P1-C): the substrate for tests and a single-process local run;
production uses ``postgres_plans.py``. One lock makes ``try_consume`` atomic here."""

from __future__ import annotations

import asyncio

from ..domain.plans import Entitlement, PlanLimitOverride, PlanToolCap, TokenLimitOverride

__all__ = [
    "InMemoryEntitlementStore", "InMemoryPlanLimitStore", "InMemoryPlanToolCapStore",
    "InMemoryTokenLimitStore", "InMemoryUsageMeter",
]


class InMemoryTokenLimitStore:
    def __init__(self) -> None:
        self._rows: dict[str, TokenLimitOverride] = {}

    async def get(self, user_id: str) -> TokenLimitOverride | None:
        return self._rows.get(user_id)

    async def put(self, override: TokenLimitOverride) -> None:
        self._rows[override.user_id] = override

    async def delete(self, user_id: str) -> bool:
        return self._rows.pop(user_id, None) is not None


class InMemoryPlanToolCapStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], PlanToolCap] = {}

    async def list_all(self) -> list[PlanToolCap]:
        return sorted(self._rows.values(), key=lambda c: (c.plan_id, c.tool))

    async def put(self, cap: PlanToolCap) -> None:
        self._rows[(cap.plan_id, cap.tool)] = cap

    async def delete(self, plan_id: str, tool: str) -> bool:
        return self._rows.pop((plan_id, tool), None) is not None


class InMemoryPlanLimitStore:
    def __init__(self) -> None:
        self._rows: dict[str, PlanLimitOverride] = {}

    async def list_all(self) -> list[PlanLimitOverride]:
        return sorted(self._rows.values(), key=lambda o: o.plan_id)

    async def put(self, override: PlanLimitOverride) -> None:
        self._rows[override.plan_id] = override

    async def delete(self, plan_id: str) -> bool:
        return self._rows.pop(plan_id, None) is not None


class InMemoryEntitlementStore:
    def __init__(self) -> None:
        self._rows: dict[str, Entitlement] = {}

    async def get(self, workspace_id: str) -> Entitlement | None:
        return self._rows.get(workspace_id)

    async def put(self, entitlement: Entitlement) -> None:
        self._rows[entitlement.workspace_id] = entitlement


class InMemoryUsageMeter:
    def __init__(self) -> None:
        self._values: dict[tuple[str, str, str], int] = {}
        self._lock = asyncio.Lock()

    async def try_consume(self, workspace_id: str, metric: str, period: str, amount: int, limit: int) -> tuple[bool, int]:
        key = (workspace_id, metric, period)
        async with self._lock:
            current = self._values.get(key, 0)
            if current + amount > limit:
                return False, current
            self._values[key] = current + amount
            return True, current + amount

    async def release(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        return await self.add(workspace_id, metric, period, -abs(amount))

    async def add(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        key = (workspace_id, metric, period)
        async with self._lock:
            value = max(self._values.get(key, 0) + amount, 0)
            self._values[key] = value
            return value

    async def get(self, workspace_id: str, metric: str, period: str) -> int:
        return self._values.get((workspace_id, metric, period), 0)

    async def purge_short_windows(self, hour_before: str, day_before: str) -> int:
        import re

        hour, day = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}$"), re.compile(r"^\d{4}-\d{2}-\d{2}$")
        async with self._lock:
            doomed = [k for k in self._values
                      if (hour.match(k[2]) and k[2] < hour_before) or (day.match(k[2]) and k[2] < day_before)]
            for key in doomed:
                del self._values[key]
        return len(doomed)
