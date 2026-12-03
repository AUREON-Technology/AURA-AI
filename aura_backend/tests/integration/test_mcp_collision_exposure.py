"""MCP tool-name collisions are visible to an operator, not only in a log line (KAN-41)."""

from __future__ import annotations

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_service import _build_authenticator

ENTRY = {
    "tool": "mcp_s_a_b", "server": "s", "mcp_name": "a_b",
    "collides_with_server": "s", "collides_with_name": "a-b",
}


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: "Admin" if claims["uid"] == "root" else "User")


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str) -> dict:
    return {"authorization": f"Bearer {person}"}


def test_readiness_reports_only_a_count_and_never_gates(client, container) -> None:
    container.mcp_tool_collisions = (ENTRY,)
    response = client.get("/health/ready")
    assert response.json()["mcp"] == {"enabled": False, "collisions": 1}
    assert "mcp_s_a_b" not in response.text  # unauthenticated: no tool or server names
    assert response.status_code == 200 or response.json()["healthy"] is False  # unchanged by the count


def test_the_admin_status_lists_each_skipped_tool(client, container) -> None:
    container.mcp_tool_collisions = (ENTRY,)
    mcp = client.get("/api/v3/admin/status", headers=_as("root")).json()["mcp"]
    assert mcp["collisions"] == 1 and mcp["skipped"] == [ENTRY]


def test_a_user_cannot_read_the_detail(client, container) -> None:
    container.mcp_tool_collisions = (ENTRY,)
    assert client.get("/api/v3/admin/status", headers=_as("alice")).status_code == 403


def test_with_nothing_skipped_the_report_is_empty(client) -> None:
    mcp = client.get("/api/v3/admin/status", headers=_as("root")).json()["mcp"]
    assert mcp["collisions"] == 0 and mcp["skipped"] == []
