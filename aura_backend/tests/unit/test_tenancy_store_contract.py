"""SaaS P1-A: the TenancyStore contract, run against every adapter.

The in-memory store runs by default; the Postgres one is added under the ``load`` marker
(it needs a real Postgres built with ``alembic upgrade head``).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.tenancy import InMemoryTenancyStore
from aura_core.domain.errors import ConflictError
from aura_core.domain.tenancy import (
    INVITE_TTL,
    Invite,
    Membership,
    Workspace,
    WorkspaceKind,
    WorkspaceRole,
    invite_digest,
    new_invite_token,
    new_workspace_id,
)

T0 = datetime(2026, 11, 16, 12, tzinfo=timezone.utc)
OWNER, ADMIN, MEMBER = WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.MEMBER

_PG_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


_PG_DSN: list[str] = [""]


class _PostgresTenancyStore:
    """A migrated throwaway database with the test's people in ``users`` (the FK target)."""

    async def __aenter__(self):
        import asyncpg

        from aura_core.adapters.postgres_store import PostgresPool
        from aura_core.adapters.postgres_tenancy import PostgresTenancyStore
        from tests.postgres_migrations import migrated_database

        if not _PG_URL:
            pytest.skip("AURA_TEST_DATABASE_URL is not set")
        self._db = migrated_database(_PG_URL, "tenancy")
        url = await self._db.__aenter__()
        _PG_DSN[:] = [url]
        conn = await asyncpg.connect(url)
        try:
            for subject in ("u1", "u2", "u3"):
                await conn.execute(
                    "INSERT INTO users (id, auth_subject, email) VALUES ($1, $2, $3)",
                    uuid.uuid4(), subject, f"{subject}@example.com",
                )
        finally:
            await conn.close()
        self._pool = PostgresPool(url, min_size=1, max_size=4)
        return PostgresTenancyStore(url, pool=self._pool)

    async def __aexit__(self, *exc):
        await self._pool.close()
        await self._db.__aexit__(*exc)


STORE_FACTORIES = [
    pytest.param(InMemoryTenancyStore, id="memory"),
    pytest.param(_PostgresTenancyStore, id="postgres", marks=pytest.mark.load),
]


@pytest.fixture(params=STORE_FACTORIES)
async def store(request):
    made = request.param()
    if hasattr(made, "__aenter__"):
        async with made as entered:
            yield entered
    else:
        yield made


async def _workspace(store, owner: str, kind=WorkspaceKind.TEAM, name="Team") -> Workspace:
    ws = Workspace(id=new_workspace_id(), kind=kind, name=name, created_by=owner, created_at=T0)
    await store.create_workspace(ws, Membership(ws.id, owner, OWNER, T0))
    return ws


async def _invite(store, ws: Workspace, *, role=MEMBER, created_at=T0) -> Invite:
    invite_id, token = new_invite_token()
    invite = Invite(
        invite_id=invite_id, workspace_id=ws.id, email="new@example.com", role=role,
        digest=invite_digest(token), created_by=ws.created_by, created_at=created_at,
        expires_at=created_at + INVITE_TTL,
    )
    await store.put_invite(invite)
    return invite


async def test_one_personal_workspace_per_user(store) -> None:
    first = await _workspace(store, "u1", kind=WorkspaceKind.PERSONAL, name="Personal")
    assert (await store.personal_workspace("u1")) == first
    with pytest.raises(ConflictError):
        await _workspace(store, "u1", kind=WorkspaceKind.PERSONAL, name="Again")
    # A team does not count against the personal limit.
    await _workspace(store, "u1")
    assert await store.personal_workspace("u2") is None


async def test_memberships_of_lists_only_own(store) -> None:
    mine = await _workspace(store, "u1")
    await _workspace(store, "u2")
    listed = await store.memberships_of("u1")
    assert [(ws.id, m.role) for ws, m in listed] == [(mine.id, OWNER)]
    assert (await store.get_membership(mine.id, "u2")) is None


