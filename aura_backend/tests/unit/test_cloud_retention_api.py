"""WP-07 over HTTP: deleting a session removes its chat and turn logs; the retention trigger is
Super Admin only and can only ever be more cautious than the settings."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.config.settings import load_settings  # noqa: E402
from aura_core.container import Container  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import SessionId, UserId  # noqa: E402

A = {"Authorization": "Bearer alice"}
B = {"Authorization": "Bearer bob"}
ROOT = {"Authorization": "Bearer root"}
T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _client(monkeypatch, **env):
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    container = Container(load_settings(refresh=True, validate=False))
    clock = FrozenClock(T0)
    container.clock = clock
    container.cloud_retention._clock = clock

    async def authenticator(request):
        who = request.headers.get("authorization", "")[7:]
        if who not in ("alice", "bob", "root"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(who), email=f"{who}@example.com", email_verified=True,
                         role="SuperAdmin" if who == "root" else "User")

    return TestClient(build_app(container, authenticator=authenticator)), container, clock


@pytest.fixture
def on(monkeypatch):
    client, container, clock = _client(monkeypatch)
    with client:
        yield client, container, clock


async def _seed_chat_and_run(container, owner: str, sid: str) -> None:
    await container.episodic.append(SessionId(sid), UserId(owner), user_message="m", assistant_message="a")
    await container.turn_run_log.open(f"run-{sid}", owner, f"{owner}:{sid}")
    await container.turn_run_log.append(f"run-{sid}", "token", {"text": "x"})


def test_deleting_a_session_removes_its_chat_and_turn_logs(on) -> None:
    import asyncio

    client, container, _ = on
    sid = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]
    asyncio.run(_seed_chat_and_run(container, "alice", sid))

    gone = client.delete(f"/api/v3/cloud/sessions/{sid}", headers=A)

    assert gone.status_code == 200 and gone.json()["deleted"] is True
    assert client.get(f"/api/v3/cloud/sessions/{sid}", headers=A).status_code == 404
    assert asyncio.run(container.turn_run_log.meta(f"run-{sid}")) is None
    history = asyncio.run(container.episodic.history(SessionId(sid), UserId("alice")))[0]
    assert len(history.messages) == 0


def test_deleting_twice_is_a_404_not_an_error(on) -> None:
    client, _, _ = on
    sid = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]
    assert client.delete(f"/api/v3/cloud/sessions/{sid}", headers=A).status_code == 200
    assert client.delete(f"/api/v3/cloud/sessions/{sid}", headers=A).status_code == 404


def test_bob_cannot_delete_alices_session_chat_or_logs(on) -> None:
    import asyncio

    client, container, _ = on
    sid = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]
    asyncio.run(_seed_chat_and_run(container, "alice", sid))

    assert client.delete(f"/api/v3/cloud/sessions/{sid}", headers=B).status_code == 404

    assert client.get(f"/api/v3/cloud/sessions/{sid}", headers=A).status_code == 200
    assert asyncio.run(container.turn_run_log.meta(f"run-{sid}")) is not None
    assert len(asyncio.run(container.episodic.history(SessionId(sid), UserId("alice")))[0].messages) == 2


def test_a_failed_cleanup_keeps_the_record_and_says_so(on) -> None:
    client, container, _ = on
    sid = client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"}).json()["session_id"]

    async def broken(owner: str, session_id: str) -> None:
        raise RuntimeError("down")

    container.cloud_retention._clear_chat = broken
    refused = client.delete(f"/api/v3/cloud/sessions/{sid}", headers=A)

    assert refused.status_code == 503 and refused.json()["deleted"] is False
    assert client.get(f"/api/v3/cloud/sessions/{sid}", headers=A).status_code == 200


class TestAdminTrigger:
    def test_it_is_super_admin_only(self, on) -> None:
        client, _, _ = on
        for headers in (A, B):
            assert client.get("/api/v3/admin/cloud-retention", headers=headers).status_code == 403
            assert client.post("/api/v3/admin/cloud-retention/run", headers=headers, json={}).status_code == 403
        assert client.get("/api/v3/admin/cloud-retention").status_code in (401, 403)

    def test_it_defaults_to_dry_run_and_the_settings_default_to_not_deleting(self, on) -> None:
        client, _, clock = on
        client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"})
        clock.advance(40 * 86400)

        status = client.get("/api/v3/admin/cloud-retention", headers=ROOT).json()
        assert status["deletes"] is False and status["dry_run"] is True and status["retention_days"] == 30

        run = client.post("/api/v3/admin/cloud-retention/run", headers=ROOT, json={})
        assert run.status_code == 200 and run.json()["mode"] == "dry_run" and run.json()["candidates"] == 1
        assert len(client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"]) == 1

    def test_asking_for_a_real_run_cannot_override_dry_run_settings(self, on) -> None:
        client, _, clock = on
        client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/app"})
        clock.advance(40 * 86400)
        run = client.post("/api/v3/admin/cloud-retention/run", headers=ROOT, json={"dry_run": False})
        assert run.json()["mode"] == "dry_run" and run.json()["deleted"] == 0

    def test_with_both_switches_set_a_real_run_deletes_only_what_is_old_enough(self, monkeypatch) -> None:
        client, _, clock = _client(monkeypatch, AURA_CLOUD_RETENTION_ENABLED="true",
                                   AURA_CLOUD_RETENTION_DRY_RUN="false")
        with client:
            client.post("/api/v3/cloud/sessions", headers=A, json={"repo": "acme/old"})
            clock.advance(29 * 86400)
            client.post("/api/v3/cloud/sessions", headers=B, json={"repo": "acme/new"})
            clock.advance(2 * 86400)  # Alice's is 31 days old, Bob's 2

            forced = client.post("/api/v3/admin/cloud-retention/run", headers=ROOT, json={})
            assert forced.json()["mode"] == "dry_run"  # the default body is cautious
            real = client.post("/api/v3/admin/cloud-retention/run", headers=ROOT, json={"dry_run": False})

            assert real.json()["mode"] == "enforce" and real.json()["deleted"] == 1
            assert client.get("/api/v3/cloud/sessions", headers=A).json()["sessions"] == []
            assert len(client.get("/api/v3/cloud/sessions", headers=B).json()["sessions"]) == 1
            again = client.post("/api/v3/admin/cloud-retention/run", headers=ROOT, json={"dry_run": False})
            assert again.json()["deleted"] == 0 and again.json()["failed"] == 0
