"""The company registry: create, switch off and give people access to a company (ADR-019 amended).

A company is a named blueprint project (``domain/companies.py``). This service owns what an operator
decides about one: whether it serves, which team it belongs to (ADR-094) and, while it belongs to
none, who is on its email list. Every change is audited, and none of it needs a restart: the company
routes read this store on every request.

**Attached to a team**, a company's people are the team's: membership and role are read from the team on
every request, its old email list stays stored and counts for nothing, and a platform role opens
nothing, a Super Admin's included (owner decision, 2027-01-01). **Not attached**, everything is as it
was before teams came in.

Access (:meth:`CompanyRegistry.access`) is the single gate for ``/api/v3/blueprint/<company>/...``.
It answers every refusal -- unknown company, switched off, not a member, a role that may not use it, an
unverified email -- the same way, ``NotFoundError``, so the route never tells a caller whether a company they are not in
exists.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Sequence

from ..domain.companies import (
    LEGACY_PROJECT_ID,
    AccessChange,
    AccessPerson,
    Company,
    CompanyMember,
    CompanyState,
    TeamAccess,
    company_tag,
    normalize_email,
    validate_company_id,
)
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.tenancy import Workspace, WorkspaceContext, WorkspaceKind
from ..observability.logging import get_logger
from ..ports.companies import CompanyStore
from ..ports.runtime import AuditEvent, Clock

__all__ = ["CompanyAccess", "CompanyRegistry"]

logger = get_logger("adaptation.companies")


@dataclass(frozen=True, slots=True)
class CompanyAccess:
    """A caller let in to a company. ``workspace`` is the team the request then acts in: its documents,
    its plan, and never the person's private memory. ``None`` for a company that belongs to no team."""

    company: Company
    workspace: WorkspaceContext | None = None


