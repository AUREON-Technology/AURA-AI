"""A task never outlives its owner's team membership (owner decision D-4; AG-102, AG-123).

A task stores the team it was submitted in (``knowledge_owner`` = ``workspace:<id>``, and the
workspace its plan charge meters). Before this, nothing rechecked that membership: a removed member's
scheduled task still ran against the team's knowledge, an awaiting-approval task could still be
approved, and a failed one retried for days.

Now: removal, leaving and team deletion cancel the person's pending team tasks; the runner refuses
one at dispatch; approve, retry and plan actions answer 403. Real queue, real store, real tenancy
service and store (in-memory adapters), real ASGI app for the routes.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from aura_core.adapters.runtime import InMemoryAuditSink
from aura_core.adapters.tenancy import InMemoryTenancyStore
from aura_core.api import Principal, build_app
from aura_core.config.settings import TenancySettings
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.tenancy import WorkspaceRole
from aura_core.tasks import AgentTask, KernelTaskRunner, TaskStatus, team_workspaces_of
from aura_core.tenancy import TenancyService
from tests.unit.test_agent_task_queue import Harness

WS_A = "a" * 32
WS_B = "b" * 32


def _spec(*, team: str | None = None, charged: str | None = None) -> dict:
    spec: dict = {"message": "do it", "user_id": "u"}
    if team:
        spec["knowledge_owner"] = f"workspace:{team}"
    if charged:
        spec["plan_charge"] = {"workspace_id": charged, "period": "2026-12"}
    return spec


def _task(status: str = TaskStatus.QUEUED, owner: str = "u", *, now=None, **fields) -> AgentTask:
    from datetime import datetime, timezone

    now = now or datetime.now(timezone.utc)
    return AgentTask(id=str(uuid.uuid4()), owner=owner, goal="g", persona="orchestrator", status=status,
                     priority="normal", created_at=now, updated_at=now, **fields)


class TestTeamWorkspacesOf:
    def test_a_personal_request_names_no_workspace(self) -> None:
        assert team_workspaces_of(_spec()) == frozenset()
        assert team_workspaces_of({"knowledge_owner": "u"}) == frozenset()

    def test_the_team_scope_and_the_charged_workspace_are_both_named(self) -> None:
        assert team_workspaces_of(_spec(team=WS_A)) == {WS_A}
        assert team_workspaces_of(_spec(team=WS_A, charged=WS_B)) == {WS_A, WS_B}


class _RecordingKernel:
    def __init__(self) -> None:
        self.ran = 0

    async def run(self, turn):
        self.ran += 1
        telemetry = SimpleNamespace(turn_id=SimpleNamespace(value="turn-1"),
                                    outcome=SimpleNamespace(value="error"), error_kind="turn_stopped")
        return SimpleNamespace(telemetry=telemetry, error_details=None, retry_after_s=None)


class TestRunnerRechecksAtDispatch:
    async def test_a_removed_member_s_task_is_cancelled_before_anything_runs(self) -> None:
        kernel = _RecordingKernel()

        async def not_a_member(user_id: str, workspace_id: str) -> bool:
            return False

        outcome = await KernelTaskRunner(kernel, membership=not_a_member)(_task(), _spec(team=WS_A))
        assert outcome.status == TaskStatus.CANCELLED
        assert outcome.error["kind"] == "membership_ended" and outcome.error["retryable"] is False
        assert outcome.error["details"]["workspace_id"] == WS_A
        assert kernel.ran == 0, "the team's data must not be read"

    async def test_a_check_that_fails_counts_as_not_a_member(self) -> None:
        kernel = _RecordingKernel()

        async def broken(user_id: str, workspace_id: str) -> bool:
            raise RuntimeError("store down")

        outcome = await KernelTaskRunner(kernel, membership=broken)(_task(), _spec(team=WS_A))
        assert outcome.status == TaskStatus.CANCELLED and kernel.ran == 0

    async def test_a_member_and_a_personal_task_run_as_before(self) -> None:
        kernel = _RecordingKernel()
        asked: list[tuple[str, str]] = []

        async def member(user_id: str, workspace_id: str) -> bool:
            asked.append((user_id, workspace_id))
            return True

        runner = KernelTaskRunner(kernel, membership=member)
        await runner(_task(), _spec(team=WS_A))
        await runner(_task(), _spec())
        assert kernel.ran == 2 and asked == [("u", WS_A)]


async def _held(h: Harness, status: str, spec: dict, owner: str = "u") -> AgentTask:
    task = _task(status, owner=owner)
    await h.store.create(task, spec)
    return task


class TestQueueCancelsTeamTasks:
    async def test_only_the_left_team_s_pending_tasks_are_cancelled(self) -> None:
        h = Harness()
        try:
            team_a = await _held(h, TaskStatus.AWAITING_APPROVAL, _spec(team=WS_A))
            charged_a = await _held(h, TaskStatus.PLAN_READY, _spec(charged=WS_A))
            team_b = await _held(h, TaskStatus.AWAITING_APPROVAL, _spec(team=WS_B))
            personal = await _held(h, TaskStatus.AWAITING_APPROVAL, _spec())
            done = await _held(h, TaskStatus.SUCCEEDED, _spec(team=WS_A))
            someone_else = await _held(h, TaskStatus.AWAITING_APPROVAL, _spec(team=WS_A), owner="v")

            assert await h.queue.cancel_team_tasks("u", WS_A) == 2

            assert await h.status(team_a) == TaskStatus.CANCELLED
            assert await h.status(charged_a) == TaskStatus.CANCELLED
            assert await h.status(team_b) == TaskStatus.AWAITING_APPROVAL
            assert await h.status(personal) == TaskStatus.AWAITING_APPROVAL
            assert await h.status(done) == TaskStatus.SUCCEEDED
            assert await h.status(someone_else) == TaskStatus.AWAITING_APPROVAL
        finally:
            await h.queue.stop()


@pytest.fixture
def tenancy(clock) -> TenancyService:
    return TenancyService(store=InMemoryTenancyStore(), clock=clock, audit=InMemoryAuditSink(clock=clock),
                          settings=TenancySettings(default_team_seats=5))


async def _team(service: TenancyService, *members: str):
    ws = await service.create_team("owner", "Acme")
    for user in members:
        _invite, token = await service.invite("owner", ws.id, f"{user}@example.com", WorkspaceRole.MEMBER)
        await service.accept(user, token)
    return ws


class TestTenancyTellsTheQueue:
    async def test_remove_leave_and_delete_each_report_the_member(self, tenancy) -> None:
        told: list[tuple[str, str]] = []

        async def hook(workspace_id: str, user_id: str) -> None:
            told.append((workspace_id, user_id))

        tenancy.member_removed = hook
        ws = await _team(tenancy, "m1", "m2", "m3")
        await tenancy.remove("owner", ws.id, "m1")
        await tenancy.leave("m2", ws.id)
        assert told == [(ws.id, "m1"), (ws.id, "m2")]
        await tenancy.delete_team("owner", ws.id)
        assert set(told[2:]) == {(ws.id, "owner"), (ws.id, "m3")}

    async def test_a_failing_hook_does_not_undo_or_block_the_removal(self, tenancy) -> None:
        async def boom(workspace_id: str, user_id: str) -> None:
            raise RuntimeError("queue down")

        tenancy.member_removed = boom
        ws = await _team(tenancy, "m1")
        await tenancy.remove("owner", ws.id, "m1")
        assert not await tenancy.is_member("m1", ws.id)

    async def test_is_member(self, tenancy) -> None:
        ws = await _team(tenancy, "m1")
        assert await tenancy.is_member("m1", ws.id)
        assert not await tenancy.is_member("stranger", ws.id)
        assert not await tenancy.is_member("m1", "not-a-workspace-id")


def _client(container) -> TestClient:
    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "owner"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), role="User")

    return TestClient(build_app(container, authenticator=authenticator))


ALICE = {"Authorization": "Bearer alice"}


class TestRoutes:
    async def test_removal_cancels_a_waiting_approval_so_it_cannot_be_approved(self, container) -> None:
        ws = await _team(container.tenancy, "alice")
        task = _task(TaskStatus.AWAITING_APPROVAL, owner="alice", now=container.clock.now(),
                     result={"pending_tool_calls": [{"approval_id": "ap-1", "name": "x"}]})
        await container.agent_task_store.create(task, _spec(team=ws.id))

        await container.tenancy.remove("owner", ws.id, "alice")

        assert (await container.agent_task_store.get("alice", task.id)).status == TaskStatus.CANCELLED
        with _client(container) as client:
            refused = client.post(f"/api/v3/agents/tasks/{task.id}/approve", headers=ALICE,
                                  json={"approval_ids": ["ap-1"]})
        assert refused.status_code >= 400

    async def test_approve_in_a_team_the_owner_is_not_in_is_403(self, container, monkeypatch) -> None:
        # The hold store is switched off so the route does not settle the (unissued) hold as
        # expired first; this test is about the membership check that follows it.
        monkeypatch.setattr(container, "tool_confirmations", None, raising=False)
        ws = await _team(container.tenancy)  # alice never joined
        task = _task(TaskStatus.AWAITING_APPROVAL, owner="alice", now=container.clock.now(),
                     result={"pending_tool_calls": [{"approval_id": "ap-1", "name": "x"}]})
        await container.agent_task_store.create(task, _spec(team=ws.id))
        with _client(container) as client:
            refused = client.post(f"/api/v3/agents/tasks/{task.id}/approve", headers=ALICE,
                                  json={"approval_ids": ["ap-1"]})
        assert refused.status_code == 403, refused.text
        assert (await container.agent_task_store.get("alice", task.id)).status == TaskStatus.AWAITING_APPROVAL

    async def test_retry_after_removal_is_403(self, container) -> None:
        ws = await _team(container.tenancy, "alice")
        task = _task(TaskStatus.FAILED, owner="alice", attempts=1, now=container.clock.now(),
                     error={"kind": "provider_unavailable", "retryable": True, "message": "x", "details": {}})
        await container.agent_task_store.create(task, _spec(team=ws.id))
        await container.tenancy.remove("owner", ws.id, "alice")
        with _client(container) as client:
            refused = client.post(f"/api/v3/agents/tasks/{task.id}/retry", headers=ALICE, json={})
        assert refused.status_code == 403, refused.text
        assert (await container.agent_task_store.get("alice", task.id)).status == TaskStatus.FAILED


class TestTheMemberIsToldWhenTheirTasksAreCancelled:
    """FR-AG-04: the member is notified, once, in a generic notification (ids and a count)."""

    async def _notices(self, container) -> list:
        return list(await container.notification_store.list(UserId("alice"), kind="membership_ended"))

    async def test_removal_cancels_the_team_task_and_raises_membership_ended(self, container) -> None:
        ws = await _team(container.tenancy, "alice")
        task = _task(TaskStatus.QUEUED, owner="alice", now=container.clock.now())
        await container.agent_task_store.create(task, _spec(team=ws.id))
        await container.tenancy.remove("owner", ws.id, "alice")
        assert (await container.agent_task_store.get("alice", task.id)).status == TaskStatus.CANCELLED
        notices = await self._notices(container)
        assert len(notices) == 1
        assert notices[0].params == {"workspace_id": ws.id, "tasks_cancelled": 1}

    async def test_nothing_cancelled_means_nothing_to_report(self, container) -> None:
        ws = await _team(container.tenancy, "alice")
        personal = _task(TaskStatus.QUEUED, owner="alice", now=container.clock.now())
        await container.agent_task_store.create(personal, _spec())
        await container.tenancy.leave("alice", ws.id)
        assert (await container.agent_task_store.get("alice", personal.id)).status == TaskStatus.QUEUED
        assert await self._notices(container) == []
