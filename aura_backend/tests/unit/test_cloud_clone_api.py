"""``POST/GET /api/v3/cloud/sessions/{id}/clone`` (ADR-072 WP-10): off by default, owner-scoped,
returns at once, gated like every route that opens the server sandbox."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.config.settings import load_settings  # noqa: E402
from aura_core.container import Container  # noqa: E402
from aura_core.domain.cloud_clone import CloneLimits  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.tools.cloud_clone import CloneService  # noqa: E402

from .test_cloud_clone import _Runner  # noqa: E402
from .test_cloud_git_transfer import _LocalRemoteGit  # noqa: E402

A = {"Authorization": "Bearer alice"}
B = {"Authorization": "Bearer bob"}
T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _client(monkeypatch, tmp_path, *, enabled=True, wire=True):
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true" if enabled else "false")
    container = Container(load_settings(refresh=True, validate=False))
    container.clock = FrozenClock(T0)

    async def allow(_subject):
        return None

    container.cloud_gate = SimpleNamespace(require_for_server_sandbox=allow)  # the gate has its own tests
    if wire:
        git = _LocalRemoteGit(tmp_path / "remotes", timeout_s=60.0)
        git.make_remote("acme/widgets", {"README.md": "hi\n"})
        root = tmp_path / "ws"
        root.mkdir()

        async def open_ws(user, repo):
            return SimpleNamespace(handle="h", evicted=())

        container.cloud_clone = CloneService(
            store=container.cloud_sessions, clock=container.clock, limits=CloneLimits(), host_git=git,
            runner=_Runner(root), open_workspace=open_ws, watch_interval_s=0.02,
        )

    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), email=f"{header[7:]}@example.com", email_verified=True)

    return TestClient(build_app(container, authenticator=authenticator)), container


def _wait_ready(client, sid, headers=A):
    for _ in range(200):
        body = client.get(f"/api/v3/cloud/sessions/{sid}/clone", headers=headers).json()["clone"]
        if body and body["state"] in ("ready", "failed"):
            return body
        time.sleep(0.02)
    raise AssertionError("clone did not finish")


def test_routes_are_404_while_cloud_sessions_are_off(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, enabled=False, wire=False)
    with client:
        assert client.post("/api/v3/cloud/sessions/abc/clone", headers=A).status_code == 404
        assert client.get("/api/v3/cloud/sessions/abc/clone", headers=A).status_code == 404


def test_without_a_clone_service_the_route_says_so_not_500(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, wire=False)
    with client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/widgets"}, headers=A).json()["session_id"]
        assert client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A).status_code == 404


def test_a_clone_returns_202_at_once_then_reaches_ready_and_shows_on_the_session(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path)
    with client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/widgets"}, headers=A).json()["session_id"]
        assert client.get(f"/api/v3/cloud/sessions/{sid}/clone", headers=A).json()["clone"] is None

        started = client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A)
        assert started.status_code == 202 and started.json()["clone"]["state"] == "queued"

        assert _wait_ready(client, sid)["state"] == "ready"
        session = client.get(f"/api/v3/cloud/sessions/{sid}", headers=A).json()
        assert session["clone"]["state"] == "ready" and session["clone"]["path"] == "widgets"
        listed = client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"][0]
        assert listed["clone"]["state"] == "ready"

        again = client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A)
        assert again.status_code == 200 and again.json()["clone"]["state"] == "ready"


def test_another_person_gets_404_not_403_and_starts_nothing(monkeypatch, tmp_path) -> None:
    client, container = _client(monkeypatch, tmp_path)
    with client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/widgets"}, headers=A).json()["session_id"]
        assert client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=B).status_code == 404
        assert client.get(f"/api/v3/cloud/sessions/{sid}/clone", headers=B).status_code == 404
        assert client.get(f"/api/v3/cloud/sessions/{sid}/clone", headers=A).json()["clone"] is None


def test_a_failed_clone_shows_its_reason_code(monkeypatch, tmp_path) -> None:
    client, container = _client(monkeypatch, tmp_path)
    container.cloud_clone._limits = CloneLimits(max_repo_bytes=1)
    with client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/widgets"}, headers=A).json()["session_id"]
        client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A)
        body = _wait_ready(client, sid)
        assert body["state"] == "failed" and body["reason_code"] == "clone_repo_too_large" and body["message"]
        retry = client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A)
        assert retry.status_code == 202 and retry.json()["clone"]["attempts"] == 2


def test_the_customer_gate_runs_before_a_clone_starts(monkeypatch, tmp_path) -> None:
    from aura_core.domain.errors import CloudRefusedError

    client, container = _client(monkeypatch, tmp_path)

    class Refusing:
        async def require_for_server_sandbox(self, subject):
            raise CloudRefusedError("engineer_not_entitled", "not on your plan")

    container.cloud_gate = Refusing()
    with client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/widgets"}, headers=A).json()["session_id"]
        refused = client.post(f"/api/v3/cloud/sessions/{sid}/clone", headers=A)
        assert refused.status_code == 403 and refused.json()["error"] == "engineer_not_entitled"
        assert client.get(f"/api/v3/cloud/sessions/{sid}/clone", headers=A).json()["clone"] is None