class CompanyRegistry:
    def __init__(self, *, store: CompanyStore, clock: Clock, audit: Any = None, teams: Any = None) -> None:
        self._store = store
        self._clock = clock
        self._audit = audit
        #: The team store (``ports/tenancy.TenancyStore``). Without one no company can be attached, and
        #: a company that says it is attached opens to nobody.
        self._teams = teams

    # ---------------------------------------------------------------------------------- reads

    async def find(self, company_id: str) -> Company | None:
        """The company, or ``None``. The pre-companies project ``p0`` is always answerable: an
        install that never created a company keeps serving it exactly as before."""
        found = await self._store.get(company_id)
        if found is None and company_id == LEGACY_PROJECT_ID:
            return Company(id=LEGACY_PROJECT_ID, name="Connected system", state=CompanyState.LEGACY,
                           created_by="system", created_at="1970-01-01T00:00:00+00:00")
        return found

    async def get(self, company_id: str) -> Company:
        found = await self.find(company_id)
        if found is None:
            raise NotFoundError("company not found", details={"company": company_id})
        return found

    async def list(self) -> Sequence[Company]:
        return await self._store.list()

    async def members(self, company_id: str) -> Sequence[CompanyMember]:
        await self.get(company_id)
        return await self._store.members(company_id)

    # --------------------------------------------------------------------------------- access

    async def access(self, company_id: str, *, email: str, email_verified: bool, super_admin: bool,
                     user_id: str = "") -> CompanyAccess:
        """The company, if this caller may use it; ``NotFoundError`` for every other outcome.

        A company attached to a team opens to that team's members whose role it allows, and to nobody
        else. One that is not attached opens to a Super Admin and to a *verified* email that is on its
        list (the same rule that guards the email role lists: an unverified address proves nothing)."""
        company = await self.find(company_id)
        if company is None or not company.serves:
            raise NotFoundError("company not found")
        if company.workspace_id is not None:
            membership = (await self._teams.get_membership(company.workspace_id, user_id)
                          if self._teams is not None and user_id else None)
            if membership is None or not company.team_access.allows(membership.role):
                raise NotFoundError("company not found")
            return CompanyAccess(company, WorkspaceContext(
                workspace_id=company.workspace_id, kind=WorkspaceKind.TEAM, role=membership.role))
        if super_admin:
            return CompanyAccess(company)
        if email_verified and email:
            try:
                address = normalize_email(email)
            except ValidationError:
                raise NotFoundError("company not found") from None
            if await self._store.is_member(company.id, address):
                return CompanyAccess(company)
        raise NotFoundError("company not found")

    # ----------------------------------------------------------------------------------- teams

    async def for_team(self, workspace_id: str) -> Company | None:
        """The company attached to a team, if any."""
        return await self._store.for_workspace(workspace_id)

    async def preview_team(self, company_id: str, workspace_id: str | None,
                           access: TeamAccess = TeamAccess.ADMINS) -> AccessChange:
        """Who would keep, lose and gain the company if it were attached to ``workspace_id`` with
        ``access`` (``None``: detached, back to its email list). Changes nothing."""
        company = await self.get(company_id)
        if workspace_id is not None:
            if company.id == LEGACY_PROJECT_ID:
                raise ValidationError("the original connected system cannot belong to a team",
                                      details={"company": company.id})
            await self._require_team(workspace_id)
            other = await self._store.for_workspace(workspace_id)
            if other is not None and other.id != company.id:
                raise ConflictError("this team already has a connected system", details={"company": other.id})
        else:
            access = TeamAccess.ADMINS
        before = await self._people(company.id, company.workspace_id, company.team_access)
        after = await self._people(company.id, workspace_id, access)
        keeps = tuple(p for p in after if any(_same(p, q) for q in before))
        return AccessChange(
            company_id=company.id, workspace_id=workspace_id, access=access, keeps=keeps,
            loses=tuple(q for q in before if not any(_same(p, q) for p in after)),
            gains=tuple(p for p in after if p not in keeps),
        )

    async def set_team(self, company_id: str, workspace_id: str | None, access: TeamAccess = TeamAccess.ADMINS, *,
                       seen: str, by: str) -> Company:
        """Attach the company to a team, change who in it may use the company, or detach it.

        ``seen`` is the :attr:`AccessChange.digest` of the preview the operator was shown. When the
        people have changed since, nothing happens and the caller is told to look again."""
        change = await self.preview_team(company_id, workspace_id, access)
        if change.digest != seen:
            raise ConflictError("who can use this company changed since you looked; look again",
                                details={"reason": "people_changed", "company": company_id})
        await self._store.set_team(company_id, workspace_id, change.access)
        company = await self.get(company_id)
        await self._record("team_attach" if workspace_id is not None else "team_detach", by, company, "ok", {
            "workspace_id": workspace_id, "access": str(change.access),
            "keeps": len(change.keeps), "loses": len(change.loses), "gains": len(change.gains),
        })
        return company

    async def team_deleting(self, workspace_id: str, by: str) -> None:
        """A team is about to be deleted: switch its company off. The company keeps the team's id, which
        then opens it to nobody, so its old email list does not come back by itself. An operator gives it
        another team or detaches it."""
        company = await self._store.for_workspace(workspace_id)
        if company is not None and company.serves:
            await self.set_enabled(company.id, False, by=by)

    async def _require_team(self, workspace_id: str) -> Workspace:
        found = await self._teams.get_workspace(workspace_id) if self._teams is not None else None
        if found is None or found.kind is not WorkspaceKind.TEAM:
            raise NotFoundError("team not found", details={"workspace_id": workspace_id})
        return found

    async def _people(self, company_id: str, workspace_id: str | None, access: TeamAccess) -> tuple[AccessPerson, ...]:
        if workspace_id is None:
            return tuple(AccessPerson(email=m.email) for m in await self._store.members(company_id))
        members = await self._teams.list_members(workspace_id) if self._teams is not None else []
        return tuple(AccessPerson(email=m.email.lower() if m.email else None, role=m.role, user_id=m.user_id)
                     for m in members if access.allows(m.role))

    # ---------------------------------------------------------------------------- operator ops

    async def create(self, company_id: str, name: str, *, by: str) -> Company:
        """A new, serving company. Its tag must not collide with another company's: the tag is a
        short hash, so a clash is possible in principle and is refused here, not discovered as two
        tools sharing a name."""
        company_id = validate_company_id(company_id)
        if company_id == LEGACY_PROJECT_ID:
            raise ValidationError("that company name is reserved", details={"field": "company"})
        if await self._store.get(company_id) is not None:
            raise ConflictError("a company with that name already exists", details={"company": company_id})
        tag = company_tag(company_id)
        for other in await self._store.list():
            if other.tag == tag:
                raise ConflictError("that company name collides with another company's tag; pick another",
                                    details={"company": company_id})
        company = Company(id=company_id, name=name.strip(), state=CompanyState.ACTIVE, created_by=by,
                          created_at=self._clock.now().isoformat())
        await self._store.put(company)
        await self._record("create", by, company, "ok")
        return company

    async def rename(self, company_id: str, name: str, *, by: str) -> Company:
        company = replace(await self.get(company_id), name=name.strip())
        await self._store.put(company)
        await self._record("rename", by, company, "ok")
        return company

    async def set_enabled(self, company_id: str, enabled: bool, *, by: str) -> Company:
        """Switch a company off (its routes answer 404, its agents leave the registry) or back on.
        Nothing is deleted."""
        current = await self.get(company_id)
        if enabled:
            target = CompanyState.LEGACY if current.id == LEGACY_PROJECT_ID else CompanyState.ACTIVE
        else:
            target = CompanyState.DISABLED
        company = replace(current, state=target)
        # The legacy project may not be stored yet (an install that never created a company).
        await self._store.put(company)
        await self._record("enable" if enabled else "disable", by, company, "ok")
        return company

    async def add_member(self, company_id: str, email: str, *, by: str) -> tuple[CompanyMember, bool]:
        """Add one member by email. ``(member, False)`` when they already were: no duplicate, no error."""
        company = await self.get(company_id)
        if company.workspace_id is not None:
            raise ConflictError("this company's people are its team's; invite them to the team",
                                details={"reason": "attached_to_team", "workspace_id": company.workspace_id})
        if company.id == LEGACY_PROJECT_ID and await self._store.get(company.id) is None:
            await self._store.put(company)
        member = CompanyMember(company_id=company.id, email=normalize_email(email), added_by=by,
                               added_at=self._clock.now().isoformat())
        added = await self._store.add_member(member)
        await self._record("member_add", by, company, "ok" if added else "already_member",
                           {"member": member.email})
        return member, added

    async def remove_member(self, company_id: str, email: str, *, by: str) -> bool:
        company = await self.get(company_id)
        address = normalize_email(email)
        removed = await self._store.remove_member(company.id, address)
        await self._record("member_remove", by, company, "ok" if removed else "not_a_member", {"member": address})
        return removed

    async def _record(self, action: str, actor: str, company: Company, outcome: str,
                      detail: dict[str, Any] | None = None) -> None:
        if self._audit is None:
            return
        try:
            await self._audit.record(AuditEvent(
                action=f"adaptation.company.{action}", actor=actor, resource=f"company:{company.id}",
                outcome=outcome, detail=detail or {},
            ))
        except Exception:  # pragma: no cover - defensive, same as the other Track AP services
            logger.debug("company audit write failed", exc_info=True)


def _same(a: AccessPerson, b: AccessPerson) -> bool:
    """One person in two lists: the same account, or the same address where one list has only that."""
    if a.user_id is not None and b.user_id is not None:
        return a.user_id == b.user_id
    return a.email is not None and a.email == b.email
