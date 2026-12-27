"""``POST /agents/stop-all`` reaches the agent task queue (ADR-041, ADR-043; owner decision D-5, AG-101).

Stop-all used to cancel running turns and background sub-tasks only. A task scheduled up to a day
ahead, any queued task, a task parked for approval and a plan waiting for review all survived
"stop everything" and could start, or be approved, afterwards. The rule now is: everything pending
is cancelled -- ``running``, ``queued`` (scheduled ones included), ``awaiting_approval`` and
``plan_ready`` -- and the response says how many of each.

Everything is the real stack on the in-memory substrate, as in ``test_agent_task_gateway.py``.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from tests.unit.test_agent_task_gateway import (  # noqa: E402
    AUTH_A, AUTH_B, AUTH_E, TASKS, _app, _container, _gated_tool, _plan, _Ran, _submit, _wait,
)
from tests.unit._task_personas import task_persona  # noqa: E402
from tests.unit.test_agent_task_projects import _plan_ready  # noqa: E402
from tests.unit.test_autonomy_profile import ScriptedPlanner  # noqa: E402
from tests.unit.test_stop_all import SlowTool  # noqa: E402

STOP_ALL = "/api/v3/agents/stop-all"


def _later() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()


def _status(client, task_id, headers=AUTH_A) -> str:
    return client.get(f"{TASKS}/{task_id}", headers=headers).json()["task"]["status"]


def _scheduled(client, goal="later", headers=AUTH_A) -> str:
    created = _submit(client, goal, headers=headers, run_at=_later())
    assert created.status_code == 202, created.text
    task = created.json()["task"]
    assert task["status"] == "queued"
    return task["id"]


def _held(client, container, target="A") -> str:
    container.router.get("echo").queue(_plan(target), ScriptedTurn(text="I need your approval."))
    tid = client.post(TASKS, json={"goal": f"delete {target}", "plan": True,
                                   "persona": task_persona(client, AUTH_A)},
                      headers=AUTH_A).json()["task"]["id"]
    task = _wait(client, tid, AUTH_A, {"awaiting_approval", "succeeded", "failed"})
    assert task["status"] == "awaiting_approval", task
    return tid


class TestStopAllCancelsEverythingPending:
    def test_a_scheduled_task_is_cancelled_and_never_starts(self, container) -> None:
        with TestClient(_app(container)) as client:
            tid = _scheduled(client)
            stopped = client.post(STOP_ALL, headers=AUTH_A)
            assert stopped.status_code == 200, stopped.text
            body = stopped.json()
            assert body["tasks_cancelled"] == 1
            assert body["tasks_cancelled_by_status"] == {"queued": 1}
            assert _status(client, tid) == "cancelled"
            time.sleep(0.3)
            task = client.get(f"{TASKS}/{tid}", headers=AUTH_A).json()["task"]
            assert task["status"] == "cancelled" and task["started_at"] is None

    def test_a_task_awaiting_approval_is_cancelled_and_can_no_longer_be_approved(self, container) -> None:
        ran = _Ran()
        container.tools.register_all([_gated_tool(ran)])
        with TestClient(_app(container)) as client:
            tid = _held(client, container)
            pending = client.get(f"{TASKS}/{tid}", headers=AUTH_A).json()["task"]["result"]["pending_tool_calls"]
            body = client.post(STOP_ALL, headers=AUTH_A).json()
            assert body["tasks_cancelled_by_status"] == {"awaiting_approval": 1}
            assert _status(client, tid) == "cancelled"

            late = client.post(f"{TASKS}/{tid}/approve", headers=AUTH_A,
                               json={"approval_ids": [pending[0]["approval_id"]]})
            assert late.status_code == 409 and late.json()["error"] == "task_not_awaiting_approval"
            assert ran.targets == []

    def test_a_plan_waiting_for_review_is_cancelled_and_can_no_longer_be_approved(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan = _plan_ready(container, client, headers=AUTH_E)
            assert plan["status"] == "plan_ready", plan
            body = client.post(STOP_ALL, headers=AUTH_E).json()
            assert body["tasks_cancelled_by_status"] == {"plan_ready": 1}
            assert _status(client, plan["id"], AUTH_E) == "cancelled"

            late = client.post(f"{TASKS}/{plan['id']}/plan/approve", headers=AUTH_E, json={})
            assert late.status_code == 409, late.text

    def test_a_running_task_is_stopped_and_counted(self, container) -> None:
        slow = SlowTool()
        container.tools.register(slow.build())
        container.kernel._deps.planner = ScriptedPlanner("slow_tool")
        with TestClient(_app(container)) as client:
            tid = _submit(client, "take your time", use_tools=True).json()["task"]["id"]
            deadline = time.time() + 15
            while not slow.started.is_set() and time.time() < deadline:
                time.sleep(0.02)
            assert slow.started.is_set(), "the task's tool never started"

            body = client.post(STOP_ALL, headers=AUTH_A).json()
            assert body["tasks_cancelled_by_status"].get("running") == 1, body
            task = _wait(client, tid, AUTH_A, {"cancelled", "failed", "succeeded"})
            assert task["status"] == "cancelled", task
            assert slow.cancelled.is_set() and not slow.finished.is_set()

    def test_every_pending_kind_at_once_is_counted_per_status(self, container) -> None:
        container.tools.register_all([_gated_tool(_Ran())])
        with TestClient(_app(container)) as client:
            first = _scheduled(client, "one")
            second = _scheduled(client, "two")
            held = _held(client, container)
            body = client.post(STOP_ALL, headers=AUTH_A).json()
            assert body["tasks_cancelled"] == 3
            assert body["tasks_cancelled_by_status"] == {"queued": 2, "awaiting_approval": 1}
            assert body["tasks_cancel_failed"] == 0
            assert {_status(client, t) for t in (first, second, held)} == {"cancelled"}


class TestStopAllLeavesTheRestAlone:
    def test_another_persons_tasks_are_untouched(self, container) -> None:
        with TestClient(_app(container)) as client:
            alice = _scheduled(client, "alice's")
            bob = _scheduled(client, "bob's", headers=AUTH_B)
            body = client.post(STOP_ALL, headers=AUTH_A).json()
            assert body["tasks_cancelled"] == 1
            assert _status(client, alice) == "cancelled"
            assert _status(client, bob, AUTH_B) == "queued"

    def test_a_finished_task_stays_finished(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="done"))
        with TestClient(_app(container)) as client:
            tid = _submit(client).json()["task"]["id"]
            _wait(client, tid, AUTH_A, {"succeeded"})
            body = client.post(STOP_ALL, headers=AUTH_A).json()
            assert body["tasks_cancelled"] == 0 and body["tasks_cancelled_by_status"] == {}
            assert _status(client, tid) == "succeeded"

    def test_pressing_it_twice_acts_once_and_then_reports_zero(self, container) -> None:
        with TestClient(_app(container)) as client:
            tid = _scheduled(client)
            assert client.post(STOP_ALL, headers=AUTH_A).json()["tasks_cancelled"] == 1
            again = client.post(STOP_ALL, headers=AUTH_A).json()
            assert again["tasks_cancelled"] == 0 and again["tasks_cancelled_by_status"] == {}
            assert _status(client, tid) == "cancelled"

    def test_with_the_task_queue_off_stop_all_still_answers(self, monkeypatch) -> None:
        container = _container(monkeypatch, AGENT_TASKS_ENABLED="false")
        with TestClient(_app(container)) as client:
            body = client.post(STOP_ALL, headers=AUTH_A).json()
        assert body["stopped"] is True
        assert body["tasks_cancelled"] == 0 and body["tasks_cancelled_by_status"] == {}
        assert body["tasks_cancel_failed"] == 0


class TestStopAllIsAudited:
    def test_the_audit_record_carries_the_task_counts(self, container) -> None:
        recorded = []
        original = container.audit.record

        async def spy(event):
            recorded.append(event)
            return await original(event)

        container.audit.record = spy
        with TestClient(_app(container)) as client:
            _scheduled(client)
            client.post(STOP_ALL, headers=AUTH_A)
        stop = [e for e in recorded if e.action == "agents.stop_all"]
        assert stop and stop[-1].detail["tasks_cancelled"] == 1
        assert stop[-1].detail["tasks_cancelled_by_status"] == {"queued": 1}
