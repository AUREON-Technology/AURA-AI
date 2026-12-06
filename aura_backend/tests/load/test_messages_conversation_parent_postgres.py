"""A message for a chat with no ``conversations`` row is accepted, on real PostgreSQL (revision 0055).

Revision 0052 gave ``messages`` a real foreign key to ``conversations``. But a chat is not a row: it is the
``conversation_id`` its messages share, and the ``conversations`` row exists only once someone sets a title,
pins or archives it (``infrastructure/db/models.py::Conversation``, ``api/chats.py``). Clients also sync
messages and conversations as separate models, so a message can arrive first. With the key alone, every such
write was refused, which failed 37 tests in ``test_chats_postgres``, ``test_messages_postgres`` and
``test_sync_postgres``. Revision 0055 makes the parent appear when a message needs it, in the database, so an
older gateway that still inserts messages directly keeps working during a rolling deploy.
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def db(monkeypatch):
    """A migrated database and a function that runs SQL on it in its own transaction."""
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import infrastructure.db.base as base
    from infrastructure.db.user_repo import get_or_create_user
    from tests.postgres_migrations import migrated_database

    async with migrated_database(_URL, "msgparent") as url:
        engine = create_async_engine(url.replace("postgresql://", "postgresql+asyncpg://", 1))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(base, "is_configured", lambda: True)
        monkeypatch.setattr(base, "get_session_factory", lambda: factory)

        async def run(sql: str, **params):
            async with factory() as session:
                result = await session.execute(text(sql), params)
                rows = result.all() if result.returns_rows else []
                await session.commit()
                return rows

        async def make_user() -> uuid.UUID:
            uid = f"user_{uuid.uuid4().hex[:8]}"
            async with factory() as session:
                await get_or_create_user(session, {"uid": uid, "email": f"{uid}@example.com"})
                await session.commit()
            return (await run("SELECT id FROM users WHERE auth_subject = :s", s=uid))[0][0]

        try:
            yield run, make_user
        finally:
            await engine.dispose()


_INSERT = (
    "INSERT INTO messages (id, user_id, conversation_id, role, content_enc) "
    "VALUES (gen_random_uuid(), :u, :c, 'user', 'ciphertext')"
)


async def _conversations(run, user, key):
    return await run(
        "SELECT title_enc, pinned, archived, deleted_at FROM conversations "
        "WHERE user_id = :u AND conversation_key = :c", u=user, c=key)


async def test_a_message_for_a_chat_with_no_row_is_accepted_and_the_row_appears(db) -> None:
    run, make_user = db
    user = await make_user()
    assert await _conversations(run, user, "chat-new") == []

    await run(_INSERT, u=user, c="chat-new")  # was: ForeignKeyViolation messages_conversation_fkey

    rows = await _conversations(run, user, "chat-new")
    assert len(rows) == 1
    title, pinned, archived, deleted_at = rows[0]
    assert (title, pinned, archived, deleted_at) == (None, False, False, None)


async def test_more_messages_in_the_same_chat_reuse_the_one_row(db) -> None:
    run, make_user = db
    user = await make_user()
    for _ in range(3):
        await run(_INSERT, u=user, c="chat-many")
    assert len(await _conversations(run, user, "chat-many")) == 1


async def test_a_row_made_before_the_first_message_is_left_exactly_as_it_was(db) -> None:
    """Pre-titling a chat (api/chats.py) and pinning it must survive the first message."""
    run, make_user = db
    user = await make_user()
    await run(
        "INSERT INTO conversations (id, user_id, conversation_key, title_enc, pinned) "
        "VALUES (gen_random_uuid(), :u, 'chat-titled', 'enc-title', true)", u=user)

    await run(_INSERT, u=user, c="chat-titled")

    assert await _conversations(run, user, "chat-titled") == [("enc-title", True, False, None)]


async def test_a_soft_deleted_chat_is_not_revived_by_a_later_message(db) -> None:
    run, make_user = db
    user = await make_user()
    await run(_INSERT, u=user, c="chat-gone")
    await run("UPDATE conversations SET deleted_at = now() WHERE user_id = :u AND conversation_key = 'chat-gone'",
              u=user)

    await run(_INSERT, u=user, c="chat-gone")

    ((_, _, _, deleted_at),) = await _conversations(run, user, "chat-gone")
    assert deleted_at is not None


async def test_two_first_messages_arriving_together_both_succeed(db) -> None:
    run, make_user = db
    user = await make_user()
    await asyncio.gather(*[run(_INSERT, u=user, c="chat-race") for _ in range(6)])
    assert len(await _conversations(run, user, "chat-race")) == 1
    ((count,),) = await run("SELECT count(*) FROM messages WHERE user_id = :u AND conversation_id = 'chat-race'",
                            u=user)
    assert count == 6


async def test_moving_a_message_to_another_chat_creates_that_chat(db) -> None:
    run, make_user = db
    user = await make_user()
    await run(_INSERT, u=user, c="chat-a")
    await run("UPDATE messages SET conversation_id = 'chat-b' WHERE user_id = :u", u=user)
    assert len(await _conversations(run, user, "chat-b")) == 1


async def test_the_foreign_key_still_protects_the_parent(db) -> None:
    """The fix keeps the integrity 0052 wanted: a chat that has messages cannot be hard-deleted."""
    import sqlalchemy.exc

    run, make_user = db
    user = await make_user()
    await run(_INSERT, u=user, c="chat-kept")
    with pytest.raises(sqlalchemy.exc.IntegrityError, match="messages_conversation_fkey"):
        await run("DELETE FROM conversations WHERE user_id = :u AND conversation_key = 'chat-kept'", u=user)


async def test_a_message_for_a_user_that_does_not_exist_is_still_refused(db) -> None:
    """The trigger makes the parent row, not the owner: a made-up user id must still fail."""
    import sqlalchemy.exc

    run, _ = db
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        await run(_INSERT, u=uuid.uuid4(), c="chat-orphan")
