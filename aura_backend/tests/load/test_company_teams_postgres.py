"""A company's team on a real Postgres (ADR-094): revision 0075 and the two stores it touches.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. What the in-memory tests (``tests/unit/test_company_teams.py``) cannot show: the migration
makes the columns the adapter reads, the database itself refuses a second company for one team, a
deleted team leaves its id behind rather than reopening the old email list, and companies that existed
before the migration come through it unattached.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adaptation.companies import CompanyRegistry
from aura_core.adapters.postgres_companies import PostgresCompanyStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.adapters.postgres_tenancy import PostgresTenancyStore
from aura_core.adapters.runtime import SystemClock
from aura_core.domain.companies import Company, CompanyState, TeamAccess
from aura_core.domain.errors import ConflictError, NotFoundError
from aura_core.domain.tenancy import Membership, Workspace, WorkspaceKind, WorkspaceRole, new_workspace_id
from tests.postgres_migrations import alembic, migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
AT = "2027-01-01T12:00:00+00:00"


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "company_teams") as url:
        import asyncpg

        conn = await asyncpg.connect(url)
        try:
            for who in ("olga", "mia"):
                await conn.execute("INSERT INTO users (id, auth_subject, email) VALUES (gen_random_uuid(), $1, $2)",
                                   who, f"{who}@velvet.example")
        finally:
            await conn.close()
        pool = PostgresPool(url, min_size=1, max_size=3)
        try:
            yield url, PostgresCompanyStore(url, pool=pool), PostgresTenancyStore(url, pool=pool)
        finally:
            await pool.close()


async def _team(teams, name: str = "VELVET") -> str:
    now = SystemClock().now()
    team = Workspace(new_workspace_id(), WorkspaceKind.TEAM, name, "olga", now)
    await teams.create_workspace(team, Membership(team.id, "olga", WorkspaceRole.OWNER, now, email="olga@velvet.example"))
    return team.id


def _company(slug: str) -> Company:
    return Company(id=slug, name=slug, state=CompanyState.ACTIVE, created_by="sa@example.com", created_at=AT)


async def test_the_whole_way_from_attached_to_a_deleted_team(database) -> None:
    _, companies, teams = database
    registry = CompanyRegistry(store=companies, clock=SystemClock(), teams=teams)
    await companies.put(_company("velvet"))
    await registry.add_member("velvet", "ann@velvet.example", by="sa")
    team = await _team(teams)

    shown = await registry.preview_team("velvet", team)
    assert [p.email for p in shown.gains] == ["olga@velvet.example"] and [p.email for p in shown.loses] == ["ann@velvet.example"]
    attached = await registry.set_team("velvet", team, seen=shown.digest, by="sa")
    assert (attached.workspace_id, attached.team_access) == (team, TeamAccess.ADMINS)
    assert (await companies.for_workspace(team)).id == "velvet"
    # a rename is an update of the same row and keeps the team
    await registry.rename("velvet", "Velvet Group", by="sa")
    assert (await companies.get("velvet")).workspace_id == team

    let_in = await registry.access("velvet", user_id="olga", email="", email_verified=False, super_admin=False)
    assert let_in.workspace.workspace_id == team
    for who in (dict(user_id="mia", email="mia@velvet.example"), dict(user_id="ann", email="ann@velvet.example")):
        with pytest.raises(NotFoundError):
            await registry.access("velvet", email_verified=True, super_admin=True, **who)

    await registry.team_deleting(team, "olga")
    await teams.delete_workspace(team)
    left = await companies.get("velvet")
    assert left.workspace_id == team and left.state is CompanyState.DISABLED  # the id stays and opens to nobody
    back = await registry.preview_team("velvet", None)
    assert [p.email for p in back.gains] == ["ann@velvet.example"]
    assert (await registry.set_team("velvet", None, seen=back.digest, by="sa")).workspace_id is None


async def test_the_database_refuses_a_second_company_for_one_team(database) -> None:
    _, companies, teams = database
    for slug in ("velvet", "acme"):
        await companies.put(_company(slug))
    team = await _team(teams)
    await companies.set_team("velvet", team, TeamAccess.EVERYONE)
    with pytest.raises(ConflictError):
        await companies.set_team("acme", team, TeamAccess.ADMINS)
    with pytest.raises(NotFoundError):
        await companies.set_team("nope", None, TeamAccess.ADMINS)
    assert [c.workspace_id for c in await companies.list()] == [None, team]


async def test_companies_from_before_the_migration_come_through_it_unattached(database) -> None:
    url, companies, _ = database
    import asyncpg

    down = alembic(url, "downgrade", "0074")
    assert down.returncode == 0, down.stderr[-2000:]
    conn = await asyncpg.connect(url)
    try:
        await conn.execute("INSERT INTO aura_adaptation_companies (id, name, state, created_by, created_at) "
                           "VALUES ('older', 'Older', 'active', 'sa', now())")
        up = alembic(url, "upgrade", "head")
        assert up.returncode == 0, up.stderr[-2000:]
        row = await conn.fetchrow("SELECT workspace_id, team_access FROM aura_adaptation_companies WHERE id = 'older'")
        assert tuple(row) == (None, "admins")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute("UPDATE aura_adaptation_companies SET team_access = 'anyone' WHERE id = 'older'")
    finally:
        await conn.close()
