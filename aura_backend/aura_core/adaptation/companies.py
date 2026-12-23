"""The company registry: create, switch off and give people access to a company (ADR-019 amended).

A company is a named blueprint project (``domain/companies.py``). This service owns the two things
an operator decides about one: whether it serves, and who is a member. Every change is audited,
and none of it needs a restart: the company routes read this store on every request.

Access (:meth:`CompanyRegistry.access`) is the single gate for ``/api/v3/blueprint/<company>/...``.
It answers every refusal -- unknown company, switched off, not a member, an unverified email -- the
same way, ``NotFoundError``, so the route never tells a caller whether a company they are not in
exists.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Sequence

from ..domain.companies import (
    LEGACY_PROJECT_ID,
    Company,
    CompanyMember,
    CompanyState,
    company_tag,
    normalize_email,
    validate_company_id,
)
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..observability.logging import get_logger
from ..ports.companies import CompanyStore
from ..ports.runtime import AuditEvent, Clock

__all__ = ["CompanyRegistry"]

logger = get_logger("adaptation.companies")


class CompanyRegistry:
    def __init__(self, *, store: CompanyStore, clock: Clock, audit: Any = None) -> None:
        self._store = store
        self._clock = clock
        self._audit = audit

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

    async def access(self, company_id: str, *, email: str, email_verified: bool, super_admin: bool) -> Company:
        """The company, if this caller may use it; ``NotFoundError`` for every other outcome.

        A Super Admin may use any serving company. Anyone else must have a *verified* email that is
        on the member list (the same rule that guards the email role lists: an unverified address
        proves nothing)."""
        company = await self.find(company_id)
        if company is None or not company.serves:
            raise NotFoundError("company not found")
        if super_admin:
            return company
        if email_verified and email:
            try:
                address = normalize_email(email)
            except ValidationError:
                raise NotFoundError("company not found") from None
            if await self._store.is_member(company.id, address):
                return company
        raise NotFoundError("company not found")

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
