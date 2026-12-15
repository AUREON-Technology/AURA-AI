"""A placeholder email is replaced by the person's real one the next time they sign in.

``@unknown.local`` rows exist because some paths create the user row before any token with an
email has been seen (``aura_core/adapters/postgres_app_users.ensure_user_id``). The Access page
finds people by exact email, so such a person could never be given a role, even after signing in
with a verified address: ``get_or_create_user`` found the row by subject and never touched its
email. Found live on 2026-11-22: a Google account that had first reached the API through a path
with no email signed in on the web, and "Set to Developer" answered "no user with that email".
"""

from __future__ import annotations

import uuid
from typing import Self

import pytest
from sqlalchemy.exc import IntegrityError

from infrastructure.db.models import User
from infrastructure.db.user_repo import get_or_create_user

SUBJECT = "113000000000000000001"
PLACEHOLDER = f"{SUBJECT}@unknown.local"
REAL = "person@example.com"


class _Result:
    def __init__(self, rows: list[User]) -> None:
        self._rows = rows

    def scalar_one_or_none(self) -> User | None:
        return self._rows[0] if self._rows else None


class _Db:
    """The two lookups ``get_or_create_user`` makes, answered from a list of rows: by
    ``auth_subject``, and by email (case-insensitively, as the query lowers the column)."""

    def __init__(self, *users: User) -> None:
        self.users = list(users)

    async def execute(self, statement) -> _Result:
        compiled = statement.compile()
        sql, value = str(compiled), next(iter(compiled.params.values()))
        if "users.auth_subject =" in sql:
            rows = [u for u in self.users if u.auth_subject == value]
        elif "lower(users.email)" in sql:
            rows = [u for u in self.users if u.email.lower() == str(value).lower()]
        else:
            raise AssertionError(f"unexpected query: {sql}")
        return _Result(rows)

    def add(self, user: User) -> None:
        self.users.append(user)

    async def flush(self) -> None:
        # ``users.email`` and ``users.auth_subject`` are UNIQUE; enforce them as Postgres does,
        # so a test cannot pass on an insert production would refuse (F-01: the fake used to
        # accept a duplicate email, and the 500 it causes in production went unseen).
        for column in ("email", "auth_subject"):
            values = [str(getattr(u, column)) for u in self.users]
            if len(values) != len(set(values)):
                raise IntegrityError("INSERT INTO users", {}, Exception(f"duplicate {column}"))

    def begin_nested(self) -> _Savepoint:
        return _Savepoint(self)


class _Savepoint:
    """``AsyncSession.begin_nested()``: on an error, what was added inside it is undone."""

    def __init__(self, db: _Db) -> None:
        self._db = db

    async def __aenter__(self) -> Self:
        self._before = list(self._db.users)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            self._db.users = self._before
        return False


def _row(subject: str, email: str, role: str = "User") -> User:
    return User(id=uuid.uuid4(), auth_subject=subject, email=email, display_name="", role=role)


def _token(email: str | None = REAL, *, verified: bool = True, uid: str = SUBJECT) -> dict:
    info: dict = {"uid": uid, "name": "Person", "email_verified": verified}
    if email is not None:
        info["email"] = email
    return info


@pytest.mark.asyncio
async def test_placeholder_email_becomes_the_verified_one() -> None:
    row = _row(SUBJECT, PLACEHOLDER)
    user = await get_or_create_user(_Db(row), _token())
    assert user is row
    assert row.email == REAL


@pytest.mark.asyncio
async def test_an_unverified_email_is_not_trusted_to_replace_it() -> None:
    row = _row(SUBJECT, PLACEHOLDER)
    await get_or_create_user(_Db(row), _token(verified=False))
    assert row.email == PLACEHOLDER


@pytest.mark.asyncio
async def test_a_token_without_an_email_leaves_the_placeholder() -> None:
    row = _row(SUBJECT, PLACEHOLDER)
    await get_or_create_user(_Db(row), _token(email=None))
    assert row.email == PLACEHOLDER


@pytest.mark.asyncio
async def test_a_token_that_is_itself_a_placeholder_changes_nothing() -> None:
    row = _row(SUBJECT, PLACEHOLDER)
    await get_or_create_user(_Db(row), _token(email="someone-else@unknown.local"))
    assert row.email == PLACEHOLDER


