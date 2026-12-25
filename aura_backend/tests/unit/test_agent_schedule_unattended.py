"""Unattended runs (KAN-284 8c, ADR-087 sections 1, 6 and 7): real app, real queue, real stores.

The principal of an occurrence is derived when it fires, never taken from the schedule.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

pytest.importorskip("fastapi")

from aura_core.api import Principal  # noqa: E402
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION  # noqa: E402
from aura_core.domain.custom_agents import CustomAgentConflict  # noqa: E402
from aura_core.domain.identifiers import ToolCallId, UserId  # noqa: E402
from aura_core.domain.plans import PlanLimitError  # noqa: E402
from aura_core.domain.messages import ToolCall  # noqa: E402
from aura_core.ports.runtime import ToolContext  # noqa: E402
from aura_core.domain.tool_preapprovals import ToolPreapproval  # noqa: E402
from tests.unit.test_agent_schedule_routes import BODY, app, h, url  # noqa: E402
from tests.unit.test_tool_preapproval_routes import make_agent  # noqa: E402


class Identity:
    """What the gateway's resolver says about an owner at the moment of firing."""

    def __init__(self) -> None:
        self.caps: tuple[str, ...] = ()
        self.active = True

    async def __call__(self, owner: str):
        if not self.active:
            return None
        return Principal(user_id=UserId(owner), email="", role="User", capabilities=self.caps)


@pytest.fixture
def identity(container, clock):
    container.clock = clock
    container.unattended_principal = Identity()
    return container.unattended_principal


def consent(c, container, clock) -> None:
    c.portal.call(lambda: container.engineer_consent.accept(
        UserId("alice"), ENGINEER_CONSENT_NOTICE_VERSION, at=clock.now()))


def schedule(c, agent="analyst") -> dict:
    made = c.post(url(agent), headers=h(), json=BODY)
    assert made.status_code == 201, made.text
    return made.json()


def fire(c, container, clock) -> None:
    clock.advance(timedelta(hours=2).total_seconds())
    c.portal.call(container.agent_schedule_firer.tick)


def occurrences(c, made) -> list[dict]:
    return c.get(url(made["agent"], made["id"]), headers=h()).json()["occurrences"]


def turns_seen(container) -> list:
    seen: list = []
    real = container.kernel.run

    async def run(turn, *args, **kwargs):
        seen.append(turn)
        return await real(turn, *args, **kwargs)

    container.kernel.run = run
    return seen


def wait_for(c, task_id: str) -> dict:
    for _ in range(200):
        task = c.get(f"/api/v3/agents/tasks/{task_id}", headers=h()).json()["task"]
        if task["status"] not in ("queued", "running"):
            return task
        c.portal.call(__import__("asyncio").sleep, 0.02)
    raise AssertionError("the task did not finish")


def test_a_fired_schedule_is_an_ordinary_task_marked_unattended(container, clock, identity) -> None:
    turns = turns_seen(container)
    with app(container) as c:
        consent(c, container, clock)
        made = schedule(c)
        due = made["next_due_at"]
        fire(c, container, clock)
        (occurrence,) = occurrences(c, made)
        assert occurrence["status"] == "claimed", occurrence
        task = wait_for(c, occurrence["task_id"])
        assert task["origin"] == "schedule" and task["source_id"] == made["id"]
        assert datetime.fromisoformat(task["occurrence_at"]) == datetime.fromisoformat(due)
        assert [t.unattended for t in turns] == [True]
        assert [e.detail["source_id"] for e in container.audit._events
                if e.action == "agent_task.unattended"] == [made["id"]]

        # A person's own task is not marked.
        own = c.post("/api/v3/agents/tasks", headers=h(), json={"goal": "hi", "persona": "analyst"})
        assert own.status_code == 202, own.text
        assert own.json()["task"]["origin"] is None
        wait_for(c, own.json()["task"]["id"])
        assert [t.unattended for t in turns] == [True, False]


def test_an_owner_who_is_gone_is_refused(container, clock, identity) -> None:
    with app(container) as c:
        made = schedule(c)
        identity.active = False
        fire(c, container, clock)
        assert [(o["status"], o["reason"]) for o in occurrences(c, made)] == [("refused", "owner_inactive")]


def test_with_no_identity_source_nothing_runs(container, clock, identity) -> None:
    with app(container) as c:
        made = schedule(c)
        container.unattended_principal = None
        fire(c, container, clock)
        assert [(o["status"], o["reason"]) for o in occurrences(c, made)] == [("refused", "identity_unavailable")]


