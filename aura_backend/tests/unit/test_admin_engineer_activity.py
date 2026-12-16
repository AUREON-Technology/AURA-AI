"""The operator's Engineer view, ``GET /api/v3/admin/engineer/activity`` (ENG-A01).

What it must show (runs across users, workspace states, connected daemons), what it must never
show (goals, output, diffs, paths, host checkout paths), and who may ask.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.engineering import AgentWorkspace, EngineerRun, EngineerRunStatus, WorkspaceStatus
from aura_core.domain.identifiers import EngineerRunId, UserId, WorkspaceId

pytest.importorskip("fastapi")

ROUTE = "/api/v3/admin/engineer/activity"
SECRET_GOAL = "refactor the payroll module in acme-secret"
SECRET_OUTPUT = "AKIA-not-a-real-key printed by a test"


def _client(container, *, role: str, capabilities: tuple[str, ...] = ()):
    from fastapi.testclient import TestClient

    async def authenticator(request):
        return Principal(
            user_id=UserId("op-1"), email="op@example.com", role=role, capabilities=capabilities,
        )

    return TestClient(build_app(container, authenticator=authenticator))


def _run(n: int, *, user: str, tool: str, status: str, age: timedelta) -> EngineerRun:
    at = datetime.now(timezone.utc) - age
    return EngineerRun(
        id=EngineerRunId(f"run-{n}"), user_id=UserId(user), turn_id=f"turn-{n}",
        correlation_id=SECRET_GOAL, persona="engineer", tool=tool, call_id=f"call-{n}",
        status=status, created_at=at, updated_at=at, sandbox_transcript=SECRET_OUTPUT,
        path="src/payroll/secret.py", diff="--- a\n+++ b\n+token = 1\n", branch="aura/secret",
    )


async def _seed(container) -> None:
    await container.engineer_runs.record_many([
        _run(1, user="alice", tool="run_command", status=EngineerRunStatus.SUCCEEDED, age=timedelta(minutes=5)),
        _run(2, user="alice", tool="run_command", status=EngineerRunStatus.FAILED, age=timedelta(minutes=4)),
        _run(3, user="bob", tool="edit_file", status=EngineerRunStatus.PENDING, age=timedelta(minutes=3)),
        _run(4, user="carol", tool="git_push", status=EngineerRunStatus.SUCCEEDED, age=timedelta(days=3)),
    ])
    now = datetime.now(timezone.utc)
    await container.workspaces.upsert(AgentWorkspace(
        id=WorkspaceId("ws-1"), user_id=UserId("alice"), repo="acme/api",
        workspace_path="/srv/aura/workspaces/alice/acme-api", status=WorkspaceStatus.HOT,
        created_at=now, last_active_at=now, container_id="c0ffee",
    ))
    await container.workspaces.upsert(AgentWorkspace(
        id=WorkspaceId("ws-2"), user_id=UserId("bob"), repo="acme/web",
        workspace_path="/srv/aura/workspaces/bob/acme-web", status=WorkspaceStatus.WARM,
        created_at=now, last_active_at=now - timedelta(hours=2),
    ))


class TestAccess:
    def test_a_plain_user_is_refused(self, container) -> None:
        with _client(container, role="User") as client:
            assert client.get(ROUTE).status_code == 403

    def test_an_admin_may_read_it_and_the_view_is_audited(self, container) -> None:
        with _client(container, role="Admin", capabilities=("admin.act",)) as client:
            response = client.get(ROUTE)
            assert response.status_code == 200, response.text
            assert response.headers["cache-control"] == "no-store"
            events = client.get(
                "/api/v3/admin/audit", params={"action": "admin.engineer.activity_viewed"},
            ).json()["events"]
        assert len(events) == 1


class TestContent:
    @pytest.fixture
    def body(self, container) -> dict:
        import asyncio

        asyncio.run(_seed(container))
        with _client(container, role="Admin", capabilities=("admin.act",)) as client:
            return client.get(ROUTE, params={"hours": 24}).json()

    def test_runs_across_users_in_the_window_newest_first(self, body) -> None:
        runs = body["runs"]
        assert runs["available"] is True
        assert runs["reason_code"] is None and runs["reason"] is None
        assert runs["total"] == 3, "the 3-day-old run is outside a 24-hour window"
        assert runs["people"] == 2
        assert runs["by_status"] == {"succeeded": 1, "failed": 1, "pending": 1}
        assert runs["by_tool"] == {"run_command": 2, "edit_file": 1}
        assert [r["id"] for r in runs["recent"]] == ["run-3", "run-2", "run-1"]
        assert set(runs["recent"][0]) == {"id", "user_id", "persona", "tool", "status", "created_at"}

    def test_workspaces_and_daemons(self, body) -> None:
        ws = body["workspaces"]
        assert ws["available"] is True
        assert ws["by_status"] == {"hot": 1, "warm": 1}
        assert {w["repo"] for w in ws["items"]} == {"acme/api", "acme/web"}
        assert set(ws["items"][0]) == {"id", "user_id", "repo", "status", "provider", "last_active_at"}
        assert body["daemons"] == {"available": True, "scope": "this_worker", "people": 0, "computers": 0}

    def test_never_the_users_work(self, body) -> None:
        import json

        text = json.dumps(body)
        for leaked in (SECRET_GOAL, SECRET_OUTPUT, "secret.py", "token = 1", "aura/secret",
                       "/srv/aura/workspaces", "c0ffee"):
            assert leaked not in text, leaked


class TestReasonCodes:
    """UX-025: the console renders its own localized sentence from a stable code; the English text
    stays beside it for one release so an older console keeps working (WP-UX-12)."""

    def test_the_code_values_are_pinned(self) -> None:
        from aura_core.api import admin_engineer as mod

        assert mod.REASON_NO_OPERATOR_READ == "no_operator_read"
        assert mod.REASON_STORE_UNAVAILABLE == "store_unavailable"

    def test_a_store_without_an_operator_read_says_so_by_code(self, container) -> None:
        container.engineer_runs = SimpleNamespace()
        with _client(container, role="Admin", capabilities=("admin.act",)) as client:
            runs = client.get(ROUTE).json()["runs"]
        assert runs["available"] is False
        assert runs["reason_code"] == "no_operator_read"
        assert "operator read" in runs["reason"], "the English fallback stays for one release"

    def test_a_failing_store_says_so_by_code(self, container) -> None:
        async def boom(**_kw):
            raise RuntimeError("db down")

        container.engineer_runs = SimpleNamespace(list_recent_across_users=boom)
        with _client(container, role="Admin", capabilities=("admin.act",)) as client:
            runs = client.get(ROUTE).json()["runs"]
        assert runs["available"] is False
        assert runs["reason_code"] == "store_unavailable"
        assert runs["reason"] == "the run store is unavailable"


class TestDaemonCounts:
    async def test_counts_people_and_computers_on_this_worker(self, container) -> None:
        registry = container.host_agent_registry

        def session(user: str, device: str) -> SimpleNamespace:
            return SimpleNamespace(
                user_id=UserId(user), device_id=device, fail_all_pending=lambda reason: None,
            )

        await registry.register(session("alice", "laptop"))
        await registry.register(session("alice", "desktop"))
        await registry.register(session("bob", "laptop"))
        assert await registry.local_counts() == (2, 3)


class TestStoreRead:
    async def test_the_operator_read_carries_metadata_only(self, container) -> None:
        await _seed(container)
        rows = await container.engineer_runs.list_recent_across_users(
            since=datetime.now(timezone.utc) - timedelta(days=7), limit=2,
        )
        assert [r.id.value for r in rows] == ["run-3", "run-2"]
        assert not hasattr(rows[0], "sandbox_transcript")
        assert not hasattr(rows[0], "diff")
