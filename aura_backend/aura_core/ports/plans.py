"""Ports for plans and usage metering (SaaS P1-C). Domain types only; stdlib only (ADR-001)."""

from __future__ import annotations

from typing import Protocol

from ..domain.plans import Entitlement, PlanToolCap, TokenLimitOverride

__all__ = ["EntitlementStore", "PlanToolCapStore", "TokenLimitStore", "UsageMeter"]


class TokenLimitStore(Protocol):
    """Per-person monthly token limits an operator set. No row: the plan's allowance applies."""

    async def get(self, user_id: str) -> TokenLimitOverride | None: ...

    async def put(self, override: TokenLimitOverride) -> None:
        """Insert or replace."""

    async def delete(self, user_id: str) -> bool:
        """Whether a row was removed."""


class PlanToolCapStore(Protocol):
    """Daily tool caps an operator set per plan (WP-TL-08). No row: the catalogue's figure applies."""

    async def list_all(self) -> list[PlanToolCap]: ...

    async def put(self, cap: PlanToolCap) -> None:
        """Insert or replace the cap for (plan, tool)."""

    async def delete(self, plan_id: str, tool: str) -> bool:
        """Whether a row was removed."""


class EntitlementStore(Protocol):
    """Which plan, and how many seats, a workspace has. No row means the default plan."""

    async def get(self, workspace_id: str) -> Entitlement | None: ...

    async def put(self, entitlement: Entitlement) -> None:
        """Insert or replace."""


class UsageMeter(Protocol):
    """Per-workspace counters. ``try_consume`` checks the limit and adds in one atomic step in
    every adapter, so two requests can never both take the last unit."""

    async def try_consume(
        self, workspace_id: str, metric: str, period: str, amount: int, limit: int
    ) -> tuple[bool, int]:
        """Add ``amount`` only if the total stays ``<= limit``. Returns ``(admitted, value)``:
        the new total when admitted, the unchanged current total when not."""

    async def release(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        """Give ``amount`` back; never below 0. Returns the new total."""

    async def add(self, workspace_id: str, metric: str, period: str, amount: int) -> int:
        """Unconditional (``amount`` may be negative); never below 0. Returns the new total."""

    async def get(self, workspace_id: str, metric: str, period: str) -> int: ...