def test_a_revoked_capability_is_refused(container, clock, identity) -> None:
    identity.caps = ("engineer_agent",)
    with app(container, caps=("engineer_agent",)) as c:
        consent(c, container, clock)
        made = schedule(c, "engineer")
        identity.caps = ()
        fire(c, container, clock)
        assert [(o["status"], o["reason"]) for o in occurrences(c, made)] == [("refused", "capability")]


def test_withdrawn_engineer_consent_is_refused(container, clock, identity) -> None:
    identity.caps = ("engineer_agent",)
    with app(container, caps=("engineer_agent",)) as c:
        made = schedule(c, "engineer")
        fire(c, container, clock)  # nobody ever accepted the current terms
        assert [(o["status"], o["reason"]) for o in occurrences(c, made)] == [("refused", "consent_required")]


def test_a_deleted_agent_is_refused(container, clock, identity) -> None:
    with app(container) as c:
        agent = c.portal.call(make_agent, container, "alice")
        made = schedule(c, agent)
        assert c.delete(f"/api/v3/agents/{agent}", headers=h()).status_code == 200
        fire(c, container, clock)
        stored = c.portal.call(lambda: container.agent_schedules.occurrences("alice", made["id"], limit=5))
        assert [(o.status, o.reason) for o in stored] == [("refused", "agent_missing")]


def preapprovals(c, container, agent: str) -> list[str]:
    rows = c.portal.call(container.tool_preapprovals.list_for_agent, "alice", agent)
    return [r.tool for r in rows]


def approve(c, container, clock, agent: str) -> None:
    async def grant():
        await container.tool_preapprovals.grant(
            ToolPreapproval(id="tpa_" + "0" * 24, owner_id="alice", agent_ref=agent, tool="create_task",
                            approved_by="alice", approved_at=clock.now()),
            limit=10)

    c.portal.call(grant)


@pytest.mark.parametrize("edit,revoked", [
    ({"name": "Renamed"}, False),
    ({"description": "words"}, False),
    ({"instruction": "do it differently"}, False),
    ({"allowed_tools": ["create_task"]}, True),
    ({"risk_ceiling": "PUBLIC"}, True),
])
def test_editing_what_an_agent_may_do_revokes_its_pre_approvals(container, clock, identity, edit, revoked) -> None:
    with app(container) as c:
        agent = c.portal.call(make_agent, container, "alice")
        approve(c, container, clock, agent)
        changed = c.patch(f"/api/v3/agents/{agent}", headers=h(), json=edit)
        assert changed.status_code == 200, changed.text
        assert preapprovals(c, container, agent) == ([] if revoked else ["create_task"])


def test_deleting_an_agent_revokes_its_pre_approvals(container, clock, identity) -> None:
    with app(container) as c:
        agent = c.portal.call(make_agent, container, "alice")
        approve(c, container, clock, agent)
        assert c.delete(f"/api/v3/agents/{agent}", headers=h()).status_code == 200
        assert preapprovals(c, container, agent) == []


@pytest.mark.parametrize("enabled", [True, False])
def test_the_gateway_ticks_only_when_schedules_are_switched_on(container, identity, enabled) -> None:
    assert container.settings.agent_tasks.schedules_enabled is False, "off until the guardrails are in"
    container.settings = replace(container.settings, agent_tasks=replace(
        container.settings.agent_tasks, schedules_enabled=enabled))
    with app(container) as c:
        assert (getattr(c.app.state, "schedule_ticker", None) is not None) is enabled


async def test_a_delegated_child_of_an_unattended_run_does_not_inherit_the_mark(container) -> None:
    """ADR-077: a child is held. Its pre-approvals are another agent's, which the person never approved
    for this run."""
    seen: list = []

    async def run(turn, *args, **kwargs):
        seen.append(turn)
        raise RuntimeError("stop here")

    container.kernel.run = run
    context = ToolContext(user_id=UserId("alice"), correlation_id="c", deadline_s=30.0, unattended=True,
                          agent_id="orchestrator", capabilities=())
    await container.tools.execute(ToolCall(id=ToolCallId.new(), name="delegate_to_agent",
                                           arguments={"target_agent_id": "task_planner", "subtask": "add a task"}),
                                  context, capabilities=())
    assert [t.unattended for t in seen] == [False]


