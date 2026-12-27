"""A build as a conversation: follow-up messages to the same Engineer (``/follow-up``, ``/thread``).

The real stack on the in-memory substrate, as in ``test_agent_task_projects.py``: the ASGI app, the
real queue and store, and the real kernel running each task on the scripted echo provider.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from types import MappingProxyType

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.delivery import delivery_note  # noqa: E402
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.domain.plans import DEFAULT_CATALOGUE  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402

ALICE, BOB, ENG = "alice", "bob", "eng"
AUTH_A = {"Authorization": f"Bearer {ALICE}"}
AUTH_B = {"Authorization": f"Bearer {BOB}"}
AUTH_E = {"Authorization": f"Bearer {ENG}"}
TASKS = "/api/v3/agents/tasks"
DONE = {"succeeded", "failed", "cancelled", "awaiting_approval", "plan_ready"}

PLAN = """## Summary
A todo API.
## Milestones
1. Models (app/models.py)
## Complexity
medium: two resources"""


from tests.unit._task_personas import task_persona  # noqa: E402

def _app(container):
    people = {ALICE: (), BOB: (), ENG: ("engineer_agent",)}

    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in people:
            raise AuthenticationError("unknown principal")
        name = header[7:]
        return Principal(user_id=UserId(name), email=f"{name}@example.com",
                         capabilities=people[name], email_verified=True)

    return build_app(container, authenticator=authenticator)


def _wait(client, task_id, headers, want=DONE, timeout=15.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get(f"{TASKS}/{task_id}", headers=headers).json()["task"]
        if last["status"] in want:
            return last
        time.sleep(0.03)
    raise AssertionError(f"task never reached {want}: {last}")


def _finished(container, client, goal="Build a Todo API", reply="Built it.", headers=AUTH_A, **extra):
    container.router.get("echo").queue(ScriptedTurn(text=reply))
    created = client.post(TASKS, json={"persona": task_persona(client, headers), "goal": goal, "plan": False, "use_tools": False, **extra},
                          headers=headers)
    assert created.status_code == 202, created.text
    return _wait(client, created.json()["task"]["id"], headers)


def _follow(client, task_id, message, headers=AUTH_A, **extra):
    return client.post(f"{TASKS}/{task_id}/follow-up", headers=headers, json={"message": message, **extra})


def _context(container, owner, task_id):
    spec = asyncio.run(container.agent_task_store.spec(owner, task_id))
    return list(spec["caller_context"])


def _engineer_ready(container, client):
    free = replace(DEFAULT_CATALOGUE["free"], engineer=True)
    container.plans.catalogue = MappingProxyType({**DEFAULT_CATALOGUE, "free": free})
    accepted = client.post("/api/v3/engineering/consent", headers=AUTH_E,
                           json={"notice_version": ENGINEER_CONSENT_NOTICE_VERSION})
    assert accepted.status_code == 200, accepted.text


class TestFollowUp:
    def test_a_follow_up_is_a_new_turn_given_the_conversation_so_far(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            assert first["status"] == "succeeded"
            container.router.get("echo").queue(ScriptedTurn(text="Added tests."))
            answered = _follow(client, first["id"], "Now add tests, please.")
            assert answered.status_code == 202, answered.text
            new, earlier = answered.json()["task"], answered.json()["plan_task"]
            assert new["goal"] == "Now add tests, please."
            assert new["persona"] == first["persona"]
            assert new["handoff"] == {"from_task_id": first["id"], "kind": "follow_up"}
            assert earlier["handoff"] == {"to_task_id": new["id"], "to_kind": "follow_up"}
            assert earlier["status"] == "succeeded"  # continuing a task does not change its outcome
            # The conversation so far rides on the DATA channel, never as an instruction.
            context = _context(container, ALICE, new["id"])
            assert {c["source"] for c in context} == {"build_conversation"}
            text = "".join(c["text"] for c in context)
            assert "The person wrote:\nBuild a Todo API" in text
            assert "The Engineer replied (succeeded):\nBuilt it." in text
            assert "Now add tests" not in text  # the new message is the request itself
            assert _wait(client, new["id"], AUTH_A)["result"]["message"] == "Added tests."

    def test_the_thread_reads_the_whole_build_in_order_from_any_of_its_tasks(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            container.router.get("echo").queue(ScriptedTurn(text="second"))
            second = _follow(client, first["id"], "and then?").json()["task"]
            _wait(client, second["id"], AUTH_A)
            container.router.get("echo").queue(ScriptedTurn(text="third"))
            third = _follow(client, second["id"], "one more").json()["task"]
            _wait(client, third["id"], AUTH_A)
            ids = [first["id"], second["id"], third["id"]]
            for task_id in ids:
                body = client.get(f"{TASKS}/{task_id}/thread", headers=AUTH_A)
                assert body.status_code == 200, body.text
                assert [t["id"] for t in body.json()["tasks"]] == ids
            replies = [t["result"]["message"] for t in body.json()["tasks"]]
            assert replies == ["Built it.", "second", "third"]
            # The third turn was given both earlier exchanges.
            text = "".join(c["text"] for c in _context(container, ALICE, third["id"]))
            assert text.index("Build a Todo API") < text.index("and then?") < text.index("second")

    def test_a_task_is_continued_once_and_the_next_message_goes_to_the_newest(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            container.router.get("echo").queue(ScriptedTurn(text="ok"))
            assert _follow(client, first["id"], "next").status_code == 202
            again = _follow(client, first["id"], "a different branch of the talk")
            assert again.status_code == 409 and again.json()["error"] == "follow_up_taken"

    def test_one_key_sent_twice_makes_one_follow_up(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            container.router.get("echo").queue(ScriptedTurn(text="ok"))
            one = _follow(client, first["id"], "next", client_request_id="f-1")
            two = _follow(client, first["id"], "next", client_request_id="f-1")
            assert one.status_code == 202 and two.status_code == 200, two.text
            assert two.json()["idempotent_replay"] is True
            assert two.json()["task"]["id"] == one.json()["task"]["id"]
            assert len(client.get(TASKS, headers=AUTH_A).json()["tasks"]) == 2

    def test_a_failed_or_stopped_build_can_be_continued(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            stored = asyncio.run(container.agent_task_store.get(ALICE, first["id"]))
            asyncio.run(container.agent_task_store.save(stored.with_(
                status="failed", result=None,
                error={"kind": "timeout", "message": "took too long", "retryable": False})))
            container.router.get("echo").queue(ScriptedTurn(text="ok"))
            answered = _follow(client, first["id"], "try a smaller step")
            assert answered.status_code == 202, answered.text
            text = "".join(c["text"] for c in _context(container, ALICE, answered.json()["task"]["id"]))
            assert "The turn ended failed with no reply: took too long" in text

    def test_a_running_task_or_a_plan_is_not_followable(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            stored = asyncio.run(container.agent_task_store.get(ALICE, first["id"]))
            for status, persona in (("awaiting_approval", "orchestrator"), ("plan_ready", "analyst"),
                                    ("succeeded", "analyst")):
                asyncio.run(container.agent_task_store.save(stored.with_(status=status, persona=persona)))
                refused = _follow(client, first["id"], "next")
                assert refused.status_code == 409, (status, refused.text)
                assert refused.json()["error"] == "task_not_followable"

    def test_empty_or_overlong_message_is_422(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            assert _follow(client, first["id"], "").status_code == 422
            assert _follow(client, first["id"], "x" * 8001).status_code == 422

    def test_bob_cannot_continue_or_read_alices_build(self, container) -> None:
        with TestClient(_app(container)) as client:
            first = _finished(container, client)
            assert _follow(client, first["id"], "mine now", headers=AUTH_B).status_code == 404
            assert client.get(f"{TASKS}/{first['id']}/thread", headers=AUTH_B).status_code == 404
            assert client.get(f"{TASKS}/{first['id']}", headers=AUTH_A).json()["task"]["handoff"] is None

    def test_a_long_conversation_keeps_its_newest_part(self, container) -> None:
        # Seven messages in a row: more than Free's hourly share (2026-12-20), which this test is not about.
        from types import MappingProxyType

        container.plans.catalogue = MappingProxyType({
            k: replace(v, messages_per_day=0, tokens_per_user_per_day=0, hour_share_percent=0)
            for k, v in container.plans.catalogue.items()
        })
        with TestClient(_app(container)) as client:
            first = _finished(container, client, reply="old " * 2000)
            task = first
            for n in range(5):  # about 43,000 characters: more than 12 entries hold
                container.router.get("echo").queue(ScriptedTurn(text=f"reply {n} " + "y" * 7000))
                task = _wait(client, _follow(client, task["id"], f"message {n}").json()["task"]["id"], AUTH_A)
            container.router.get("echo").queue(ScriptedTurn(text="ok"))
            last = _follow(client, task["id"], "and finally").json()["task"]
            context = _context(container, ALICE, last["id"])
            assert len(context) <= 13
            assert context[0]["text"] == "Earlier parts of this build's conversation are not carried."
            assert "reply 4" in "".join(c["text"] for c in context)


class TestFollowUpOfAProject:
    def test_it_keeps_the_branch_the_plan_and_the_model_tier(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            container.router.get("echo").queue(ScriptedTurn(text=PLAN))
            plan = client.post(TASKS, headers=AUTH_E, json={
                "goal": "Build a Todo API", "plan": False, "use_tools": False, "persona": "analyst",
                "delivery": {"repo": "acme/app", "base": "develop", "target": "desktop"}}).json()["task"]
            plan = _wait(client, plan["id"], AUTH_E)
            container.router.get("echo").queue(ScriptedTurn(text="Built the models."))
            engineer = client.post(f"{TASKS}/{plan['id']}/plan/approve", headers=AUTH_E, json={}).json()["task"]
            engineer = _wait(client, engineer["id"], AUTH_E)
            container.router.get("echo").queue(ScriptedTurn(text="Renamed."))
            answered = _follow(client, engineer["id"], "Rename the model to Item.", headers=AUTH_E)
            assert answered.status_code == 202, answered.text
            new, earlier = answered.json()["task"], answered.json()["plan_task"]
            assert new["persona"] == "engineer" and new["complexity"] == "medium"
            assert new["delivery"] == {**engineer["delivery"], "continues": True}
            # The Engineer task keeps its link to the plan beside the new one.
            assert earlier["handoff"] == {"from_task_id": plan["id"], "kind": "approved",
                                          "to_task_id": new["id"], "to_kind": "follow_up"}
            context = _context(container, ENG, new["id"])
            assert [c["source"] for c in context][0] == "approved_plan"
            text = "".join(c["text"] for c in context if c["source"] == "build_conversation")
            # The plan is said once (as the plan), and the first request once.
            assert text.count("The person wrote:\nBuild a Todo API") == 1
            assert "The analyst's plan (plan_approved)" in text
            assert f"The Engineer replied (succeeded):\n{engineer['result']['message']}" in text
            thread = client.get(f"{TASKS}/{new['id']}/thread", headers=AUTH_E).json()["tasks"]
            assert [t["id"] for t in thread] == [plan["id"], engineer["id"], new["id"]]


def test_the_delivery_note_for_a_continued_build_updates_the_open_pull_request() -> None:
    base = {"mode": "pull_request", "repo": "acme/app", "base": "develop", "agent_branch": "aura/1-x"}
    assert "then open a draft pull request" in delivery_note(base)
    note = delivery_note({**base, "continues": True})
    assert "continues an earlier build on the branch aura/1-x" in note
    assert "only if none is open" in note
    assert "The person confirms each push" in note
