"""Super Admin routes for companies and their members (ADR-019 amended, Track AP).

A company is a named blueprint project. These routes create and switch off companies and manage who
may use each one; the company's own connectors, twin and blueprints are managed under
``/api/v3/admin/blueprint/<company>/...`` (``admin_adaptation.py``).

Every route needs the Super Admin role. A company attached to a team (ADR-094, ``admin_teams.py``)
takes its people from the team, and its member list here is kept but counts for nothing until it is
detached. For any other company a member is a verified email: adding one grants nothing by
itself -- the person must sign in, and the company routes then match their *verified* address
(``CompanyRegistry.access``).
"""

# No `from __future__ import annotations`: the request models are defined inside the register
# function, and FastAPI must resolve their annotations at decoration time (as in v3.py).
from typing import Any, Callable, Literal

from ..domain.companies import Company, CompanyMember, company_capability
from ..domain.errors import FeatureDisabledError, ValidationError

__all__ = ["register_company_ops"]


def _company(company: Company, blueprint: dict[str, Any] | None = None, *, team_name: str | None = None,
             email_list: int | None = None) -> dict[str, Any]:
    return {
        "id": company.id,
        "slug": company.id,
        "name": company.name,
        "state": str(company.state),
        "capability": company_capability(company.id),
        "created_by": company.created_by,
        "created_at": company.created_at,
        # The team it belongs to and who in it may use it (ADR-094); ``None`` while it keeps its own list.
        "workspace_id": company.workspace_id,
        "team_access": str(company.team_access) if company.workspace_id is not None else None,
        # The list and one company only: the team's name (``None`` beside a ``workspace_id`` means the
        # team was deleted), and how many addresses its own list holds.
        "team_name": team_name,
        "email_list": email_list,
        # What this process serves for the company: ``state`` (active, core_only, degraded,
        # disabled), and ``version`` and ``digest`` when active. ``None`` until it is first used.
        "blueprint": blueprint,
    }


def _member(member: CompanyMember) -> dict[str, Any]:
    return {"company": member.company_id, "email": member.email, "added_by": member.added_by,
            "added_at": member.added_at}


