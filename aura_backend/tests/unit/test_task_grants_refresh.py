"""Approving a task re-reads what its owner may use now (AG-027).

A task stores the capabilities its submitter held, and approval used to run the held calls under that
stored copy -- days later, after a role change or an expired plan. Approval now takes the
intersection of what was stored and what the approving caller is granted at that moment: never more
than either, so a revoked grant stops and nothing is ever widened.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from tests.unit.test_agent_task_gateway import TASKS, _Ran, _gated_tool, _plan, _wait  # noqa: E402

AUTH = {"Authorization": "Bearer alice"}


from tests.unit._task_personas import task_persona  # noqa: E402

def _app(container, people: dict):
    async def authenticator(request):
        if request.headers.get("authorization") != "Bearer alice":
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId("alice"), email="alice@example.com",
                         capabilities=people["alice"], email_verified=True)

    return build_app(container, authenticator=authenticator)


def _stored_caps(client, container, task_id: str) -> tuple[str, ...]:
    spec = client.portal.call(lambda: container.agent_task_store.spec("alice", task_id))
    return tuple(spec["capabilities"])


def test_a_grant_revoked_while_the_task_waited_is_not_used_when_it_runs(container) -> None:
    container.tools.register_all([_gated_tool(_Ran())])
    people = {"alice": ("cap_kept", "cap_revoked")}
    with TestClient(_app(container, people)) as client:
        container.router.get("echo").queue(_plan("A"), ScriptedTurn(text="I need your approval."))
        tid = client.post(TASKS, json={"persona": task_persona(client, AUTH), "goal": "delete A", "plan": True}, headers=AUTH).json()["task"]["id"]
        task = _wait(client, tid, AUTH, {"awaiting_approval", "succeeded", "failed"})
        assert task["status"] == "awaiting_approval"
        assert set(_stored_caps(client, container, tid)) >= {"cap_kept", "cap_revoked"}
        [pending] = task["result"]["pending_tool_calls"]

        people["alice"] = ("cap_kept",)  # revoked while the task waited
        container.router.get("echo").queue(ScriptedTurn(text="done"))
        approved = client.post(f"{TASKS}/{tid}/approve", headers=AUTH,
                               json={"approval_ids": [pending["approval_id"]]})
        assert approved.status_code == 202, approved.text

        caps = _stored_caps(client, container, tid)
        assert "cap_revoked" not in caps and "cap_kept" in caps


def test_approval_never_adds_a_grant_the_task_was_not_submitted_with(container) -> None:
    container.tools.register_all([_gated_tool(_Ran())])
    people = {"alice": ("cap_kept",)}
    with TestClient(_app(container, people)) as client:
        container.router.get("echo").queue(_plan("A"), ScriptedTurn(text="I need your approval."))
        tid = client.post(TASKS, json={"persona": task_persona(client, AUTH), "goal": "delete A", "plan": True}, headers=AUTH).json()["task"]["id"]
        task = _wait(client, tid, AUTH, {"awaiting_approval", "succeeded", "failed"})
        [pending] = task["result"]["pending_tool_calls"]

        people["alice"] = ("cap_kept", "cap_new")  # granted since submission
        container.router.get("echo").queue(ScriptedTurn(text="done"))
        client.post(f"{TASKS}/{tid}/approve", headers=AUTH, json={"approval_ids": [pending["approval_id"]]})

        assert "cap_new" not in _stored_caps(client, container, tid)
