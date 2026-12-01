"""The person is told when a project needs them or is done (Phase 5, ADR-065, COMP-009).

Approval-waiting already notified (inbox and push, ADR-060). Now a plan that waits for review
raises ``plan_ready`` and an Engineer task that ends raises ``task_finished`` -- in the inbox
(a kind and its params, no prose) and as a push with generic wording.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from tests.unit.test_agent_task_projects import (  # noqa: E402
    AUTH_A, AUTH_E, TASKS, _app, _engineer_ready, _plan_ready, _wait,
)


class _Push:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def notify_task_update(self, user_id: str, *, kind: str, task_id: str) -> int:
        self.sent.append((user_id, kind, task_id))
        return 1

    async def notify_approval_needed(self, *args, **kwargs) -> int:  # the existing path
        return 0


def _inbox(client, headers) -> list[dict]:
    body = client.get("/api/v3/notifications", headers=headers).json()
    return list(body.get("notifications") or body.get("items") or [])


def test_a_plan_waiting_for_review_raises_plan_ready(container) -> None:
    push = _Push()
    container.push_notifier = push
    with TestClient(_app(container)) as client:
        task = _plan_ready(container, client, headers=AUTH_A)
        assert task["status"] == "plan_ready"
        mine = [n for n in _inbox(client, AUTH_A) if n["kind"] == "plan_ready"]
        assert len(mine) == 1 and mine[0]["params"] == {"task_id": task["id"]}
        assert ("alice", "plan_ready", task["id"]) in push.sent


def test_finished_is_raised_once_per_task(container) -> None:
    push = _Push()
    container.push_notifier = push
    with TestClient(_app(container)) as client:
        _engineer_ready(container, client)
        plan = _plan_ready(container, client)
        engineer = client.post(f"{TASKS}/{plan['id']}/plan/approve", headers=AUTH_E, json={}).json()["task"]
        done = _wait(client, engineer["id"], AUTH_E, {"succeeded", "failed", "cancelled", "awaiting_approval"})
        finished = [n for n in _inbox(client, AUTH_E)
                    if n["kind"] == "task_finished" and n["params"]["task_id"] == engineer["id"]]
        if done["status"] == "awaiting_approval":
            assert finished == [], "waiting is not finished (it raised approval_pending instead)"
            return
        assert len(finished) == 1
        assert finished[0]["params"] == {"task_id": engineer["id"], "status": done["status"]}
        assert [s for s in push.sent if s[1] == "task_finished"] == [("eng", "task_finished", engineer["id"])]


def test_ordinary_tasks_raise_nothing_new(container) -> None:
    from aura_core.llm.providers.echo import ScriptedTurn
    from tests.unit.test_agent_task_projects import _submit

    container.router.get("echo").queue(ScriptedTurn(text="ok"))
    with TestClient(_app(container)) as client:
        task = _submit(client, "say hello").json()["task"]
        _wait(client, task["id"], AUTH_A, {"succeeded"})
        assert [n for n in _inbox(client, AUTH_A) if n["kind"] in ("plan_ready", "task_finished")] == []
