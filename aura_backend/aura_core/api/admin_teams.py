"""The console's Companies page: every team, and the connected system attached to it (ADR-094).

    GET    /admin/teams                               every team: plan, people, usage, connected system
    GET    /admin/teams/{workspace_id}                one team and its members
    GET    /admin/companies/{slug}/team/preview       who would keep, lose and gain access
    PUT    /admin/companies/{slug}/team               attach to a team, or change who in it may use it
    DELETE /admin/companies/{slug}/team               detach: back to the company's own email list

Super Admin only. Counts and states, never content: no route here returns a document, a chat or a row
of a connected system. None needs billing to be on. A new team for a customer is made by
``POST /admin/teams`` in ``api/admin_platform.py``, where accounts are looked up by email.

A change carries back the ``seen`` value of the preview the operator was shown. When the people have
moved since, it is refused with 409 (``details.reason`` ``people_changed``) and nothing changes.
"""

# No `from __future__ import annotations`: the request models are defined inside the register
# function, and FastAPI must resolve their annotations at decoration time (as in v3.py).
from typing import Any, Callable, Literal

from ..domain.companies import AccessChange, AccessPerson, Company, TeamAccess
from ..domain.errors import FeatureDisabledError, NotFoundError
from ..domain.tenancy import TeamSummary, WorkspaceKind, WorkspaceRole

__all__ = ["register_team_ops"]


def _system(company: Company | None) -> dict[str, Any] | None:
    if company is None:
        return None
    return {"slug": company.id, "name": company.name, "state": str(company.state), "access": str(company.team_access)}


def _person(person: AccessPerson) -> dict[str, Any]:
    return {"email": person.email, "role": person.role.value if person.role else None}