def register_company_ops(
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

    class CreateCompany(BaseModel):
        model_config = ConfigDict(extra="forbid")

        slug: str = Field(min_length=1, max_length=32)
        name: str = Field(min_length=1, max_length=120)

    class UpdateCompany(BaseModel):
        model_config = ConfigDict(extra="forbid")

        name: str | None = Field(default=None, min_length=1, max_length=120)
        #: ``false`` switches the company off (its routes answer 404 and its agents leave the
        #: registry); ``true`` switches it back on. Nothing is deleted.
        enabled: bool | None = None
        #: The same switch by name: ``disabled`` is ``enabled: false``, ``active`` is ``enabled: true``.
        #: Sending both is fine when they agree.
        state: Literal["active", "disabled"] | None = None

    class CompanyView(BaseModel):
        id: str
        slug: str
        name: str
        state: str
        capability: str
        created_by: str
        created_at: str
        workspace_id: str | None = None
        team_access: str | None = None
        team_name: str | None = None
        email_list: int | None = None
        blueprint: dict[str, Any] | None = None

    class CompanyReply(BaseModel):
        company: CompanyView

    class CompaniesReply(BaseModel):
        companies: list[CompanyView]
        default: str

    class MemberView(BaseModel):
        company: str
        email: str
        added_by: str
        added_at: str

    class MembersReply(BaseModel):
        members: list[MemberView]

    class MemberAddedReply(BaseModel):
        member: MemberView
        added: bool

    class MemberRemovedReply(BaseModel):
        removed: bool

    class CompanyApprovalsReply(BaseModel):
        approvals: list[dict[str, Any]]

    async def people(company: Company) -> dict[str, Any]:
        """Where a company's people come from: its team's name, and the size of its own email list."""
        team = await container.tenancy.store.get_workspace(company.workspace_id) if company.workspace_id else None
        return {"team_name": team.name if team is not None else None,
                "email_list": len(await companies().members(company.id))}

    def companies() -> Any:
        registry = getattr(container, "companies", None)
        if registry is None:
            raise FeatureDisabledError(
                "the adaptation layer is disabled on this install (AURA_ADAPTATION_ENABLED)",
                feature="adaptation",
            )
        return registry

    def actor(caller: Any) -> str:
        return caller.email or caller.user_id.value

    @router.get("/admin/companies", response_model=CompaniesReply)
    async def list_companies(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        registry = companies()
        statuses = await container.runtimes.statuses()
        return JSONResponse(content={
            "companies": [_company(c, statuses.get(c.id), **await people(c)) for c in await registry.list()],
            "default": await container.runtimes.default_id(),
        })

    @router.post("/admin/companies", status_code=201, dependencies=list(idempotent), response_model=CompanyReply)
    async def create_company(payload: CreateCompany, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        company = await companies().create(payload.slug, payload.name, by=actor(caller))
        return JSONResponse(status_code=201, content={"company": _company(company)})

    @router.get("/admin/companies/{slug}", response_model=CompanyReply)
    async def get_company(slug: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        company = await companies().get(slug)
        status = (await container.runtimes.statuses()).get(company.id)
        return JSONResponse(content={"company": _company(company, status, **await people(company))})

    @router.patch("/admin/companies/{slug}", dependencies=list(idempotent), response_model=CompanyReply)
    async def update_company(slug: str, payload: UpdateCompany, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        registry = companies()
        company = await registry.get(slug)
        enabled = payload.enabled
        if payload.state is not None:
            by_state = payload.state == "active"
            if enabled is not None and enabled != by_state:
                raise ValidationError("enabled and state disagree", details={"fields": ["enabled", "state"]})
            enabled = by_state
        if payload.name is not None:
            company = await registry.rename(slug, payload.name, by=actor(caller))
        if enabled is not None:
            company = await registry.set_enabled(slug, enabled, by=actor(caller))
            # This worker follows at once; the others at their next sync (``ProjectRuntimes.sync``).
            runtime = container.runtimes.current(slug)
            if runtime is not None:
                await (runtime.deployment.sync() if enabled else runtime.deployment.unload())
        return JSONResponse(content={"company": _company(company)})

    @router.get("/admin/companies/{slug}/members", response_model=MembersReply)
    async def list_members(slug: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"members": [_member(m) for m in await companies().members(slug)]})

    @router.put("/admin/companies/{slug}/members/{email}", dependencies=list(idempotent), response_model=MemberAddedReply)
    async def add_member(slug: str, email: str, caller=Depends(principal)) -> JSONResponse:
        """Add a member by email. Idempotent: adding someone who already is one answers 200. 409 for a
        company attached to a team: its people are the team's, and are invited there."""
        require_super_admin(caller)
        member, added = await companies().add_member(slug, email, by=actor(caller))
        return JSONResponse(status_code=201 if added else 200, content={"member": _member(member), "added": added})

    @router.delete("/admin/companies/{slug}/members/{email}", response_model=MemberRemovedReply)
    async def remove_member(slug: str, email: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"removed": await companies().remove_member(slug, email, by=actor(caller))})

    @router.get("/admin/blueprint/{company}/approvals", response_model=CompanyApprovalsReply)
    async def list_company_approvals(
        company: str,
        caller=Depends(principal),
        status: str | None = Query(default=None),
        kind: str | None = Query(default=None),
    ) -> JSONResponse:
        """The approvals raised for one company: its connector registrations and blueprint
        deployments. Deciding one goes through ``POST /admin/approvals/{id}/decide``, unchanged."""
        from ..learning.approval import ApprovalKind, ApprovalStatus

        require_super_admin(caller)
        await companies().get(company)
        status_enum = ApprovalStatus(status) if status else None
        kind_enum = ApprovalKind(kind) if kind else None
        rows = await container.approvals._store.list(status=status_enum, kind=kind_enum, limit=500)
        # Approvals raised before companies existed carry no project and belong to the legacy one.
        own = [row for row in rows if row.payload.get("project_id", "p0") == company]
        return JSONResponse(content={"approvals": [row.as_dict() for row in own]})
