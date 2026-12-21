"""A background task's held calls wait long enough to be approved (Phase 5, ADR-065, COMP-009).

A chat turn's held call waits an hour -- the person is right there. A project task that stops on
its push or its draft PR says "waiting for you" for days, so a one-hour hold meant that approving
it the next morning failed. Task holds now wait ``AGENT_TASKS_APPROVAL_TTL_S`` (24 h by default).
"""

from __future__ import annotations

from datetime import datetime

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from tests.unit.test_agent_task_gateway import (  # noqa: E402
    AUTH_A, TASKS, _Ran, _app, _gated_tool, _plan, _wait,
)


from tests.unit._task_personas import task_persona  # noqa: E402

def _window_s(client, approval_id: str) -> float:
    row = client.get(f"/api/v3/approvals/{approval_id}", headers=AUTH_A)
    assert row.status_code == 200, row.text
    body = row.json()
    created = datetime.fromisoformat(body["created_at"])
    expires = datetime.fromisoformat(body["expires_at"])
    return (expires - created).total_seconds()


def test_a_task_hold_waits_a_day_and_a_chat_hold_an_hour(container) -> None:
    container.tools.register_all([_gated_tool(_Ran())])
    with TestClient(_app(container)) as client:
        container.router.get("echo").queue(_plan("A"), ScriptedTurn(text="I need your approval."))
        tid = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": "delete A", "plan": True}, headers=AUTH_A).json()["task"]["id"]
        task = _wait(client, tid, AUTH_A, {"awaiting_approval", "succeeded", "failed"})
        [pending] = task["result"]["pending_tool_calls"]
        assert _window_s(client, pending["approval_id"]) == pytest.approx(86_400, abs=5)

        container.router.get("echo").queue(_plan("B"), ScriptedTurn(text="I need your approval."))
        chat = client.post("/api/v3/chat", headers=AUTH_A,
                           json={"message": "delete B", "plan": True}).json()
        [held] = chat["pending_tool_calls"]
        assert _window_s(client, held["approval_id"]) == pytest.approx(3_600, abs=5)


def test_a_task_whose_hold_expired_stops_claiming_to_await_approval(container) -> None:
    """AG-015: the task record lives 7 days but its hold 24 h, and nothing tied them together, so a
    task kept saying ``awaiting_approval`` for six days after the hold behind it was gone and
    approving it only failed deeper in. The task now reads what the confirmations store says."""
    container.tools.register_all([_gated_tool(_Ran())])
    with TestClient(_app(container)) as client:
        container.router.get("echo").queue(_plan("A"), ScriptedTurn(text="I need your approval."))
        tid = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": "delete A", "plan": True}, headers=AUTH_A).json()["task"]["id"]
        task = _wait(client, tid, AUTH_A, {"awaiting_approval", "succeeded", "failed"})
        assert task["status"] == "awaiting_approval"
        [pending] = task["result"]["pending_tool_calls"]

        token = pending["approval_id"].split(".")[1]
        # The in-memory cache stands in for Redis: dropping the record is what its TTL does.
        client.portal.call(lambda: container.cache_backend.delete(f"tool-confirm:pending:v1:{token}"))

        after = client.get(f"{TASKS}/{tid}", headers=AUTH_A).json()["task"]
        assert after["status"] == "failed"
        assert after["error"]["kind"] == "approval_expired" and after["error"]["retryable"] is True
        again = client.post(f"{TASKS}/{tid}/approve", headers=AUTH_A,
                            json={"approval_ids": [pending["approval_id"]]})
        assert again.status_code == 409
