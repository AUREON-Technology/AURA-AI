"""A reasoning model that spends its whole output budget thinking wrote no answer (KAN-150).

Seen live on ``openai/gpt-oss-120b`` with a 256-token reply: the call ended ``finish_reason:
length`` with only reasoning, in half a second, and a delegated turn ended in the kernel's
"generation returned no text" fallback. The provider now asks once more with a larger budget, in a
stream and in a completion, and only then. Nothing here mocks the provider's own logic: the HTTP
transport is the only fake, and it answers in the shapes the existing wire fixtures pin.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

httpx = pytest.importorskip("httpx")

from aura_core.domain import CompletionRequest, Conversation, Message  # noqa: E402
from aura_core.domain.llm import FinishReason, ProviderCapabilities, SamplingParams  # noqa: E402
from aura_core.llm.providers.openai_compatible import (  # noqa: E402
    REASONING_RETRY_FACTOR, OpenAICompatibleProvider,
)


def _caps(**kw) -> ProviderCapabilities:
    base = dict(model_id="openai/gpt-oss-120b", context_window=32768, max_output_tokens=4096)
    base.update(kw)
    return ProviderCapabilities(**base)


def _request(max_output: int = 256) -> CompletionRequest:
    return CompletionRequest(
        conversation=Conversation.of([Message.user("Define idempotency in one sentence.")]),
        sampling=SamplingParams(temperature=0.0, max_output_tokens=max_output),
    )


def _sse(*events: dict[str, Any]) -> httpx.Response:
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def _delta(**delta) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]}


def _finish(reason: str, prompt: int, completion: int) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


def _thinking_only_stream(prompt: int = 100, completion: int = 256) -> httpx.Response:
    return _sse(_delta(reasoning="The user wants a definition"), _delta(reasoning=" of idempotency"),
                _finish("length", prompt, completion))


def _answer_stream(text: str = "Idempotency means repeating it changes nothing.") -> httpx.Response:
    return _sse(_delta(content=text), _finish("stop", 100, 30))


def _thinking_only_json(prompt: int = 100, completion: int = 256) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": "", "reasoning": "The user wants a definition"},
                     "finish_reason": "length"}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    })


def _answer_json(text: str = "Idempotency means repeating it changes nothing.") -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 30},
    })


def _provider(responses: list[httpx.Response], seen: list[dict[str, Any]], **caps) -> OpenAICompatibleProvider:
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return queue.pop(0)

    provider = OpenAICompatibleProvider(
        name="hosted", base_url="http://provider.test/v1", model="openai/gpt-oss-120b",
        api_key="k", capabilities=_caps(**caps), timeout_s=60.0,
    )
    provider._client = httpx.AsyncClient(
        base_url="http://provider.test/v1", transport=httpx.MockTransport(handler))
    return provider


async def _drain(provider: OpenAICompatibleProvider, request: CompletionRequest):
    return [c async for c in provider.stream(request)]


class TestStream:
    async def test_a_budget_spent_on_reasoning_is_retried_once_with_a_larger_one(self) -> None:
        seen: list[dict[str, Any]] = []
        chunks = await _drain(_provider([_thinking_only_stream(), _answer_stream()], seen), _request(256))

        assert "".join(c.delta for c in chunks) == "Idempotency means repeating it changes nothing."
        assert [b["max_tokens"] for b in seen] == [256, 256 * REASONING_RETRY_FACTOR]
        assert chunks[-1].finish_reason is FinishReason.STOP
        # The first attempt's tokens were spent too: quota and cost see both.
        assert chunks[-1].usage.completion_tokens == 256 + 30
        assert chunks[-1].usage.prompt_tokens == 200

    async def test_only_one_final_chunk_reaches_the_caller(self) -> None:
        chunks = await _drain(_provider([_thinking_only_stream(), _answer_stream()], []), _request())
        assert sum(1 for c in chunks if not c.delta) == 1

    async def test_a_normal_answer_is_never_retried(self) -> None:
        seen: list[dict[str, Any]] = []
        chunks = await _drain(_provider([_answer_stream()], seen), _request())
        assert len(seen) == 1
        assert "".join(c.delta for c in chunks).startswith("Idempotency")

    async def test_a_truncated_real_answer_is_kept_not_retried(self) -> None:
        # Cut off mid-answer: the user already has words, and a second attempt would repeat them.
        seen: list[dict[str, Any]] = []
        cut = _sse(_delta(content="Idempotency means"), _finish("length", 100, 256))
        chunks = await _drain(_provider([cut], seen), _request())
        assert len(seen) == 1 and "".join(c.delta for c in chunks) == "Idempotency means"
        assert chunks[-1].finish_reason is FinishReason.LENGTH

    async def test_a_second_attempt_that_also_runs_out_is_not_retried_again(self) -> None:
        seen: list[dict[str, Any]] = []
        chunks = await _drain(
            _provider([_thinking_only_stream(), _thinking_only_stream(completion=1024)], seen), _request(256))
        assert len(seen) == 2
        assert "".join(c.delta for c in chunks) == ""
        assert chunks[-1].finish_reason is FinishReason.LENGTH  # the kernel's fallback still applies

    async def test_the_retry_stops_at_the_providers_own_ceiling(self) -> None:
        seen: list[dict[str, Any]] = []
        await _drain(_provider([_thinking_only_stream(), _answer_stream()], seen, max_output_tokens=600),
                     _request(256))
        assert [b["max_tokens"] for b in seen] == [256, 600]

    async def test_no_retry_when_the_budget_is_already_the_ceiling(self, caplog) -> None:
        seen: list[dict[str, Any]] = []
        with caplog.at_level(logging.WARNING, logger="aura.llm.provider"):
            chunks = await _drain(
                _provider([_thinking_only_stream()], seen, max_output_tokens=256), _request(256))
        assert len(seen) == 1 and chunks[-1].finish_reason is FinishReason.LENGTH
        assert "no larger budget is available" in caplog.text

    async def test_the_retry_leaves_room_in_the_context_window(self) -> None:
        seen: list[dict[str, Any]] = []
        await _drain(_provider([_thinking_only_stream(prompt=1500), _answer_stream()], seen,
                               context_window=2048, max_output_tokens=1024), _request(256))
        assert seen[1]["max_tokens"] == 2048 - 1500 - 64

    async def test_no_retry_when_the_prompt_leaves_no_more_room_than_the_first_try_had(self) -> None:
        seen: list[dict[str, Any]] = []
        chunks = await _drain(_provider([_thinking_only_stream(prompt=1900)], seen,
                                        context_window=2048, max_output_tokens=1024), _request(256))
        assert len(seen) == 1 and chunks[-1].finish_reason is FinishReason.LENGTH

    async def test_the_cause_is_logged_with_the_numbers(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="aura.llm.provider"):
            await _drain(_provider([_thinking_only_stream(), _answer_stream()], []), _request(256))
        record = next(r for r in caplog.records if "output budget on reasoning" in r.getMessage())
        assert (record.max_tokens, record.retry_max_tokens, record.completion_tokens) == (256, 1024, 256)
        assert record.reasoning_chars > 0

    async def test_a_tool_call_ending_in_length_is_not_a_reasoning_failure(self) -> None:
        seen: list[dict[str, Any]] = []
        calls = _sse(
            _delta(reasoning="thinking",
                   tool_calls=[{"index": 0, "id": "c1", "function": {"name": "t", "arguments": "{}"}}]),
            _finish("length", 100, 256))
        await _drain(_provider([calls], seen), _request())
        assert len(seen) == 1


class TestComplete:
    async def test_a_completion_is_retried_once_with_a_larger_budget_and_summed_usage(self) -> None:
        seen: list[dict[str, Any]] = []
        response = await _provider([_thinking_only_json(), _answer_json()], seen).complete(_request(256))
        assert response.text.startswith("Idempotency")
        assert [b["max_tokens"] for b in seen] == [256, 1024]
        assert response.usage.completion_tokens == 256 + 30
        assert response.raw_metadata["reasoning_retry"] is True

    async def test_a_normal_completion_is_not_retried(self) -> None:
        seen: list[dict[str, Any]] = []
        response = await _provider([_answer_json()], seen).complete(_request())
        assert len(seen) == 1 and "reasoning_retry" not in response.raw_metadata

    async def test_a_second_empty_completion_is_returned_as_it_is(self) -> None:
        seen: list[dict[str, Any]] = []
        response = await _provider([_thinking_only_json(), _thinking_only_json()], seen).complete(_request())
        assert len(seen) == 2 and response.text == "" and response.finish_reason is FinishReason.LENGTH
