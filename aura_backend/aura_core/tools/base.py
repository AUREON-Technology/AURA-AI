"""Helpers for writing tools.

:class:`FunctionTool` adapts a plain async callable into the :class:`~aura_core.ports.runtime.Tool`
protocol, so a tool is a function plus a declaration rather than a class hierarchy. The
declaration stays explicit -- deriving a schema from type hints reads well in a demo but produces
parameter descriptions the model cannot use, and description quality is what actually drives
correct tool selection.
"""

from __future__ import annotations

import inspect
from dataclasses import replace
from typing import Any, Awaitable, Callable, Mapping, Sequence

from ..domain.errors import ToolExecutionError, ToolUpstreamError
from ..domain.tools import ParameterSpec, ToolCategory, ToolSensitivity, ToolSpec
from ..ports.runtime import ToolContext

__all__ = ["FunctionTool", "tool", "param"]

Handler = Callable[..., Awaitable[Any]]


def param(
    name: str,
    type: str,
    description: str,
    *,
    required: bool = True,
    enum: Sequence[str] | None = None,
    default: Any = None,
    minimum: float | None = None,
    maximum: float | None = None,
    max_length: int | None = None,
    item_type: str | None = None,
    format: str | None = None,
) -> ParameterSpec:
    return ParameterSpec(
        name=name,
        type=type,
        description=description,
        required=required,
        enum=tuple(enum) if enum else None,
        default=default,
        minimum=minimum,
        maximum=maximum,
        max_length=max_length,
        item_type=item_type,
        format=format,
    )


class FunctionTool:
    """Wraps an async callable as a tool.

    The handler receives validated keyword arguments and, if it declares a ``context``
    parameter, the :class:`ToolContext`. Inspecting the signature once at construction keeps the
    per-call path free of reflection.
    """

    def __init__(self, spec: ToolSpec, handler: Handler) -> None:
        self._spec = spec
        self._handler = handler
        signature = inspect.signature(handler)
        self._wants_context = "context" in signature.parameters
        if not inspect.iscoroutinefunction(handler):
            raise TypeError(
                f"tool {spec.name!r} handler must be async -- a synchronous handler would block "
                "the event loop for every concurrent request"
            )

    @property
    def spec(self) -> ToolSpec:
        return self._spec

    def warmed_by(self, warm_up: Callable[[ToolContext], Awaitable[None]]) -> "FunctionTool":
        """This tool with ``ToolSpec.warm_up`` set."""
        return FunctionTool(replace(self._spec, warm_up=warm_up), self._handler)

    async def execute(self, arguments: Mapping[str, Any], context: ToolContext) -> str:
        kwargs = dict(arguments)
        if self._wants_context:
            kwargs["context"] = context
        try:
            result = await self._handler(**kwargs)
        except ToolExecutionError:
            raise
        except Exception as exc:
            upstream = _upstream_error(exc, self._spec.name)
            if upstream is not None:
                raise upstream from exc
            detail = str(exc) or type(exc).__name__
            raise ToolExecutionError(
                f"{self._spec.name} failed: {detail}",
                tool=self._spec.name,
                cause=exc,
            ) from exc
        return result if isinstance(result, str) else str(result)


