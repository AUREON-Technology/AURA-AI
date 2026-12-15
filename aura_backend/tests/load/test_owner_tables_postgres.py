"""KAN-227 against a real migrated Postgres: the owner-table registry matches the live schema, and
the SQL the two new erase steps run removes exactly the person's rows.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN.
"""

from __future__ import annotations

import os

import pytest

from aura_core.security.owner_tables import ATTRIBUTION_COLUMNS, OWNER_COLUMNS, OWNER_TABLES
from tests.migration_schema import tables_with_columns
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database_url():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "ownertables") as url:
        yield url


async def _live_owner_tables(url: str) -> set[str]:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        rows = await conn.fetch(
            "SELECT DISTINCT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = ANY($1::text[])",
            sorted(OWNER_COLUMNS | ATTRIBUTION_COLUMNS),
        )
    finally:
        await conn.close()
    return {r["table_name"] for r in rows} - {"alembic_version"}


async def test_the_registry_covers_every_owner_keyed_table_of_the_live_schema(database_url) -> None:
    live = await _live_owner_tables(database_url)
    assert live - set(OWNER_TABLES) == set(), "a migrated table has no erasure decision"
    # And the static reading the default suite uses finds the same tables as the database does.
    assert set(tables_with_columns(OWNER_COLUMNS | ATTRIBUTION_COLUMNS)) == live


async def test_sources_invites_and_memberships_are_erased_in_sql(database_url) -> None:
    from datetime import datetime, timedelta, timezone

    from aura_core.adapters.postgres_sources import PostgresSourceRegistry
    from aura_core.adapters.postgres_tenancy import PostgresTenancyStore
    from aura_core.domain.identifiers import UserId
    from aura_core.domain.knowledge import KnowledgeSource, SourceType
    from aura_core.domain.tenancy import (
        Invite, Membership, Workspace, WorkspaceKind, WorkspaceRole,
    )

    registry = PostgresSourceRegistry(database_url)
    for owner in ("erase-a", "erase-b", None):
        await registry.register(KnowledgeSource(
            id=f"s-{owner}", type=SourceType.WEB, uri="https://example.com/x",
            owner_id=UserId(owner) if owner else None))
    assert await registry.remove_owner(UserId("erase-a")) == 1
    assert {s.id for s in await registry.list_all()} == {"s-erase-b", "s-None"}

    store = PostgresTenancyStore(database_url)
    now = datetime.now(timezone.utc)
    from aura_core.domain.tenancy import new_workspace_id

    IDS = {"erase-a": "0000000000000001", "erase-b": "0000000000000002"}
    wid = {who: new_workspace_id() for who in ("erase-a", "erase-b")}
    for who in ("erase-a", "erase-b"):
        ws = Workspace(wid[who], WorkspaceKind.TEAM, f"{who} team", who, now)
        await store.create_workspace(ws, Membership(ws.id, who, WorkspaceRole.OWNER, now, email=f"{who}@x.test"))
        await store.put_invite(Invite(IDS[who], ws.id, "someone@x.test", WorkspaceRole.MEMBER,
                                      "a" * 64, who, now, now + timedelta(days=1)))
    # B's team also invited A's address, and A accepted nothing: addressed-to-A goes too.
    await store.put_invite(Invite("0000000000000003", wid["erase-b"], "a@x.test", WorkspaceRole.MEMBER,
                                  "b" * 64, "erase-b", now, now + timedelta(days=1)))

    removed = await store.erase_user("erase-a", emails=["A@x.test"])

    assert removed == 3                                   # her invite, the one to her, her membership
    assert await store.list_invites(wid["erase-a"]) == []
    assert [i.invite_id for i in await store.list_invites(wid["erase-b"])] == [IDS["erase-b"]]
    assert await store.memberships_of("erase-a") == []
    assert len(await store.memberships_of("erase-b")) == 1
