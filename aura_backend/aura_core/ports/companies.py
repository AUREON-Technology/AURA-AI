"""Port for companies and their members (ADR-019 amended, Track AP).

Stdlib only (ADR-001), async throughout. Adapters: ``adapters/memory_companies.py`` (the real
substrate for the default test run) and ``adapters/postgres_companies.py``.
"""

from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from ..domain.companies import Company, CompanyMember

__all__ = ["CompanyStore"]


@runtime_checkable
class CompanyStore(Protocol):
    """Companies and who may use them. Holds no secrets."""

    async def put(self, company: Company) -> None:
        """Create or update (by ``id``). Members are untouched."""
        ...

    async def get(self, company_id: str) -> Company | None: ...

    async def list(self) -> Sequence[Company]:
        """Every company, ordered by id."""
        ...

    async def add_member(self, member: CompanyMember) -> bool:
        """Add one member; ``False`` when that email was already a member (nothing changes)."""
        ...

    async def remove_member(self, company_id: str, email: str) -> bool:
        """Remove one member; ``False`` when that email was not a member."""
        ...

    async def members(self, company_id: str) -> Sequence[CompanyMember]:
        """A company's members, ordered by email."""
        ...

    async def is_member(self, company_id: str, email: str) -> bool: ...
