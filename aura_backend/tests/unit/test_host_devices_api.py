"""``GET /host/devices``: the caller's paired computers and whether each is online right now."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.host_agent import HostAgentRegistry, HostAgentSession  # noqa: E402
from tests.unit.test_workspace_lifecycle_api import ALICE, AUTH_A, AUTH_B, _app  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402

DESK = {"device_id": "dev-desk", "name": "Work desktop", "kind": "daemon", "created_at": "2026-12-01T00:00:00+00:00"}
LAPTOP = {"device_id": "dev-laptop", "name": "Laptop", "kind": "daemon", "created_at": "2026-11-01T00:00:00+00:00"}
APP = {"device_id": "dev-app", "name": "Desktop app", "kind": "app", "created_at": "2026-11-01T00:00:00+00:00"}


def _daemon(registry, user: str, device_id: str, *, remote_control=True):
    async def send(frame):
        session.resolve({"type": "result", "id": frame["id"], "result": {"roots": [], "remote_control": remote_control}})

    session = HostAgentSession(UserId(user), send, device_id=device_id)
    return session


def _wire(container, devices, registry=None):
    container.paired_device_lister = lambda uid: list(devices) if uid == ALICE else []
    container.host_agent_registry = registry or HostAgentRegistry()


def test_a_deployment_without_a_device_registry_says_unsupported(container) -> None:
    container.paired_device_lister = None
    with TestClient(_app(container)) as client:
        assert client.get("/api/v3/host/devices", headers=AUTH_A).json() == {"supported": False, "devices": []}


def test_each_computer_is_online_or_not_and_app_sign_ins_are_not_listed(container) -> None:
    registry = HostAgentRegistry()
    _wire(container, [DESK, LAPTOP, APP], registry)
    with TestClient(_app(container)) as client:
        client.portal.call(registry.register, _daemon(registry, ALICE, "dev-desk"))
        body = client.get("/api/v3/host/devices", headers=AUTH_A).json()
    assert body["supported"] is True
    by_id = {d["device_id"]: d for d in body["devices"]}
    assert set(by_id) == {"dev-desk", "dev-laptop"}
    assert by_id["dev-desk"]["online"] is True and by_id["dev-desk"]["remote_control"] is True
    assert by_id["dev-laptop"]["online"] is False and by_id["dev-laptop"]["remote_control"] is None
    assert by_id["dev-desk"]["name"] == "Work desktop"


def test_last_seen_comes_from_the_cache_when_known(container) -> None:
    _wire(container, [LAPTOP])
    at = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
    with TestClient(_app(container)) as client:
        client.portal.call(container.host_last_seen.mark, ALICE, "dev-laptop", at)
        body = client.get("/api/v3/host/devices", headers=AUTH_A).json()
    assert body["devices"][0]["last_seen"] == at.isoformat()


def test_a_computer_that_does_not_answer_is_online_with_unknown_remote_control(container) -> None:
    registry = HostAgentRegistry()
    _wire(container, [DESK], registry)

    async def send(frame):
        session.resolve({"type": "error", "id": frame["id"], "message": "unknown method"})

    session = HostAgentSession(UserId(ALICE), send, device_id="dev-desk")
    with TestClient(_app(container)) as client:
        client.portal.call(registry.register, session)
        [device] = client.get("/api/v3/host/devices", headers=AUTH_A).json()["devices"]
    assert device["online"] is True and device["remote_control"] is None


def test_another_person_sees_only_their_own(container) -> None:
    _wire(container, [DESK])
    with TestClient(_app(container)) as client:
        assert client.get("/api/v3/host/devices", headers=AUTH_B).json()["devices"] == []
