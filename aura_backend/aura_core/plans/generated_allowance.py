"""The plan's rules for made files, images and videos (ADR-084), as the generated-media tools ask
for them.

A team-scoped run (``knowledge_owner`` is ``workspace:<id>``) is governed by that team's plan;
anything else by the person's personal workspace -- the same rule as per-plan tool caps. Counts are
per person (``made_<kind>:<user>``), never pooled, so one teammate cannot spend another's share.
"""

from __future__ import annotations

from typing import Any

from ..tools.generated_media import Admission, GeneratedAllowance
from .service import PlanService

__all__ = ["PlanGeneratedAllowance"]


class PlanGeneratedAllowance(GeneratedAllowance):
    def __init__(self, plans: PlanService) -> None:
        self._plans = plans

    async def _workspace(self, context: Any) -> str:
        owner = getattr(getattr(context, "knowledge_owner", None), "value", None)
        if isinstance(owner, str) and owner.startswith("workspace:"):
            return owner.split(":", 1)[1]
        return await self._plans.generated_workspace(str(context.user_id.value))

    async def admit(self, context: Any, kind: str) -> Admission:
        workspace = await self._workspace(context)
        reservation = await self._plans.admit_generated(workspace, str(context.user_id.value), kind)

        async def give_back() -> None:
            await self._plans.release(reservation)

        return Admission(give_back)

    async def storage(self, context: Any) -> tuple[int | None, int | None]:
        plan, _seats = await self._plans.entitlement(await self._workspace(context))
        return plan.generated_storage_bytes, (plan.generated_retention_days or None)

    async def allows(self, context: Any, feature: str) -> bool:
        plan, _seats = await self._plans.entitlement(await self._workspace(context))
        if feature == "sandbox":
            return plan.videos_per_month > 0
        return True
