"""``/agents/{agent_id}/schedules``: owner-only, validated, audited (KAN-284, FR-AG-05, BR-AG-02/03)."""

from __future__ import annotations

import asyncio
import itertools
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.agents.registry import build_default_agent_registry  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.agent_schedules import MAX_SCHEDULES_PER_OWNER, Occurrence  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from tests.unit.test_tool_preapproval_routes import make_agent  # noqa: E402

_keys = itertools.count()


def app(container, *, caps=(), service=False):
    async def authenticator(request):
        user = request.headers.get("authorization", "Bearer u")[7:]
        return Principal(user_id=UserId(user), email="", role="User", capabilities=caps, email_verified=True,
                         **({"service_key": SimpleNamespace(allows=lambda *a: True, key_id="k1", principal_id="svc", rate_per_minute=600)} if service else {}))

    return TestClient(build_app(container, authenticator=authenticator))


def h(user: str = "alice") -> dict:
    return {"authorization": f"Bearer {user}", "Idempotency-Key": f"{user}-{next(_keys)}"}


def url(agent: str = "analyst", schedule: str = "", action: str = "") -> str:
    return "/api/v3/agents/" + agent + "/schedules" + (f"/{schedule}" if schedule else "") + (
        f"/{action}" if action else "")


BODY = {"prompt": "Summarise the week", "interval_minutes": 120, "timezone": "Africa/Cairo"}


def make(c, user="alice", **changes) -> dict:
    made = c.post(url(), headers=h(user), json={**BODY, **changes})
    assert made.status_code == 201, made.text
    return made.json()


def audits(container) -> list:
    return [e for e in container.audit._events if e.action.startswith("agents.schedule_")]


def test_create_read_edit_delete_round_trip(container) -> None:
    with app(container) as c:
        made = make(c)
        assert made["agent"] == "analyst" and made["state"] == "active" and made["next_due_at"]
        assert [s["id"] for s in c.get(url(), headers=h()).json()["schedules"]] == [made["id"]]
        read = c.get(url(schedule=made["id"]), headers=h()).json()
        assert read["prompt"] == BODY["prompt"] and read["occurrences"] == []

        edited = c.patch(url(schedule=made["id"]), headers=h(),
                         json={"times": ["09:00"], "weekdays": [0], "prompt": "Mondays"})
        assert edited.status_code == 200, edited.text
        assert edited.json()["interval_minutes"] is None and edited.json()["times"] == ["09:00"]
        assert edited.json()["prompt"] == "Mondays" and edited.json()["timezone"] == "Africa/Cairo"

        assert c.delete(url(schedule=made["id"]), headers=h()).status_code == 200
        assert c.get(url(schedule=made["id"]), headers=h()).status_code == 404


def test_pause_stops_it_and_resume_gives_only_the_next_due_time(container, clock) -> None:
    container.clock = clock
    with app(container) as c:
        made = make(c)
        paused = c.post(url(schedule=made["id"], action="pause"), headers=h()).json()
        assert paused["state"] == "paused" and paused["next_due_at"] is None
        assert c.post(url(schedule=made["id"], action="pause"), headers=h()).status_code == 200

        clock.advance(timedelta(hours=7).total_seconds())
        resumed = c.post(url(schedule=made["id"], action="resume"), headers=h()).json()
        assert resumed["state"] == "active"
        due = datetime.fromisoformat(resumed["next_due_at"])
        assert timedelta(0) < due - container.clock.now() <= timedelta(hours=2), "no catch-up"
    assert [e.action for e in audits(container)] == [
        "agents.schedule_created", "agents.schedule_paused", "agents.schedule_resumed"]


@pytest.mark.parametrize("changes", [
    {"interval_minutes": 59},
    {"interval_minutes": None, "times": ["09:00", "09:30"], "weekdays": [0]},
    {"interval_minutes": None},
    {"times": ["09:00"], "weekdays": [0]},
    {"timezone": "Mars/Base"},
    {"prompt": "   "},
    {"end_at": "2000-01-01T00:00:00+00:00"},
    {"end_at": "2099-01-01T00:00:00"},
])
def test_a_schedule_that_cannot_run_as_asked_is_422(container, changes) -> None:
    with app(container) as c:
        assert c.post(url(), headers=h(), json={**BODY, **changes}).status_code == 422
        made = make(c)
        assert c.patch(url(schedule=made["id"]), headers=h(), json=changes).status_code in (200, 422)
    assert len(audits(container)) >= 1


def test_only_the_task_personas_and_ones_own_agents_take_a_schedule(container) -> None:
    mine = asyncio.run(make_agent(container, "alice", base="research_agent"))
    with app(container) as c:
        for persona in ("research_agent", "orchestrator", "auto"):
            refused = c.post(url(persona), headers=h(), json=BODY)
            assert refused.status_code == 422 and "persona_not_accepted" in refused.text, persona
        assert c.post(url(mine), headers=h(), json=BODY).status_code == 201
        assert c.post(url(mine), headers=h("bob"), json=BODY).status_code == 404
        assert c.post(url("engineer"), headers=h(), json=BODY).status_code == 404, "no capability"
    with app(container, caps=tuple(build_default_agent_registry().get("engineer").required_capabilities)) as c:
        assert c.post(url("engineer"), headers=h(), json=BODY).status_code == 201


