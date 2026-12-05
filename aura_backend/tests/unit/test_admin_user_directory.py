"""The Users page's directory (every person who signed in) and the sign-in invitation for someone
who has not."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import infrastructure.db.base as base
from api.admin_platform import MAX_DIRECTORY_PAGE, invite_to_sign_in, list_users


def _user(n: int, **extra):
    fields = dict(email=f"p{n:03d}@example.com", auth_subject=f"uid-{n}", display_name=f"Person {n}",
                  role="User", role_assigned_at=None, role_assigned_by=None,
                  created_at=datetime(2026, 11, 1, tzinfo=timezone.utc))
    fields.update(extra)
    return SimpleNamespace(**fields)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


def _fake_db(monkeypatch, rows, seen):
    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            seen.append(str(statement.compile(compile_kwargs={"literal_binds": True})))
            return _Result(rows)

    monkeypatch.setattr(base, "is_configured", lambda: True)
    monkeypatch.setattr(base, "get_session_factory", lambda: (lambda: _Session()))


def test_a_page_lists_people_and_says_where_the_next_starts(monkeypatch) -> None:
    seen: list = []
    _fake_db(monkeypatch, [_user(i) for i in range(3)], seen)  # one more than the page of 2
    page = asyncio.run(list_users(q="", limit=2, after=None, user_info={}))
    assert [u["email"] for u in page["users"]] == ["p000@example.com", "p001@example.com"]
    assert page["next"] == "p001@example.com"
    assert page["users"][0]["subject"] == "uid-0" and page["users"][0]["role"] == "User"
    assert "LIMIT 3" in seen[0]


def test_the_last_page_has_no_next(monkeypatch) -> None:
    _fake_db(monkeypatch, [_user(0), _user(1)], [])
    page = asyncio.run(list_users(q="", limit=2, after=None, user_info={}))
    assert len(page["users"]) == 2 and page["next"] is None


def test_search_and_cursor_are_part_of_the_query_and_the_page_size_is_capped(monkeypatch) -> None:
    seen: list = []
    _fake_db(monkeypatch, [], seen)
    asyncio.run(list_users(q=" 50%_Off ", limit=100000, after="P010@Example.com", user_info={}))
    sql = seen[0]
    assert f"LIMIT {MAX_DIRECTORY_PAGE + 1}" in sql
    assert "lower(users.email) > 'p010@example.com'" in sql
    assert "50\\%\\_off" in sql  # the user's % and _ are matched literally


def test_a_database_failure_is_an_error_not_an_empty_directory(monkeypatch) -> None:
    def broken():
        raise RuntimeError("down")

    monkeypatch.setattr(base, "is_configured", lambda: True)
    monkeypatch.setattr(base, "get_session_factory", lambda: (lambda: SimpleNamespace(
        __aenter__=broken)))
    with pytest.raises(HTTPException) as caught:
        asyncio.run(list_users(q="", limit=5, after=None, user_info={}))
    assert caught.value.status_code == 503


class _Notifier:
    def __init__(self, fail=False):
        self.sent, self.failures, self._fail = [], 0, fail

    async def sign_in_invite(self, to, inviter):
        if self._fail:
            self.failures += 1
        else:
            self.sent.append((to, inviter))


def _request(notifier):
    app = SimpleNamespace(state=SimpleNamespace(aura=SimpleNamespace(billing=SimpleNamespace(notifier=notifier), audit=None)))
    return SimpleNamespace(app=app, headers={}, client=None)


def _invite(email, notifier, rows):
    return asyncio.run(invite_to_sign_in(SimpleNamespace(email=email), _request(notifier), user_info={"email": "sa@x.com"}))


def test_someone_without_an_account_is_emailed_to_sign_in(monkeypatch) -> None:
    _fake_db(monkeypatch, [], [])
    notifier = _Notifier()
    assert _invite(" new@example.com ", notifier, []) == {"email": "new@example.com", "sent": True}
    assert notifier.sent == [("new@example.com", "sa@x.com")]


def test_someone_who_already_signed_in_is_409_and_nothing_is_sent(monkeypatch) -> None:
    _fake_db(monkeypatch, [_user(1)], [])
    notifier = _Notifier()
    with pytest.raises(HTTPException) as caught:
        _invite("p001@example.com", notifier, [])
    assert caught.value.status_code == 409 and notifier.sent == []


@pytest.mark.parametrize("bad", ["nobody", "a@b", "a@b.com, c@d.com", "a b@c.com"])
def test_a_bad_address_is_422(monkeypatch, bad) -> None:
    _fake_db(monkeypatch, [], [])
    with pytest.raises(HTTPException) as caught:
        _invite(bad, _Notifier(), [])
    assert caught.value.status_code == 422


def test_email_off_is_503_and_a_failed_send_is_502(monkeypatch) -> None:
    _fake_db(monkeypatch, [], [])
    with pytest.raises(HTTPException) as off:
        _invite("new@example.com", None, [])
    assert off.value.status_code == 503
    with pytest.raises(HTTPException) as failed:
        _invite("new@example.com", _Notifier(fail=True), [])
    assert failed.value.status_code == 502
