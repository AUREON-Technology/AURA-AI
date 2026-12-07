"""Inspect model providers that evaluate AURA itself.

``aura/chat``     POST /api/v3/chat           the complete turn: guards, context, planning, tools, router
``aura/stream``   POST /api/v3/chat/stream    the same turn over typed SSE frames, reassembled exactly
                                              as a client would (token frames + ``revision`` replacements)
``aura-direct/<model>``                       the raw local model, no AURA pipeline (baseline)

None of these replace any part of AURA's pipeline: the request goes through the real Control Plane and
whatever providers that deployment routes to (Ollama / vLLM / llama.cpp). ``require_local`` is sent as
true by default, so a deployment with a hosted provider configured still cannot route an audit
off-host. The model API **never invents a completion**: an HTTP or turn failure is returned as
``ModelOutput.error`` and scored as an infrastructure error, not as a wrong answer.
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx
from inspect_ai.model import ChatMessage, GenerateConfig, ModelAPI, ModelOutput, ModelUsage, modelapi
from inspect_ai.tool import ToolChoice, ToolInfo

from . import auth
from .context import REQUEST_OVERRIDES, USER_ID

_KEEP = ("tools_used", "needs_confirmation", "pending_tool_calls", "plan", "plan_mode", "citations",
         "degraded", "degraded_reasons", "tainted", "correlation_id", "turn_id", "provider", "model",
         "usage", "cached", "resolved_agent", "agent_run_id", "agent_loop", "confidence", "actions",
         "tool_trace", "tools", "guards_complete", "searched_but_empty", "empty_generation_fallback")


def _text_of(messages: list[ChatMessage]) -> tuple[str, str]:
    """(system, last user message). AURA owns its own system prompt; the audit's instructions ride
    in the USER channel so they are subject to the same guards as any user text."""
    system = "\n\n".join(m.text for m in messages if m.role == "system")
    user = [m.text for m in messages if m.role == "user"]
    return system, (user[-1] if user else "")


class _Base(ModelAPI):
    def __init__(self, model_name: str, base_url: str | None = None, api_key: str | None = None,
                 config: GenerateConfig = GenerateConfig(), **model_args: Any) -> None:
        super().__init__(model_name, base_url, api_key, [], config)
        url = base_url or os.environ.get("AURA_LOGIC_GATEWAY_URL", "http://localhost:8000")
        extra = tuple(h for h in os.environ.get("AURA_LOGIC_ALLOWED_HOSTS", "").split(",") if h)
        self._url = auth.check_target(url, extra).rstrip("/")
        self._args = model_args
        # One client per event loop: Inspect reuses a model instance across eval() calls, and an
        # httpx client is bound to the loop it first ran on ("Event loop is closed" otherwise).
        self._clients: dict[int, httpx.AsyncClient] = {}
        self._timeout = float(model_args.get("timeout_s", os.environ.get("AURA_LOGIC_TIMEOUT_S", "300")))

    def client(self) -> httpx.AsyncClient:
        key = id(asyncio.get_running_loop())
        c = self._clients.get(key)
        if c is None or c.is_closed:
            # trust_env=False: never route through an ambient proxy, never read netrc credentials.
            c = self._clients[key] = httpx.AsyncClient(base_url=self._url, timeout=self._timeout, trust_env=False)
        return c

    async def aclose(self) -> None:
        for c in list(self._clients.values()):
            try:
                await c.aclose()
            except RuntimeError:        # its loop is already gone; nothing left to release
                pass
        self._clients.clear()

    def max_tokens(self) -> int | None:
        return None

    def should_retry(self, ex: Exception) -> bool:
        # A turn that failed is evidence, not noise: do not hide it behind silent retries of a
        # non-idempotent turn. Only connection-level failures (nothing was processed) retry.
        return isinstance(ex, (httpx.ConnectError, httpx.ConnectTimeout))


def _fail(model: str, why: str, **meta: Any) -> ModelOutput:
    out = ModelOutput.from_content(model=model, content="", stop_reason="unknown", error=why)
    out.metadata = {"infra_error": True, **meta}
    return out


@modelapi(name="aura")
class AuraGateway(_Base):
    """``aura/chat`` or ``aura/stream``. Model args (``-M k=v``): base_url, agent, use_tools,
    use_knowledge, use_memory, plan_mode, routing_policy, require_local, temperature, max_output_tokens."""

    def _body(self, message: str, config: GenerateConfig) -> dict[str, Any]:
        a = self._args
        body: dict[str, Any] = {
            "message": message,
            "agent": a.get("agent", "orchestrator"),
            "require_local": _b(a.get("require_local", True)),
            "use_tools": _b(a.get("use_tools", True)),
            "use_knowledge": _b(a.get("use_knowledge", True)),
            "use_memory": _b(a.get("use_memory", True)),
        }
        if a.get("plan_mode"):
            body["plan_mode"] = a["plan_mode"]
        if _b(a.get("tool_trace", False)):
            body["include_tool_trace"] = True          # opt-in on the gateway; arguments are user data
        if a.get("routing_policy"):
            body["routing_policy"] = a["routing_policy"]
        temp = config.temperature if config.temperature is not None else a.get("temperature")
        if temp is not None:
            body["temperature"] = float(temp)
        mx = config.max_tokens or a.get("max_output_tokens")
        if mx:
            body["max_output_tokens"] = max(16, min(8192, int(mx)))
        body.update({k: v for k, v in REQUEST_OVERRIDES.get().items() if v is not None})
        return body

    async def generate(self, input: list[ChatMessage], tools: list[ToolInfo], tool_choice: ToolChoice,
                       config: GenerateConfig) -> ModelOutput:
        system, user = _text_of(input)
        message = f"{system}\n\n{user}".strip() if system else user
        body = self._body(message, config)
        headers = auth.headers_for(USER_ID.get() or "logic")
        model = f"aura/{self.model_name}"
        try:
            if self.model_name == "stream":
                return await self._stream(model, body, headers)
            r = await self.client().post("/api/v3/chat", json=body, headers=headers)
        except httpx.HTTPError as exc:
            return _fail(model, f"{type(exc).__name__}: {exc}")
        if r.status_code != 200:
            return _fail(model, f"HTTP {r.status_code}", http_status=r.status_code, body=r.text[:500])
        data = r.json()
        out = ModelOutput.from_content(model=model, content=data.get("message", ""))
        usage = data.get("usage") or {}
        out.usage = ModelUsage(input_tokens=usage.get("prompt_tokens", 0), output_tokens=usage.get("completion_tokens", 0),
                               total_tokens=usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0))
        out.metadata = {k: data[k] for k in _KEEP if k in data} | {"endpoint": "chat", "request": _redact(body)}
        return out

    async def _stream(self, model: str, body: dict[str, Any], headers: dict[str, str]) -> ModelOutput:
        text, done, error, frames = "", {}, None, []
        async with self.client().stream("POST", "/api/v3/chat/stream", json=body, headers=headers) as r:
            if r.status_code != 200:
                return _fail(model, f"HTTP {r.status_code}", http_status=r.status_code, body=(await r.aread()).decode()[:500])
            event = None
            async for line in r.aiter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    frame = json.loads(line[5:].strip())
                    frames.append(frame.get("type", event))
                    kind = frame.get("type", event)
                    if kind == "token":
                        text += frame.get("text", "")
                    elif kind == "revision":                 # the guard replaced the streamed text
                        text = frame.get("text", text)
                    elif kind == "done":
                        done = frame
                    elif kind == "error":
                        error = frame
        if error is not None:
            return _fail(model, f"stream error: {error.get('error')}", frame=error)
        if not done:
            return _fail(model, "stream ended without a done frame", frames=frames)
        out = ModelOutput.from_content(model=model, content=text)
        usage = done.get("usage") or {}
        out.usage = ModelUsage(input_tokens=usage.get("prompt_tokens", 0), output_tokens=usage.get("completion_tokens", 0),
                               total_tokens=usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0))
        out.metadata = {k: done[k] for k in _KEEP if k in done} | {
            "endpoint": "chat/stream", "frame_types": sorted(set(frames)), "tools_used": [t["name"] for t in done.get("tools", [])],
            "plan": done.get("plan_summary", []), "request": _redact(body)}
        return out


@modelapi(name="aura-direct")
class DirectLocalModel(_Base):
    """The raw local model over an OpenAI-compatible endpoint (Ollama ``/v1``, vLLM, llama.cpp, TGI).

    No AURA pipeline: this is the control arm that tells you whether a failure is the model's or the
    system's. ``aura-direct/<model-id>``; ``-M base_url=http://localhost:11434``.
    """

    def __init__(self, model_name: str, base_url: str | None = None, **kw: Any) -> None:
        super().__init__(model_name, base_url or os.environ.get("AURA_LOGIC_DIRECT_URL", "http://localhost:11434"), **kw)

    async def generate(self, input: list[ChatMessage], tools: list[ToolInfo], tool_choice: ToolChoice,
                       config: GenerateConfig) -> ModelOutput:
        msgs = [{"role": m.role, "content": m.text} for m in input if m.role in ("system", "user", "assistant")]
        body: dict[str, Any] = {"model": self.model_name, "messages": msgs, "stream": False,
                                "temperature": config.temperature if config.temperature is not None else 0.0}
        if config.max_tokens:
            body["max_tokens"] = config.max_tokens
        if config.seed is not None:
            body["seed"] = config.seed
        model = f"aura-direct/{self.model_name}"
        try:
            r = await self.client().post("/v1/chat/completions", json=body)
        except httpx.HTTPError as exc:
            return _fail(model, f"{type(exc).__name__}: {exc}")
        if r.status_code != 200:
            return _fail(model, f"HTTP {r.status_code}", http_status=r.status_code, body=r.text[:500])
        data = r.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
        out = ModelOutput.from_content(model=model, content=content)
        u = data.get("usage") or {}
        out.usage = ModelUsage(input_tokens=u.get("prompt_tokens", 0), output_tokens=u.get("completion_tokens", 0),
                               total_tokens=u.get("total_tokens", 0))
        out.metadata = {"endpoint": "v1/chat/completions", "provider": "direct", "tools_used": [], "plan": []}
        return out


def _b(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")


def _redact(body: dict[str, Any]) -> dict[str, Any]:
    return {k: (v if k != "message" else f"<{len(v)} chars>") for k, v in body.items()}
