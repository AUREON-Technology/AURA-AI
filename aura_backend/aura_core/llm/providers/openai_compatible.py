"""OpenAI-compatible chat provider -- the universal local-inference adapter (ADR-003).

vLLM, Ollama's ``/v1`` surface, text-generation-inference, llama.cpp's server, LM Studio,
Together, Groq, Fireworks, DeepInfra, OpenRouter, and OpenAI itself all expose
``POST /v1/chat/completions`` with the same request and SSE shapes. One well-tested adapter
therefore covers every local serving option and most cloud ones, which is precisely why the
protocol was chosen as the contract rather than inventing one.

Streaming contract (from ``ports/llm.py``): nothing is yielded until the upstream connection is
established. A connection failure must surface *before* the first chunk, because after that
point failover would duplicate output -- a real defect in the legacy code, which retries the
whole generation at ``services/agent.py:308`` after tokens have already been sent.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import time
from typing import Any, AsyncIterator, Mapping

from ...domain.errors import ProviderError
from ...domain.identifiers import ToolCallId
from ...domain.llm import (
    CompletionRequest,
    CompletionResponse,
    FinishReason,
    ProviderCapabilities,
    StreamChunk,
    TokenUsage,
    ToolChoice,
)
from ...domain.messages import ToolCall
from ...ports.llm import HealthStatus
from .base import BaseProvider, attach_images, flatten_conversation, provider_error_code

__all__ = ["OpenAICompatibleProvider"]

logger = logging.getLogger("aura.llm.provider")

#: A reasoning model counts its hidden thinking against ``max_tokens``. When the budget runs out
#: inside the thinking, the call ends ``finish_reason: length`` with no answer at all -- seen live
#: on ``openai/gpt-oss-120b`` with a 256-token reply, ending a delegated turn in the kernel's
#: "generation returned no text" fallback. Nothing the user could see has been produced, so one
#: more attempt with this many times the budget is clean; it is bounded by the provider's own
#: ``max_output_tokens`` and by the context window the first attempt's prompt left.
REASONING_RETRY_FACTOR = 4
#: Room left in the window beyond the prompt and the retried budget, for tokenizer disagreement.
_RETRY_WINDOW_MARGIN = 64

#: What a provider answers when the model called a tool in a request that offered none. Groq does
#: this with gpt-oss, whose training includes built-in browser and code tools: a final answer
#: written over web search results is where it most often tries to "open" a link (HTTP 400,
#: ``tool_use_failed``). Nothing was generated, so asking once more, with a plain note, is clean.
_TOOL_USE_FAILED = "tool_use_failed"
_NO_TOOLS_NOTE = (
    "No tools, browser or functions are available in this reply. Write the answer as plain text "
    "from what is already in this conversation; do not call any tool."
)


def _called_a_tool_it_was_not_given(exc: ProviderError, request: CompletionRequest) -> bool:
    details = exc.details if isinstance(exc.details, Mapping) else {}
    return not request.tools and details.get("error_code") == _TOOL_USE_FAILED


def _with_no_tools_note(payload: Mapping[str, Any]) -> dict[str, Any]:
    """``payload`` with :data:`_NO_TOOLS_NOTE` added to its system message (or as one)."""
    messages = [dict(m) for m in payload.get("messages") or []]
    for message in messages:
        if message.get("role") == "system" and isinstance(message.get("content"), str):
            message["content"] = f"{message['content']}\n\n{_NO_TOOLS_NOTE}"
            break
    else:
        messages.insert(0, {"role": "system", "content": _NO_TOOLS_NOTE})
    return {**payload, "messages": messages}

_FINISH_REASONS = {
    "stop": FinishReason.STOP,
    "length": FinishReason.LENGTH,
    "max_tokens": FinishReason.LENGTH,
    "tool_calls": FinishReason.TOOL_CALLS,
    "function_call": FinishReason.TOOL_CALLS,
    "content_filter": FinishReason.CONTENT_FILTER,
}


def _is_copied_reasoning(content: str | None, reasoning: str | None) -> bool:
    """Whether ``content`` is only the model's reasoning, copied over.

    Some upstreams serving a reasoning model fill ``content`` with the reasoning text when the
    output budget runs out mid-thought (``finish_reason: length``), in a completion and as the
    last delta of a stream. That text is not an answer, and showing it would put the model's
    chain of thought in front of the user as if it were one. Seen live on a hosted open-weight
    API (``tests/fixtures/provider_wire/openrouter_*truncated_reasoning.json``).
    """
    return bool(content and reasoning and content.strip() == reasoning.strip())


def _meets_strict_rules(schema: Any) -> bool:
    """Whether ``schema`` may be sent with ``strict: true``.

    Hosted APIs that offer strict structured output refuse, with a 400, a schema in which any
    object leaves a property optional or does not forbid others. Sending ``strict`` with such a
    schema loses the call; sending it without still asks for the shape.
    """
    if isinstance(schema, Mapping):
        properties = schema.get("properties")
        if schema.get("type") == "object" or properties is not None:
            if schema.get("additionalProperties") is not False:
                return False
            if set(properties or {}) != set(schema.get("required") or ()):
                return False
        return all(
            _meets_strict_rules(sub) for sub in ((properties or {}).values())
        ) and _meets_strict_rules(schema.get("items"))
    return True


class OpenAICompatibleProvider(BaseProvider):
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key: str = "",
        capabilities: ProviderCapabilities | None = None,
        timeout_s: float = 60.0,
        health_timeout_s: float = 5.0,
        extra_headers: Mapping[str, str] | None = None,
        health_path: str = "/models",
        extra_body: Mapping[str, Any] | None = None,
    ) -> None:
        caps = capabilities or ProviderCapabilities(
            model_id=model,
            context_window=8192,
            max_output_tokens=2048,
            supports_streaming=True,
            supports_tools=True,
            supports_json_mode=True,
        )
        super().__init__(
            name=name, capabilities=caps, timeout_s=timeout_s,
            health_timeout_s=health_timeout_s,
        )
        self._url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._extra_headers = dict(extra_headers or {})
        self._health_path = health_path or "/models"
        #: Provider-specific body fields (``AURA_PROVIDER_<NAME>_EXTRA_BODY``). Reserved fields
        #: are refused at configuration time; merged *under* AURA's own, so AURA's win anyway.
        self._extra_body = dict(extra_body or {})

    def _base_url(self) -> str:
        return self._url

    def _headers(self) -> Mapping[str, str]:
        headers = {"Content-Type": "application/json", **self._extra_headers}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    # -- payload -----------------------------------------------------------------------

    def _payload(self, request: CompletionRequest, *, stream: bool) -> dict[str, Any]:
        _, messages = flatten_conversation(request.conversation)
        attach_images(messages, request.images, style="openai")
        sampling = request.sampling
        payload: dict[str, Any] = {
            **self._extra_body,
            "model": request.model or self._model,
            "messages": messages,
            "temperature": sampling.temperature,
            "top_p": sampling.top_p,
            "max_tokens": self._effective_max_output(request),
            "stream": stream,
        }
        if sampling.stop:
            payload["stop"] = list(sampling.stop)
        if sampling.seed is not None:
            payload["seed"] = sampling.seed
        if sampling.presence_penalty:
            payload["presence_penalty"] = sampling.presence_penalty
        if sampling.frequency_penalty:
            payload["frequency_penalty"] = sampling.frequency_penalty
        if stream:
            # Without this, most servers omit usage entirely on streamed responses and cost
            # accounting silently falls back to estimates.
            payload["stream_options"] = {"include_usage": True}
        if request.tools and self._capabilities.supports_tools:
            payload["tools"] = list(self._tool_declarations(request))
            payload["tool_choice"] = (
                "auto" if request.tool_choice is ToolChoice.AUTO else str(request.tool_choice)
            )
        if request.response_schema and self._capabilities.supports_json_mode:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "aura_response",
                    "schema": dict(request.response_schema),
                    "strict": _meets_strict_rules(request.response_schema),
                },
            }
        return payload

    def _upstream_error(self, error: Any, *, operation: str) -> ProviderError:
        """An ``{"error": ...}`` object a provider sent inside a 200 response or an SSE stream.

        OpenRouter does this when an upstream it routed to fails after the stream has started.
        Ignoring it -- what a parser that only looks at ``choices`` does -- turns a failed
        generation into an empty successful one. A numeric ``code`` is treated as the HTTP status
        it stands for, so an upstream 429 still benches the provider instead of tripping the
        breaker (ADR-030 Phase 2).
        """
        message = error.get("message") if isinstance(error, Mapping) else error
        code = error.get("code") if isinstance(error, Mapping) else None
        status = code if isinstance(code, int) and 100 <= code < 600 else None
        retryable = status is None or status >= 500 or status == 429
        error_code = provider_error_code({"error": error}) if isinstance(error, Mapping) else None
        return ProviderError(
            f"{self.name}: {operation} reported an upstream error",
            provider=self.name,
            model=self._model,
            retryable=retryable,
            details={
                "operation": operation,
                "upstream_error": str(message)[:300],
                **({"status": status} if status else {}),
                **({"error_code": error_code} if error_code else {}),
            },
        )

    @staticmethod
    def _event_usage(event: Mapping[str, Any]) -> Mapping[str, Any] | None:
        """Usage from a response or stream event: standard ``usage``, else Groq's ``x_groq.usage``."""
        if event.get("usage"):
            return event["usage"]
        vendor = event.get("x_groq")
        if isinstance(vendor, Mapping) and vendor.get("usage"):
            return vendor["usage"]
        return None

    @staticmethod
    def _usage(raw: Mapping[str, Any] | None) -> TokenUsage | None:
        if not raw:
            return None
        # Some hosted APIs report the charge itself, which beats tokens times list price when
        # several upstreams with different prices may answer. 0 is "not billed here", not a price.
        charge = raw.get("cost")
        billed = float(charge) if isinstance(charge, (int, float)) and charge > 0 else None
        details = raw.get("prompt_tokens_details")
        cached = details.get("cached_tokens") if isinstance(details, Mapping) else 0
        return TokenUsage(
            prompt_tokens=int(raw.get("prompt_tokens", 0) or 0),
            completion_tokens=int(raw.get("completion_tokens", 0) or 0),
            billed_usd=billed,
            cached_tokens=int(cached) if isinstance(cached, (int, float)) else 0,
        )

    @staticmethod
    def _parse_tool_calls(raw_calls: Any) -> tuple[ToolCall, ...]:
        """Parse tool calls, tolerating malformed argument JSON.

        Small models emit invalid JSON often enough that raising here would make them unusable.
        The call is preserved with an ``_unparsed`` marker; the tool registry's schema validation
        rejects it with a clear message the model can act on, which is a far better failure mode
        than an exception inside a stream.
        """
        if not raw_calls:
            return ()
        calls: list[ToolCall] = []
        for index, raw in enumerate(raw_calls):
            function = raw.get("function", {}) if isinstance(raw, Mapping) else {}
            name = function.get("name") or ""
            if not name:
                continue
            raw_args = function.get("arguments") or "{}"
            if isinstance(raw_args, Mapping):
                arguments: dict[str, Any] = dict(raw_args)
            else:
                try:
                    parsed = json.loads(raw_args)
                    arguments = parsed if isinstance(parsed, dict) else {"_value": parsed}
                except (json.JSONDecodeError, TypeError):
                    arguments = {"_unparsed": str(raw_args)[:2000]}
            calls.append(
                ToolCall(
                    id=ToolCallId(str(raw.get("id") or f"call_{index}")),
                    name=name,
                    arguments=arguments,
                )
            )
        return tuple(calls)

    # -- reasoning that used up the whole output budget ---------------------------------

    def _retry_payload(
        self, payload: Mapping[str, Any], usage: TokenUsage | None, *, reasoning_chars: int,
    ) -> dict[str, Any] | None:
        """``payload`` with a larger ``max_tokens``, or ``None`` when there is no room to grow.

        Called only for a call that ended ``length`` with no answer and some reasoning. Logs both
        outcomes, so the next time this happens the cause is a log line, not a guess."""
        current = int(payload.get("max_tokens") or 0)
        ceiling = int(self._capabilities.max_output_tokens or 0)
        grown = min(current * REASONING_RETRY_FACTOR, ceiling)
        window = int(self._capabilities.context_window or 0)
        if window and usage is not None and usage.prompt_tokens:
            grown = min(grown, window - usage.prompt_tokens - _RETRY_WINDOW_MARGIN)
        details = {
            "provider": self.name, "model": self._model, "max_tokens": current,
            "retry_max_tokens": grown, "provider_max_output_tokens": ceiling,
            "reasoning_chars": reasoning_chars,
            "completion_tokens": usage.completion_tokens if usage is not None else None,
        }
        if grown <= current:
            logger.warning(
                "the model used its whole output budget on reasoning and wrote no answer; "
                "no larger budget is available", extra=details)
            return None
        logger.warning(
            "the model used its whole output budget on reasoning and wrote no answer; "
            "trying once more with a larger budget", extra=details)
        return {**payload, "max_tokens": grown}

    # -- completion --------------------------------------------------------------------


    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        payload = self._payload(request, stream=False)
        response = await self._complete_once(request, payload)
        if (
            response.finish_reason is FinishReason.LENGTH and not response.text
            and not response.tool_calls and response.raw_metadata.get("reasoning_chars")
        ):
            retry = self._retry_payload(
                payload, response.usage, reasoning_chars=int(response.raw_metadata["reasoning_chars"]))
            if retry is not None:
                second = await self._complete_once(request, retry)
                usage = response.usage + second.usage
                return dataclasses.replace(
                    second, usage=usage, cost_usd=self._cost(usage),
                    latency_ms=response.latency_ms + second.latency_ms,
                    raw_metadata={**second.raw_metadata, "reasoning_retry": True},
                )
        return response

    async def _complete_once(self, request: CompletionRequest, payload: dict[str, Any]) -> CompletionResponse:
        client = await self._get_client()
        started = time.perf_counter()
        for attempt in range(2):
            try:
                response = await client.post("/chat/completions", json=payload)
            except Exception as exc:
                raise self._translate(exc, operation="complete") from exc
            self._note_rate_limits(response)
            try:
                await self._raise_for_status(response, operation="complete")
            except ProviderError as exc:
                if attempt == 0 and _called_a_tool_it_was_not_given(exc, request):
                    payload = _with_no_tools_note(payload)
                    continue
                raise
            break
        try:
            body = response.json()
        except Exception as exc:
            raise ProviderError(
                f"{self.name}: response was not valid JSON", provider=self.name, cause=exc
            ) from exc

        choices = body.get("choices") or []
        if not choices and body.get("error"):
            raise self._upstream_error(body["error"], operation="complete")
        if not choices:
            raise ProviderError(
                f"{self.name}: response contained no choices",
                provider=self.name,
                model=self._model,
                details={"body_keys": sorted(body.keys())},
            )
        choice = choices[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        reasoning = message.get("reasoning") or message.get("reasoning_content") or ""
        if _is_copied_reasoning(text, reasoning):
            text = ""
        tool_calls = self._parse_tool_calls(message.get("tool_calls"))

        usage = self._usage(self._event_usage(body))
        estimated = usage is None
        if usage is None:
            usage = self._estimate_usage(request, text)

        return CompletionResponse(
            text=text,
            provider=self.name,
            model=body.get("model") or self._model,
            finish_reason=_FINISH_REASONS.get(
                choice.get("finish_reason") or "stop",
                FinishReason.TOOL_CALLS if tool_calls else FinishReason.STOP,
            ),
            usage=usage,
            tool_calls=tool_calls,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            cost_usd=self._cost(usage),
            raw_metadata={"usage_estimated": estimated, "reasoning_chars": len(reasoning)},
        )

    # -- streaming ---------------------------------------------------------------------

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        """The stream, with one retry when the model's reasoning used up the whole output budget.

        Text chunks pass straight through. The closing chunk (finish reason, usage) is held until
        the attempt ends: when the attempt wrote no answer because it ran out of budget inside its
        reasoning, nothing has reached the caller, so a second attempt duplicates nothing."""
        payload = self._payload(request, stream=True)
        outcome: dict[str, Any] = {}
        final: StreamChunk | None = None
        async for chunk in self._stream_once(request, payload, outcome):
            if chunk.delta:
                yield chunk
            else:
                final = chunk
        if final is not None and outcome.get("reasoning_only"):
            retry = self._retry_payload(
                payload, final.usage, reasoning_chars=int(outcome.get("reasoning_chars") or 0))
            if retry is not None:
                first_usage = final.usage
                final = None
                async for chunk in self._stream_once(request, retry, {}):
                    if chunk.delta:
                        yield chunk
                    else:
                        final = chunk
                if final is not None and first_usage is not None and final.usage is not None:
                    final = dataclasses.replace(final, usage=first_usage + final.usage)
        if final is not None:
            yield final

    async def _stream_once(
        self, request: CompletionRequest, payload: dict[str, Any], outcome: dict[str, Any],
    ) -> AsyncIterator[StreamChunk]:
        client = await self._get_client()

        # Open the connection before yielding anything: the port contract requires connection
        # failures to be raisable, so the router can still fail over.
        for attempt in range(2):
            try:
                context = client.stream("POST", "/chat/completions", json=payload)
                response = await context.__aenter__()
            except Exception as exc:
                raise self._translate(exc, operation="stream") from exc
            self._note_rate_limits(response)
            try:
                await self._raise_for_status(response, operation="stream")
            except ProviderError as exc:
                await context.__aexit__(None, None, None)
                if attempt == 0 and _called_a_tool_it_was_not_given(exc, request):
                    payload = _with_no_tools_note(payload)
                    continue
                raise
            except BaseException:
                await context.__aexit__(None, None, None)
                raise
            break

        try:

            # Tool-call fragments arrive spread across chunks and must be reassembled by index.
            pending: dict[int, dict[str, Any]] = {}
            usage: TokenUsage | None = None
            finish: FinishReason | None = None
            completion_chars = 0
            completion_text: list[str] = []
            reasoning_so_far = ""

            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue

                if event.get("error"):
                    raise self._upstream_error(event["error"], operation="stream")
                event_usage = self._event_usage(event)
                if event_usage:
                    usage = self._usage(event_usage)

                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    reasoning = delta.get("reasoning") or delta.get("reasoning_content")
                    reasoning_so_far += reasoning or ""
                    content = delta.get("content")
                    if not completion_chars and _is_copied_reasoning(content, reasoning_so_far):
                        content = None
                    if content:
                        completion_chars += len(content)
                        completion_text.append(content)
                        yield StreamChunk(delta=content, provider=self.name, model=self._model)
                    for fragment in delta.get("tool_calls") or []:
                        index = int(fragment.get("index", 0))
                        slot = pending.setdefault(index, {"id": "", "function": {"name": "", "arguments": ""}})
                        if fragment.get("id"):
                            slot["id"] = fragment["id"]
                        function = fragment.get("function") or {}
                        if function.get("name"):
                            slot["function"]["name"] = function["name"]
                        if function.get("arguments"):
                            slot["function"]["arguments"] += function["arguments"]
                    if choice.get("finish_reason"):
                        finish = _FINISH_REASONS.get(choice["finish_reason"], FinishReason.STOP)

            tool_calls = self._parse_tool_calls([pending[k] for k in sorted(pending)])
            outcome["reasoning_chars"] = len(reasoning_so_far)
            outcome["reasoning_only"] = bool(
                not completion_chars and not tool_calls and reasoning_so_far
                and finish is FinishReason.LENGTH
            )
            if usage is None:
                # The server sent no usage: AURA's own estimate, with this provider's tokenizer
                # (KAN-104) and marked so (KAN-106), like the non-streaming path.
                usage = self._estimate_usage(request, "".join(completion_text))
            yield StreamChunk(
                tool_calls=tool_calls,
                finish_reason=finish or (FinishReason.TOOL_CALLS if tool_calls else FinishReason.STOP),
                usage=usage,
                provider=self.name,
                model=self._model,
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate(exc, operation="stream") from exc
        finally:
            await context.__aexit__(None, None, None)

    # -- health ------------------------------------------------------------------------

    async def health(self) -> HealthStatus:
        """Probe ``/models``. Cheap, universally implemented, and consumes no generation quota.

        The timeout is ``health_timeout_s`` rather than a literal, because a provider that
        scales to zero needs a longer one than a provider that is always up -- see the field's
        own comment in ``base.py`` for the production measurement behind that.

        The path is configurable (``AURA_PROVIDER_<NAME>_HEALTH_PATH``) for a hosted API that
        serves chat but not ``/models`` at the same base URL. A health probe must never be a
        completion: on a free tier that would spend quota just to ask whether quota is left.
        """
        started = time.perf_counter()
        try:
            client = await self._get_client()
            response = await client.get(self._health_path, timeout=self._health_timeout_s)
            elapsed = (time.perf_counter() - started) * 1000.0
            if response.status_code >= 400:
                return HealthStatus(False, f"HTTP {response.status_code}", elapsed)
            return HealthStatus(True, "ok", elapsed)
        except Exception as exc:
            return HealthStatus(False, type(exc).__name__, (time.perf_counter() - started) * 1000.0)
