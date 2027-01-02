"""``/admin/care``: the SuperAdmin's alone, audited, and it starts nothing by itself (ADR-093)."""

from __future__ import annotations

import asyncio
import itertools
from dataclasses import replace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.care.service import CareService  # noqa: E402
from aura_core.config.settings import CareSettings  # noqa: E402
from aura_core.domain.errors import ConfigurationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from tests.care_store_cases import NOW, a_fault  # noqa: E402

_keys = itertools.count()
ROUTES = [
    ("GET", "", None), ("PUT", "/schedule", {"interval_minutes": 60, "timezone": "UTC"}),
    ("POST", "/schedule/preview", {"interval_minutes": 60, "timezone": "UTC"}), ("PUT", "/paused", {"paused": True}),
    ("POST", "/runs", {}), ("GET", "/runs", None), ("GET", "/faults", None),
    ("POST", "/faults/flt_1/set-aside", {}), ("POST", "/faults/flt_1/reopen", None), ("GET", "/map", None),
    ("PUT", "/alerts", {"on": True}),
]


@pytest.fixture
def client(container, monkeypatch):
    monkeypatch.setattr(container, "care", CareService(container.care_store, container.clock, enabled=True))

    async def authenticator(request):
        role = request.headers.get("authorization", "Bearer SuperAdmin")[7:]
        return Principal(user_id=UserId(f"u-{role}"), email=f"{role}@example.com", role=role, email_verified=True)

    return TestClient(build_app(container, authenticator=authenticator))


def call(client, method: str, path: str, body=None, role: str = "SuperAdmin"):
    return client.request(method, "/api/v3/admin/care" + path, json=body, headers={
        "authorization": f"Bearer {role}", "Idempotency-Key": f"care-{next(_keys)}"})


def audits(container) -> list[str]:
    return [e.action for e in container.audit._events if e.action.startswith("care.")]


@pytest.mark.parametrize("method,path,body", ROUTES)
@pytest.mark.parametrize("role", ["Admin", "User"])
def test_nobody_else_gets_in(client, container, method, path, body, role) -> None:
    assert call(client, method, path, body, role).status_code == 403
    assert audits(container) == []


def test_the_button(client, container) -> None:
    refused = call(client, "POST", "/runs", {})
    assert refused.status_code == 409  # no runner has reported in
    asyncio.run(container.care_store.put_value("runner", {"at": container.clock.now().isoformat()}, container.clock.now()))
    started = call(client, "POST", "/runs", {})
    assert (started.status_code, started.json()["created"]) == (202, True)
    again = call(client, "POST", "/runs", {})
    assert (again.status_code, again.json()["created"]) == (200, False)
    assert again.json()["run"]["id"] == started.json()["run"]["id"]
    seen = call(client, "GET", "").json()
    assert seen["current"]["state"] == "queued" and seen["runner"]["state"] == "ok"
    assert [r["trigger"] for r in call(client, "GET", "/runs").json()["runs"]] == ["button"]
    assert audits(container) == ["care.run"]
    assert call(client, "POST", "/runs", {"job": "upgrade_improve"}).status_code == 422


def test_the_schedule_is_edited_previewed_and_paused(client, container) -> None:
    first = call(client, "GET", "").json()["schedule"]
    assert (first["times"], first["weekdays"], first["timezone"]) == (["00:30"], list(range(7)), "Africa/Cairo")
    week = {"times": ["09:00"], "weekdays": [6], "timezone": "Africa/Cairo"}
    preview = call(client, "POST", "/schedule/preview", week).json()["next_runs"]
    saved = call(client, "PUT", "/schedule", week)
    assert saved.status_code == 200 and saved.json()["next_runs"] == preview and len(preview) == 3
    assert call(client, "PUT", "/schedule", week).status_code == 409  # an editor that never saw this version
    hourly = {"interval_minutes": 180, "timezone": "UTC", "expected_updated_at": saved.json()["updated_at"]}
    assert call(client, "PUT", "/schedule", hourly).json()["interval_minutes"] == 180
    paused = call(client, "PUT", "/paused", {"paused": True}).json()
    assert (paused["paused"], paused["next_runs"], paused["interval_minutes"]) == (True, [], 180)
    assert audits(container) == ["care.schedule", "care.schedule", "care.pause"]


@pytest.mark.parametrize("body", [
    {"timezone": "UTC"}, {"interval_minutes": 59, "timezone": "UTC"}, {"interval_minutes": 60, "timezone": "Mars"},
    {"interval_minutes": 60, "times": ["09:00"], "weekdays": [1], "timezone": "UTC"},
    {"times": ["9am"], "weekdays": [1], "timezone": "UTC"}, {"times": ["09:00"], "weekdays": [7], "timezone": "UTC"},
    {"times": ["09:00", "09:30"], "weekdays": [1], "timezone": "UTC"}, {"interval_minutes": 60},
])
def test_a_schedule_that_makes_no_sense_is_refused(client, body) -> None:
    assert call(client, "PUT", "/schedule", body).status_code == 422
    assert call(client, "POST", "/schedule/preview", body).status_code == 422


def test_a_fault_is_set_aside_and_taken_back(client, container) -> None:
    asyncio.run(container.care_store.record_faults([a_fault()], NOW))
    answer = call(client, "GET", "/faults?state=open").json()
    (fault,) = answer["faults"]
    assert (fault["name"], fault["ran_at"], answer["notes"], answer["notes_at"]) == (None, None, [], None)
    assert call(client, "GET", "").json()["open"] == {"critical": 0, "high": 0, "medium": 1, "low": 0}
    aside = call(client, "POST", f"/faults/{fault['id']}/set-aside", {"reason": " billing is off "}).json()
    assert (aside["state"], aside["reason"]) == ("set_aside", "billing is off")
    assert call(client, "GET", "/faults?state=open").json()["faults"] == []
    assert call(client, "POST", f"/faults/{fault['id']}/reopen").json()["state"] == "open"
    assert call(client, "POST", "/faults/flt_none/reopen").status_code == 404
    assert call(client, "GET", "/faults?state=lost").status_code == 422
    assert audits(container) == ["care.fault_aside", "care.fault_reopen"]


def test_the_map_and_the_alert_switch(client) -> None:
    modules = call(client, "GET", "/map").json()["modules"]
    assert (len(modules), sum(len(m["parts"]) for m in modules)) == (16, 92)
    assert all(p["name"]["en"] and p["name"]["ar"] for m in modules for p in m["parts"])
    assert call(client, "GET", "").json()["alerts_on"] is False
    assert call(client, "PUT", "/alerts", {"on": True}).json() == {"alerts_on": True}
    assert call(client, "GET", "").json()["alerts_on"] is True
    assert call(client, "PUT", "/alerts", {"on": False}).json() == {"alerts_on": False}


def test_it_is_off_until_it_is_set(monkeypatch) -> None:
    for name in ("ENABLED", "RAILWAY_TOKEN", "GITHUB_REPO", "GATEWAY_URL"):
        monkeypatch.delenv(f"AURA_CARE_{name}", raising=False)
    assert CareSettings.from_env() == CareSettings() and not CareSettings().enabled
    assert "s3cret" not in repr(CareSettings(railway_token="s3cret"))
    assert CareSettings(github_repo="x", gateway_url="ftp://x").problems() != []
    monkeypatch.setenv("AURA_CARE_ENABLED", "perhaps")
    with pytest.raises(ConfigurationError):
        CareSettings.from_env()


def test_the_gateway_builds_no_alert_loop_while_it_is_off(container) -> None:
    assert container.care_alerts is None
    assert replace(container.settings.care, enabled=True).enabled
