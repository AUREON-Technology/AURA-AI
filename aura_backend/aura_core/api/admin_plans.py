"""SuperAdmin: set a workspace's plan by hand (SaaS P1-C, spec 5.4), and one person's tokens.

Until billing (Plan D) sets plans from subscriptions, this is how a customer gets Pro or Team:
the operator records it, the change is audited (``plan.set``), and it takes effect on the
workspace's next request. Billing will overwrite a ``manual`` entitlement with a ``subscription``
one.

The console's Users page finds a person by email (``GET /admin/users/lookup``, api/admin_platform.py)
and then uses the routes below with their account subject:

    GET /admin/users/{user_id}/plans        their workspaces, each one's plan and their tokens there
    PUT /admin/users/{user_id}/token-limit  their monthly tokens in every workspace (null: the plan's)

and, for the daily per-person tool caps of each plan (WP-TL-08):

    GET /admin/plans/tool-caps                         every plan x cappable tool, the figure and its source
    PUT /admin/plans/{plan_id}/tool-caps/{tool}        set it (0: no cap on this plan; null: back to the catalogue)

and each plan's daily, hourly and monthly limits (2026-12-20, the console's Plan limits page):

    GET    /admin/plans/limits              every plan's limits in force, the catalogue's and their source
    PUT    /admin/plans/{plan_id}/limits    set all five figures (0: no limit for that window) and, when
                                            sent, the coding tokens a month (null: coding shares chat's)
    DELETE /admin/plans/{plan_id}/limits    back to the catalogue's figures
"""

# No `from __future__ import annotations`: the request model is defined inside the register
# function, and FastAPI must resolve its annotation at decoration time (as in v3.py).
from typing import Any, Callable

__all__ = ["register_plan_ops"]


