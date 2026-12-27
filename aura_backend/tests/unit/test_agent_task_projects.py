"""Project tasks over the agent task gateway: delivery intent and plan mode (Phase 1).

The real stack on the in-memory substrate, as in ``test_agent_task_gateway.py``: the ASGI app,
the real queue and store, and the real kernel running each task on the scripted echo provider.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from dataclasses import replace  # noqa: E402
from types import MappingProxyType  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION  # noqa: E402
from aura_core.domain.plans import DEFAULT_CATALOGUE  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402

ALICE, BOB, ENG = "alice", "bob", "eng"
AUTH_A = {"Authorization": f"Bearer {ALICE}"}
AUTH_B = {"Authorization": f"Bearer {BOB}"}
AUTH_E = {"Authorization": f"Bearer {ENG}"}
TASKS = "/api/v3/agents/tasks"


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


def _wait(client, task_id, headers, want, timeout=15.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get(f"{TASKS}/{task_id}", headers=headers).json()["task"]
        if last["status"] in want:
            return last
        time.sleep(0.03)
    raise AssertionError(f"task never reached {want}: {last}")


def _submit(client, goal="Build a Todo API", headers=AUTH_A, **extra):
    if "persona" not in extra:  # a bare orchestrator is refused (BR-AG-02)
        extra["persona"] = task_persona(client, headers)
    return client.post(TASKS, json={"goal": goal, "plan": False, "use_tools": False, **extra},
                       headers=headers)


class TestDelivery:
    def test_delivery_is_stored_with_mode_and_agent_branch(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            created = _submit(client, delivery={"repo": "acme/app", "base": "develop", "target": "cloud"})
            assert created.status_code == 202, created.text
            task = created.json()["task"]
            assert task["delivery"] == {
                "repo": "acme/app", "base": "develop", "target": "cloud", "mode": "pull_request",
                "agent_branch": f"aura/{task['id'].replace('-', '')[:8]}-build-a-todo-api",
            }
            # Kept on the stored record, not only echoed back.
            again = client.get(f"{TASKS}/{task['id']}", headers=AUTH_A).json()["task"]
            assert again["delivery"] == task["delivery"]
            assert again["handoff"] is None

    def test_no_repo_on_desktop_is_folder_delivery(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client, delivery={"target": "desktop"}).json()["task"]
            assert task["delivery"] == {"repo": None, "base": None, "target": "desktop", "mode": "folder"}

    def test_no_delivery_is_null(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client).json()["task"]
            assert task["delivery"] is None and task["handoff"] is None

    @pytest.mark.parametrize("delivery", [
        {"repo": "acme"}, {"repo": "a/b/c"}, {"repo": "acme/app", "base": "-x"},
        {"repo": "acme/app", "base": "a..b"}, {"target": "moon"}, {"repo": "acme/app", "extra": 1},
    ])
    def test_bad_delivery_is_422(self, container, delivery) -> None:
        with TestClient(_app(container)) as client:
            assert _submit(client, delivery=delivery).status_code == 422


class TestPlanMode:
    def test_plan_mode_is_accepted_and_an_unknown_one_is_422(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            assert _submit(client, plan_mode="fast").status_code == 202
            assert _submit(client, plan_mode="whenever").status_code == 422

    def test_plan_mode_survives_the_queue(self, container) -> None:
        """The queue runs a task from its stored request; a field missing there is silently
        dropped between submission and the run."""
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client, plan_mode="fast").json()["task"]
            spec = asyncio.run(container.agent_task_store.spec(ALICE, task["id"]))
            assert spec["plan_mode"] == "fast"


def test_the_stored_request_round_trips_plan_mode() -> None:
    from aura_core.domain.identifiers import UserId as _UserId
    from aura_core.kernel.kernel import TurnRequest
    from aura_core.tasks import AgentTask, spec_to_turn, turn_to_spec

    turn = TurnRequest(message="m", user_id=_UserId("u"), plan_mode="review")
    spec = turn_to_spec(turn)
    now = datetime.now(timezone.utc)
    task = AgentTask(id="t1", owner="u", goal="m", persona="orchestrator", status="queued",
                     priority="normal", created_at=now, updated_at=now)
    assert spec_to_turn(spec, task=task).plan_mode == "review"


# -- plan review: analyst -> approve / request changes / reject -> Engineer (owner decision D-6) --

PLAN = """## Summary
A todo API.
## Milestones
1. Models (app/models.py)
## Acceptance criteria
- GET /todos returns 200
## Assumptions
None
## Questions
None
## Complexity
low: one resource"""


def _engineer_ready(container, client, *, consent: bool = True) -> None:
    """The plan grants the Engineer, and (by default) ENG has accepted the current notice."""
    free = replace(DEFAULT_CATALOGUE["free"], engineer=True)
    container.plans.catalogue = MappingProxyType({**DEFAULT_CATALOGUE, "free": free})
    if consent:
        accepted = client.post("/api/v3/engineering/consent", headers=AUTH_E,
                               json={"notice_version": ENGINEER_CONSENT_NOTICE_VERSION})
        assert accepted.status_code == 200, accepted.text


def _consent(client, headers) -> None:
    """The person accepts the Engineer notice. An analyst task needs it too: its turns are
    Engineer work and can reach the Engineer's third-party model (D-03)."""
    accepted = client.post("/api/v3/engineering/consent", headers=headers,
                           json={"notice_version": ENGINEER_CONSENT_NOTICE_VERSION})
    assert accepted.status_code == 200, accepted.text


