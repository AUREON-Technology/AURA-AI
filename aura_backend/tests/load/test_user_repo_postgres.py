"""F-01 against a real Postgres: a new subject whose email another account holds gets its own row.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN. The database
is built by ``alembic upgrade head``.

What the unit fake cannot show and this does: ``users_email_key`` really refuses the insert, the
savepoint really leaves the caller's transaction usable afterwards (Postgres aborts a transaction
on any error), and two sessions racing to create the same subject both end on one row. Before the
fix the first case raised ``IntegrityError``, which every legacy route (``/me``, ``/sync``,
``/chats``, ``/insights``) answered with a 500.
"""

from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from infrastructure.db.base import with_asyncpg_driver
from infrastructure.db.models import User
from infrastructure.db.user_repo import get_or_create_user
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
EMAIL = "returning@example.com"


@pytest.fixture
async def sessions():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "user_repo") as url:
        engine = create_async_engine(with_asyncpg_driver(url))
        try:
            yield async_sessionmaker(engine, expire_on_commit=False)
        finally:
            await engine.dispose()


def _token(uid: str, email: str = EMAIL) -> dict:
    return {"uid": uid, "email": email, "name": "Person", "email_verified": True}


async def _rows(make) -> list[tuple[str, str]]:
    async with make() as db:
        result = await db.execute(select(User.auth_subject, User.email).order_by(User.created_at))
        return [tuple(r) for r in result.all()]


async def test_new_subject_with_held_email_gets_a_placeholder_row(sessions) -> None:
    async with sessions() as db, db.begin():
        holder = await get_or_create_user(db, _token("google-sub-1"))
    async with sessions() as db, db.begin():
        user = await get_or_create_user(db, _token("firebase-uid-2"))
        # The transaction is still usable after the refused insert.
        assert (await db.execute(select(func.count()).select_from(User))).scalar_one() == 2
    assert user.id != holder.id
    assert await _rows(sessions) == [
        ("google-sub-1", EMAIL),
        ("firebase-uid-2", "firebase-uid-2@unknown.local"),
    ]
    # And again: found by subject, placeholder kept, never the held address.
    async with sessions() as db, db.begin():
        again = await get_or_create_user(db, _token("firebase-uid-2"))
    assert again.id == user.id and again.email == "firebase-uid-2@unknown.local"


async def test_two_sessions_creating_one_subject_end_on_one_row(sessions) -> None:
    async def sign_in():
        async with sessions() as db, db.begin():
            return (await get_or_create_user(db, _token("racing-uid", "racer@example.com"))).id

    first, second = await asyncio.gather(sign_in(), sign_in())
    assert first == second
    assert await _rows(sessions) == [("racing-uid", "racer@example.com")]
