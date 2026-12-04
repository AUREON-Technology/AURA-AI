"""Audit C1 / Phase 6: an empty generation with nothing to stand in for it is not a success.

When the model returns no text and no tool result backs the turn:
* the outcome is ``degraded`` (not ``success``) and ``error_kind`` is ``empty_generation``;
* the person still gets a fallback reply (HTTP 200 on /chat, a token frame on the stream);
* the empty reply is not cached, and nothing is stored in history as the assistant's answer.

A turn whose tool succeeded, or that awaits confirmation, keeps its old shape: the fallback text is
about that result and the turn is a success.
"""

from __future__ import annotations

import json

from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.telemetry import ToolTelemetry, TurnOutcome
from aura_core.kernel import AIKernel, TurnRequest
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn

USER = UserId("empty-user")


def _echo(container) -> EchoProvider:
    return next(p for p in container.router._providers.values() if isinstance(p, EchoProvider))


def _say(container, *texts: str) -> None:
    _echo(container).queue(*(ScriptedTurn(text=t) for t in texts))


def _request(message: str = "what is the capital of France?", session: str | None = "empty-s") -> TurnRequest:
    return TurnRequest(message=message, user_id=USER,
                       session_id=SessionId(session) if session else None)


async def _history(container, session: str = "empty-s") -> list[tuple[str, str]]:
    conversation, _ = await container.kernel._deps.episodic.history(SessionId(session), USER)
    return [(str(m.role), m.content) for m in conversation]


def _assert_degraded(telemetry) -> None:
    assert telemetry.outcome is TurnOutcome.DEGRADED
    assert telemetry.outcome is not TurnOutcome.SUCCESS
    assert telemetry.error_kind == "empty_generation"
    assert "empty_generation_fallback" in telemetry.degraded_reasons
    assert telemetry.degraded is True


class TestRun:
    async def test_is_degraded_not_success_and_returns_a_fallback(self, container) -> None:
        await container.startup()
        _say(container, *[""] * 6)
        result = await container.kernel.run(_request())
        _assert_degraded(result.telemetry)
        assert result.text.strip() and "rephrase" in result.text

    async def test_the_empty_reply_is_not_stored_as_an_assistant_answer(self, container) -> None:
        await container.startup()
        _say(container, *[""] * 6)
        await container.kernel.run(_request())
        roles = [role for role, _ in await _history(container)]
        assert roles == ["user"], f"history kept an assistant turn: {roles}"

    async def test_a_later_turn_is_not_poisoned_by_it(self, container) -> None:
        await container.startup()
        _say(container, "")
        first = await container.kernel.run(_request())
        assert first.telemetry.outcome is TurnOutcome.DEGRADED
        _echo(container).reset()
        _echo(container)._script.clear()  # drop any scripted turns the first turn did not consume
        _say(container, "Paris.")
        second = await container.kernel.run(_request())
        assert second.telemetry.outcome is TurnOutcome.SUCCESS
        assert second.text == "Paris."  # the empty answer was not cached

    async def test_a_normal_answer_is_unchanged(self, container) -> None:
        await container.startup()
        _say(container, "Paris is the capital of France.")
        result = await container.kernel.run(_request())
        assert result.telemetry.outcome is TurnOutcome.SUCCESS
        assert result.telemetry.error_kind is None
        assert [r for r, _ in await _history(container)] == ["user", "assistant"]


class TestStream:
    async def test_is_degraded_not_success_and_streams_a_fallback(self, container) -> None:
        await container.startup()
        seen: list = []
        original = container.kernel._observe_turn
        container.kernel._observe_turn = lambda t: (seen.append(t), original(t))[1]
        _say(container, *[""] * 6)
        frames = [f async for f in container.kernel.stream(_request())]
        text = "".join(f["text"] for f in frames if f["type"] == "token")
        assert "rephrase" in text
        assert "empty_generation_fallback" in frames[-1]["degraded_reasons"]
        _assert_degraded(seen[-1])

    async def test_the_empty_reply_is_not_stored_as_an_assistant_answer(self, container) -> None:
        await container.startup()
        _say(container, *[""] * 6)
        _ = [f async for f in container.kernel.stream(_request())]
        await container.kernel.wait_for_post_turn()
        assert [r for r, _ in await _history(container)] == ["user"]


PROPOSE_TASK = {"id": "s1", "kind": "tool", "tool": "propose_task",
                "description": "Create a task", "arguments": {"title": "Buy milk"}}


class TestABackedTurnKeepsItsShape:
    async def test_a_succeeded_tool_with_an_empty_answer_is_not_degraded_to_empty_generation(self, container) -> None:
        await container.startup()
        _echo(container).queue(
            ScriptedTurn(text=json.dumps({"steps": [PROPOSE_TASK]})), *[ScriptedTurn(text="")] * 6)
        result = await container.kernel.run(TurnRequest(
            message="add a task to buy milk", user_id=USER, agent="task_planner",
            session_id=SessionId("empty-s")))
        assert any(t.name == "propose_task" and t.ok for t in result.telemetry.tools)
        assert result.telemetry.outcome is TurnOutcome.SUCCESS
        assert result.telemetry.error_kind is None
        assert [r for r, _ in await _history(container)] == ["user", "assistant"]


class TestTheRule:
    def _t(self, ok=True, allowed=True):
        return ToolTelemetry(name="x", ok=ok, duration_ms=1.0, allowed=allowed)

    def test_nothing_backs_an_empty_answer(self) -> None:
        assert AIKernel._empty_without_result([], [], [])
        assert AIKernel._empty_without_result([self._t(ok=False)], [], [])
        assert AIKernel._empty_without_result([self._t(allowed=False)], [], [])

    def test_a_succeeded_tool_a_confirmation_or_a_pending_call_backs_it(self) -> None:
        assert not AIKernel._empty_without_result([self._t()], [], [])
        assert not AIKernel._empty_without_result([], ["write_file"], [])
        assert not AIKernel._empty_without_result([], [], [{"call_id": "step_s1"}])


class TestApi:
    async def test_chat_delivers_the_fallback_as_a_200(self, container) -> None:
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app

        await container.startup()
        _say(container, *[""] * 6)

        async def authenticator(request):
            return Principal(user_id=USER, email="", role="User", capabilities=(), email_verified=True)

        with TestClient(build_app(container, authenticator=authenticator)) as client:
            response = client.post("/api/v3/chat", json={"message": "hello there"},
                                   headers={"authorization": "Bearer x", "idempotency-key": "e1"})
        assert response.status_code == 200, response.text
        assert "rephrase" in response.json()["message"]
