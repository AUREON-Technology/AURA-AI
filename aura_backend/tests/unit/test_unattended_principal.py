"""The identity of an owner when no request carries it (KAN-284, ADR-087 section 7).

Never more than the person has: with no token there is no verified email, so the email lists grant nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

import aura_service  # noqa: E402
from infrastructure.db import user_repo  # noqa: E402
from services import jwt_auth  # noqa: E402

SETTINGS = SimpleNamespace(security=SimpleNamespace(
    admin_roles=("SuperAdmin", "Admin"), engineer_agent_roles=("Developer",), project_data_roles=(),
    ops_read_roles=(),
))


@pytest.fixture
def assigned(monkeypatch):
    roles: dict[str, str] = {}

    async def assigned_role(subject: str):
        return roles.get(subject)

    monkeypatch.setattr(user_repo, "assigned_role", assigned_role)
    monkeypatch.setattr(jwt_auth, "account_erased_and_not_reinstated", lambda uid: False)
    return roles


async def test_the_operators_assignment_decides_the_capabilities(assigned) -> None:
    resolve = aura_service._build_unattended_principal(SETTINGS)
    assigned["dev"] = "Developer"
    developer = await resolve("dev")
    assert developer.role == "Developer" and developer.capabilities == ("engineer_agent",)
    assert developer.user_id.value == "dev" and developer.email_verified is False
    plain = await resolve("someone")
    assert plain.role == "User" and plain.capabilities == ()


async def test_an_email_list_grants_nothing_without_a_verified_token(assigned, monkeypatch) -> None:
    monkeypatch.setenv("SUPERADMIN_EMAILS", "boss@example.test")
    assert (await aura_service._build_unattended_principal(SETTINGS)("boss")).role == "User"


async def test_an_erased_account_and_a_reserved_name_have_no_identity(assigned, monkeypatch) -> None:
    resolve = aura_service._build_unattended_principal(SETTINGS)
    assert await resolve("service:abc") is None
    monkeypatch.setattr(jwt_auth, "account_erased_and_not_reinstated", lambda uid: uid == "gone")
    assert await resolve("gone") is None


async def test_the_role_is_read_strictly_so_an_outage_is_not_a_demotion(assigned, monkeypatch) -> None:
    async def assigned_role(subject: str):
        assert user_repo._strict_role_lookup.get(), "an unreadable assignment must raise"
        raise user_repo.RoleLookupUnavailable("down")

    monkeypatch.setattr(user_repo, "assigned_role", assigned_role)
    with pytest.raises(user_repo.RoleLookupUnavailable):
        await aura_service._build_unattended_principal(SETTINGS)("dev")
