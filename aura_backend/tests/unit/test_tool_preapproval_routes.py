"""``/agents/{agent}/tool-preapprovals``: owner-only, validated, audited (WP-TL-03, SEC-TL-06).

Real app, real container, real stores. Each refusal names its reason; another person's agent or approval is
a 404, never a 403; revoke keeps the row.
"""

from __future__ import annotations

import itertools
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.custom_agents import CustomAgent, new_custom_agent_id  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402

BASE = "/api/v3/agents"


def app(container, *, caps=()):
    async def authenticator(request):
        user = request.headers.get("authorization", "Bearer u")[7:]
        return Principal(user_id=UserId(user), email="", role="User", capabilities=caps, email_verified=True)

    return TestClient(build_app(container, authenticator=authenticator))


_keys = itertools.count()


def h(user: str, key: str = "") -> dict:
    """Each call gets its own Idempotency-Key: the server rejects one key reused for a different request."""
    return {"authorization": f"Bearer {user}", "Idempotency-Key": f"{user}-{key}-{next(_keys)}"}


def url(agent: str, tool: str = "") -> str:
    return f"{BASE}/{agent}/tool-preapprovals" + (f"/{tool}" if tool else "")


async def make_agent(container, owner: str, base: str = "task_planner") -> str:
    now = datetime.now(timezone.utc)
    agent = CustomAgent(id=new_custom_agent_id(), owner_id=UserId(owner), name=f"agent-{owner}",
                        base_agent_id=base, created_at=now, updated_at=now)
    await container.custom_agents.create(agent, limit=10)
    return agent.id


def audit_actions(container) -> list[str]:
    return [e.action for e in container.audit._events if e.action.startswith("tool_preapproval.")]


def test_the_owner_grants_lists_and_revokes_for_a_built_in_persona(container) -> None:
    with app(container) as c:
        granted = c.put(url("task_planner", "create_task"), headers=h("alice"))
        assert granted.status_code == 200, granted.text
        body = granted.json()
        assert body["created"] and body["tool"] == "create_task" and body["approved_by"] == "alice"
        assert "changes nothing" in body["note"], "the response says a stored approval is only a record today"
        listed = c.get(url("task_planner"), headers=h("alice")).json()
        assert [p["tool"] for p in listed["preapprovals"]] == ["create_task"] and listed["limit"] == 50
        revoked = c.delete(url("task_planner", "create_task"), headers=h("alice", "r1"))
        assert revoked.json() == {"agent": "task_planner", "tool": "create_task", "revoked": True}
        assert c.get(url("task_planner"), headers=h("alice")).json()["preapprovals"] == []
        again = c.delete(url("task_planner", "create_task"), headers=h("alice", "r2"))
        assert again.status_code == 200 and again.json()["revoked"] is False, "revoking nothing is not an error"


def test_the_same_idempotency_key_replays_instead_of_repeating(container) -> None:
    headers = {"authorization": "Bearer alice", "Idempotency-Key": "fixed-key-1"}
    with app(container) as c:
        first = c.put(url("task_planner", "create_task"), headers=headers)
        replay = c.put(url("task_planner", "create_task"), headers=headers)
    assert first.status_code == replay.status_code == 200 and first.json()["id"] == replay.json()["id"]
    assert audit_actions(container).count("tool_preapproval.grant") == 1


def test_granting_twice_is_idempotent_and_audited_once(container) -> None:
    with app(container) as c:
        first = c.put(url("task_planner", "create_task"), headers=h("alice", "a")).json()
        second = c.put(url("task_planner", "create_task"), headers=h("alice", "b")).json()
    assert first["id"] == second["id"] and first["created"] and not second["created"]
    assert audit_actions(container).count("tool_preapproval.grant") == 1


def test_grant_and_revoke_are_audited_with_the_actor_and_the_target(container) -> None:
    with app(container) as c:
        c.put(url("task_planner", "update_task"), headers=h("alice"))
        c.delete(url("task_planner", "update_task"), headers=h("alice", "r"))
    rows = [e for e in container.audit._events if e.action.startswith("tool_preapproval.")]
    assert [(e.action, e.actor, e.resource) for e in rows] == [
        ("tool_preapproval.grant", "alice", "task_planner:update_task"),
        ("tool_preapproval.revoke", "alice", "task_planner:update_task")]


@pytest.mark.parametrize("agent, tool, status, reason", [
    ("task_planner", "delete_task", 422, "not_preapprovable"),      # a delete is always confirmed
    ("task_planner", "calculator", 422, "not_in_agent_grant"),      # not in this persona's grant at all
    ("orchestrator", "calculator", 422, "not_preapprovable"),       # a read never needs approving
    ("finance_advisor", "create_task", 422, "not_in_agent_grant"),  # that persona cannot call it
])
def test_each_refusal_names_its_reason_and_stores_nothing(container, agent, tool, status, reason) -> None:
    with app(container) as c:
        response = c.put(url(agent, tool), headers=h("alice"))
        assert response.status_code == status, response.text
        assert reason in response.text
        assert c.get(url(agent), headers=h("alice")).json()["preapprovals"] == []
    assert audit_actions(container) == []


