"""A conversation's first message and figures survive every way a summary can go wrong (2026-12-20).

Live chat: a gold-price answer in message 1 was gone by message 15, so a later request to compute a
gram price was answered from an invented "example" ounce price. Found by running the real code:
a summariser that returns nothing deleted what it had just been handed to fold, and one that failed
after a good summary cut that summary out of the fallback excerpt. These tests pin the invariant --
the first message and the latest figures stay readable in the prompt, verbatim or as an anchor.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from aura_core.config.settings import MemorySettings
from aura_core.context import ContextEngine, ContextRequest
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.messages import Message
from aura_core.kernel.kernel import AIKernel
from aura_core.llm import InMemoryCache
from aura_core.memory.anchors import (
    ANCHOR_HEADER, MAX_ANCHORS, merge_anchors, render_summary, split_anchors,
)
from aura_core.memory.session import FALLBACK_SUMMARY_MARKER, EpisodicMemory, SessionState

SID, UID = SessionId("s"), UserId("u")
FIRST = "ما سعر الذهب الرسمي اليوم"
OUNCE = "سعر الأونصة 3,685.10 دولار【source=agent.helper.0】"


async def _chat(episodic: EpisodicMemory, exchanges: int, *, first: str = FIRST) -> SessionState:
    state = None
    for i in range(exchanges):
        user = first if i == 0 else f"unrelated question {i}"
        assistant = OUNCE if i == 0 else f"unrelated answer {i} " + "word " * 30
        state = await episodic.append(SID, UID, user_message=user, assistant_message=assistant)
    assert state is not None
    return state


async def _prompt_text(episodic: EpisodicMemory, user_message: str = "calculate the gram price") -> str:
    """Everything the model would read about the past, as the real context engine renders it."""
    snapshot = await episodic.history_snapshot(SID, UID)
    assembled = ContextEngine(history_turns=MemorySettings().prompt_history_messages).assemble(
        ContextRequest(
            system_prompt="You are AURA.", user_message=user_message, history=snapshot.conversation,
            history_summary=snapshot.summary, context_window=8192, max_output_tokens=512,
            max_prompt_tokens=0,
        )
    )
    return "\n".join(m.content for m in assembled.conversation)


class TestAnchors:
    def test_the_first_user_message_is_pinned_and_figures_are_kept(self) -> None:
        folded = [Message.user(FIRST), Message.assistant(f"{OUNCE}. نصيحة عامة بدون أرقام")]
        anchors = merge_anchors([], folded, first_session=True)
        assert anchors[0] == f"first message: {FIRST}"
        assert any("3,685.10" in a for a in anchors)
        assert not any("نصيحة" in a for a in anchors)

    def test_arabic_indic_digits_count_as_figures(self) -> None:
        anchors = merge_anchors([], [Message.assistant("السعر ٣٦٨٥٫١٠ دولار")], first_session=False)
        assert anchors and "٣٦٨٥٫١٠" in anchors[0]

    def test_the_first_message_is_never_dropped_for_age(self) -> None:
        anchors = merge_anchors([], [Message.user(FIRST)], first_session=True)
        for i in range(60):
            anchors = merge_anchors(anchors, [Message.assistant(f"value {i:03d} is {i + 100}")], first_session=False)
        assert len(anchors) == MAX_ANCHORS
        assert anchors[0] == f"first message: {FIRST}"
        assert "value 059" in anchors[-1] and not any("value 000" in a for a in anchors)

    def test_the_same_figure_twice_keeps_one_newest_copy(self) -> None:
        once = merge_anchors([], [Message.assistant("rate is 54.10")], first_session=False)
        twice = merge_anchors(once, [Message.assistant("rate is 54.10")], first_session=False)
        assert twice == once

    def test_a_later_session_start_does_not_repin(self) -> None:
        anchors = merge_anchors([], [Message.user("later message 99")], first_session=False)
        assert not any(a.startswith("first message") for a in anchors)

    def test_split_and_render_round_trip(self) -> None:
        text = render_summary("prose", ["user: a 11", "assistant: b 22"])
        assert text.startswith(ANCHOR_HEADER) and text.endswith("prose"), "anchors lead the prose"
        prose, anchors = split_anchors(text)
        assert prose == "prose" and sorted(anchors) == ["assistant: b 22", "user: a 11"]
        assert render_summary("prose", []) == "prose"
        assert split_anchors("old summary") == ("old summary", [])


class TestTheFirstMessageSurvives:
    async def test_after_ten_exchanges_with_a_working_summariser(self) -> None:
        async def summariser(transcript: str, previous: str) -> str:
            return "The user compared several prices."  # deliberately drops every figure

        episodic = EpisodicMemory(InMemoryCache(), window=4, summarise_after=8, summariser=summariser)
        await _chat(episodic, 11)
        text = await _prompt_text(episodic)
        assert FIRST in text and "3,685.10" in text

    async def test_after_twenty_five_exchanges_and_many_folds(self) -> None:
        calls = []

        async def summariser(transcript: str, previous: str) -> str:
            calls.append(previous)
            return f"summary v{len(calls)}"

        episodic = EpisodicMemory(InMemoryCache(), window=4, summarise_after=8, summariser=summariser)
        state = await _chat(episodic, 25)
        assert len(calls) >= 3, "several summary updates, so the figure crossed several folds"
        text = await _prompt_text(episodic)
        assert FIRST in text and "3,685.10" in text and "agent.helper.0" in text
        assert state.folded > 20

    async def test_an_old_numeric_value_is_still_exact(self) -> None:
        async def summariser(transcript: str, previous: str) -> str:
            return "gist"

        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4, summariser=summariser)
        await episodic.append(SID, UID, user_message="the dollar rate is 54.1014", assistant_message="noted")
        for i in range(8):
            await episodic.append(SID, UID, user_message=f"chat {i}", assistant_message="ok")
        assert "54.1014" in await _prompt_text(episodic)

    async def test_without_any_summariser(self) -> None:
        episodic = EpisodicMemory(InMemoryCache(), window=4, summarise_after=8)
        await _chat(episodic, 12)
        text = await _prompt_text(episodic)
        assert FIRST in text and "3,685.10" in text


class TestSummaryFailureRecovery:
    async def test_an_empty_summary_is_a_failure_not_a_summary(self) -> None:
        async def empty(transcript: str, previous: str) -> str:
            return "   "

        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4, summariser=empty)
        state = await _chat(episodic, 5)
        assert state.summary.startswith(FALLBACK_SUMMARY_MARKER)
        assert FIRST in state.summary or FIRST in "".join(state.anchors)
        assert "3,685.10" in await _prompt_text(episodic)

    async def test_a_provider_failure_after_a_good_summary_keeps_the_good_summary(self) -> None:
        calls = {"n": 0}

        async def flaky(transcript: str, previous: str) -> str:
            calls["n"] += 1
            if calls["n"] == 1:
                return "GOOD-EARLY-SUMMARY gold ounce was quoted"
            raise RuntimeError("provider down")

        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4, summariser=flaky)
        state = await _chat(episodic, 14)
        assert calls["n"] > 1
        assert "GOOD-EARLY-SUMMARY" in state.summary, "the oldest settled summary is not cut out"
        assert len(state.summary) <= 4000
        assert "3,685.10" in await _prompt_text(episodic)

    async def test_a_raising_summariser_never_loses_a_message(self) -> None:
        async def broken(transcript: str, previous: str) -> str:
            raise RuntimeError("down")

        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4, summariser=broken)
        state = await _chat(episodic, 9)
        assert state.folded + len(state.messages) == 18


class TestConcurrency:
    async def test_appends_during_a_slow_summary_are_all_kept_with_their_anchors(self) -> None:
        gate = asyncio.Event()

        async def slow(transcript: str, previous: str) -> str:
            await gate.wait()
            return "slow summary"

        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4, summariser=slow)
        for i in range(2):
            await episodic.append(SID, UID, user_message=FIRST if i == 0 else f"q{i}",
                                  assistant_message=OUNCE if i == 0 else f"a{i}")
        folding = asyncio.create_task(
            episodic.append(SID, UID, user_message="q2 with 777", assistant_message="a2")
        )
        await asyncio.sleep(0)
        for i in range(3, 6):
            await episodic.append(SID, UID, user_message=f"q{i}", assistant_message=f"a{i}")
        gate.set()
        await folding
        state = await episodic.load(SID, UID)
        assert state.folded + len(state.messages) == 12, "nothing lost, nothing counted twice"
        assert "3,685.10" in await _prompt_text(episodic)

    async def test_a_stale_summary_does_not_replace_newer_anchors(self) -> None:
        episodic = EpisodicMemory(InMemoryCache(), window=2, summarise_after=4)
        await _chat(episodic, 6)
        before = await episodic.load(SID, UID)
        await episodic.clear(SID, UID)
        await _chat(episodic, 2)
        after = await episodic.load(SID, UID)
        assert after.folded == 0 and after.anchors == () and before.folded > 0


class TestStoredShape:
    def test_state_written_before_anchors_existed_still_loads(self) -> None:
        raw = ('{"session_id": "s", "owner_id": "u", "summary": "old", "turn_count": 3, '
               '"updated_at": 1.0, "folded": 6, "messages": []}')
        state = SessionState.from_json(raw)
        assert state is not None and state.summary == "old" and state.anchors == ()

    def test_state_without_anchors_keeps_its_old_json_shape(self) -> None:
        state = SessionState(session_id=SID, owner_id=UID, summary="x")
        assert "anchors" not in state.to_json()
        with_anchors = SessionState(session_id=SID, owner_id=UID, summary="x", anchors=("user: a 11",))
        assert SessionState.from_json(with_anchors.to_json()).anchors == ("user: a 11",)


class TestTheTokenBudget:
    async def test_what_the_budget_leaves_out_is_folded_after_the_turn(self) -> None:
        episodic = EpisodicMemory(InMemoryCache(), window=12, summarise_after=40)  # count-based fold off
        await _chat(episodic, 6)
        snapshot = await episodic.history_snapshot(SID, UID)
        assembled = ContextEngine(history_turns=8).assemble(
            ContextRequest(
                system_prompt="You are AURA.", user_message="next", history=snapshot.conversation,
                history_summary=snapshot.summary, context_window=8192, max_output_tokens=256,
                max_prompt_tokens=150,
            )
        )
        shown = AIKernel._shown_messages(assembled)
        assert assembled.omitted_messages > 0 and shown is not None, "the cap really left messages out"

        kernel = SimpleNamespace(_deps=SimpleNamespace(episodic=episodic))
        request = SimpleNamespace(session_id=SID, user_id=UID)
        await AIKernel._fold_unshown_history(kernel, request, shown)

        state = await episodic.load(SID, UID)
        assert state.folded > 0 and len(state.messages) <= shown + 2
        assert FIRST in await _prompt_text(episodic)

    async def test_a_turn_that_left_nothing_out_folds_nothing(self) -> None:
        episodic = EpisodicMemory(InMemoryCache(), window=12, summarise_after=40)
        await _chat(episodic, 2)
        kernel = SimpleNamespace(_deps=SimpleNamespace(episodic=episodic))
        await AIKernel._fold_unshown_history(kernel, SimpleNamespace(session_id=SID, user_id=UID), None)
        assert (await episodic.load(SID, UID)).folded == 0
        assert AIKernel._shown_messages(SimpleNamespace(omitted_messages=0)) is None


class TestEnvironmentOverrides:
    @pytest.mark.parametrize("history,after,window", [("6", "20", "12"), ("4", "100", "50"), ("10", "2", "9")])
    def test_no_override_reopens_the_gap(self, monkeypatch, history, after, window) -> None:
        monkeypatch.setenv("AURA_MEMORY_PROMPT_HISTORY_MESSAGES", history)
        monkeypatch.setenv("AURA_MEMORY_SUMMARISE_AFTER", after)
        monkeypatch.setenv("AURA_MEMORY_EPISODIC_WINDOW", window)
        memory = MemorySettings.from_env()
        assert memory.summarise_after_turns <= memory.prompt_history_messages
        assert memory.episodic_window < memory.summarise_after_turns

    def test_history_off_leaves_the_session_settings_alone(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_MEMORY_PROMPT_HISTORY_MESSAGES", "0")
        monkeypatch.setenv("AURA_MEMORY_SUMMARISE_AFTER", "30")
        assert MemorySettings.from_env().summarise_after_turns == 30


def test_a_small_cut_does_not_fold() -> None:
    # Each fold is a summariser call; one or two messages over a tight cap wait for more.
    small = SimpleNamespace(omitted_messages=2, snapshot={"history": {"kept": 6}})
    large = SimpleNamespace(omitted_messages=4, snapshot={"history": {"kept": 6}})
    assert AIKernel._shown_messages(small) is None
    assert AIKernel._shown_messages(large) == 6
