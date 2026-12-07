"""``/api/v3/cloud/sessions`` (ADR-072 WP-03): off by default, owner-scoped, one open session per repo."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.config.settings import load_settings  # noqa: E402
from aura_core.container import Container  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402

A = {"Authorization": "Bearer alice"}
B = {"Authorization": "Bearer bob"}
T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _client(monkeypatch, *, enabled: bool):
    if enabled:
        monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    else:
        monkeypatch.delenv("AURA_CLOUD_SESSIONS_ENABLED", raising=False)
    container = Container(load_settings(refresh=True, validate=False))
    container.clock = FrozenClock(T0)

    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), email=f"{header[7:]}@example.com", email_verified=True)

    return TestClient(build_app(container, authenticator=authenticator)), container


@pytest.fixture
def on(monkeypatch):
    client, container = _client(monkeypatch, enabled=True)
    with client:
        yield client, container


def test_the_flag_defaults_off_and_every_route_is_404(monkeypatch) -> None:
    client, container = _client(monkeypatch, enabled=False)
    assert container.settings.cloud_sessions.enabled is False
    with client:
        assert client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).status_code == 404
        assert client.get("/api/v3/cloud/sessions", headers=A).status_code == 404
        assert client.get("/api/v3/cloud/sessions/x", headers=A).status_code == 404
        assert client.post("/api/v3/cloud/sessions/x/archive", headers=A).status_code == 404
        assert client.delete("/api/v3/cloud/sessions/x", headers=A).status_code == 404
        assert asyncio_run(container.cloud_sessions.list("alice")) == []  # and nothing was written


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


def test_unauthenticated_is_refused(on) -> None:
    client, _ = on
    assert client.get("/api/v3/cloud/sessions").status_code in (401, 403)


def test_create_returns_201_then_the_same_session_with_200(on) -> None:
    client, _ = on
    first = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app", "title": "Fix login"})
    assert first.status_code == 201
    body = first.json()
    assert body["created"] is True and body["repo"] == "acme/app" and body["status"] == "running"
    assert body["title"] == "Fix login" and body["archived_at"] is None
    second = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "Acme/APP"})
    assert second.status_code == 200 and second.json()["created"] is False
    assert second.json()["session_id"] == body["session_id"]
    assert len(client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"]) == 1


@pytest.mark.parametrize("repo", ["acme", "acme/", "a/b/c", "https://github.com/a/b", "acme/app;ls"])
def test_a_malformed_repo_is_a_validation_error(on, repo) -> None:
    client, _ = on
    r = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": repo})
    assert r.status_code in (400, 422)
    assert client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"] == []


def test_get_returns_the_payload_but_list_does_not(on) -> None:
    client, _ = on
    sid = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]
    listed = client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"][0]
    assert "events" not in listed and "output" not in listed
    one = client.get(f"/api/v3/cloud/sessions/{sid}", headers=A).json()
    assert one["events"] == [] and one["text"] == "" and one["output"] == ""


def test_archive_frees_the_repo_and_delete_removes(on) -> None:
    client, _ = on
    first = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]
    arch = client.post(f"/api/v3/cloud/sessions/{first}/archive", headers=A)
    assert arch.status_code == 200 and arch.json()["archived_at"]
    assert client.get(f"/api/v3/cloud/sessions/{first}", headers=A).status_code == 200  # still readable
    second = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"})
    assert second.status_code == 201 and second.json()["session_id"] != first
    assert [s["session_id"] for s in client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"]] == [second.json()["session_id"]]
    deleted = client.delete(f"/api/v3/cloud/sessions/{first}", headers=A).json()
    assert deleted["deleted"] is True and deleted["session_id"] == first and deleted["workspace"] == "skipped"
    assert client.get(f"/api/v3/cloud/sessions/{first}", headers=A).status_code == 404
    assert client.delete(f"/api/v3/cloud/sessions/{first}", headers=A).status_code == 404


def test_two_people_can_each_have_a_session_on_the_same_repo(on) -> None:
    client, _ = on
    a = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"})
    b = client.post("/api/v3/cloud/sessions", headers=B, json={"repo": "acme/app"})
    assert a.status_code == b.status_code == 201 and a.json()["session_id"] != b.json()["session_id"]
