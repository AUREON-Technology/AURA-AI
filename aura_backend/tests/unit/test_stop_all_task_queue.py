"""Stop-all reaches the task queue: everything pending is cancelled (owner decision D-5, AG-101).

Before this, ``POST /api/v3/agents/stop-all`` stopped running turns, delegated sub-tasks and the
desktop session, but never touched the task queue (ADR-042). A task scheduled for later still
started after "stop everything", a queued one ran when a slot freed, and one awaiting approval
could still be approved.

The queue tests use the real queue over the real store (``Harness`` from
``test_agent_task_queue``). The route tests go through the real ASGI app and the container's own
queue and store.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.tasks import AgentTask, TaskStatus
from tests.unit.test_agent_task_queue import Harness

UNTOUCHED = (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.PLAN_APPROVED, TaskStatus.PLAN_REVISED)


async def _held(h: Harness, status: str, owner: str = "u") -> AgentTask:
    """A task parked in ``status`` (awaiting approval, plan ready, or a terminal one)."""
    now = h.clock.now()
    task = AgentTask(id=str(uuid.uuid4()), owner=owner, goal=status, persona="orchestrator", status=status,
                     priority="normal", created_at=now, updated_at=now)
    await h.store.create(task, {"message": status})
    return task


class TestQueueCancelAll:
    async def test_every_pending_state_is_cancelled_and_counted(self) -> None:
        h = Harness()
        try:
            running = await h.submit("running")
            await h.settle()
            queued = await h.submit("queued")
            scheduled = await h.submit("scheduled", run_at=h.clock.now() + timedelta(hours=1))
            awaiting = await _held(h, TaskStatus.AWAITING_APPROVAL)
            plan = await _held(h, TaskStatus.PLAN_READY)

            counts = await h.queue.cancel_all("u")

            assert counts == {TaskStatus.RUNNING: 1, TaskStatus.QUEUED: 2,
                              TaskStatus.AWAITING_APPROVAL: 1, TaskStatus.PLAN_READY: 1}
            for task in (running, queued, scheduled, awaiting, plan):
                assert await h.status(task) == TaskStatus.CANCELLED, task.goal
            assert h.cancelled == ["running"]
        finally:
            await h.queue.stop()

    async def test_a_scheduled_task_never_starts_after_the_stop(self) -> None:
        h = Harness()
        try:
            scheduled = await h.submit("scheduled", run_at=h.clock.now() + timedelta(minutes=30))
            await h.queue.cancel_all("u")
            h.clock.advance(3600)
            await h.settle()
            assert h.started == [] and await h.status(scheduled) == TaskStatus.CANCELLED
        finally:
            await h.queue.stop()

    async def test_finished_and_handed_off_tasks_are_left_alone(self) -> None:
        h = Harness()
        try:
            done = [await _held(h, status) for status in UNTOUCHED]
            counts = await h.queue.cancel_all("u")
            assert sum(counts.values()) == 0
            for task, status in zip(done, UNTOUCHED):
                assert await h.status(task) == status
        finally:
            await h.queue.stop()

    async def test_only_the_callers_tasks_are_touched(self) -> None:
        h = Harness()
        try:
            mine = await _held(h, TaskStatus.AWAITING_APPROVAL, owner="u")
            theirs = await _held(h, TaskStatus.AWAITING_APPROVAL, owner="other")
            theirs_queued = await h.submit("theirs", owner="other", run_at=h.clock.now() + timedelta(hours=1))
            await h.queue.cancel_all("u")
            assert await h.status(mine) == TaskStatus.CANCELLED
            assert await h.status(theirs) == TaskStatus.AWAITING_APPROVAL
            assert await h.status(theirs_queued) == TaskStatus.QUEUED
        finally:
            await h.queue.stop()

    async def test_with_nothing_pending_it_answers_zeros(self) -> None:
        h = Harness()
        try:
            assert sum((await h.queue.cancel_all("nobody")).values()) == 0
        finally:
            await h.queue.stop()


def _client(container) -> TestClient:
    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), role="User")

    return TestClient(build_app(container, authenticator=authenticator))


async def _record(container, owner: str, status: str) -> AgentTask:
    now = container.clock.now()
    task = AgentTask(id=str(uuid.uuid4()), owner=owner, goal=status, persona="orchestrator", status=status,
                     priority="normal", created_at=now, updated_at=now)
    await container.agent_task_store.create(task, {"message": status})
    return task


class TestStopAllRoute:
    async def test_the_route_cancels_held_tasks_reports_counts_and_approval_is_refused_after(
        self, container,
    ) -> None:
        assert container.task_queue is not None
        awaiting = await _record(container, "alice", TaskStatus.AWAITING_APPROVAL)
        plan = await _record(container, "alice", TaskStatus.PLAN_READY)
        bobs = await _record(container, "bob", TaskStatus.AWAITING_APPROVAL)

        with _client(container) as client:
            response = client.post("/api/v3/agents/stop-all", headers={"Authorization": "Bearer alice"})
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["tasks_cancelled"][TaskStatus.AWAITING_APPROVAL] == 1
            assert body["tasks_cancelled"][TaskStatus.PLAN_READY] == 1
            assert body["queued_tasks_cancelled"] == 2

            approve = client.post(f"/api/v3/agents/tasks/{awaiting.id}/approve",
                                  headers={"Authorization": "Bearer alice"}, json={})
            assert approve.status_code >= 400, "a task stop-all cancelled must not be approvable"

        store = container.agent_task_store
        assert (await store.get("alice", awaiting.id)).status == TaskStatus.CANCELLED
        assert (await store.get("alice", plan.id)).status == TaskStatus.CANCELLED
        assert (await store.get("bob", bobs.id)).status == TaskStatus.AWAITING_APPROVAL
