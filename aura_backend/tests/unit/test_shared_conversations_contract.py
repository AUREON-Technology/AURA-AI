"""SaaS P1-F1: SharedConversationStore, run against every adapter."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from aura_core.adapters.sharing import InMemorySharedConversationStore
from aura_core.domain.sharing import SharedConversation, SharedMessage
from aura_core.domain.tenancy import Membership, Workspace, WorkspaceKind, WorkspaceRole, new_workspace_id

T0 = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
_PG_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


class _Memory:
    async def __aenter__(self):
        self.workspace, self.tenancy = new_workspace_id(), None
        return InMemorySharedConversationStore()

    async def __aexit__(self, *exc):
        return None


class _Postgres:
    async def __aenter__(self):
        from aura_core.adapters.postgres_sharing import PostgresSharedConversationStore
        from aura_core.adapters.postgres_store import PostgresPool
        from aura_core.adapters.postgres_tenancy import PostgresTenancyStore
        from tests.postgres_migrations import migrated_database

        if not _PG_URL:
            pytest.skip("AURA_TEST_DATABASE_URL is not set")
        self._db = migrated_database(_PG_URL, "sharing")
        url = await self._db.__aenter__()
        self._pool = PostgresPool(url, min_size=1, max_size=2)
        self.tenancy = PostgresTenancyStore(url, pool=self._pool)
        ws = Workspace(new_workspace_id(), WorkspaceKind.TEAM, "T", "u1", T0)
        await self.tenancy.create_workspace(ws, Membership(ws.id, "u1", WorkspaceRole.OWNER, T0))
        self.workspace = ws.id
        return PostgresSharedConversationStore(url, pool=self._pool)

    async def __aexit__(self, *exc):
        await self._pool.close()
        await self._db.__aexit__(*exc)


@pytest.fixture(params=[pytest.param(_Memory, id="memory"), pytest.param(_Postgres, id="postgres", marks=pytest.mark.load)])
async def env(request):
    backend = request.param()
    async with backend as store:
        yield store, backend


def _conv(ws, cid="c1", source="s1", by="u1", title="Plan", text="hi") -> SharedConversation:
    return SharedConversation(id=cid, workspace_id=ws, shared_by=by, source_id=source, title=title,
                              messages=(SharedMessage("user", text), SharedMessage("assistant", "ok")), created_at=T0)


async def test_put_get_list_delete(env) -> None:
    store, backend = env
    ws = backend.workspace
    stored = await store.put(_conv(ws))
    got = await store.get(ws, stored.id)
    assert got.title == "Plan" and [m.role for m in got.messages] == ["user", "assistant"]
    assert [c.id for c in await store.list(ws, 10)] == [stored.id]
    assert await store.get("0" * 32, stored.id) is None  # another workspace sees nothing
    assert await store.delete(ws, stored.id) is True and await store.delete(ws, stored.id) is False


async def test_resharing_the_same_source_replaces(env) -> None:
    store, backend = env
    ws = backend.workspace
    first = await store.put(_conv(ws, cid="c1", text="v1"))
    second = await store.put(_conv(ws, cid="c2", text="v2"))
    assert second.id == first.id
    [only] = await store.list(ws, 10)
    assert (await store.get(ws, only.id)).messages[0].text == "v2"
    other = await store.put(_conv(ws, cid="c3", by="u2"))
    assert other.id != first.id and len(await store.list(ws, 10)) == 2


async def test_shares_survive_archival_and_hide_with_their_workspace(env) -> None:
    store, backend = env
    if backend.tenancy is None:
        pytest.skip("archival is a database property")
    stored = await store.put(_conv(backend.workspace))
    await backend.tenancy.archive_workspace(backend.workspace, archive_id="a1", archived_by="u1", reason=None, at=T0)
    assert await store.get(backend.workspace, stored.id) is not None  # kept, not erased
    assert await store.revoke_in_workspace(backend.workspace, reason="workspace_archived", now=T0) == 1
    assert await store.get(backend.workspace, stored.id, T0) is None   # and no longer readable


# -- approved sharing rules: revocation, expiry, atomic capacity --------------------------------------------

from dataclasses import replace  # noqa: E402
from datetime import timedelta  # noqa: E402

from aura_core.domain.errors import ConflictError  # noqa: E402
from aura_core.domain.sharing import REVOKED_ACCOUNT_DELETED, REVOKED_UNSHARED, SHARE_TTL  # noqa: E402


def _shared(ws, cid, source, by="u1", expires=None) -> SharedConversation:
    c = _conv(ws, cid=cid, source=source, by=by)
    return replace(c, expires_at=expires if expires is not None else T0 + SHARE_TTL)


async def test_revoke_hides_at_once_and_frees_the_slot(env) -> None:
    store, backend = env
    ws = backend.workspace
    one = await store.share(_shared(ws, "c1", "s1"), max_active=1, now=T0)
    assert await store.count_by(ws, "u1", T0) == 1
    assert await store.revoke(ws, one.id, reason=REVOKED_UNSHARED, now=T0) is True
    assert await store.get(ws, one.id, T0) is None and await store.list(ws, 10, T0) == []
    assert await store.count_by(ws, "u1", T0) == 0
    assert await store.revoke(ws, one.id, reason=REVOKED_UNSHARED, now=T0) is False  # already hidden
    await store.share(_shared(ws, "c2", "s2"), max_active=1, now=T0)  # the freed slot is usable


async def test_explicit_reshare_reuses_the_row_and_restarts_expiry(env) -> None:
    store, backend = env
    ws = backend.workspace
    first = await store.share(_shared(ws, "c1", "s1"), max_active=5, now=T0)
    await store.revoke(ws, first.id, reason=REVOKED_UNSHARED, now=T0)
    later = T0 + timedelta(days=10)
    again = await store.share(_shared(ws, "c9", "s1", expires=later + SHARE_TTL), max_active=5, now=later)
    assert again.id == first.id and again.revoked_at is None and again.expires_at == later + SHARE_TTL
    assert [c.id for c in await store.list(ws, 10, later)] == [first.id]


async def test_expired_share_is_invisible_and_does_not_count(env) -> None:
    store, backend = env
    ws = backend.workspace
    one = await store.share(_shared(ws, "c1", "s1"), max_active=1, now=T0)
    after = T0 + SHARE_TTL + timedelta(seconds=1)
    assert await store.get(ws, one.id, after) is None and await store.count_by(ws, "u1", after) == 0
    await store.share(_shared(ws, "c2", "s2", expires=after + SHARE_TTL), max_active=1, now=after)


async def test_capacity_is_enforced_and_a_refresh_uses_its_own_slot(env) -> None:
    store, backend = env
    ws = backend.workspace
    await store.share(_shared(ws, "c1", "s1"), max_active=2, now=T0)
    await store.share(_shared(ws, "c2", "s2"), max_active=2, now=T0)
    with pytest.raises(ConflictError):
        await store.share(_shared(ws, "c3", "s3"), max_active=2, now=T0)
    await store.share(_shared(ws, "c4", "s1"), max_active=2, now=T0)  # refreshing an active share needs no new slot


async def test_concurrent_shares_never_exceed_the_cap(env) -> None:
    import asyncio
    store, backend = env
    ws = backend.workspace
    results = await asyncio.gather(
        *[store.share(_shared(ws, f"c{i}", f"s{i}"), max_active=3, now=T0) for i in range(8)],
        return_exceptions=True)
    assert sum(1 for r in results if isinstance(r, SharedConversation)) == 3
    assert all(isinstance(r, ConflictError) for r in results if not isinstance(r, SharedConversation))
    assert await store.count_by(ws, "u1", T0) == 3


async def test_reinstate_only_undoes_the_named_reason(env) -> None:
    store, backend = env
    ws = backend.workspace
    on_purpose = await store.share(_shared(ws, "c1", "s1"), max_active=5, now=T0)
    by_deletion = await store.share(_shared(ws, "c2", "s2"), max_active=5, now=T0)
    await store.revoke(ws, on_purpose.id, reason=REVOKED_UNSHARED, now=T0)
    assert await store.revoke_by_sharer("u1", reason=REVOKED_ACCOUNT_DELETED, now=T0) == 1  # only the active one
    assert await store.reinstate_revoked(reason=REVOKED_ACCOUNT_DELETED, shared_by="u1") == 1
    assert await store.get(ws, by_deletion.id, T0) is not None
    assert await store.get(ws, on_purpose.id, T0) is None  # a deliberate unshare stays unshared
