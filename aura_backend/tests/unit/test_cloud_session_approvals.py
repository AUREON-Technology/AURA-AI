"""A cloud session's held calls as phone cards, and refusing one from another device (KAN-336, WP-UX-04).

Approving is ``POST /chat`` with ``approval_ids`` (``api/approvals.py``); these routes are the cards
around it and a refusal scoped to the session. Nothing is mocked: the in-memory ledger and
confirmation store are the real substrate.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.config.settings import load_settings  # noqa: E402
from aura_core.container import Container  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import PlanId, StepId, UserId  # noqa: E402
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind  # noqa: E402
from aura_core.execution.confirmations import PendingCall  # noqa: E402

A = {"Authorization": "Bearer alice"}
B = {"Authorization": "Bearer bob"}
T0 = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    container = Container(load_settings(refresh=True, validate=False))
    container.clock = FrozenClock(T0)

    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), email=f"{header[7:]}@example.com", email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as client:
        yield client, container


def _session(client, headers=A, repo="acme/api") -> str:
    return client.post("/api/v3/cloud/sessions", json={"repo": repo}, headers=headers).json()["session_id"]


async def _hold(container, *, user: str, session: str, turn: str = "t-1") -> str:
    """Hold one call for ``user`` in ``session``; returns its approval id."""
    step = PlanStep(
        id=StepId("s1"), kind=StepKind.TOOL, tool="run_command", description="run_command ls",
        arguments={"cmd": "SECRET-ARGUMENT"},
    ).blocked("needs_confirmation")
    issued = await container.tool_confirmations.issue(
        user_id=user, session_id=session, agent="engineer", message="do it",
        plan=Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(step,)), tainted=False, turn_id=turn,
        calls=[PendingCall("s1", "step_s1", "run_command", {"cmd": "SECRET-ARGUMENT"})],
    )
    return next(iter(issued.values()))


def _cards(client, session: str, headers=A):
    return client.get(f"/api/v3/cloud/sessions/{session}/approvals", headers=headers)


class TestCards:
    async def test_a_held_call_is_a_pending_card_without_its_arguments(self, env) -> None:
        client, container = env
        session = _session(client)
        approval_id = await _hold(container, user="alice", session=session)
        response = _cards(client, session)
        assert response.status_code == 200, response.text
        [card] = response.json()["approvals"]
        assert card["approval_id"] == approval_id
        assert card["state"] == "pending" and card["decided"] is False
        assert card["tool"] == "run_command"
        assert "SECRET-ARGUMENT" not in response.text

    async def test_only_this_sessions_calls_are_listed(self, env) -> None:
        client, container = env
        mine, other = _session(client), _session(client, repo="acme/web")
        await _hold(container, user="alice", session=other, turn="t-2")
        assert _cards(client, mine).json()["approvals"] == []

    async def test_another_persons_session_is_a_404(self, env) -> None:
        client, _ = env
        assert _cards(client, _session(client), headers=B).status_code == 404

    async def test_a_card_expires_with_the_hour(self, env) -> None:
        client, container = env
        session = _session(client)
        await _hold(container, user="alice", session=session)
        assert _cards(client, session).json()["approvals"][0]["state"] == "pending"
        container.clock.advance(2 * 3600)
        card = _cards(client, session).json()["approvals"][0]
        assert card["state"] == "expired" and card["decided"] is False
        url = f"/api/v3/cloud/sessions/{session}/approvals/{card['approval_id']}/reject"
        late = client.post(url, headers={**A, "Idempotency-Key": "k-5"})
        assert late.status_code == 409 and late.json()["details"] == {"reason": "not_pending", "status": "expired"}


class TestReject:
    async def test_reject_decides_the_card_and_a_second_try_is_a_409(self, env) -> None:
        client, container = env
        session = _session(client)
        approval_id = await _hold(container, user="alice", session=session)
        url = f"/api/v3/cloud/sessions/{session}/approvals/{approval_id}/reject"
        first = client.post(url, headers={**A, "Idempotency-Key": "k-1"})
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "rejected"
        assert _cards(client, session).json()["approvals"][0]["state"] == "rejected"
        again = client.post(url, headers={**A, "Idempotency-Key": "k-2"})
        assert again.status_code == 409
        assert again.json()["details"]["reason"] == "not_pending"

    async def test_a_refused_session_no_longer_says_it_is_waiting(self, env) -> None:
        client, container = env
        session = _session(client)
        approval_id = await _hold(container, user="alice", session=session)
        await container.cloud_sessions.update(
            "alice", session, at=container.clock.now(), status="waiting_approval")
        url = f"/api/v3/cloud/sessions/{session}/approvals/{approval_id}/reject"
        assert client.post(url, headers={**A, "Idempotency-Key": "k-6"}).status_code == 200
        assert client.get(f"/api/v3/cloud/sessions/{session}", headers=A).json()["status"] == "stopped"

    async def test_another_persons_session_is_a_404_and_nothing_is_decided(self, env) -> None:
        client, container = env
        session = _session(client)
        approval_id = await _hold(container, user="alice", session=session)
        url = f"/api/v3/cloud/sessions/{session}/approvals/{approval_id}/reject"
        assert client.post(url, headers={**B, "Idempotency-Key": "k-3"}).status_code == 404
        assert _cards(client, session).json()["approvals"][0]["state"] == "pending"

    async def test_an_approval_of_a_different_session_is_a_404(self, env) -> None:
        client, container = env
        mine, other = _session(client), _session(client, repo="acme/web")
        approval_id = await _hold(container, user="alice", session=other, turn="t-2")
        url = f"/api/v3/cloud/sessions/{mine}/approvals/{approval_id}/reject"
        assert client.post(url, headers={**A, "Idempotency-Key": "k-4"}).status_code == 404


class TestApproveAsThePhoneDoes:
    """The whole way round, over HTTP with the real kernel: a server-run turn holds a call, the page
    reads the card and what it would do, and approves with ``approval_ids`` on a second server-run
    turn. The person never types the message again and the call runs once."""

    def test_the_held_call_runs_once_and_the_session_follows(self, monkeypatch) -> None:
        import json

        from aura_core.domain.tools import ToolCategory, ToolSensitivity
        from aura_core.tools.base import tool
        from tests.unit.test_autonomy_profile import CAPS, ScriptedPlanner

        monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
        monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
        container = Container(load_settings(refresh=True, validate=False))
        ran: list[str] = []

        @tool("publish_branch", "Publishes the branch.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.CONFIDENTIAL, side_effecting=True)
        async def publish_branch() -> str:
            ran.append("published")
            return "published"

        container.tools.register(publish_branch)
        container.kernel._deps.planner = ScriptedPlanner("publish_branch")

        async def authenticator(request):
            return Principal(user_id=UserId("alice"), role="Developer", capabilities=CAPS)

        def turn(client, session: str, message: str, **extra) -> dict:
            """Start a server-run turn and read it to its end; the ``done`` (or ``error``) frame."""
            response = client.post("/api/v3/chat/stream", headers=A, json={
                "message": message, "session_id": session, "detach": True, "use_tools": True, **extra})
            assert response.status_code == 200, response.text
            assert response.headers["x-run-id"]
            last = [line for line in response.text.splitlines() if line.startswith("data: ")][-1]
            return json.loads(last.removeprefix("data: "))

        with TestClient(build_app(container, authenticator=authenticator)) as client:
            session = _session(client)

            def status() -> str:
                return client.get(f"/api/v3/cloud/sessions/{session}", headers=A).json()["status"]

            held = turn(client, session, "please publish it")
            assert [c["tool"] for c in held["pending_tool_calls"]] == ["publish_branch"] and ran == []
            assert status() == "waiting_approval"

            [card] = _cards(client, session).json()["approvals"]
            assert card["state"] == "pending"
            assert card["approval_id"] == held["pending_tool_calls"][0]["approval_id"]
            preview = client.get(f"/api/v3/approvals/{card['approval_id']}/preview", headers=A).json()
            assert [c["headline"] for c in preview["calls"]] == ["Run publish_branch"]

            turn(client, session, "approve", approval_ids=[card["approval_id"]])
            assert ran == ["published"] and status() == "done"
            assert _cards(client, session).json()["approvals"][0]["state"] == "approved"

            # A second tap (or another device) cannot run it again.
            again = turn(client, session, "approve", approval_ids=[card["approval_id"]])
            assert again["type"] == "error" and ran == ["published"], again
