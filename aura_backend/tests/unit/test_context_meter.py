"""The chat's context meter (2026-12-20): each turn reports how full its context was, counts only."""

from __future__ import annotations

from aura_core.context.engine import CONTEXT_PARTS, ContextEngine, ContextRequest
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.messages import Conversation, Message
from aura_core.kernel import TurnRequest


def _assemble(history_turns: int = 0, max_prompt_tokens: int = 2000):
    history = []
    for n in range(history_turns):
        history += [Message.user(f"question {n} " + "word " * 40), Message.assistant(f"answer {n} " + "word " * 40)]
    engine = ContextEngine(max_prompt_tokens=max_prompt_tokens)
    return engine.assemble(ContextRequest(
        system_prompt="You are a helpful assistant.", user_message="What is next?",
        history=Conversation.of(history), context_window=8192, max_output_tokens=512,
    ))


def test_the_snapshot_counts_the_prompt_against_its_budget() -> None:
    snapshot = _assemble(history_turns=2).snapshot
    assert snapshot is not None
    assert snapshot["used"] > 0 and snapshot["budget"] == 2000 and snapshot["window"] == 8192
    assert snapshot["percent"] == round(100 * snapshot["used"] / snapshot["budget"])
    assert list(snapshot["parts"]) == list(CONTEXT_PARTS)
    assert sum(snapshot["parts"].values()) >= snapshot["used"] - 1
    assert snapshot["parts"]["conversation"] > 0 and snapshot["parts"]["instructions"] > 0
    assert snapshot["history"] == {"kept": 4, "summarized": False, "left_out": 0}
    assert snapshot["reply_reserve"] > 0


def test_a_tight_budget_leaves_older_messages_out_and_says_so() -> None:
    snapshot = _assemble(history_turns=12, max_prompt_tokens=300).snapshot
    assert snapshot["history"]["kept"] < 24
    assert snapshot["history"]["left_out"] > 0
    assert snapshot["percent"] <= 100


def test_the_snapshot_holds_no_text() -> None:
    snapshot = _assemble(history_turns=1).snapshot
    assert "question" not in repr(snapshot) and "assistant" not in repr(snapshot)


async def test_the_done_frame_and_the_run_result_carry_the_meter(container) -> None:
    await container.startup()
    request = TurnRequest(
        message="hello", user_id=UserId("meter-user"), session_id=SessionId("meter-session"),
        plan=False, use_tools=False, use_knowledge=False, use_memory=False)
    frames = [f async for f in container.kernel.stream(request)]
    context = frames[-1]["context"]
    assert context["provider"] == "echo" and context["used"] > 0 and 0 <= context["percent"] <= 100
    result = await container.kernel.run(request)
    assert result.context is not None and result.context["model"]