async def test_accept_invite_adds_member_once(store) -> None:
    ws = await _workspace(store, "u1")
    invite = await _invite(store, ws, role=ADMIN)
    member = await store.accept_invite(invite.invite_id, user_id="u2", at=T0 + timedelta(hours=1), seat_limit=5)
    assert member.role is ADMIN and member.invited_by == "u1"
    stored = await store.get_invite(invite.invite_id)
    assert stored.accepted_by == "u2" and stored.accepted_at is not None
    with pytest.raises(ConflictError):
        await store.accept_invite(invite.invite_id, user_id="u3", at=T0 + timedelta(hours=2), seat_limit=5)
    assert {m.user_id for m in await store.list_members(ws.id)} == {"u1", "u2"}


async def test_accept_refuses_an_existing_member(store) -> None:
    ws = await _workspace(store, "u1")
    invite = await _invite(store, ws)
    with pytest.raises(ConflictError):
        await store.accept_invite(invite.invite_id, user_id="u1", at=T0, seat_limit=5)


async def test_accept_respects_seat_limit(store) -> None:
    ws = await _workspace(store, "u1")
    first, second = await _invite(store, ws), await _invite(store, ws)
    await store.accept_invite(first.invite_id, user_id="u2", at=T0, seat_limit=2)
    with pytest.raises(ConflictError):
        await store.accept_invite(second.invite_id, user_id="u3", at=T0, seat_limit=2)
    assert (await store.get_invite(second.invite_id)).accepted_at is None


async def test_accept_expired_invite_refused(store) -> None:
    ws = await _workspace(store, "u1")
    invite = await _invite(store, ws)
    with pytest.raises(ConflictError):
        await store.accept_invite(invite.invite_id, user_id="u2", at=T0 + INVITE_TTL, seat_limit=5)


async def test_accept_unknown_invite_refused(store) -> None:
    with pytest.raises(ConflictError):
        await store.accept_invite("0" * 16, user_id="u2", at=T0, seat_limit=5)


async def test_revoked_invite_cannot_be_accepted(store) -> None:
    ws = await _workspace(store, "u1")
    invite = await _invite(store, ws)
    assert await store.revoke_invite(invite.invite_id) is True
    assert await store.revoke_invite(invite.invite_id) is False
    with pytest.raises(ConflictError):
        await store.accept_invite(invite.invite_id, user_id="u2", at=T0, seat_limit=5)
    assert await store.list_invites(ws.id) == []


async def test_transfer_swaps_roles(store) -> None:
    ws = await _workspace(store, "u1")
    await store.add_member(Membership(ws.id, "u2", MEMBER, T0, invited_by="u1"))
    await store.transfer_ownership(ws.id, "u1", "u2")
    roles = {m.user_id: m.role for m in await store.list_members(ws.id)}
    assert roles == {"u1": ADMIN, "u2": OWNER}


async def test_set_role_and_remove(store) -> None:
    ws = await _workspace(store, "u1")
    await store.add_member(Membership(ws.id, "u2", MEMBER, T0))
    with pytest.raises(ConflictError):
        await store.add_member(Membership(ws.id, "u2", MEMBER, T0))
    await store.set_role(ws.id, "u2", ADMIN)
    assert (await store.get_membership(ws.id, "u2")).role is ADMIN
    assert await store.remove_member(ws.id, "u2") is True
    assert await store.remove_member(ws.id, "u2") is False


async def test_archiving_a_workspace_makes_it_unreachable_but_keeps_everything(store) -> None:
    ws = await _workspace(store, "u1")
    await store.add_member(Membership(ws.id, "u2", MEMBER, T0))
    invite = await _invite(store, ws)
    assert await store.archive_workspace(ws.id, archive_id="a1", archived_by="u1", reason="closing", at=T0) is True
    # Nothing can resolve it ...
    assert await store.get_workspace(ws.id) is None
    assert await store.get_membership(ws.id, "u2") is None
    assert await store.memberships_of("u2") == []
    # ... but nothing was erased: the archive path still sees it, and so do its members and invites once restored.
    assert (await store.get_workspace_including_archived(ws.id)).id == ws.id
    assert await store.get_invite(invite.invite_id) is not None
    assert await store.archive_workspace(ws.id, archive_id="a2", archived_by="u1", reason=None, at=T0) is False
    assert await store.restore_workspace(ws.id, at=T0) is True
    assert (await store.get_workspace(ws.id)).id == ws.id
    assert (await store.get_membership(ws.id, "u2")).role == MEMBER
    assert await store.restore_workspace(ws.id, at=T0) is False


