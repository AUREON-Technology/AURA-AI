"""Postgres company store (``aura_adaptation_companies``, ``aura_adaptation_company_members``).

Like the other Track AP stores it does **not** create its tables: Alembic migrations ``0068`` and
``0075`` own them (CB-20), and a missing table surfaces as ``DependencyUnavailableError`` naming the fix.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

from ..domain.companies import Company, CompanyMember, CompanyState, TeamAccess
from ..domain.errors import ConflictError, NotFoundError
from .postgres_adaptation import _unavailable
from .postgres_store import PostgresPool

__all__ = ["PostgresCompanyStore"]

_COMPANY = "id, name, state, created_by, created_at, workspace_id, team_access"


def _when(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()


def _company(row: Any) -> Company:
    return Company(id=row["id"], name=row["name"], state=CompanyState(row["state"]),
                   created_by=row["created_by"], created_at=_iso(row["created_at"]),
                   workspace_id=row["workspace_id"], team_access=TeamAccess(row["team_access"]))


class PostgresCompanyStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, company: Company) -> None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    f"""
                    INSERT INTO aura_adaptation_companies ({_COMPANY})
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, state = EXCLUDED.state
                    """,
                    company.id, company.name, str(company.state), company.created_by, _when(company.created_at),
                    company.workspace_id, str(company.team_access),
                )
        except Exception as exc:
            raise _unavailable("write the company", exc) from exc

    async def set_team(self, company_id: str, workspace_id: str | None, access: TeamAccess) -> None:
        import asyncpg

        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute(
                    "UPDATE aura_adaptation_companies SET workspace_id = $2, team_access = $3 WHERE id = $1",
                    company_id, workspace_id, str(access),
                )
        except asyncpg.UniqueViolationError as exc:
            raise ConflictError("this team already has a connected system") from exc
        except Exception as exc:
            raise _unavailable("attach the company to a team", exc) from exc
        if not status.endswith(" 1"):
            raise NotFoundError("unknown company", details={"company": company_id})

    async def for_workspace(self, workspace_id: str) -> Company | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    f"SELECT {_COMPANY} FROM aura_adaptation_companies WHERE workspace_id = $1", workspace_id)
        except Exception as exc:
            raise _unavailable("read the team's company", exc) from exc
        return _company(row) if row else None

    async def get(self, company_id: str) -> Company | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    f"SELECT {_COMPANY} FROM aura_adaptation_companies WHERE id = $1",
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
                    f"SELECT {_COMPANY} FROM aura_adaptation_companies ORDER BY id"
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
