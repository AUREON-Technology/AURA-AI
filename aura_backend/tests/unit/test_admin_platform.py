"""SuperAdmin-only Access guards: last SuperAdmin cannot be demoted or forgotten."""

from api.admin_platform import last_superadmin_block


def test_admin_may_be_changed() -> None:
    assert (
        last_superadmin_block(
            target_role="Admin",
            remaining=1,
            new_role="Developer",
            action="demote",
        )
        is None
    )


def test_last_superadmin_cannot_be_demoted() -> None:
    assert (
        last_superadmin_block(
            target_role="SuperAdmin",
            remaining=1,
            new_role="Admin",
            action="demote",
        )
        == "cannot demote the last SuperAdmin"
    )


def test_superadmin_cannot_change_own_role_when_peers_exist() -> None:
    assert (
        last_superadmin_block(
            target_role="SuperAdmin",
            remaining=2,
            actor_email="root@aura.ai",
            target_email="root@aura.ai",
            new_role="Admin",
            action="demote",
        )
        == "cannot change your own SuperAdmin role"
    )


def test_peer_superadmin_can_be_demoted_when_another_remains() -> None:
    assert (
        last_superadmin_block(
            target_role="SuperAdmin",
            remaining=2,
            actor_email="root@aura.ai",
            target_email="ops@aura.ai",
            new_role="Admin",
            action="demote",
        )
        is None
    )


def test_last_superadmin_cannot_be_forgotten() -> None:
    assert (
        last_superadmin_block(target_role="SuperAdmin", remaining=1, action="forget")
        == "cannot forget the last SuperAdmin"
    )


def test_operator_directory_failure_is_an_error_not_an_empty_list(monkeypatch) -> None:
    """Audit INT-034: a database failure used to answer 200 with ``[]``, which the Access page
    shows as "nobody has access" -- indistinguishable from a real, empty directory."""
    import asyncio

    import pytest
    from fastapi import HTTPException

    import infrastructure.db.base as base
    from api.admin_platform import list_operators

    def broken_factory():
        raise RuntimeError("database is down")

    monkeypatch.setattr(base, "is_configured", lambda: True)
    monkeypatch.setattr(base, "get_session_factory", broken_factory)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(list_operators(user_info={"role": "Admin"}))
    assert caught.value.status_code == 503
    assert "database is down" not in str(caught.value.detail)


class _Rows:
    def __init__(self, user):
        self._user = user

    def scalars(self):
        return self

    def first(self):
        return self._user


def _fake_db(monkeypatch, user, seen: list):
    import infrastructure.db.base as base

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            seen.append(str(statement.compile(compile_kwargs={"literal_binds": True})))
            return _Rows(user)

    monkeypatch.setattr(base, "is_configured", lambda: True)
    monkeypatch.setattr(base, "get_session_factory", lambda: (lambda: _Session()))


def test_lookup_finds_a_person_by_email_case_insensitively(monkeypatch) -> None:
    """The console's Users page: an email becomes the account subject the plan routes take."""
    import asyncio
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from api.admin_platform import lookup_user

    user = SimpleNamespace(email="Ann@Example.com", auth_subject="uid-ann", display_name="Ann",
                           role="Developer", role_assigned_at=datetime.now(timezone.utc))
    seen: list = []
    _fake_db(monkeypatch, user, seen)
    found = asyncio.run(lookup_user(email="  ann@example.COM ", user_info={"email": "sa@x"}))
    assert found == {"email": "Ann@Example.com", "subject": "uid-ann", "display_name": "Ann",
                     "role": "Developer", "granted_by": found["granted_by"]}
    assert "lower(users.email) = 'ann@example.com'" in seen[0]


def test_lookup_of_someone_who_never_signed_in_is_404_and_an_empty_email_422(monkeypatch) -> None:
    import asyncio

    import pytest
    from fastapi import HTTPException

    from api.admin_platform import lookup_user

    _fake_db(monkeypatch, None, [])
    with pytest.raises(HTTPException) as missing:
        asyncio.run(lookup_user(email="nobody@example.com", user_info={}))
    assert missing.value.status_code == 404
    with pytest.raises(HTTPException) as empty:
        asyncio.run(lookup_user(email="  ", user_info={}))
    assert empty.value.status_code == 422


def test_lookup_is_superadmin_only(monkeypatch) -> None:
    import inspect

    import pytest
    from fastapi import HTTPException

    import services.rbac as rbac
    from api.admin_platform import lookup_user

    guard = inspect.signature(lookup_user).parameters["user_info"].default.dependency
    monkeypatch.setattr(rbac, "get_user_role", lambda info: info["claimed"])
    with pytest.raises(HTTPException) as refused:
        guard(user_info={"claimed": "Admin"})
    assert refused.value.status_code == 403
    assert guard(user_info={"claimed": "SuperAdmin"})["role"] == "SuperAdmin"
