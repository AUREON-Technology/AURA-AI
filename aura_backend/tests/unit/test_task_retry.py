"""Retrying a task that failed for a reason worth retrying (Phase 5, ADR-065, COMP-009).

A server restart leaves a running task ``failed`` / ``interrupted`` with ``retryable: true``
(ADR-043); before this, the only way on was to submit it again by hand, losing its plan link,
delivery and attachments. ``POST /agents/tasks/{id}/retry`` re-queues the same task from its
stored request as a new attempt.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from aura_core.tasks import TaskStatus  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_A, AUTH_B, TASKS, _app, _submit, _wait  # noqa: E402


def _finished(client, container, *, retryable: bool | None) -> dict:
    """A task that ran; with ``retryable`` set, rewritten as a failure of that kind."""
    container.router.get("echo").queue(ScriptedTurn(text="ok"))
    task = _submit(client, "build it", delivery={"target": "cloud"}).json()["task"]
    _wait(client, task["id"], AUTH_A, {"succeeded"})
    if retryable is not None:
        stored = asyncio.run(container.agent_task_store.get("alice", task["id"]))
        asyncio.run(container.agent_task_store.save(stored.with_(
            status=TaskStatus.FAILED,
            error={"kind": "interrupted" if retryable else "consent_required",
                   "retryable": retryable, "details": {}, "message": "x"})))
    return task


def test_an_interrupted_task_runs_again_as_the_same_task(container) -> None:
    with TestClient(_app(container)) as client:
        task = _finished(client, container, retryable=True)
        container.router.get("echo").queue(ScriptedTurn(text="The second answer."))
        retried = client.post(f"{TASKS}/{task['id']}/retry", headers=AUTH_A, json={})
        assert retried.status_code == 202, retried.text
        again = retried.json()["task"]
        assert again["id"] == task["id"] and again["status"] == "queued" and again["attempts"] == 2
        assert again["delivery"] == task["delivery"], "the task keeps what it was"
        done = _wait(client, task["id"], AUTH_A, {"succeeded", "failed"})
        assert done["status"] == "succeeded" and done["result"]["message"] == "The second answer."


def test_only_a_retryable_failure_can_be_retried(container) -> None:
    with TestClient(_app(container)) as client:
        succeeded = _finished(client, container, retryable=None)
        refused = client.post(f"{TASKS}/{succeeded['id']}/retry", headers=AUTH_A, json={})
        assert refused.status_code == 409 and refused.json()["error"] == "task_not_retryable"
        final = _finished(client, container, retryable=False)
        refused = client.post(f"{TASKS}/{final['id']}/retry", headers=AUTH_A, json={})
        assert refused.status_code == 409
        assert client.get(f"{TASKS}/{final['id']}", headers=AUTH_A).json()["task"]["status"] == "failed"


def test_a_retry_is_idempotent(container) -> None:
    with TestClient(_app(container)) as client:
        task = _finished(client, container, retryable=True)
        container.router.get("echo").queue(ScriptedTurn(text="once"))
        first = client.post(f"{TASKS}/{task['id']}/retry", headers=AUTH_A, json={"client_request_id": "r-1"})
        second = client.post(f"{TASKS}/{task['id']}/retry", headers=AUTH_A, json={"client_request_id": "r-1"})
        assert first.status_code == 202 and second.status_code == 200
        assert second.json()["idempotent_replay"] is True
        done = _wait(client, task["id"], AUTH_A, {"succeeded", "failed"})
        assert done["attempts"] == 2, "queued once, not twice"


def test_bob_cannot_retry_alices_task(container) -> None:
    with TestClient(_app(container)) as client:
        task = _finished(client, container, retryable=True)
        assert client.post(f"{TASKS}/{task['id']}/retry", headers=AUTH_B, json={}).status_code == 404
