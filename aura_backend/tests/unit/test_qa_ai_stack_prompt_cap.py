"""The AI evaluation stack must hand the model the facts its golden questions ask about.

``ai-golden`` failed every night in December 2026 on questions whose answer the model never saw: the
stack left ``AURA_LLM_MAX_PROMPT_TOKENS`` at its 400-token default, which trims earlier turns and
retrieved documents. This runs the same questions with the stack's own cap and reads the prompt that
ends with the question, so no model is needed.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
import yaml

from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.kernel import TurnRequest
from aura_core.llm.providers.echo import EchoProvider

QA = Path(__file__).resolve().parents[3] / "qa"
STACK = yaml.safe_load((QA / "stack" / "docker-compose.qa.yml").read_text(encoding="utf-8"))["services"]
CASES = [
    case for case in map(json.loads, (QA / "datasets" / "golden-v1.jsonl").read_text(encoding="utf-8").splitlines())
    if case["category"] in ("multi_turn", "retrieval")
]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_the_answer_prompt_holds_the_fact_the_question_needs(case, monkeypatch) -> None:
    monkeypatch.setenv(
        "AURA_LLM_MAX_PROMPT_TOKENS", STACK["gateway-ai"]["environment"]["AURA_LLM_MAX_PROMPT_TOKENS"])
    # conftest.py switches skill matching off; the stack leaves it on, and it takes room in the prompt.
    monkeypatch.delenv("AURA_SKILL_MATCH", raising=False)
    question = case["turns"][-1]
    answer_prompts: list[str] = []
    for name in ("complete", "stream"):
        original = getattr(EchoProvider, name)

        def spy(self, request, *args, _original=original, **kwargs):
            messages = request.conversation.messages
            if (messages[-1].content or "").strip() == question:  # not a summary or helper call
                answer_prompts.append("\n".join(m.content or "" for m in messages))
            return _original(self, request, *args, **kwargs)

        monkeypatch.setattr(EchoProvider, name, spy)

    async def run() -> None:
        container = Container(load_settings(refresh=True, validate=False))
        await container.startup()
        try:
            user, session = UserId("golden"), SessionId("golden")
            for document in case.get("documents", []):
                await container.knowledge.ingest(owner_id=user, **document)
            for message in case["turns"]:
                await container.kernel.run(TurnRequest(message=message, user_id=user, session_id=session))
        finally:
            await container.shutdown()

    asyncio.run(run())
    wanted = case["expect"]["contains_any"]
    assert answer_prompts, "the question never reached the model as the last message"
    assert any(fact.lower() in answer_prompts[-1].lower() for fact in wanted), f"none of {wanted} reached the model"


def test_the_prompt_and_its_answer_fit_the_window_ollama_is_given() -> None:
    gateway, ollama = STACK["gateway-ai"]["environment"], STACK["ollama"]["environment"]
    window = int(ollama["OLLAMA_CONTEXT_LENGTH"])
    assert window == int(gateway.get("AURA_PROVIDER_LOCAL_CONTEXT_WINDOW", 8192))
    assert int(gateway["AURA_LLM_MAX_PROMPT_TOKENS"]) + 2048 <= window
