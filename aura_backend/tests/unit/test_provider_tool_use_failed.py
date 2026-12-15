"""A provider error says *why* (status + the provider's own code), and a ``tool_use_failed``
on an answer that offered no tools is asked once more (Research Agent screen record).

Groq's gpt-oss sometimes "opens" a link while writing an answer over web results, in a request
that offered no tools: HTTP 400 ``tool_use_failed``. That used to end the turn, and because a
streamed error body was never read, the logs only said ``hosted1:provider_error``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

httpx = pytest.importorskip("httpx")

from aura_core.domain.errors import ProviderError
from aura_core.llm.providers.base import provider_error_code
from aura_core.llm.router import (
    _attempt_summary,
    _failed_attempt,
    attempt_label,
)

from .test_provider_wire_contracts import _provider, _request

_TOOL_USE_FAILED = {"error": {
    "message": "Tool choice is none, but model called a tool",
    "type": "invalid_request_error",
    "code": "tool_use_failed",
}}
_OK_COMPLETE = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
_OK_STREAM = (
    'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":null}]}\n\n'
    'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
    "data: [DONE]\n\n"
)


def _scripted(*responses: httpx.Response) -> tuple[Any, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []
    queue = list(responses)
    provider = _provider()

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return queue.pop(0)

    provider._client = httpx.AsyncClient(
        base_url="http://provider.test/v1", transport=httpx.MockTransport(handler)
    )
    return provider, sent


def _system_text(body: dict[str, Any]) -> str:
    return "\n".join(m["content"] for m in body["messages"] if m["role"] == "system")


class TestProviderErrorCode:
    def test_reads_code_then_type(self) -> None:
        assert provider_error_code(_TOOL_USE_FAILED) == "tool_use_failed"
        assert provider_error_code({"error": {"type": "rate_limit_exceeded"}}) == "rate_limit_exceeded"
        assert provider_error_code(json.dumps(_TOOL_USE_FAILED)) == "tool_use_failed"

    def test_never_keeps_message_text(self) -> None:
        assert provider_error_code({"error": {"code": "a sentence with spaces"}}) is None
        assert provider_error_code("<html>bad gateway</html>") is None
        assert provider_error_code(None) is None

    def test_a_cut_body_still_gives_its_code(self) -> None:
        body = json.dumps({"error": {"code": "tool_use_failed", "message": "x" * 600}})
        cut = body[:300]
        assert provider_error_code(cut) == "tool_use_failed"


class TestAttemptLabels:
    def test_status_and_code_are_named(self) -> None:
        exc = ProviderError("x", provider="hosted1", details={"status": 400, "error_code": "tool_use_failed"})
        attempt = _failed_attempt("hosted1", exc, "provider_error")
        assert attempt_label(attempt) == "hosted1:provider_error:400:tool_use_failed"
        assert _attempt_summary([attempt]) == " (hosted1:provider_error:400:tool_use_failed)"

    def test_bare_attempts_keep_the_old_shape(self) -> None:
        assert attempt_label({"provider": "local", "error": "timeout"}) == "local:timeout"


class TestToolUseFailedIsAskedOnce:
    async def test_complete_retries_once_with_a_plain_text_note(self) -> None:
        provider, sent = _scripted(
            httpx.Response(400, json=_TOOL_USE_FAILED), httpx.Response(200, json=_OK_COMPLETE)
        )
        response = await provider.complete(_request())
        assert response.text == "ok"
        assert len(sent) == 2
        assert "No tools" not in _system_text(sent[0]) and "No tools" in _system_text(sent[1])

    async def test_stream_retries_once_and_the_error_body_is_read(self) -> None:
        provider, sent = _scripted(
            httpx.Response(400, json=_TOOL_USE_FAILED),
            httpx.Response(200, headers={"content-type": "text/event-stream"}, content=_OK_STREAM.encode()),
        )
        chunks = [c async for c in provider.stream(_request())]
        assert "".join(c.delta for c in chunks) == "ok"
        assert len(sent) == 2 and "No tools" in _system_text(sent[1])

    async def test_a_second_failure_is_raised_with_its_code(self) -> None:
        provider, sent = _scripted(
            httpx.Response(400, json=_TOOL_USE_FAILED), httpx.Response(400, json=_TOOL_USE_FAILED)
        )
        with pytest.raises(ProviderError) as excinfo:
            [c async for c in provider.stream(_request())]
        assert len(sent) == 2
        assert excinfo.value.details["status"] == 400
        assert excinfo.value.details["error_code"] == "tool_use_failed"

    async def test_other_errors_are_not_retried(self) -> None:
        provider, sent = _scripted(
            httpx.Response(400, json={"error": {"code": "context_length_exceeded"}})
        )
        with pytest.raises(ProviderError) as excinfo:
            await provider.complete(_request())
        assert len(sent) == 1
        assert excinfo.value.details["error_code"] == "context_length_exceeded"