def test_another_person_and_a_service_key_reach_nothing(container) -> None:
    with app(container) as c:
        made = make(c)
        assert c.get(url(), headers=h("bob")).json()["schedules"] == []
        for method, action, body in (("get", "", None), ("patch", "", {"prompt": "x"}), ("delete", "", None),
                                     ("post", "pause", None), ("post", "resume", None)):
            kwargs = {"json": body} if body is not None else {}
            answer = getattr(c, method)(url(schedule=made["id"], action=action), headers=h("bob"), **kwargs)
            assert answer.status_code == 404, (method, action)
        assert c.get(url("research_agent", made["id"]), headers=h()).status_code in (404, 422)
    with app(container, service=True) as c:
        assert c.get(url(), headers=h()).status_code in (403, 404)
        assert c.post(url(), headers=h(), json=BODY).status_code in (403, 404)


def test_one_audit_record_per_change_names_fields_and_never_the_prompt(container) -> None:
    with app(container) as c:
        made = make(c, prompt="secret plan")
        c.patch(url(schedule=made["id"]), headers=h(), json={"prompt": "another secret"})
        c.patch(url(schedule=made["id"]), headers=h(), json={"prompt": "another secret"})
        c.delete(url(schedule=made["id"]), headers=h())
    events = audits(container)
    assert [e.action for e in events] == [
        "agents.schedule_created", "agents.schedule_changed", "agents.schedule_deleted"]
    assert {e.resource for e in events} == {made["id"]} and events[1].detail["fields"] == ["prompt"]
    assert "secret" not in repr([(e.resource, e.detail) for e in events])


def test_resume_keeps_the_hour_from_the_last_occurrence_and_clears_an_auto_pause(container) -> None:
    with app(container) as c:
        made = make(c)
    store = container.agent_schedules

    async def auto_pause() -> None:
        stored = await store.get("alice", made["id"])
        await store.claim(Occurrence(schedule_id=stored.id, owner_id="alice", due_at=container.clock.now(),
                                     created_at=container.clock.now()))
        await store.save(stored.with_(state="auto_paused", pause_reason="consecutive_failures",
                                      consecutive_failures=3, next_due_at=None,
                                      updated_at=stored.updated_at + timedelta(microseconds=1)),
                         expected_updated_at=stored.updated_at)

    asyncio.run(auto_pause())
    with app(container) as c:
        resumed = c.post(url(schedule=made["id"], action="resume"), headers=h()).json()
    assert resumed["state"] == "active" and resumed["pause_reason"] is None
    assert resumed["consecutive_failures"] == 0


def test_a_person_has_a_bounded_number_of_schedules(container) -> None:
    with app(container) as c:
        for _ in range(MAX_SCHEDULES_PER_OWNER):
            make(c)
        full = c.post(url(), headers=h(), json=BODY)
    assert full.status_code == 409 and "schedule" in full.text


def test_schedules_left_by_a_deleted_agent_can_still_be_listed_and_removed(container) -> None:
    agent = asyncio.run(make_agent(container, "alice"))
    with app(container) as c:
        made = c.post(url(agent), headers=h(), json=BODY).json()
        assert c.delete(f"/api/v3/agents/{agent}", headers=h()).status_code in (200, 204)
        assert [s["id"] for s in c.get(url(agent), headers=h()).json()["schedules"]] == [made["id"]]
        assert c.get(url(agent), headers=h("bob")).status_code == 404
        assert c.post(url(agent, made["id"], "resume"), headers=h()).status_code == 404
        assert c.delete(url(agent, made["id"]), headers=h("bob")).status_code == 404
        assert c.delete(url(agent, made["id"]), headers=h()).status_code == 200
        assert c.get(url(agent), headers=h()).status_code == 404


def test_a_customer_whose_engineer_comes_from_the_plan_can_schedule_it(container) -> None:
    container.settings = replace(container.settings, security=replace(
        container.settings.security, engineer_for_customers=True))

    async def on_pro() -> None:
        workspace = (await container.tenancy.ensure_personal("pro-user")).id
        await container.plans.set_plan("sa", workspace, "pro", 1)

    asyncio.run(on_pro())
    with app(container) as c:
        made = c.post(url("engineer"), headers=h("pro-user"), json=BODY)
    assert made.status_code == 201, made.text


def test_losing_a_capability_leaves_the_owner_able_to_see_pause_and_delete(container) -> None:
    caps = tuple(build_default_agent_registry().get("engineer").required_capabilities)
    with app(container, caps=caps) as c:
        made = c.post(url("engineer"), headers=h(), json=BODY).json()
    with app(container) as c:
        assert [s["id"] for s in c.get(url("engineer"), headers=h()).json()["schedules"]] == [made["id"]]
        assert c.get(url("engineer", made["id"]), headers=h()).status_code == 200
        assert c.post(url("engineer", made["id"], "pause"), headers=h()).status_code == 200
        assert c.post(url("engineer", made["id"], "resume"), headers=h()).status_code == 404
        assert c.patch(url("engineer", made["id"]), headers=h(), json={"prompt": "x"}).status_code == 404
        assert c.delete(url("engineer", made["id"]), headers=h()).status_code == 200
        assert c.get(url("engineer"), headers=h()).status_code == 404


@pytest.mark.parametrize("changes", [
    {"end_at": "2000-01-01T00:00:00+00:00"}, {"times": ["09:00"], "weekdays": [0], "end_at": "2000-01-01T00:00:00+00:00"},
])
def test_a_paused_schedule_cannot_be_given_an_end_that_leaves_it_no_run(container, changes) -> None:
    with app(container) as c:
        made = make(c)
        c.post(url(schedule=made["id"], action="pause"), headers=h())
        assert c.patch(url(schedule=made["id"]), headers=h(), json=changes).status_code == 422
