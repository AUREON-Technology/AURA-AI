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


@pytest.fixture(autouse=True)
def not_erased(monkeypatch):
    monkeypatch.setattr(jwt_auth, "account_erased_and_not_reinstated", lambda uid: False)


async def test_an_operators_role_never_reaches_an_unattended_run(monkeypatch) -> None:
    """A consumer web or desktop session of the same uid is capped at User (no device attestation), and a
    schedule does not record which session wrote it, so the run gets no more than the least of them."""

    async def assigned_role(subject: str):
        return "SuperAdmin"

    monkeypatch.setattr(user_repo, "assigned_role", assigned_role)
    monkeypatch.setenv("SUPERADMIN_EMAILS", "boss@example.test")
    boss = await aura_service._build_unattended_principal(SETTINGS)("boss")
    assert boss.role == "User" and boss.capabilities == () and boss.email_verified is False
    assert boss.user_id.value == "boss"


async def test_an_erased_account_and_a_reserved_name_have_no_identity(monkeypatch) -> None:
    resolve = aura_service._build_unattended_principal(SETTINGS)
    assert await resolve("service:abc") is None
    monkeypatch.setattr(jwt_auth, "account_erased_and_not_reinstated", lambda uid: uid == "gone")
    assert await resolve("gone") is None
