"""Chat files on a real Postgres (ADR-082, ADR-095): the store, and revision 0076.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. What the in-memory tests cannot show: the migrations make the columns the adapter writes, a
file stored before 0076 comes through it as finished, and going back keeps its text.
"""

from __future__ import annotations

import os
import uuid

import pytest

from aura_core.adapters.postgres_chat_files import PostgresChatFileStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.chat_files import ChatFile, ChatFileLimit
from tests.postgres_migrations import alembic, migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


def _file(**over: object) -> ChatFile:
    return ChatFile(**{"id": str(uuid.uuid4()), "owner_id": "ana", "session_id": "chat-1", "name": "الأسعار.csv",
                       "kind": "csv", "bytes": 12, "status": "read", "text": "الصنف,السعر", **over})  # type: ignore[arg-type]


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "chat_files") as url:
        pool = PostgresPool(url, min_size=1, max_size=3)
        try:
            yield url, PostgresChatFileStore(url, pool=pool)
        finally:
            await pool.close()


async def test_a_file_comes_back_with_its_state_and_details(database) -> None:
    _, store = database
    details = {"type": "exe", "label": "Windows program", "reason": "program", "claimed": "pdf", "members": [{"name": "س"}]}
    added = await store.add(_file(status="unreadable", text="", details=details, notes=("why",)), limit=2)
    assert added.state == "ready" and added.details == details and added.notes == ("why",)
    await store.add(_file(state="reading"), limit=2)
    listed = await store.list_for_session("ana", "chat-1")
    assert [f.state for f in listed] == ["ready", "reading"] and listed[0].details == details
    assert (await store.get("ana", "chat-1", added.id)).name_only
    assert await store.get("bo", "chat-1", added.id) is None
    with pytest.raises(ChatFileLimit):
        await store.add(_file(), limit=2)


async def test_what_the_file_reader_found_takes_the_place_of_reading_once(database) -> None:
    from dataclasses import replace

    _, store = database
    waiting = await store.add(_file(kind="audio", status="partial", state="reading", text="", details={"_reader": {"job": "j"}}), limit=2)
    done = replace(waiting, status="read", state="ready", text="صباح الخير", details={"duration_s": 4}, notes=("n",))
    assert await store.finish_reading(replace(done, owner_id="bo")) is None
    found = await store.finish_reading(done)
    assert found is not None and (found.state, found.text, found.details, found.notes) == ("ready", "صباح الخير", {"duration_s": 4}, ("n",))
    # A second answer, from another server process, changes nothing.
    assert await store.finish_reading(replace(done, text="later")) is None
    assert (await store.get("ana", "chat-1", waiting.id)).text == "صباح الخير"
    await store.delete("ana", "chat-1", waiting.id)
    assert await store.finish_reading(done) is None


async def test_an_older_file_reads_as_finished_and_going_back_keeps_its_text(database) -> None:
    url, store = database
    import asyncpg

    alembic(url, "downgrade", "0075")
    conn = await asyncpg.connect(url)
    try:
        await conn.execute(
            "INSERT INTO aura_chat_files (id, owner_id, session_id, name, kind, size_bytes, status, text) "
            "VALUES (gen_random_uuid(), 'ana', 'chat-1', 'old.txt', 'text', 3, 'read', 'old')")
        alembic(url, "upgrade", "head")
        (file,) = await store.list_for_session("ana", "chat-1")
        assert (file.state, file.details, file.text) == ("ready", {}, "old")
        alembic(url, "downgrade", "0075")
        assert await conn.fetchval("SELECT text FROM aura_chat_files") == "old"
        alembic(url, "upgrade", "head")
    finally:
        await conn.close()