def register_team_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    require_super_admin: Callable,
    Depends: Any,
    JSONResponse: Any,
    Query: Any,
    idempotent: Any = (),
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class TeamSystem(BaseModel):
        slug: str
        name: str
        state: str
        #: ``admins`` (the team's Owner and Admins) or ``everyone``.
        access: str

    class TeamRow(BaseModel):
        workspace_id: str
        name: str
        created_at: str
        owner_email: str | None
        plan: str
        members: int
        seat_limit: int
        #: More members than the plan has seats: the team may be read and runs nothing until that changes.
        over_seats: bool
        #: This month's messages. Null on a plan that does not pool them per seat (Free): there each
        #: person's messages count on their own allowance, not on the team.
        messages_used: int | None
        messages_allowed: int | None
        #: The subscription's state (``active``, ``past_due``, ...); null for a team nobody has paid for.
        subscription: str | None
        #: The connected system attached to this team, or null.
        system: TeamSystem | None

    class TeamsReply(BaseModel):
        teams: list[TeamRow]
        #: Pass as ``after`` for the next page; null on the last one.
        next: str | None

    class TeamMember(BaseModel):
        user_id: str
        email: str | None
        role: str
        joined_at: str
        #: Whether their role may use the connected system; null when the team has none.
        may_use_system: bool | None

    class TeamPlan(BaseModel):
        id: str
        workspace_kinds: list[str]
        min_seats: int
        max_seats: int
        #: Each person's monthly tokens; 0 for no limit.
        tokens_per_user_per_month: int

    class TeamReply(BaseModel):
        team: TeamRow
        members: list[TeamMember]
        seats: int
        storage_used: int
        storage_allowed: int
        #: The plans a team may hold, for "change plan" (``PUT /admin/workspaces/{id}/plan``).
        plans: list[TeamPlan]

    class PersonView(BaseModel):
        #: Null for a team member who joined before memberships recorded an address.
        email: str | None
        #: Their role in the team; null for someone who is only on the company's email list.
        role: str | None

    class AccessChangeReply(BaseModel):
        company: str
        workspace_id: str | None
        access: str
        keeps: list[PersonView]
        loses: list[PersonView]
        gains: list[PersonView]
        #: Whether the operator asking may use the company now, and after the change.
        you_before: bool
        you_after: bool
        #: Send this back with the change.
        seen: str

    class TeamChange(BaseModel):
        model_config = ConfigDict(extra="forbid")

        workspace_id: str = Field(min_length=1, max_length=64)
        access: Literal["admins", "everyone"] = "admins"
        seen: str = Field(min_length=1, max_length=64)

    class TeamChangeReply(BaseModel):
        company: str
        workspace_id: str | None
        access: str

    def companies() -> Any:
        registry = getattr(container, "companies", None)
        if registry is None:
            raise FeatureDisabledError(
                "the adaptation layer is disabled on this install (AURA_ADAPTATION_ENABLED)", feature="adaptation")
        return registry

    async def attached(workspace_id: str) -> Company | None:
        registry = getattr(container, "companies", None)
        return await registry.for_team(workspace_id) if registry is not None else None

    async def row(summary: TeamSummary, system: Company | None, usage: dict[str, Any]) -> dict[str, Any]:
        workspace = summary.workspace
        pooled = container.plans.catalogue[usage["plan"]].messages_pooled_per_seat
        billing = getattr(container, "billing", None)
        subscription = await billing.subscriptions.get(workspace.id) if billing is not None else None
        return {
            "workspace_id": workspace.id, "name": workspace.name, "created_at": workspace.created_at.isoformat(),
            "owner_email": summary.owner_email, "plan": usage["plan"], "members": summary.members,
            "seat_limit": usage["seat_limit"], "over_seats": "seats" in usage["over_limits"],
            "messages_used": usage["messages_used"] if pooled else None,
            "messages_allowed": usage["messages_allowed"] if pooled else None,
            "subscription": subscription.status.value if subscription is not None else None,
            "system": _system(system),
        }

    @router.get("/admin/teams", response_model=TeamsReply)
    async def list_teams(
        caller=Depends(principal),
        limit: int = Query(default=25, ge=1, le=100),
        after: str | None = Query(default=None, max_length=64),
        search: str = Query(default="", max_length=200),
    ) -> JSONResponse:
        """Every team, newest first. ``search`` matches part of its name or of its Owner's email."""
        require_super_admin(caller)
        page = await container.tenancy.store.list_teams(limit, after, search)
        teams = [await row(s, await attached(s.workspace.id), await container.plans.usage(s.workspace.id)) for s in page]
        return JSONResponse(content={"teams": teams, "next": page[-1].workspace.id if len(page) == limit else None})

    @router.get("/admin/teams/{workspace_id}", response_model=TeamReply)
    async def get_team(workspace_id: str, caller=Depends(principal)) -> JSONResponse:
        """One team, the people in it and its usage this month."""
        require_super_admin(caller)
        store = container.tenancy.store
        workspace = await store.get_workspace(workspace_id)
        if workspace is None or workspace.kind is not WorkspaceKind.TEAM:
            raise NotFoundError("team not found", details={"workspace_id": workspace_id})
        members = await store.list_members(workspace_id)
        owner = next((m.email for m in members if m.role is WorkspaceRole.OWNER), None)
        system, usage = await attached(workspace_id), await container.plans.usage(workspace_id)
        return JSONResponse(content={
            "team": await row(TeamSummary(workspace, owner, len(members)), system, usage),
            "members": [
                {"user_id": m.user_id, "email": m.email, "role": m.role.value, "joined_at": m.joined_at.isoformat(),
                 "may_use_system": system.team_access.allows(m.role) if system is not None else None}
                for m in members
            ],
            "seats": usage["seats"],
            "storage_used": usage["storage_used"], "storage_allowed": usage["storage_allowed"],
            "plans": [{"id": p.id, "workspace_kinds": sorted(k.value for k in p.workspace_kinds),
                       "min_seats": p.min_seats, "max_seats": p.max_seats,
                       "tokens_per_user_per_month": p.tokens_per_user_per_month}
                      for p in container.plans.catalogue.values() if WorkspaceKind.TEAM in p.workspace_kinds],
        })

    async def change_view(change: AccessChange, caller: Any) -> dict[str, Any]:
        company = await companies().get(change.company_id)
        me = caller.user_id.value

        async def may(workspace_id: str | None, access: TeamAccess) -> bool:
            if workspace_id is None:
                return True  # a company with no team opens to every Super Admin, which the caller is
            mine = await container.tenancy.store.get_membership(workspace_id, me)
            return mine is not None and access.allows(mine.role)

        return {
            "company": change.company_id, "workspace_id": change.workspace_id, "access": str(change.access),
            "keeps": [_person(p) for p in change.keeps], "loses": [_person(p) for p in change.loses],
            "gains": [_person(p) for p in change.gains],
            "you_before": await may(company.workspace_id, company.team_access),
            "you_after": await may(change.workspace_id, change.access),
            "seen": change.digest,
        }

    def actor(caller: Any) -> str:
        return caller.email or caller.user_id.value

    @router.get("/admin/companies/{slug}/team/preview", response_model=AccessChangeReply)
    async def preview_team(
        slug: str, caller=Depends(principal),
        workspace_id: str | None = Query(default=None, max_length=64),
        access: Literal["admins", "everyone"] = Query(default="admins"),
    ) -> JSONResponse:
        """Who would keep, lose and gain the company. Without ``workspace_id``: if it were detached.
        Changes nothing."""
        require_super_admin(caller)
        change = await companies().preview_team(slug, workspace_id, TeamAccess(access))
        return JSONResponse(content=await change_view(change, caller))

    @router.put("/admin/companies/{slug}/team", dependencies=list(idempotent), response_model=TeamChangeReply)
    async def set_team(slug: str, payload: TeamChange, caller=Depends(principal)) -> JSONResponse:
        """Attach the company to a team, or change who in its team may use it. From the next request on
        the team decides who gets in, and the company's email list, which stays stored, does not."""
        require_super_admin(caller)
        company = await companies().set_team(slug, payload.workspace_id, TeamAccess(payload.access),
                                             seen=payload.seen, by=actor(caller))
        return JSONResponse(content={"company": company.id, "workspace_id": company.workspace_id,
                                     "access": str(company.team_access)})

    @router.delete("/admin/companies/{slug}/team", response_model=TeamChangeReply)
    async def clear_team(slug: str, caller=Depends(principal),
                         seen: str = Query(min_length=1, max_length=64)) -> JSONResponse:
        """Detach the company: its own email list, and any Super Admin, open it again."""
        require_super_admin(caller)
        company = await companies().set_team(slug, None, seen=seen, by=actor(caller))
        return JSONResponse(content={"company": company.id, "workspace_id": None, "access": str(company.team_access)})
