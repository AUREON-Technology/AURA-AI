"""The ``approval_needed`` push names the task that is waiting (WP-06, G-05 / INT-001).

A task parked for approval pushed ``{type, turn_id, session_id}``. The tap opened the chat session or
History, not the task that needs the answer. The push now also carries ``task_id`` when the held turn
belongs to a task, and nothing new when it does not (an ordinary chat turn).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from aura_core.push.notifier import PushNotifier  # noqa: E402
from tests.unit.test_agent_task_gateway import (  # noqa: E402
    AUTH_A, TASKS, _app, _gated_tool, _plan, _Ran, _wait,
)
from tests.unit.test_push_notifications import RecordingPushSender, _notifier  # noqa: E402


from tests.unit._task_personas import task_persona  # noqa: E402

class TestNotifier:
    async def test_the_push_carries_the_task_id_when_there_is_one(self) -> None:
        sender = RecordingPushSender()
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_approval_needed("alice", turn_id="t1", session_id="s1", task_id="task-9")
        assert sender.sent[0][1].data == {
            "type": "approval_needed", "turn_id": "t1", "session_id": "s1", "session_kind": "local",
            "task_id": "task-9",
        }

    async def test_a_chat_turn_push_is_unchanged(self) -> None:
        sender = RecordingPushSender()
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_approval_needed("alice", turn_id="t1", session_id="s1")
        assert sender.sent[0][1].data == {"type": "approval_needed", "turn_id": "t1", "session_id": "s1", "session_kind": "local"}


class TestHeldTaskPush:
    def test_a_task_parked_for_approval_pushes_its_own_id(self, container) -> None:
        pushes: list[dict] = []

        class _Push:
            delivering = True

            async def notify_approval_needed(self, user_id, **kwargs):
                pushes.append(dict(kwargs))
                return 1

        container.kernel._deps.push_notifier = _Push()
        container.tools.register_all([_gated_tool(_Ran())])
        container.router.get("echo").queue(_plan("A"), ScriptedTurn(text="I need your approval."))
        with TestClient(_app(container)) as client:
            tid = client.post(TASKS, json={"goal": "delete A", "plan": True, "persona": task_persona(client, AUTH_A)},
                             headers=AUTH_A).json()["task"]["id"]
            task = _wait(client, tid, AUTH_A, {"awaiting_approval", "succeeded", "failed"})
        assert task["status"] == "awaiting_approval", task
        assert [p.get("task_id") for p in pushes] == [tid]