def test_an_unknown_agent_or_tool_is_not_found(container) -> None:
    with app(container) as c:
        assert c.put(url("no_such_agent", "create_task"), headers=h("alice")).status_code == 404
        assert c.put(url("task_planner", "no_such_tool"), headers=h("alice")).status_code == 404
        assert c.get(url("no_such_agent"), headers=h("alice")).status_code == 404


def test_a_tool_the_caller_may_not_use_is_not_found_not_forbidden(container) -> None:
    """`git_push` needs the Engineer capability: to a caller without it the tool does not exist."""
    with app(container, caps=()) as c:
        assert c.put(url("orchestrator", "git_push"), headers=h("alice")).status_code == 404


def test_a_persona_the_caller_may_not_use_is_not_found(container) -> None:
    with app(container, caps=()) as c:
        assert c.get(url("engineer"), headers=h("alice")).status_code == 404


async def test_another_persons_agent_is_not_found_for_every_verb(container) -> None:
    alices = await make_agent(container, "alice")
    with app(container) as c:
        assert c.put(url(alices, "create_task"), headers=h("alice")).status_code == 200
        assert c.get(url(alices), headers=h("bob")).status_code == 404
        assert c.put(url(alices, "create_task"), headers=h("bob")).status_code == 404
        assert c.delete(url(alices, "create_task"), headers=h("bob", "d")).status_code == 404
        still = c.get(url(alices), headers=h("alice")).json()["preapprovals"]
    assert [p["tool"] for p in still] == ["create_task"], "bob's attempts changed nothing"


def test_an_approval_on_a_built_in_persona_is_each_persons_own(container) -> None:
    with app(container) as c:
        c.put(url("task_planner", "create_task"), headers=h("alice"))
        assert c.get(url("task_planner"), headers=h("bob")).json()["preapprovals"] == []
        assert c.delete(url("task_planner", "create_task"), headers=h("bob", "d")).json()["revoked"] is False
        assert len(c.get(url("task_planner"), headers=h("alice")).json()["preapprovals"]) == 1


async def test_a_custom_agent_is_checked_against_its_base_personas_grant(container) -> None:
    mine = await make_agent(container, "alice", base="finance_advisor")
    with app(container) as c:
        assert c.put(url(mine, "create_task"), headers=h("alice")).status_code == 422
        assert c.put(url(mine, "update_finance_record"), headers=h("alice")).status_code == 200


def test_the_per_agent_limit_is_a_409_naming_the_limit(container, monkeypatch) -> None:
    from aura_core.api import tool_preapprovals as module

    monkeypatch.setattr(module, "MAX_PREAPPROVALS_PER_AGENT", 1)
    with app(container) as c:
        assert c.put(url("task_planner", "create_task"), headers=h("alice")).status_code == 200
        full = c.put(url("task_planner", "update_task"), headers=h("alice", "k2"))
    assert full.status_code == 409 and "limit" in full.text


def test_a_deployment_without_the_store_says_so(container) -> None:
    container.tool_preapprovals = None
    with app(container) as c:
        assert c.get(url("task_planner"), headers=h("alice")).status_code == 404


async def test_account_erasure_removes_the_persons_approvals_and_only_theirs(container) -> None:
    """DATA-TL-03: the real erasure flow's step, revoked rows included."""
    from api.admin_platform import _erase_core

    with app(container) as c:
        c.put(url("task_planner", "create_task"), headers=h("alice"))
        c.put(url("task_planner", "create_task"), headers=h("bob"))
        c.delete(url("task_planner", "create_task"), headers=h("alice", "r"))   # leaves a revoked row
        c.put(url("task_planner", "update_task"), headers=h("alice", "p"))
    store = container.tool_preapprovals
    assert len(await store.list_for_agent("alice", "task_planner", include_revoked=True)) == 2

    counts, failed = await _erase_core(container, "alice", set())

    assert failed == [] and counts["tool_preapprovals"] == 2
    assert await store.list_for_agent("alice", "task_planner", include_revoked=True) == []
    assert await store.active("bob", "task_planner", "create_task") is not None


def test_a_custom_agent_with_a_narrowed_tool_list_can_only_approve_from_that_list(container) -> None:
    with app(container) as c:
        made = c.post(BASE, headers=h("alice"), json={"name": "Narrow", "base_agent": "task_planner",
                                                      "allowed_tools": ["update_task"]})
        assert made.status_code == 201, made.text
        mine = made.json()["id"]
        assert c.put(url(mine, "create_task"), headers=h("alice")).status_code == 422, "outside its own list"
        assert c.put(url(mine, "update_task"), headers=h("alice")).status_code == 200
