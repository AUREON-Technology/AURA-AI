"""Cloud session record (ADR-072 WP-03): the domain rules and the in-memory store.

The in-memory store is a real implementation; the same behaviours are re-proved against Postgres in
``tests/load/test_cloud_sessions_postgres.py``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.cloud_sessions import InMemoryCloudSessionStore
from aura_core.domain.cloud_sessions import (
    CLOUD_SESSION_STATUSES, CloudSession, CloudSessionPayload, normalize_repo, repo_key,
)
from aura_core.domain.errors import ValidationError
from aura_core.ports.cloud_sessions import CloudSessionStore

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _s(sid: str = "s1", owner: str = "alice", repo: str = "acme/app", **kw) -> CloudSession:
    return CloudSession(session_id=sid, owner_id=owner, repo=repo, status="running",
                        created_at=T0, updated_at=T0, last_activity_at=T0, **kw)


class TestRepo:
    @pytest.mark.parametrize("raw", ["acme/app", " acme/app ", "Acme/My.Repo_1", "a/b"])
    def test_accepts_github_shapes(self, raw: str) -> None:
        assert normalize_repo(raw) == raw.strip()

    @pytest.mark.parametrize("raw", ["", "acme", "/app", "acme/", "acme/a/b", "-acme/app", "acme/..",
                                     "acme/app.git", "ac me/app", "acme/app;rm", "https://github.com/a/b", None])
    def test_refuses_everything_else(self, raw) -> None:
        with pytest.raises(ValidationError):
            normalize_repo(raw)

    def test_case_is_one_repository(self) -> None:
        assert repo_key("Acme/App") == repo_key("acme/app")


def test_status_vocabulary_is_the_adrs() -> None:
    assert CLOUD_SESSION_STATUSES == ("running", "waiting_approval", "done", "failed", "stopped", "expired")


def test_in_memory_store_satisfies_the_port() -> None:
    assert isinstance(InMemoryCloudSessionStore(), CloudSessionStore)


class TestStore:
    async def test_second_create_for_the_repo_returns_the_existing_one(self) -> None:
        store = InMemoryCloudSessionStore()
        first, created1 = await store.create_or_get(_s("s1"))
        second, created2 = await store.create_or_get(_s("s2", repo="ACME/App"))
        assert (created1, created2) == (True, False)
        assert second.session_id == first.session_id == "s1"
        assert len(await store.list("alice")) == 1

    async def test_concurrent_creates_make_one_row(self) -> None:
        store = InMemoryCloudSessionStore()
        results = await asyncio.gather(*(store.create_or_get(_s(f"s{i}")) for i in range(8)))
        assert sum(1 for _, created in results if created) == 1
        assert len({r.session_id for r, _ in results}) == 1

    async def test_the_slot_is_per_owner_and_per_repo(self) -> None:
        store = InMemoryCloudSessionStore()
        assert (await store.create_or_get(_s("a", "alice", "acme/app")))[1]
        assert (await store.create_or_get(_s("b", "bob", "acme/app")))[1]
        assert (await store.create_or_get(_s("c", "alice", "acme/other")))[1]

    async def test_archiving_frees_the_slot_and_keeps_the_record(self) -> None:
        store = InMemoryCloudSessionStore()
        await store.create_or_get(_s("s1"))
        archived = await store.archive("alice", "s1", T0 + timedelta(hours=1))
        assert archived and archived.archived_at and not archived.is_open
        fresh, created = await store.create_or_get(_s("s2"))
        assert created and fresh.session_id == "s2"
        assert [r.session_id for r in await store.list("alice")] == ["s2"]
        assert {r.session_id for r in await store.list("alice", include_archived=True)} == {"s1", "s2"}

    async def test_update_moves_activity_status_and_payload(self) -> None:
        store = InMemoryCloudSessionStore()
        await store.create_or_get(_s("s1"))
        at = T0 + timedelta(minutes=5)
        got = await store.update("alice", "s1", at=at, status="waiting_approval",
                                 payload=CloudSessionPayload(title="Fix it", events=({"kind": "step"},)))
        assert got and got.status == "waiting_approval" and got.last_activity_at == at and got.created_at == T0
        assert (await store.get("alice", "s1")).payload.events == ({"kind": "step"},)
        with pytest.raises(ValidationError):
            await store.update("alice", "s1", at=at, status="bogus")

    async def test_a_conditional_update_writes_only_over_what_was_read(self) -> None:
        store = InMemoryCloudSessionStore()
        read, _ = await store.create_or_get(_s("s1"))
        at = T0 + timedelta(minutes=1)
        assert await store.update("alice", "s1", at=at, status="done", if_updated_at=read.updated_at)
        assert await store.update("alice", "s1", at=at, status="failed", if_updated_at=read.updated_at) is None
        assert (await store.get("alice", "s1")).status == "done"

    async def test_another_owner_finds_nothing_and_changes_nothing(self) -> None:
        store = InMemoryCloudSessionStore()
        await store.create_or_get(_s("s1"))
        assert await store.get("bob", "s1") is None
        assert await store.update("bob", "s1", at=T0, status="done") is None
        assert await store.archive("bob", "s1", T0) is None
        assert await store.delete("bob", "s1") is False
        assert (await store.get("alice", "s1")).status == "running"

    async def test_delete_removes_the_record(self) -> None:
        store = InMemoryCloudSessionStore()
        await store.create_or_get(_s("s1"))
        assert await store.delete("alice", "s1") is True
        assert await store.get("alice", "s1") is None and await store.delete("alice", "s1") is False

    async def test_list_is_most_recently_active_first(self) -> None:
        store = InMemoryCloudSessionStore()
        await store.create_or_get(_s("old", repo="a/one"))
        await store.create_or_get(_s("new", repo="a/two"))
        await store.update("alice", "old", at=T0 + timedelta(hours=1))
        assert [r.session_id for r in await store.list("alice")] == ["old", "new"]


def test_payload_limits() -> None:
    with pytest.raises(ValidationError):
        CloudSessionPayload(title="x" * 301).validated()
    assert CloudSessionPayload.from_mapping(CloudSessionPayload(title="t", text="x").as_mapping()).title == "t"
