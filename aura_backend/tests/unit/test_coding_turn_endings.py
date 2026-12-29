"""A coding turn that could not be planned, or whose answer was cut, says so (cloud session, 2026-12-29).

* no allowance left to plan with: no model answers in the plan's place, and the refusal names the reset;
* an answer cut by its size limit is carried on, twice at most, and otherwise reported as cut;
* model markers are the real ones on the person's screen and stay in brackets in the history;
* a coding answer gets more room than the ordinary default the app sends.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain import FinishReason, Message
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.errors import AllProvidersFailedError, PlanningError, UserQuotaExhaustedError
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.model_settings import CODING_OUTPUT_TOKENS, answer_room
from aura_core.domain.planning import Goal
from aura_core.domain.workspace_text import ScreenText
from aura_core.kernel import TurnRequest
from aura_core.kernel.endings import CARRY_ON, allowance_spent
from aura_core.llm.providers.echo import ScriptedTurn

USER = UserId("test-user")
RESET = "2026-12-30T00:00:00+00:00"


def _echo(container):
    return next(p for p in container.providers if hasattr(p, "calls"))


async def _ready(container):
    await container.startup()
    await container.engineer_consent.accept(USER, ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    return _echo(container)


async def _frames(container, message="Explain the layout of a small web project", *, agent="engineer", **kw):
    request = dict(
        message=message, user_id=USER, session_id=SessionId("s-end"), agent=agent,
        capabilities=("engineer_agent",), use_knowledge=False, use_memory=False, plan=False,
    )
    request.update(kw)
    return [f async for f in container.kernel.stream(TurnRequest(**request))]


def _text(frames) -> str:
    return "".join(f["text"] for f in frames if f["type"] == "token")


def _cut(text: str) -> ScriptedTurn:
    return ScriptedTurn(text=text, finish_reason=FinishReason.LENGTH)


class _NoAllowance:
    """A router that has nothing left for this person, wrapping the real one's other methods."""

    def __init__(self, router) -> None:
        self._router = router

    def __getattr__(self, name):
        return getattr(self._router, name)

    async def complete(self, request, **kw):
        raise UserQuotaExhaustedError("spent", details={"reset_at": RESET, "limit_tokens": 250_000})


class TestAllowance:
    async def test_the_turn_is_refused_with_the_reset_and_no_model_answers(self, container) -> None:
        echo = await _ready(container)
        container.planner._router = _NoAllowance(container.planner._router)
        before = len(echo.calls)
        frames = await _frames(container, "Read my repository and list the tests", plan=True)
        last = frames[-1]
        # The frame a client already words when no model is left at all.
        assert (last["type"], last["error"], last["retryable"]) == ("error", "user_quota_exhausted", False)
        assert last["details"] == {"reset_at": RESET, "limit_tokens": 250_000}
        assert _text(frames) == "" and len(echo.calls) == before
        # Nothing made up reaches the next turn's prompt.
        await container.kernel.wait_for_post_turn()
        history, _ = await container.episodic.history(SessionId("s-end"), USER)
        assert not [m for m in history if str(m.role) == "assistant"]

    async def test_the_non_streaming_turn_is_refused_too(self, container) -> None:
        echo = await _ready(container)
        container.planner._router = _NoAllowance(container.planner._router)
        before = len(echo.calls)
        result = await container.kernel.run(TurnRequest(
            message="Read my repository", user_id=USER, session_id=SessionId("s-run"), agent="engineer",
            capabilities=("engineer_agent",), use_knowledge=False, use_memory=False, plan=True))
        assert result.telemetry.error_kind == "user_quota_exhausted" and len(echo.calls) == before

    async def test_an_ordinary_chat_is_still_answered(self, container) -> None:
        echo = await _ready(container)
        container.planner._router = _NoAllowance(container.planner._router)
        echo.queue(ScriptedTurn(text="Here is what I know."))
        frames = await _frames(container, "Remind me to call Sam", agent="orchestrator", plan=True)
        assert "Here is what I know." in _text(frames)
        assert frames[-1]["type"] == "done" and frames[-1]["stopped_early"] is None

    async def test_another_planning_failure_is_unfinished_not_the_allowance(self, container) -> None:
        echo = await _ready(container)

        class _Down(_NoAllowance):
            async def complete(self, request, **kw):
                raise AllProvidersFailedError("down")

        container.planner._router = _Down(container.planner._router)
        echo.queue(ScriptedTurn(text="I could not do that just now."))
        done = (await _frames(container, "Read my repository", plan=True))[-1]
        assert (done["type"], done["stopped_early"]) == ("done", "unfinished")

    async def test_the_planner_names_the_reason(self, container) -> None:
        await _ready(container)
        container.planner._router = _NoAllowance(container.planner._router)
        plan = await container.planner.plan(
            Goal(description="fix it"), available_tools=[{"name": "run_command", "description": "d"}])
        assert plan.fallback_reason == "user_quota_exhausted" and plan.fallback_details["reset_at"] == RESET

    def test_only_the_planners_own_report_counts(self) -> None:
        # Raised while steps were running, "I didn't open your project" would be untrue.
        assert allowance_spent(UserQuotaExhaustedError("spent")) is None
        assert allowance_spent(PlanningError("no", details={"reason": "planner_error"})) is None


