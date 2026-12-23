"""Postgres company store (``aura_adaptation_companies``, ``aura_adaptation_company_members``).

Like the other Track AP stores it does **not** create its tables: Alembic migration ``0068`` owns
them (CB-20), and a missing table surfaces as ``DependencyUnavailableError`` naming the fix.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

from ..domain.companies import Company, CompanyMember, CompanyState
from ..domain.errors import NotFoundError
from .postgres_adaptation import _unavailable
from .postgres_store import PostgresPool

__all__ = ["PostgresCompanyStore"]


def _when(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()


def _company(row: Any) -> Company:
    return Company(id=row["id"], name=row["name"], state=CompanyState(row["state"]),
                   created_by=row["created_by"], created_at=_iso(row["created_at"]))


class PostgresCompanyStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, company: Company) -> None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO aura_adaptation_companies (id, name, state, created_by, created_at)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, state = EXCLUDED.state
                    """,
                    company.id, company.name, str(company.state), company.created_by, _when(company.created_at),
                )
        except Exception as exc:
            raise _unavailable("write the company", exc) from exc

    async def get(self, company_id: str) -> Company | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT id, name, state, created_by, created_at FROM aura_adaptation_companies WHERE id = $1",
                    company_id,
                )
        except Exception as exc:
            raise _unavailable("read the company", exc) from exc
        return _company(row) if row else None

    async def list(self) -> Sequence[Company]:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT id, name, state, created_by, created_at FROM aura_adaptation_companies ORDER BY id"
                )
        except Exception as exc:
            raise _unavailable("list companies", exc) from exc
        return [_company(row) for row in rows]

    async def add_member(self, member: CompanyMember) -> bool:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                if await conn.fetchval("SELECT 1 FROM aura_adaptation_companies WHERE id = $1", member.company_id) is None:
                    raise NotFoundError("unknown company", details={"company": member.company_id})
                status = await conn.execute(
                    """
                    INSERT INTO aura_adaptation_company_members (company_id, email, added_by, added_at)
                    VALUES ($1, $2, $3, $4) ON CONFLICT (company_id, email) DO NOTHING
                    """,
                    member.company_id, member.email, member.added_by, _when(member.added_at),
                )
        except NotFoundError:
            raise
        except Exception as exc:
            raise _unavailable("add the member", exc) from exc
        return status.endswith(" 1")

    async def remove_member(self, company_id: str, email: str) -> bool:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute(
                    "DELETE FROM aura_adaptation_company_members WHERE company_id = $1 AND email = $2",
                    company_id, email,
                )
        except Exception as exc:
            raise _unavailable("remove the member", exc) from exc
        return status.endswith(" 1")

    async def members(self, company_id: str) -> Sequence[CompanyMember]:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT company_id, email, added_by, added_at FROM aura_adaptation_company_members "
                    "WHERE company_id = $1 ORDER BY email",
                    company_id,
                )
        except Exception as exc:
            raise _unavailable("list the members", exc) from exc
        return [CompanyMember(company_id=r["company_id"], email=r["email"], added_by=r["added_by"],
                              added_at=_iso(r["added_at"])) for r in rows]

    async def is_member(self, company_id: str, email: str) -> bool:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                found = await conn.fetchval(
                    "SELECT 1 FROM aura_adaptation_company_members WHERE company_id = $1 AND email = $2",
                    company_id, email,
                )
        except Exception as exc:
            raise _unavailable("check the membership", exc) from exc
        return found is not None