def _plan_ready(container, client, plan: str = PLAN, headers=AUTH_E, **extra) -> dict:
    _consent(client, headers)
    container.router.get("echo").queue(ScriptedTurn(text=plan))
    created = _submit(client, "Build a Todo API", headers=headers, persona="analyst", **extra)
    assert created.status_code == 202, created.text
    return _wait(client, created.json()["task"]["id"], headers, {"plan_ready", "succeeded", "failed"})


def _context(container, owner: str, task_id: str) -> list[dict]:
    spec = asyncio.run(container.agent_task_store.spec(owner, task_id))
    return list(spec["caller_context"])


class TestPlanReview:
    def test_an_analyst_task_ends_plan_ready_with_the_plan_as_its_message(self, container) -> None:
        with TestClient(_app(container)) as client:
            task = _plan_ready(container, client, headers=AUTH_A)
            assert task["status"] == "plan_ready", task
            assert task["persona"] == "analyst"
            assert task["result"]["message"] == PLAN
            assert task["finished_at"] is not None
            listed = client.get(f"{TASKS}?status=plan_ready", headers=AUTH_A).json()["tasks"]
            assert [t["id"] for t in listed] == [task["id"]]

    def test_approve_hands_off_to_an_engineer_task_with_the_plan_as_context(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            plan_task = _plan_ready(container, client,
                                    delivery={"repo": "acme/app", "base": "develop", "target": "desktop"})
            approved = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E, json={})
            assert approved.status_code == 202, approved.text
            body = approved.json()
            engineer, original = body["task"], body["plan_task"]
            assert engineer["persona"] == "engineer" and engineer["goal"] == "Build a Todo API"
            assert engineer["handoff"] == {"from_task_id": plan_task["id"], "kind": "approved"}
            assert engineer["delivery"]["repo"] == "acme/app" and engineer["delivery"]["base"] == "develop"
            assert engineer["delivery"]["target"] == "desktop"
            assert engineer["delivery"]["agent_branch"].startswith(
                f"aura/{engineer['id'].replace('-', '')[:8]}-build-a-todo-api")
            assert original["status"] == "plan_approved"
            assert original["handoff"] == {"to_task_id": engineer["id"], "kind": "approved"}
            stored = client.get(f"{TASKS}/{plan_task['id']}", headers=AUTH_E).json()["task"]
            assert stored["status"] == "plan_approved"
            # The plan rides on the DATA channel as caller context, never as an instruction.
            context = _context(container, ENG, engineer["id"])
            assert {c["source"] for c in context} == {"approved_plan"}
            assert "".join(c["text"] for c in context) == PLAN

    def test_feedback_makes_a_revised_analyst_task_carrying_plan_and_feedback(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan_task = _plan_ready(container, client, headers=AUTH_A)
            container.router.get("echo").queue(ScriptedTurn(text=PLAN + "\n2. Auth"))
            revised = client.post(f"{TASKS}/{plan_task['id']}/plan/feedback", headers=AUTH_A,
                                  json={"feedback": "Add authentication."})
            assert revised.status_code == 202, revised.text
            new, original = revised.json()["task"], revised.json()["plan_task"]
            assert new["persona"] == "analyst"
            assert new["handoff"] == {"from_task_id": plan_task["id"], "kind": "revised"}
            assert original["status"] == "plan_revised"
            context = _context(container, ALICE, new["id"])
            assert context[-1] == {"id": "feedback", "text": "Add authentication.", "source": "plan_feedback"}
            assert "".join(c["text"] for c in context[:-1]) == PLAN
            assert _wait(client, new["id"], AUTH_A, {"plan_ready", "failed"})["status"] == "plan_ready"

    def test_empty_feedback_is_422(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan_task = _plan_ready(container, client, headers=AUTH_A)
            refused = client.post(f"{TASKS}/{plan_task['id']}/plan/feedback", headers=AUTH_A,
                                  json={"feedback": ""})
            assert refused.status_code == 422

    def test_reject_closes_the_plan_and_nothing_runs(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan_task = _plan_ready(container, client, headers=AUTH_A)
            rejected = client.post(f"{TASKS}/{plan_task['id']}/plan/reject", headers=AUTH_A, json={})
            assert rejected.status_code == 200, rejected.text
            assert rejected.json()["task"]["status"] == "plan_rejected"
            assert [t["id"] for t in client.get(TASKS, headers=AUTH_A).json()["tasks"]] == [plan_task["id"]]
            again = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_A, json={})
            assert again.status_code == 409 and again.json()["error"] == "task_not_plan_ready"

    def test_only_a_plan_ready_task_accepts_plan_actions(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="hello"))
        with TestClient(_app(container)) as client:
            task = _submit(client, "say hello").json()["task"]
            assert _wait(client, task["id"], AUTH_A, {"succeeded"})["status"] == "succeeded"
            for action, body in (("approve", {}), ("feedback", {"feedback": "x"}), ("reject", {})):
                refused = client.post(f"{TASKS}/{task['id']}/plan/{action}", headers=AUTH_A, json=body)
                assert refused.status_code == 409, (action, refused.text)
                assert refused.json()["error"] == "task_not_plan_ready"

    def test_bob_cannot_act_on_alices_plan(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan_task = _plan_ready(container, client, headers=AUTH_A)
            for action, body in (("approve", {}), ("feedback", {"feedback": "x"}), ("reject", {})):
                assert client.post(f"{TASKS}/{plan_task['id']}/plan/{action}", headers=AUTH_B,
                                   json=body).status_code == 404
            assert client.get(f"{TASKS}/{plan_task['id']}", headers=AUTH_A).json()["task"]["status"] == "plan_ready"

    def test_a_plan_ready_task_can_be_cancelled(self, container) -> None:
        with TestClient(_app(container)) as client:
            plan_task = _plan_ready(container, client, headers=AUTH_A)
            cancelled = client.post(f"{TASKS}/{plan_task['id']}/cancel", headers=AUTH_A)
            assert cancelled.status_code == 200, cancelled.text
            assert cancelled.json()["task"]["status"] == "cancelled"


class TestComplexity:
    def test_approve_carries_the_plans_complexity_to_the_engineer_task_and_turn(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            plan_task = _plan_ready(container, client, plan=PLAN.replace("low: one resource", "high: many services"))
            engineer = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E,
                                   json={}).json()["task"]
            assert engineer["complexity"] == "high"
            spec = asyncio.run(container.agent_task_store.spec(ENG, engineer["id"]))
            assert spec["complexity"] == "high"

    def test_a_plan_without_a_rating_leaves_it_unset(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            plan_task = _plan_ready(container, client, plan="## Summary\nA todo API.")
            engineer = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E,
                                   json={}).json()["task"]
            assert engineer["complexity"] is None


class TestPlanReviewFocus:
    def test_approving_twice_with_one_key_makes_one_engineer_task(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            plan_task = _plan_ready(container, client)
            url = f"{TASKS}/{plan_task['id']}/plan/approve"
            first = client.post(url, headers=AUTH_E, json={"client_request_id": "approve-1"})
            second = client.post(url, headers=AUTH_E, json={"client_request_id": "approve-1"})
            assert first.status_code == 202 and second.status_code == 200, second.text
            assert second.json()["idempotent_replay"] is True
            assert second.json()["task"]["id"] == first.json()["task"]["id"]
            # A second, different approval of the same plan is refused, not a second Engineer run.
            third = client.post(url, headers=AUTH_E, json={})
            assert third.status_code == 409
            engineers = client.get(f"{TASKS}?persona=engineer", headers=AUTH_E).json()["tasks"]
            assert len(engineers) == 1

    def test_approve_without_engineer_consent_is_403_and_the_plan_stays_ready(self, container) -> None:
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client, consent=False)
            plan_task = _plan_ready(container, client)  # submitting the plan needed consent
            # Withdrawn while the plan waited: the approval is refused, the plan stays ready.
            asyncio.run(container.engineer_consent.withdraw(UserId(ENG), at=datetime.now(timezone.utc)))
            refused = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E, json={})
            assert refused.status_code == 403 and refused.json()["error"] == "consent_required"
            assert client.get(f"{TASKS}/{plan_task['id']}", headers=AUTH_E).json()["task"]["status"] == "plan_ready"
            # Consent, then the same approval goes through.
            client.post("/api/v3/engineering/consent", headers=AUTH_E,
                        json={"notice_version": ENGINEER_CONSENT_NOTICE_VERSION})
            assert client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E,
                               json={}).status_code == 202

    def test_a_long_plan_is_split_in_order_and_a_truncated_one_is_refused(self, container) -> None:
        long_plan = "".join(f"{i:05d}" for i in range(1000))  # 5,000 characters, all distinct
        with TestClient(_app(container)) as client:
            _engineer_ready(container, client)
            plan_task = _plan_ready(container, client, plan=long_plan)
            engineer = client.post(f"{TASKS}/{plan_task['id']}/plan/approve", headers=AUTH_E,
                                   json={}).json()["task"]
            context = _context(container, ENG, engineer["id"])
            assert [c["id"] for c in context] == ["plan-1", "plan-2", "plan-3"]
            assert "".join(c["text"] for c in context) == long_plan
            # The Engineer task runs in the background on the same scripted provider: let it
            # finish first, or it can take the next scripted reply (the plan below) itself.
            _wait(client, engineer["id"], AUTH_E,
                  {"succeeded", "failed", "awaiting_approval", "cancelled"})

            cut = _plan_ready(container, client, plan="x" * 17_000)
            assert cut["result"]["truncated"] is True
            refused = client.post(f"{TASKS}/{cut['id']}/plan/approve", headers=AUTH_E, json={})
            assert refused.status_code == 422 and refused.json()["error"] == "plan_truncated"
            assert client.get(f"{TASKS}/{cut['id']}", headers=AUTH_E).json()["task"]["status"] == "plan_ready"