def _upstream_error(exc: Exception, tool_name: str) -> ToolUpstreamError | None:
    """A structured failure for an exception a service raised, or ``None`` for any other (AG-036).

    Read by attribute, so this layer imports no adapter: an exception carrying ``tool_error_kind``
    names its own kind (a missing sandbox image), and one carrying an HTTP ``status`` (the GitHub
    client's) is mapped for the statuses a model can act on. The message says what to do; the
    vendor's own text is kept after it, since it is what an operator greps for.
    """
    vendor = str(exc)
    kind = getattr(exc, "tool_error_kind", None)
    if isinstance(kind, str) and kind:
        return ToolUpstreamError(vendor, tool=tool_name, kind=kind, cause=exc)
    status = getattr(exc, "status", None)
    if not isinstance(status, int):
        return None
    service = str(getattr(exc, "service", "") or "The service")
    if getattr(exc, "rate_limited", False) or status == 429:
        wait = getattr(exc, "retry_after", None)
        when = f"; retry after {wait}" if wait else "; try again shortly"
        return ToolUpstreamError(
            f"{service} rate limit reached (HTTP {status}){when}. {vendor}",
            tool=tool_name, kind="rate_limited", retryable=True, cause=exc,
        )
    if status == 401:
        return ToolUpstreamError(
            f"{service} rejected the saved credentials (HTTP 401): the account's access has expired "
            f"or was revoked. Ask the user to reconnect their account. {vendor}",
            tool=tool_name, kind="authentication_error", cause=exc,
        )
    if status == 403:
        return ToolUpstreamError(
            f"{service} refused access (HTTP 403): the connected account lacks permission for this "
            f"repository or action. Do not retry; tell the user what access is needed. {vendor}",
            tool=tool_name, kind="authorization_error", cause=exc,
        )
    if status == 404:
        return ToolUpstreamError(
            f"{service} reported not found (HTTP 404): the repository, branch, path or number does "
            "not exist, or the connected account cannot see it (private resources answer 404). "
            f"Check the name before trying again. {vendor}",
            tool=tool_name, kind="not_found", cause=exc,
        )
    return None


def tool(
    name: str,
    description: str,
    *parameters: ParameterSpec,
    category: ToolCategory = ToolCategory.UTILITY,
    sensitivity: ToolSensitivity = ToolSensitivity.PUBLIC,
    side_effecting: bool = False,
    required_capability: str | None = None,
    timeout_s: float = 15.0,
    max_result_chars: int = 16_000,
    version: str = "1.0.0",
    tags: tuple[str, ...] = (),
    workspace_local: bool = False,
    preview: Callable[[Mapping[str, Any], ToolContext], Awaitable[str | None]] | None = None,
    audit_target: tuple[str, ...] = (),
    max_concurrency: int | None = None,
    prepare: Callable[[Mapping[str, Any], ToolContext], Awaitable[Mapping[str, Any]]] | None = None,
    server_filled: tuple[str, ...] = (),
) -> Callable[[Handler], FunctionTool]:
    """Decorator form.

        @tool("add", "Add two numbers.", param("a", "number", "First"), param("b", "number", "Second"))
        async def add(a: float, b: float) -> str:
            return str(a + b)

    ``tags`` is free-form metadata read by the registry rather than the policy engine directly --
    e.g. ``"untrusted_content"`` marks a tool whose *output* is attacker-influenceable external
    text (registry.execute taints the calling ToolContext when it sees this tag; see
    tools/registry.py and tools/builtin.py's fetch_url).

    ``workspace_local`` is read by the policy engine and exempts a tool from confirmation: set it
    only where the effect really is confined to an ephemeral agent workspace. See
    ``ToolSpec.workspace_local`` and ADR-014.

    ``audit_target`` names the arguments that say what a side-effecting call acts on (path,
    repository, branch ...); the audit log records them as the call's ``target``. See
    ``ToolSpec.audit_target``.
    """

    def decorate(handler: Handler) -> FunctionTool:
        spec = ToolSpec(
            name=name,
            description=description,
            parameters=tuple(parameters),
            category=category,
            sensitivity=sensitivity,
            side_effecting=side_effecting,
            required_capability=required_capability,
            timeout_s=timeout_s,
            max_result_chars=max_result_chars,
            version=version,
            tags=tags,
            workspace_local=workspace_local,
            preview=preview,
            prepare=prepare,
            server_filled=server_filled,
            audit_target=audit_target,
            # None keeps ToolSpec's own default, so every existing tool is unchanged.
            **({} if max_concurrency is None else {"max_concurrency": max_concurrency}),
        )
        return FunctionTool(spec, handler)

    return decorate
