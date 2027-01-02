"""In-memory company store: the real substrate for the default test run (no infrastructure)."""

from __future__ import annotations

from dataclasses import replace
from typing import Sequence

from ..domain.companies import Company, CompanyMember, TeamAccess
from ..domain.errors import ConflictError, NotFoundError

__all__ = ["InMemoryCompanyStore"]


class InMemoryCompanyStore:
    def __init__(self) -> None:
        self._companies: dict[str, Company] = {}
        self._members: dict[str, dict[str, CompanyMember]] = {}

    async def put(self, company: Company) -> None:
        stored = self._companies.get(company.id)
        if stored is not None:
            company = replace(company, workspace_id=stored.workspace_id, team_access=stored.team_access)
        self._companies[company.id] = company
        self._members.setdefault(company.id, {})

    async def set_team(self, company_id: str, workspace_id: str | None, access: TeamAccess) -> None:
        stored = self._companies.get(company_id)
        if stored is None:
            raise NotFoundError("unknown company", details={"company": company_id})
        if workspace_id is not None:
            other = await self.for_workspace(workspace_id)
            if other is not None and other.id != company_id:
                raise ConflictError("this team already has a connected system", details={"company": other.id})
        self._companies[company_id] = replace(stored, workspace_id=workspace_id, team_access=access)

    async def for_workspace(self, workspace_id: str) -> Company | None:
        return next((c for c in self._companies.values() if c.workspace_id == workspace_id), None)

    async def get(self, company_id: str) -> Company | None:
        return self._companies.get(company_id)

    async def list(self) -> Sequence[Company]:
        return [self._companies[key] for key in sorted(self._companies)]

    async def add_member(self, member: CompanyMember) -> bool:
        group = self._members.get(member.company_id)
        if group is None:
            raise NotFoundError("unknown company", details={"company": member.company_id})
        if member.email in group:
            return False
        group[member.email] = member
        return True

    async def remove_member(self, company_id: str, email: str) -> bool:
        return self._members.get(company_id, {}).pop(email, None) is not None

    async def members(self, company_id: str) -> Sequence[CompanyMember]:
        group = self._members.get(company_id, {})
        return [group[key] for key in sorted(group)]

    async def is_member(self, company_id: str, email: str) -> bool:
        return email in self._members.get(company_id, {})