def test_revocation_is_audited_even_when_the_edit_is_then_refused(container, clock, identity) -> None:
    with app(container) as c:
        agent = c.portal.call(make_agent, container, "alice")
        approve(c, container, clock, agent)

        async def conflict(*args, **kwargs):
            raise CustomAgentConflict("version", "changed meanwhile")

        container.custom_agents.update = conflict
        refused = c.patch(f"/api/v3/agents/{agent}", headers=h(), json={"allowed_tools": ["create_task"]})
        assert refused.status_code == 409, refused.text
        assert preapprovals(c, container, agent) == []
        assert "agents.preapprovals_revoked" in [e.action for e in container.audit._events]


def held(c, container, clock, made) -> str:
    """Fire once, then leave the task as a run that stopped for approval."""
    fire(c, container, clock)
    (occurrence,) = c.portal.call(lambda: container.agent_schedules.occurrences("alice", made["id"], limit=1))
    wait_for(c, occurrence.task_id)

    async def park():
        store = container.task_queue._store
        task = await store.get("alice", occurrence.task_id)
        await store.save(task.with_(status="awaiting_approval", finished_at=None, result={}))

    c.portal.call(park)
    return occurrence.task_id


def test_a_held_call_waits_until_the_next_due_time_then_counts_as_a_failure(container, clock, identity) -> None:
    with app(container) as c:
        consent(c, container, clock)
        made = schedule(c)
        task_id = held(c, container, clock, made)
        task = c.get(f"/api/v3/agents/tasks/{task_id}", headers=h()).json()["task"]
        assert task["status"] == "awaiting_approval"
        deadline = datetime.fromisoformat(task["approval_deadline"])
        assert deadline == datetime.fromisoformat(made["next_due_at"]) + timedelta(hours=2)

        clock.advance((deadline - clock.now()).total_seconds() + 1)
        c.portal.call(container.agent_schedule_firer.reconcile)
        task = c.get(f"/api/v3/agents/tasks/{task_id}", headers=h()).json()["task"]
        assert (task["status"], task["error"]["kind"]) == ("failed", "approval_expired")
        (occurrence,) = occurrences(c, made)
        assert (occurrence["status"], occurrence["reason"]) == ("failed", "approval_expired")
        late = c.post(f"/api/v3/agents/tasks/{task_id}/approve", headers=h(), json={"approval_ids": ["a.b"]})
        assert late.status_code == 409, late.text


@pytest.mark.parametrize("window,reason", [("day", "plan_allowance"), (None, "plan_limit")])
def test_a_used_up_allowance_is_told_apart_from_a_plan_that_lacks_the_agent(
    container, clock, identity, window, reason
) -> None:
    async def refuse(turn, *args, **kwargs):
        raise PlanLimitError("no", limit="messages", plan="free", used=10, allowed=10, window=window)

    with app(container) as c:
        made = schedule(c)
        container.kernel.preflight = refuse
        fire(c, container, clock)
        assert [(o["status"], o["reason"]) for o in occurrences(c, made)] == [("refused", reason)]


def test_the_owner_is_told_when_a_schedule_pauses_itself(container, clock, identity) -> None:
    with app(container) as c:
        made = schedule(c)
        identity.active = False
        for _ in range(3):
            fire(c, container, clock)
        stored = c.portal.call(lambda: container.agent_schedules.get("alice", made["id"]))
        assert stored.state == "auto_paused"
        inbox = c.get("/api/v3/notifications", headers=h()).json()["notifications"]
        assert [(n["kind"], n["params"]["schedule_id"], n["params"]["status"]) for n in inbox] == [
            ("run_failed", made["id"], "auto_paused")]


def test_stop_all_pauses_the_callers_schedules_and_nobody_elses(container, clock, identity) -> None:
    with app(container) as c:
        made = schedule(c)
        theirs = c.portal.call(lambda: container.agent_schedules.get("alice", made["id"]))
        other = replace(theirs, id="sch_" + "b" * 24, owner_id="bob")
        c.portal.call(container.agent_schedules.create, other)

        stopped = c.post("/api/v3/agents/stop-all", headers=h())
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["schedules_paused"] == 1
        after = c.portal.call(lambda: container.agent_schedules.get("alice", made["id"]))
        assert (after.state, after.pause_reason, after.next_due_at) == ("paused", "stop_all", None)
        assert c.portal.call(lambda: container.agent_schedules.get("bob", other.id)).state == "active"
        assert c.post("/api/v3/agents/stop-all", headers=h()).json()["schedules_paused"] == 0
        fire(c, container, clock)
        assert occurrences(c, made) == []
