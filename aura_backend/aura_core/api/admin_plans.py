"""SuperAdmin: set a workspace's plan by hand (SaaS P1-C, spec 5.4), and one person's tokens.

Until billing (Plan D) sets plans from subscriptions, this is how a customer gets Pro or Team:
the operator records it, the change is audited (``plan.set``), and it takes effect on the
workspace's next request. Billing will overwrite a ``manual`` entitlement with a ``subscription``
one.

The console's Users page finds a person by email (``GET /admin/users/lookup``, api/admin_platform.py)
and then uses the routes below with their account subject:

    GET /admin/users/{user_id}/plans        their workspaces, each one's plan and their tokens there
    PUT /admin/users/{user_id}/token-limit  their monthly tokens in every workspace (null: the plan's)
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