@pytest.mark.asyncio
async def test_an_email_another_account_has_is_never_taken_over() -> None:
    row = _row(SUBJECT, PLACEHOLDER)
    other = _row("firebase-uid-xyz", "Person@Example.com")
    await get_or_create_user(_Db(row, other), _token())
    assert row.email == PLACEHOLDER
    assert other.email == "Person@Example.com"


@pytest.mark.asyncio
async def test_a_real_email_is_not_overwritten_by_a_different_one() -> None:
    row = _row(SUBJECT, "kept@example.com")
    await get_or_create_user(_Db(row), _token())
    assert row.email == "kept@example.com"


@pytest.mark.asyncio
async def test_the_role_is_never_written() -> None:
    row = _row(SUBJECT, PLACEHOLDER, role="Developer")
    await get_or_create_user(_Db(row), _token())
    assert row.role == "Developer"


@pytest.mark.asyncio
async def test_a_new_subject_still_gets_a_row_with_the_token_email() -> None:
    db = _Db()
    user = await get_or_create_user(db, _token(uid="fresh-uid"))
    assert db.users == [user]
    assert user.email == REAL and user.role == "User"


@pytest.mark.asyncio
async def test_a_new_subject_without_an_email_gets_the_placeholder() -> None:
    db = _Db()
    user = await get_or_create_user(db, _token(email=None, uid="fresh-uid"))
    assert user.email == "fresh-uid@unknown.local"


# --- audit W-06: a new subject arriving with an address another account holds is logged, not linked ---

@pytest.mark.asyncio
async def test_new_subject_with_held_email_is_warned_not_linked(caplog) -> None:
    holder = User(id=uuid.uuid4(), auth_subject=SUBJECT, email=REAL, display_name="")
    db = _Db(holder)

    with caplog.at_level("WARNING", logger="aura_backend.user_repo"):
        user = await get_or_create_user(db, {"uid": "FirebaseUid0000000000000000028", "email": REAL.upper(),
                                              "email_verified": True, "sign_in_provider": "password"})

    assert holder.auth_subject == SUBJECT and user is not holder  # nothing linked or moved
    text = caplog.text
    assert SUBJECT in text and "NOT linked" in text
    assert REAL not in text and REAL.upper() not in text  # subjects only, never the address


# --- F-01: that sign-in used to end in a 500 (users_email_key), on every legacy route ---

@pytest.mark.asyncio
async def test_new_subject_with_held_email_gets_its_own_row_under_a_placeholder() -> None:
    holder = _row(SUBJECT, REAL)
    db = _Db(holder)
    user = await get_or_create_user(db, _token(email=REAL.upper(), uid="fresh-uid"))
    assert user is not holder and user.auth_subject == "fresh-uid"
    assert user.email == "fresh-uid@unknown.local"
    assert holder.email == REAL and holder.auth_subject == SUBJECT  # nothing moved or linked
    # Signing in again finds the same row, and its placeholder is kept, never the held address.
    again = await get_or_create_user(db, _token(email=REAL, uid="fresh-uid"))
    assert again is user and again.email == "fresh-uid@unknown.local"


class _RacingDb(_Db):
    """The email is free when looked up, and taken by a concurrent sign-in before the insert."""

    def __init__(self, racer: User) -> None:
        super().__init__()
        self._racer = racer
        self._raced = False

    def begin_nested(self) -> _Savepoint:
        if not self._raced:  # another transaction commits just before our insert
            self._raced = True
            self.users.insert(0, self._racer)
        return super().begin_nested()


@pytest.mark.asyncio
async def test_email_taken_between_lookup_and_insert_falls_back_to_the_placeholder() -> None:
    db = _RacingDb(_row("other-subject", REAL))
    user = await get_or_create_user(db, _token(uid="fresh-uid"))
    assert user.auth_subject == "fresh-uid" and user.email == "fresh-uid@unknown.local"


@pytest.mark.asyncio
async def test_same_subject_created_concurrently_returns_that_row() -> None:
    racer = _row("fresh-uid", REAL)
    db = _RacingDb(racer)
    user = await get_or_create_user(db, _token(uid="fresh-uid"))
    assert user is racer and [u.auth_subject for u in db.users] == ["fresh-uid"]
