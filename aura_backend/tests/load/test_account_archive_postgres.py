"""Deleting an account archives it, on real PostgreSQL (decision register: archive, never erase).

The ``users`` row is kept (``status='deleted'``) with an ``aura_archives`` manifest row, nothing the account
owned is deleted, and the same login can never resurrect it.
"""

from __future__ import annotations

import os
import uuid

import pytest

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def session_factory(monkeypatch):
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import infrastructure.db.base as base
    from tests.postgres_migrations import migrated_database

    async with migrated_database(_URL, "acctarchive") as url:
        engine = create_async_engine(url.replace("postgresql://", "postgresql+asyncpg://", 1))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(base, "is_configured", lambda: True)
        monkeypatch.setattr(base, "get_session_factory", lambda: factory)
        try:
            yield factory
        finally:
            await engine.dispose()


async def test_deleting_an_account_archives_the_row_and_refuses_a_return(session_factory, container) -> None:
    from sqlalchemy import text

    from api.admin_platform import archive_account
    from aura_core.domain.identifiers import UserId
    from infrastructure.db.user_repo import AccountDeletedError, get_or_create_user

    uid = f"user_{uuid.uuid4().hex[:8]}"
    async with session_factory() as db:
        await get_or_create_user(db, {"uid": uid, "email": f"{uid}@example.com"})
        await db.commit()
    await container.memory.remember(owner_id=UserId(uid), content="keep me", subject="s")

    result = await archive_account(container, uid, actor=uid)
    assert result["archived"] is True and result["failed"] == [] and result["archive_id"]
    assert result["counts"]["user"] == 1

    async with session_factory() as db:
        row = (await db.execute(text(
            "SELECT status, archived_at, archive_id FROM users WHERE auth_subject = :u"), {"u": uid})).one()
        assert row.status == "deleted" and row.archived_at is not None and row.archive_id == result["archive_id"]
        manifest = (await db.execute(text(
            "SELECT scope_type, scope_id, archived_by, state FROM aura_archives WHERE id = :i"),
            {"i": result["archive_id"]})).one()
        assert tuple(manifest) == ("account", uid, uid, "archived")
        with pytest.raises(AccountDeletedError):
            await get_or_create_user(db, {"uid": uid, "email": f"{uid}@example.com"})

    # Nothing it owned was deleted.
    assert len(await container.memory._store.list_for_owner(UserId(uid), include_superseded=True)) == 1

    # Idempotent: a second call reports the row is already archived and changes nothing.
    again = await archive_account(container, uid, actor=uid)
    assert again["already_archived"] is True and again["archive_id"] is None


async def test_a_new_signup_with_the_same_email_is_not_blocked_by_the_archived_row(session_factory, container) -> None:
    from api.admin_platform import archive_account
    from infrastructure.db.user_repo import get_or_create_user

    old, new = f"user_{uuid.uuid4().hex[:8]}", f"user_{uuid.uuid4().hex[:8]}"
    email = f"{old}@example.com"
    async with session_factory() as db:
        await get_or_create_user(db, {"uid": old, "email": email})
        await db.commit()
    await archive_account(container, old, actor=old)
    async with session_factory() as db:
        fresh = await get_or_create_user(db, {"uid": new, "email": email})
        await db.commit()
    assert fresh.auth_subject == new
