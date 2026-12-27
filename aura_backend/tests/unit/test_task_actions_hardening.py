"""Task actions are audited, a cancel revokes its held approval, and one task cannot run twice (WP-05).

G-06 / SEC-003: submit, cancel, approve and the plan decisions changed state with no audit record.
G-07 / SEC-002: cancelling a task parked for approval left the held confirmation answerable, so the same
call could still be approved -- and run -- through ``/chat``.
G-08 / NFR-004: queued -> running was a plain save, so two workers that both picked up one queued task
(a recovery requeue plus a worker that had only stalled) both ran it.

Everything is the real stack on the in-memory substrate; only the planning model is scripted.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.config.settings import AgentTaskSettings  # noqa: E402
from aura_core.llm.cache import InMemoryCache  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus  # noqa: E402
from aura_core.tasks.queue import _Entry  # noqa: E402
from tests.unit.test_agent_task_gateway import (  # noqa: E402
    AUTH_A, AUTH_E, TASKS, _app, _gated_tool, _plan, _Ran, _submit, _wait,
)
from tests.unit.test_agent_task_projects import _plan_ready  # noqa: E402


from tests.unit._task_personas import task_persona  # noqa: E402

def _record(container):
    recorded: list = []
    original = container.audit.record

    async def spy(event):
        recorded.append(event)
        return await original(event)

    container.audit.record = spy
    return recorded


def _held(client, container, ran, target="A"):
    if "delete_record" not in container.tools.names():
        container.tools.register_all([_gated_tool(ran)])
    container.router.get("echo").queue(_plan(target), ScriptedTurn(text="I need your approval."))
    tid = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": f"delete {target}", "plan": True}, headers=AUTH_A).json()["task"]["id"]
    task = _wait(client, tid, AUTH_A, {"awaiting_approval", "succeeded", "failed"})
    assert task["status"] == "awaiting_approval", task
    return task


class TestEveryActionIsAudited:
    def test_submit_cancel_and_approve_each_leave_a_record_without_the_goal_text(self, container) -> None:
        recorded = _record(container)
        ran = _Ran()
        with TestClient(_app(container)) as client:
            task = _held(client, container, ran)
            approval = task["result"]["pending_tool_calls"][0]["approval_id"]
            container.router.get("echo").queue(ScriptedTurn(text="Deleted A."))
            client.post(f"{TASKS}/{task['id']}/approve", headers=AUTH_A, json={"approval_ids": [approval]})
            _wait(client, task["id"], AUTH_A, {"succeeded"})
            later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            other = _submit(client, "something private", run_at=later).json()["task"]["id"]
            client.post(f"{TASKS}/{other}/cancel", headers=AUTH_A)

        actions = [e.action for e in recorded if e.action.startswith("agent_task.")]
        assert actions.count("agent_task.submit") == 2
        assert "agent_task.approve" in actions and "agent_task.cancel" in actions
        for event in (e for e in recorded if e.action.startswith("agent_task.")):
            assert event.resource.startswith("agent_task:") and event.outcome == "ok"
            assert event.detail.get("task_id") and "goal" not in event.detail
            assert "something private" not in repr(event.detail) and "delete A" not in repr(event.detail)

    def test_a_plan_decision_is_audited(self, container) -> None:
        recorded = _record(container)
        with TestClient(_app(container)) as client:
            plan = _plan_ready(container, client, headers=AUTH_E)
            assert plan["status"] == "plan_ready", plan
            client.post(f"{TASKS}/{plan['id']}/plan/reject", headers=AUTH_E, json={})
        assert "agent_task.plan_reject" in [e.action for e in recorded]

    def test_a_refused_action_is_not_recorded_as_done(self, container) -> None:
        recorded = _record(container)
        with TestClient(_app(container)) as client:
            tid = _submit(client).json()["task"]["id"]
            _wait(client, tid, AUTH_A, {"succeeded", "failed"})
            refused = client.post(f"{TASKS}/{tid}/approve", json={"approval_ids": ["x"]}, headers=AUTH_A)
        assert refused.status_code == 409
        assert "agent_task.approve" not in [e.action for e in recorded]


class TestCancelRevokesTheHeldApproval:
    def test_a_cancelled_task_cannot_be_approved_through_chat(self, container) -> None:
        ran = _Ran()
        with TestClient(_app(container)) as client:
            doomed = _held(client, container, ran, target="DOOMED")
            doomed_approval = doomed["result"]["pending_tool_calls"][0]["approval_id"]
            kept = _held(client, container, ran, target="KEPT")
            kept_approval = kept["result"]["pending_tool_calls"][0]["approval_id"]

            cancelled = client.post(f"{TASKS}/{doomed['id']}/cancel", headers=AUTH_A).json()
            assert cancelled["task"]["status"] == "cancelled"

            late = client.post("/api/v3/chat", headers=AUTH_A,
                               json={"message": "yes", "approval_ids": [doomed_approval]})
            assert late.status_code == 409 and late.json()["error"] == "confirmation_invalid", late.text
            assert "DOOMED" not in ran.targets, "a cancelled task's call ran"

            row = client.get(f"/api/v3/approvals/{doomed_approval}", headers=AUTH_A).json()
            assert row["status"] == "rejected", row

            # The control: a task nobody cancelled is untouched by the revocation.
            still = client.get(f"/api/v3/approvals/{kept_approval}", headers=AUTH_A).json()
            assert still["status"] == "pending", still

    def test_stopping_an_approved_task_still_in_the_queue_revokes_its_holds(self, container) -> None:
        """AP-04: approving requeues the task with its approved ids in the stored request and no
        ``pending_tool_calls``; stopping it before a worker claims them used to leave them live."""
        ran = _Ran()
        with TestClient(_app(container)) as client:
            task = _held(client, container, ran, target="QUEUED")
            approval = task["result"]["pending_tool_calls"][0]["approval_id"]
            store = container.agent_task_store

            async def approve_then_stop() -> None:
                current = await store.get("alice", task["id"])
                assert current is not None
                spec = await store.spec(current.owner, current.id)
                await store.set_spec(current.owner, current.id, {**spec, "approval_ids": [approval]})
                queued = current.with_(status=TaskStatus.QUEUED, result=None)
                await store.save(queued)
                after = await container.task_queue.cancel(queued)
                assert after.status == TaskStatus.CANCELLED

            asyncio.run(approve_then_stop())

            row = client.get(f"/api/v3/approvals/{approval}", headers=AUTH_A).json()
            assert row["status"] == "rejected", row
            late = client.post("/api/v3/chat", headers=AUTH_A, json={"message": "yes", "approval_ids": [approval]})
            assert late.status_code == 409, late.text
        assert "QUEUED" not in ran.targets

    def test_declining_a_held_call_reads_as_declined_not_as_a_closed_window(self, container) -> None:
        """AP-05: a refusal through ``/approvals/{id}/reject`` must not surface as a retryable timeout."""
        ran = _Ran()
        with TestClient(_app(container)) as client:
            task = _held(client, container, ran, target="NO")
            approval = task["result"]["pending_tool_calls"][0]["approval_id"]
            assert client.post(f"/api/v3/approvals/{approval}/reject", headers=AUTH_A).status_code == 200
            after = client.get(f"{TASKS}/{task['id']}", headers=AUTH_A).json()["task"]
        assert after["status"] == "cancelled", after
        assert after["error"]["kind"] == "approval_rejected" and after["error"]["retryable"] is False
        assert ran.targets == []

    def test_stop_all_revokes_every_held_approval_too(self, container) -> None:
        ran = _Ran()
        with TestClient(_app(container)) as client:
            task = _held(client, container, ran)
            approval = task["result"]["pending_tool_calls"][0]["approval_id"]
            client.post("/api/v3/agents/stop-all", headers=AUTH_A)
            late = client.post("/api/v3/chat", headers=AUTH_A, json={"message": "yes", "approval_ids": [approval]})
            assert late.status_code == 409, late.text
        assert ran.targets == []


T0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


class TestOneTaskRunsOnce:
    async def test_two_workers_picking_up_one_queued_task_run_it_once(self) -> None:
        class Yielding(InMemoryCache):
            async def get(self, key):  # a real cache round trip: both workers read before either writes
                value = await super().get(key)
                await asyncio.sleep(0)
                return value

        store = AgentTaskStore(Yielding(max_entries=1000))
        runs: list[str] = []

        async def runner(task, spec):
            runs.append(task.id)
            await asyncio.sleep(0.05)  # long enough that both workers are inside the run window
            return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})

        def worker() -> AgentTaskQueue:
            return AgentTaskQueue(
                store=store, runner=runner, clock=FrozenClock(T0),
                settings=AgentTaskSettings(max_concurrent=2, max_concurrent_per_user=2, heartbeat_s=0.2, stale_after_s=5.0))

        a, b = worker(), worker()
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator", status=TaskStatus.QUEUED,
            priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, attempts=1)
        await store.create(task, {"message": "g"})

        def entry(seq: int) -> _Entry:
            return _Entry(task_id=task.id, owner="u", rank=1, seq=seq, eligible_at=T0)

        await asyncio.gather(a._execute(entry(1)), b._execute(entry(2)))

        assert runs == [task.id], f"the task ran {len(runs)} times"
        final = await store.get("u", task.id)
        assert final is not None and final.status == TaskStatus.SUCCEEDED