def register_plan_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    idempotent: list, Depends: Any, JSONResponse: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class SetPlanRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        plan: str = Field(min_length=1, max_length=40)
        seats: int = Field(ge=1, le=10_000)

    @router.put("/admin/workspaces/{workspace_id}/plan", dependencies=idempotent)
    async def set_workspace_plan(workspace_id: str, payload: SetPlanRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        entitlement = await container.plans.set_plan(
            caller.email or str(caller.user_id), workspace_id, payload.plan, payload.seats
        )
        return JSONResponse(content={
            "workspace_id": workspace_id,
            "entitlement": {"plan": entitlement.plan_id, "seats": entitlement.seats, "source": entitlement.source},
            "usage": await container.plans.usage(workspace_id),
        })

    class TokenLimitRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Tokens a month in every workspace; 0 means no limit; null returns to each plan's.
        tokens_per_month: int | None = Field(default=None, ge=0, le=10**12)

    def plan_summary(p: Any) -> dict:
        return {
            "id": p.id, "workspace_kinds": sorted(k.value for k in p.workspace_kinds),
            "min_seats": p.min_seats, "max_seats": p.max_seats, "engineer": p.engineer,
            "messages_per_month": p.messages_per_month,
            "tokens_per_user_per_month": p.tokens_per_user_per_month,
            "tool_daily_calls": dict(p.tool_daily_calls),
        }

    async def user_view(user_id: str) -> dict:
        plans = container.plans
        override = await plans.token_limits.get(user_id) if plans.token_limits is not None else None
        rows = []
        for workspace, membership in await container.tenancy.list_for(user_id):
            plan, seats = await plans.entitlement(workspace.id)
            stored = await plans.entitlements.get(workspace.id)
            allowed, source = await plans.token_allowance(workspace.id, user_id)
            used = (await plans.member_tokens(workspace.id, [user_id]))[user_id]
            rows.append({
                "workspace_id": workspace.id, "name": workspace.name, "kind": workspace.kind.value,
                "role": membership.role.value, "plan": plan.id, "seats": seats,
                "plan_source": stored.source if stored is not None else "default",
                "tokens_used": used, "tokens_allowed": allowed, "tokens_allowed_source": source,
            })
        return {
            "user_id": user_id,
            "token_limit": None if override is None else {
                "tokens_per_month": override.tokens_per_month,
                "updated_at": override.updated_at.isoformat(), "updated_by": override.updated_by,
            },
            "workspaces": rows,
            "plans": [plan_summary(p) for p in plans.catalogue.values()],
        }

    @router.get("/admin/users/{user_id}/plans")
    async def user_plans(user_id: str, caller=Depends(principal)) -> JSONResponse:
        """One person's workspaces with each one's plan, and their tokens this month in each."""
        require_super_admin(caller)
        return JSONResponse(content=await user_view(user_id))

    @router.put("/admin/users/{user_id}/token-limit", dependencies=idempotent)
    async def set_user_token_limit(user_id: str, payload: TokenLimitRequest, caller=Depends(principal)) -> JSONResponse:
        """Set one person's monthly tokens in every workspace they work in (0: no limit), or null to
        return to each plan's per-member allowance. Takes effect on their next turn. Audited."""
        require_super_admin(caller)
        await container.plans.set_token_limit(caller.email or str(caller.user_id), user_id, payload.tokens_per_month)
        return JSONResponse(content=await user_view(user_id))

    class ToolCapRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Calls per person per UTC day on this plan; 0 means no cap on this plan; null returns to the catalogue.
        calls: int | None = Field(default=None, ge=0, le=1_000_000)

    class ToolCapRow(BaseModel):
        plan: str
        tool: str
        #: The figure in force: the console's, else the catalogue's, else null. 0 means no cap on this plan.
        calls: int | None
        source: str
        catalogue_calls: int | None

    class ToolCapsView(BaseModel):
        tools: list[str]
        caps: list[ToolCapRow]
        operator_default: dict[str, int]

    async def tool_cap_view() -> dict:
        from ..domain.plans import PLAN_CAPPABLE_TOOLS

        return {
            "tools": list(PLAN_CAPPABLE_TOOLS),
            "caps": await container.plans.tool_cap_table(),
            # What applies to a tool no plan figure covers: the operator-wide default (read-only here).
            "operator_default": dict(container.settings.tools.daily_caps),
        }

    @router.get("/admin/plans/tool-caps", response_model=ToolCapsView)
    async def list_tool_caps(caller=Depends(principal)) -> dict:
        """Every plan x cappable tool with the daily per-person figure in force and where it came from
        (``console``, ``catalogue`` or ``none``)."""
        require_super_admin(caller)
        return await tool_cap_view()

    class PlanLimitsRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        messages_per_day: int = Field(ge=0, le=10_000_000)
        #: The most of a day one clock hour may use; 0 or 100 means no hourly limit.
        hour_share_percent: int = Field(ge=0, le=100)
        tokens_per_user_per_day: int = Field(ge=0, le=1_000_000_000_000)
        messages_per_month: int = Field(ge=0, le=10_000_000)
        tokens_per_user_per_month: int = Field(ge=0, le=1_000_000_000_000)
        #: Engineer tokens a month, apart from chat; 0: no limit; null: coding uses the chat tokens.
        #: Left out (an older console page): whatever is in force stays.
        coding_tokens_per_user_per_month: int | None = Field(default=None, ge=0, le=1_000_000_000_000)

    class PlanLimitFigures(BaseModel):
        messages_per_day: int
        hour_share_percent: int
        tokens_per_user_per_day: int
        messages_per_month: int
        tokens_per_user_per_month: int
        coding_tokens_per_user_per_month: int | None = None

    class PlanLimitRow(BaseModel):
        plan: str
        messages_pooled_per_seat: bool
        #: The figures in force: the console's if set, else the catalogue's.
        limits: PlanLimitFigures
        catalogue: PlanLimitFigures
        source: str
        updated_at: str | None
        updated_by: str | None

    class PlanLimitsView(BaseModel):
        plans: list[PlanLimitRow]
        #: The zone days refill in (``AURA_LIMITS_DAY_TZ``).
        day_tz: str

    async def limits_view() -> dict:
        return {"plans": await container.plans.limit_table(), "day_tz": container.plans.day_tz}

    @router.get("/admin/plans/limits", response_model=PlanLimitsView)
    async def list_plan_limits(caller=Depends(principal)) -> dict:
        """Every plan's daily, hourly and monthly limits in force, the catalogue's figures and where the
        figures come from (``console`` or ``catalogue``), plus the zone days refill in."""
        require_super_admin(caller)
        return await limits_view()

    @router.put("/admin/plans/{plan_id}/limits", dependencies=idempotent, response_model=PlanLimitsView)
    async def set_plan_limits(plan_id: str, payload: PlanLimitsRequest, caller=Depends(principal)) -> dict:
        """Set a plan's limits, effective on the next message (other gateway workers within seconds). Audited."""
        require_super_admin(caller)
        await container.plans.set_plan_limits(caller.email or str(caller.user_id), plan_id, payload.model_dump(exclude_unset=True))
        return await limits_view()

    @router.delete("/admin/plans/{plan_id}/limits", dependencies=idempotent, response_model=PlanLimitsView)
    async def reset_plan_limits(plan_id: str, caller=Depends(principal)) -> dict:
        """Return a plan to the catalogue's limits. Audited."""
        require_super_admin(caller)
        await container.plans.set_plan_limits(caller.email or str(caller.user_id), plan_id, None)
        return await limits_view()

    @router.put("/admin/plans/{plan_id}/tool-caps/{tool}", dependencies=idempotent, response_model=ToolCapsView)
    async def set_tool_cap(plan_id: str, tool: str, payload: ToolCapRequest, caller=Depends(principal)) -> dict:
        """Set a plan's per-person daily cap for one tool, effective on the next call (other gateway workers
        within seconds). 0 means no cap on that plan; null returns to the catalogue's figure. Audited."""
        require_super_admin(caller)
        await container.plans.set_tool_cap(caller.email or str(caller.user_id), plan_id, tool, payload.calls)
        return await tool_cap_view()