class TestCutAnswer:
    async def test_it_is_carried_on_as_one_answer(self, container) -> None:
        echo = await _ready(container)
        echo.queue(_cut("One, two, th"), ScriptedTurn(text="ree, four."))
        frames = await _frames(container)
        assert _text(frames) == "One, two, three, four." and frames[-1]["stopped_early"] is None
        first, second = echo.calls[-2:]
        messages = list(second.conversation)
        assert messages[-2:] == [Message.assistant("One, two, th"), Message.user(CARRY_ON)] or (
            messages[-2].content, messages[-1].content) == ("One, two, th", CARRY_ON)
        assert [m.content for m in messages[:-2]] == [m.content for m in first.conversation]

        await container.kernel.wait_for_post_turn()
        history, _ = await container.episodic.history(SessionId("s-end"), USER)
        assert [m.content for m in history if str(m.role) == "assistant"] == ["One, two, three, four."]

    async def test_it_stops_after_two_more_parts_and_says_so(self, container) -> None:
        echo = await _ready(container)
        echo.queue(_cut("a "), _cut("b "), _cut("c "), ScriptedTurn(text="never asked for"))
        frames = await _frames(container)
        assert _text(frames) == "a b c " and frames[-1]["stopped_early"] == "cut"

    async def test_a_failure_while_carrying_on_keeps_what_was_said(self, container) -> None:
        echo = await _ready(container)
        echo.queue(_cut("The first half"), ScriptedTurn(raise_error=AllProvidersFailedError("down")))
        frames = await _frames(container)
        assert _text(frames).startswith("The first half")
        assert frames[-1]["type"] == "done" and frames[-1]["stopped_early"] == "cut"

    async def test_an_ordinary_chat_is_not_carried_on(self, container) -> None:
        echo = await _ready(container)
        echo.queue(_cut("Short"), ScriptedTurn(text=" and more"))
        frames = await _frames(container, agent="orchestrator")
        assert _text(frames) == "Short" and frames[-1]["stopped_early"] == "cut"


class TestMarkersOnScreen:
    async def test_the_person_sees_the_real_ones_and_the_history_keeps_the_brackets(self, container) -> None:
        echo = await _ready(container)
        echo.queue(ScriptedTurn(text="The test asserts `⟦|im_start|⟧` comes first."))
        frames = await _frames(container)
        assert _text(frames) == "The test asserts `<|im_start|>` comes first."
        await container.kernel.wait_for_post_turn()
        history, _ = await container.episodic.history(SessionId("s-end"), USER)
        assert "⟦|im_start|⟧" in [m.content for m in history if str(m.role) == "assistant"][-1]

    @pytest.mark.parametrize("size", [1, 3, 7, 100])
    @pytest.mark.parametrize("text, shown", [
        ("a ⟦|name|⟧ b ⟦im_end⟧", "a <|name|> b <im_end>"),
        ("x ⟦not a marker at all, and longer than any marker is⟧ y",) * 2,
        ("ends with ⟦",) * 2,
        ("⟦⟦|s|⟧", "⟦<|s|>"),
        ("a ⟦\nb",) * 2,
    ])
    def test_any_chunking_gives_the_same_text(self, text, shown, size) -> None:
        screen = ScreenText()
        out = [screen.feed(text[i:i + size]) for i in range(0, len(text), size)]
        assert "".join(out) + screen.flush() == shown


def test_a_coding_answer_has_more_room_unless_someone_chose() -> None:
    # The app sends 1,024 with every message, so for a coding turn it is not a choice.
    assert answer_room(1024, None, coding=True) == answer_room(None, None, coding=True) == CODING_OUTPUT_TOKENS
    assert answer_room(1024, 2000, coding=True) == 2000 and answer_room(512, 2000, coding=True) == 512
    assert answer_room(None, None, coding=False) == 1024 and answer_room(1024, 2000, coding=False) == 1024