async def test_archiving_a_personal_workspace_hides_it(store) -> None:
    ws = await _workspace(store, "u9", kind=WorkspaceKind.PERSONAL, name="Me")
    assert await store.archive_workspace(ws.id, archive_id="a3", archived_by="u9", reason=None, at=T0)
    assert await store.personal_workspace("u9") is None


async def test_conditional_writes_refuse_a_changed_target(store) -> None:
    """Review #1: a role change or removal decided against a stale read never lands on an Owner."""
    ws = await _workspace(store, "u1")
    await store.add_member(Membership(ws.id, "u2", MEMBER, T0))
    await store.transfer_ownership(ws.id, "u1", "u2")  # races ahead of an admin's demotion of u2
    with pytest.raises(ConflictError):
        await store.set_role(ws.id, "u2", MEMBER, expected=MEMBER)
    assert await store.remove_member(ws.id, "u2", expected=MEMBER) is False
    assert (await store.get_membership(ws.id, "u2")).role is OWNER


async def test_people_without_a_users_row_can_join(store) -> None:
    """Review #3: a valid v3 subject that never synced has no ``users`` row yet."""
    ws = await _workspace(store, "ghost-owner")
    personal = Workspace(new_workspace_id(), WorkspaceKind.PERSONAL, "Personal", "ghost-2", T0)
    await store.create_workspace(personal, Membership(personal.id, "ghost-2", OWNER, T0))
    invite = await _invite(store, ws)
    member = await store.accept_invite(invite.invite_id, user_id="ghost-3", at=T0, seat_limit=5)
    assert member.user_id == "ghost-3"


@pytest.mark.load
async def test_archiving_the_creators_account_keeps_a_transferred_team() -> None:
    """Review #2, restated for archival: a deleted account archives its own personal workspace and must
    not touch a team its creator gave away. (Deleting the ``users`` row itself is now refused while a
    workspace references it: test_migration_data_guards_postgres.)"""
    async with _PostgresTenancyStore() as pg:
        ws = await _workspace(pg, "u1")
        personal = await _workspace(pg, "u1", kind=WorkspaceKind.PERSONAL, name="Personal")
        await pg.add_member(Membership(ws.id, "u2", MEMBER, T0))
        await pg.transfer_ownership(ws.id, "u1", "u2")
        await pg.archive_workspace(personal.id, archive_id="acct1", archived_by="u1", reason="account deleted", at=T0)
        assert await pg.get_workspace(ws.id) is not None
        assert OWNER == (await pg.get_membership(ws.id, "u2")).role
        assert await pg.personal_workspace("u1") is None
        assert await pg.get_workspace(personal.id) is None
        assert (await pg.get_workspace_including_archived(personal.id)).id == personal.id


async def test_member_email_roundtrips(store) -> None:
    """SaaS P1-F2: a creator's email on creation, an invitee's from the invite on acceptance."""
    ws = Workspace(id=new_workspace_id(), kind=WorkspaceKind.TEAM, name="T", created_by="u1", created_at=T0)
    await store.create_workspace(ws, Membership(ws.id, "u1", OWNER, T0, email="u1@example.com"))
    invite = await _invite(store, ws)
    await store.accept_invite(invite.invite_id, user_id="u2", at=T0 + timedelta(hours=1), seat_limit=5)
    emails = {m.user_id: m.email for m in await store.list_members(ws.id)}
    assert emails == {"u1": "u1@example.com", "u2": "new@example.com"}
    [(_ws, mine)] = [(w, m) for w, m in await store.memberships_of("u2") if w.id == ws.id]
    assert mine.email == "new@example.com"



async def test_accept_stores_the_given_email(store) -> None:
    ws = await _workspace(store, "u1")
    invite = await _invite(store, ws)
    await store.accept_invite(invite.invite_id, user_id="u3", at=T0 + timedelta(hours=1), seat_limit=5, email="u3@example.com")
    assert {m.user_id: m.email for m in await store.list_members(ws.id)}["u3"] == "u3@example.com"
