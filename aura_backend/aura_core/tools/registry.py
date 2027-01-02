"""Tool registry: declaration, schema validation, policy, and sandboxed dispatch.

Replaces the pattern at ``services/agent.py:108-288``, where tools are Python closures created
per request and dispatched by an ``if/elif`` chain on a model-chosen name, with model-supplied
arguments splatted into the callable -- no validation, no timeout, no authorisation, no audit
(SEC-07).

Four things happen between a model naming a tool and that tool running:

1. **Resolution** -- the name must be registered, enabled, and not denied by configuration.
2. **Validation** -- arguments are checked against the tool's JSON schema. Unknown keys are
   rejected rather than passed through, so a hallucinated parameter cannot reach a callable.
3. **Policy** -- capability grants, taint rules, side-effect confirmation.
4. **Sandbox** -- per-tool timeout, global concurrency limit, result size cap.

Every dispatch attempt is audited, including refusals. "The model tried to read your Drive and
policy stopped it" is exactly the event a reviewer needs to see.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable, Mapping, Sequence

from ..domain.errors import (
    ToolExecutionError,
    ToolNotFoundError,
    ToolTimeoutError,
    ValidationError,
)
from ..domain.events import ToolCallsRecorded, ToolInvoked
from ..domain.llm import DataClassification
from ..domain.messages import ToolCall, ToolResult
from ..domain.output_schema import output_errors
from ..domain.side_effects import mark_side_effect, settle_side_effect
from ..domain.custom_agents import CUSTOM_SPEC_PREFIX
from ..domain.tool_preapprovals import preapproval_refusal
from ..domain.tool_usage import DAILY_CAP_KIND, next_reset, usage_day
from ..domain.tools import (
    NESTED_DISPATCH_TAG,
    PUBLIC_WEB_OUTPUT_TAG,
    ToolPolicyDecision,
    ToolSensitivity,
    ToolSpec,
    may_taint,
)
from ..llm.sensitivity import escalate
from ..observability.logging import get_logger
from ..ports.coding import TOOL_CALL_CONFIRMED
from ..ports.runtime import Tool, ToolContext
from .journal import ToolCallJournal, audit_to_record
from .policy import PREAPPROVED_ON_TAINTED_RUN, ToolPolicy
from .schema import validate_arguments

#: The daemon waits up to five minutes for a human to approve a host-routed call
#: (aura_hostd/lib/src/approval_queue.dart's approvalTimeout) -- this is that window plus slack,
#: the floor on a host-routed tool's server-side budget (audit FSA-041). The Engineer loop's
#: deadline must cover it on top of the longest tool run (settings.reasoning.engineer_loop_deadline_s).
HOST_APPROVAL_WINDOW_S = 330.0

#: The most a tool's ``preview`` hook may take. It runs before the human is even asked, outside the
#: tool's own timeout and concurrency slot, and the one that exists reads the forge once per file;
#: a hook that cannot finish in this long degrades to "no diff" like one that raised.
PREVIEW_TIMEOUT_S = 15.0

#: The most a tool's ``prepare`` hook may take, also before the person is asked. Unlike a preview it has
#: to finish: the call it returns is the one the person approves.
PREPARE_TIMEOUT_S = 75.0
#: The most a tool's ``warm_up`` may take. A cloud sandbox starts in about half a minute, a slow day in two.
WARM_UP_TIMEOUT_S = 180.0

__all__ = ["ToolRegistry", "ToolExecutionReport"]

logger = get_logger("tools")


#: Completion audit rows of the pass now running (KAN-51), or ``None`` outside one. Only the row
#: that says how an *allowed* call ended is held here; every row written before or instead of
#: execution (denied, needs_confirmation, and the side-effecting "attempted" row of KAN-204) is
#: still written at once.
_AUDIT_BATCH: contextvars.ContextVar[list[Any] | None] = contextvars.ContextVar(
    "aura_tool_audit_batch", default=None
)


def _note_taint(context: ToolContext, source: str) -> None:
    """Remember where this run's taint came from (DATA-TL-01), once per source."""
    if source not in context.taint_sources:
        context.taint_sources.append(source)


class ToolExecutionReport:
    """Outcome of one dispatch, for telemetry and audit."""

    __slots__ = ("call_id", "tool", "allowed", "ok", "duration_ms", "error_kind",
                 "policy_reason", "result_chars", "needs_confirmation", "arguments", "diff_preview",
                 "permission_lock", "rule_suggestion")

    def __init__(
        self,
        *,
        call_id: str,
        tool: str,
        allowed: bool,
        ok: bool,
        duration_ms: float,
        error_kind: str | None = None,
        policy_reason: str = "",
        result_chars: int = 0,
        needs_confirmation: bool = False,
        arguments: Mapping[str, Any] | None = None,
        diff_preview: str | None = None,
        permission_lock: str | None = None,
        rule_suggestion: Mapping[str, Any] | None = None,
    ) -> None:
        self.call_id = call_id
        self.tool = tool
        self.allowed = allowed
        self.ok = ok
        self.duration_ms = duration_ms
        self.error_kind = error_kind
        self.policy_reason = policy_reason
        self.result_chars = result_chars
        self.needs_confirmation = needs_confirmation
        # Only ever populated on the confirmation-required path (see `execute()`'s matching
        # `finish()` call below) -- never for a call that already ran or was denied outright.
        # This deliberately does NOT follow `_audit_call`'s digest-only rule: that rule protects
        # a long-lived, widely-readable audit log from a user's private data; this instead rides
        # a same-user SSE/API response for a call that hasn't executed and is sitting in
        # confirm-required limbo -- the user is being asked right now to approve exactly these
        # arguments, so they must be able to see them. Different artefact, different lifetime,
        # different audience.
        self.arguments = dict(arguments) if arguments else {}
        # D6: a diff of what this call would change, produced by `spec.preview` (see
        # `ToolSpec.preview`'s docstring) -- same confirmation-required-only lifetime/audience
        # reasoning as `arguments` above. `None` for a tool with no `preview` hook, or if the hook
        # itself declined/failed to produce one.
        self.diff_preview = diff_preview
        # ADR-085: on a held call, why no rule may cover it (the always-asks list), else what the card
        # offers to save ({"tool", "pattern", "label"}); both ``None`` on every other path.
        self.permission_lock = permission_lock
        self.rule_suggestion = dict(rule_suggestion) if rule_suggestion else None


class _UserSlot:
    """Async context manager for one user's share of the tool pool; entries are freed when idle."""

    __slots__ = ("_slots", "_key", "_limit", "_entry")

    def __init__(self, slots: dict[str, list[Any]], key: str, limit: int) -> None:
        self._slots, self._key, self._limit = slots, key, limit
        self._entry: list[Any] | None = None

    async def __aenter__(self) -> None:
        entry = self._slots.get(self._key)
        if entry is None:
            entry = self._slots[self._key] = [asyncio.Semaphore(self._limit), 0]
        entry[1] += 1  # counted before waiting, so a cancelled waiter is always un-counted below
        self._entry = entry
        try:
            await entry[0].acquire()
        except BaseException:
            self._drop(entry)
            raise

    async def __aexit__(self, *exc: object) -> None:
        entry = self._entry
        if entry is not None:
            entry[0].release()
            self._drop(entry)

    def _drop(self, entry: list[Any]) -> None:
        entry[1] -= 1
        if entry[1] <= 0 and self._slots.get(self._key) is entry:
            del self._slots[self._key]


class _NoSlot:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> None:
        return None


class ToolRegistry:
    """Holds tools and executes them under policy."""

    def _user_slot(self, user_id: Any) -> Any:
        if not self._user_limit:
            return _NoSlot()
        return _UserSlot(self._user_slots, str(user_id), self._user_limit)

    def user_tools_in_flight(self, user_id: Any) -> int:
        """Calls of this user running or waiting for a slot in this process (introspection)."""
        entry = self._user_slots.get(str(user_id))
        return entry[1] if entry else 0

    def __init__(
        self,
        *,
        policy: ToolPolicy | None = None,
        allowlist: Sequence[str] = (),
        denylist: Sequence[str] = (),
        max_parallel: int = 4,
        user_max_parallel: int = 0,
        default_timeout_s: float = 15.0,
        metrics: Any = None,
        event_bus: Any = None,
        audit: Any = None,
        record_sink: Callable[[ToolCallsRecorded], Awaitable[None]] | None = None,
        host_routed: Callable[[ToolContext], Awaitable[bool]] | None = None,
        result_guard: Callable[[str, str, ToolContext], Awaitable[Any]] | None = None,
        usage: Any = None,
        daily_caps: Mapping[str, int] | None = None,
        clock: Callable[[], datetime] | None = None,
        preapprovals: Any = None,
        plan_daily_cap: Callable[[ToolContext, str], Awaitable[int | None]] | None = None,
        plan_capped_tools: Iterable[str] = (),
        permissions: Any = None,
    ) -> None:
        self._tools: dict[str, Tool] = {}
        # ADR-085: a ``PermissionDecider``. Asked on every interactive call that is not already confirmed;
        # ``None`` keeps today's decisions exactly.
        self._permissions = permissions
        # WP-TL-08: ``await plan_daily_cap(context, tool)`` -> the caller's plan cap for ``tool`` or ``None``.
        # Asked only for the tools in ``plan_capped_tools`` (some plan names them), so an uncapped tool
        # costs no plan lookup. The plan's figure wins over the operator-wide one; a lookup that fails
        # falls back to that operator-wide figure (the same fail-open choice as a counter outage).
        self._plan_daily_cap = plan_daily_cap
        self._plan_capped_tools = frozenset(plan_capped_tools)
        # ADR-077: a ``ToolPreapprovalStore``. Asked only for an unattended, tainted, side-effecting call
        # (see ``_honoured_preapproval``), so an interactive turn never reaches it. ``None`` honours nothing.
        self._preapprovals = preapprovals
        # FR-TL-02: a daily per-person allowance for the tools named in ``daily_caps`` (name -> calls),
        # counted in ``usage`` (a ``ToolUsageCounter``) on the UTC day ``clock`` gives. Both must be
        # given for a cap to apply; with neither, nothing is counted and nothing changes. The check is
        # here, not in a tool, so every caller path (a turn, delegation, ``research_topic``'s own
        # calls, an unattended run) draws on the one allowance.
        self._usage = usage
        self._daily_caps = {k: int(v) for k, v in (daily_caps or {}).items() if int(v) >= 1}
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        # ``await result_guard(content, tool_name, context)`` -> a ``SafetyDecision`` (the container
        # passes ``SafetyPipeline.guard_tool_result``). Every successful tool result goes through it
        # before the model, a UI or the transcript sees it: credentials are redacted, and output
        # that looks like an injection or cannot be checked is withheld. ``None`` = unguarded.
        self._result_guard = result_guard
        self._policy = policy or ToolPolicy()
        # An allowlist, when non-empty, is exclusive: only listed tools are visible at all.
        self._allowlist = frozenset(allowlist)
        self._denylist = frozenset(denylist)
        self._semaphore = asyncio.Semaphore(max(1, max_parallel))
        # Per-user share of the pool (audit problem 8). 0 = off. Capped at the pool size, since a
        # larger share could never be used.
        self._user_limit = max(0, min(user_max_parallel, max(1, max_parallel)))
        self._user_slots: dict[str, list[Any]] = {}  # user -> [semaphore, holders+waiters]
        self._default_timeout = default_timeout_s
        self._metrics = metrics
        self._events = event_bus
        self._audit = audit
        # Where per-call audit rows and ``ToolInvoked`` events go instead of straight to
        # ``audit`` / ``event_bus``: a coroutine function taking one ``ToolCallsRecorded`` (the
        # container passes the durable event bus's ``publish``, which writes it to the outbox).
        # ``None`` keeps the direct, awaited writes.
        self._record_sink = record_sink
        # Whether a call for this context runs on the user's paired desktop rather than in the
        # sandbox; None when no desktop routing exists. Only asked for workspace_local side
        # effects, the one place the answer changes the policy (ToolPolicy.evaluate) and the
        # timeout (call_timeout) -- the latter for confirmed calls too (tool audit T-02).
        self._host_routed = host_routed
        #: The least a host-routed call may wait: the daemon's approval window plus slack.
        self.host_approval_window_s = HOST_APPROVAL_WINDOW_S

    # -- registration ------------------------------------------------------------------

    def register(self, tool: Tool, *, overwrite: bool = False) -> None:
        spec = tool.spec
        if spec.name in self._tools and not overwrite:
            raise ValidationError(
                f"tool {spec.name!r} is already registered",
                details={"registered": sorted(self._tools)},
            )
        self._tools[spec.name] = tool
        logger.info(
            "tool registered",
            extra={"tool": spec.name, "category": str(spec.category),
                   "sensitivity": spec.sensitivity.name, "side_effecting": spec.side_effecting},
        )

    def register_all(self, tools: Iterable[Tool]) -> None:
        for tool in tools:
            self.register(tool)

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def names(self) -> tuple[str, ...]:
        """Every registered tool name, sorted (no capability filtering -- see ``available``)."""
        return tuple(sorted(self._tools))

    # -- budgets -----------------------------------------------------------------------

    async def runs_on_user_machine(self, context: ToolContext) -> bool:
        """Whether this turn's workspace-local calls would run on the person's own computer
        through a paired daemon -- the case in which the taint rule gates them (policy). The
        execution engine asks it to order steps the way policy will judge them (ENG-B07)."""
        if self._host_routed is None:
            return False
        try:
            return bool(await self._host_routed(context))
        except Exception:  # pragma: no cover - fail safe: assume it does, so ordering is strict
            return True

    def call_timeout(self, spec: ToolSpec, context: ToolContext, *, host_routed: bool) -> float:
        """Server-side seconds one call of ``spec`` may take for this caller.

        The tool's own budget, capped by the caller's per-call ``deadline_s`` (set per persona by
        ``AIKernel._tool_context``). On the user's own machine the daemon may first hold the call
        for up to its approval window (aura_hostd approval_queue.dart) and only then run it, so
        that wait is added on top. It used to be ``max(budget, window)``, which left a command
        approved after a minute four minutes to run, not its declared ten (tool audit T-01). The
        older bug was worse: cutting the call off at 15 s told the model a write had failed
        while the daemon kept waiting, and a late Approve then executed with nothing upstream
        expecting it (FSA-041).
        """
        timeout = min(spec.timeout_s or self._default_timeout, context.deadline_s or spec.timeout_s)
        if host_routed:
            timeout += self.host_approval_window_s
        return timeout

    @staticmethod
    async def _warm_up(spec: ToolSpec, context: ToolContext) -> None:
        """``spec.warm_up``, bounded. The tool reports what is wrong better than this can."""
        try:
            await asyncio.wait_for(spec.warm_up(context), timeout=WARM_UP_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            logger.warning("a tool's workspace did not get ready", extra={"tool": spec.name}, exc_info=True)

    # -- discovery ---------------------------------------------------------------------

    def _is_visible(self, spec: ToolSpec) -> bool:
        if spec.name in self._denylist:
            return False
        if self._allowlist and spec.name not in self._allowlist:
            return False
        return True

    def available(
        self,
        *,
        capabilities: Sequence[str] = (),
        max_sensitivity: ToolSensitivity = ToolSensitivity.SYSTEM,
    ) -> tuple[ToolSpec, ...]:
        """Specs this caller may actually use.

        Filtering here rather than at dispatch matters: a tool the caller cannot use should not
        appear in the model's tool list at all. Advertising it produces calls that are always
        refused, wasting a generation and teaching the model a capability it does not have.
        """
        granted = frozenset(capabilities)
        result = []
        for tool in self._tools.values():
            spec = tool.spec
            if not self._is_visible(spec):
                continue
            if spec.sensitivity > max_sensitivity:
                continue
            if spec.required_capability and spec.required_capability not in granted:
                continue
            result.append(spec)
        return tuple(sorted(result, key=lambda s: s.name))

    def declarations(
        self,
        *,
        capabilities: Sequence[str] = (),
        max_sensitivity: ToolSensitivity = ToolSensitivity.SYSTEM,
    ) -> tuple[dict[str, Any], ...]:
        """Vendor-neutral declarations for a :class:`CompletionRequest`."""
        return tuple(
            spec.declaration()
            for spec in self.available(capabilities=capabilities, max_sensitivity=max_sensitivity)
        )

    def get(self, name: str, *, capabilities: Sequence[str] = ()) -> Tool:
        """The tool ``name``, or :class:`ToolNotFoundError` naming what ``capabilities`` may use.

        The list in the error follows the caller's real grants (audit AG-023): an unknown name
        must not read as "here is what exists" to someone who may use only part of it."""
        tool = self._tools.get(name)
        if tool is None or not self._is_visible(tool.spec):
            raise ToolNotFoundError(
                f"tool {name!r} is not available",
                tool=name,
                details={"available": [s.name for s in self.available(capabilities=capabilities)]},
            )
        return tool

    def spec(self, name: str) -> ToolSpec:
        return self.get(name).spec

    def tags(self, name: str) -> tuple[str, ...]:
        """The tags of the registered tool ``name``; none for a name this registry does not hold."""
        tool = self._tools.get(name)
        return tuple(tool.spec.tags) if tool is not None else ()

    # -- execution ---------------------------------------------------------------------

    async def _take_daily_use(
        self, name: str, context: ToolContext,
    ) -> tuple[int | None, datetime | None, bool]:
        """``(cap, when, admitted)``: count one use of ``name`` against the person's day. ``cap`` is
        ``None`` when this tool has no daily limit for them, and then nothing was counted."""
        cap = self._daily_caps.get(name)
        if self._plan_daily_cap is not None and name in self._plan_capped_tools:
            try:
                plan_cap = await self._plan_daily_cap(context, name)
            except Exception:  # noqa: BLE001
                logger.warning("plan daily cap lookup failed; using the operator-wide cap",
                               extra={"tool": name}, exc_info=True)
                plan_cap = None
            if plan_cap is not None:
                # 0 from a plan (console or catalogue) is "no cap on this plan": it lifts the operator-wide one.
                cap = plan_cap if plan_cap >= 1 else None
        if cap is None or self._usage is None:
            return None, None, True
        now = self._clock()
        try:
            admitted, _used = await self._usage.admit(context.user_id.value, name, usage_day(now), cap)
        except Exception:  # noqa: BLE001
            # A counter outage must not take a tool away from everyone in an interactive turn:
            # fail open, loudly (the call runs uncounted). An unattended run has nobody to see a
            # runaway, so it fails closed (WP-TL-08 recommendation): the call is refused as a cap.
            unattended = context.unattended is True
            logger.warning("tool usage counter unavailable; %s the call", "refusing" if unattended else "admitting uncounted",
                           extra={"tool": name}, exc_info=True)
            admitted = not unattended
        return cap, now, admitted

    async def _take_one_more(self, context: ToolContext, name: str) -> bool:
        """``ToolContext.take_use``: a tool about to do one more call's work inside its own call."""
        _, _, admitted = await self._take_daily_use(name, context)
        if not admitted:
            self._observe(name, outcome="daily_cap")
        return admitted

    async def execute(
        self,
        call: ToolCall,
        context: ToolContext,
        *,
        capabilities: Sequence[str] = (),
        confirmed: bool = False,
        plan_permitted: bool = False,
    ) -> tuple[ToolResult, ToolExecutionReport]:
        """Validate, authorise, and run one tool call.

        Returns a :class:`ToolResult` even on failure -- an error the model can read and react
        to ("the city name was invalid, try again") is more useful than an exception that ends
        the turn. Failures are still counted and audited; nothing is silent.
        """
        started = time.perf_counter()
        name = call.name
        arguments_digest = _arguments_digest(call.arguments)

        def finish(
            *, ok: bool, content: str, error_kind: str | None = None, allowed: bool = True,
            policy_reason: str = "", needs_confirmation: bool = False,
            arguments: Mapping[str, Any] | None = None, diff_preview: str | None = None,
            truncation: Mapping[str, Any] | None = None,
            permission_lock: str | None = None, rule_suggestion: Mapping[str, Any] | None = None,
        ) -> tuple[ToolResult, ToolExecutionReport]:
            duration = (time.perf_counter() - started) * 1000.0
            metadata: dict[str, Any] = {"allowed": allowed, "policy_reason": policy_reason}
            if truncation:
                metadata["truncation"] = dict(truncation)
            result = ToolResult(
                call_id=call.id,
                name=name,
                ok=ok,
                content=content,
                duration_ms=duration,
                error_kind=error_kind,
                metadata=metadata,
            )
            report = ToolExecutionReport(
                call_id=call.id.value,
                tool=name,
                allowed=allowed,
                ok=ok,
                duration_ms=duration,
                error_kind=error_kind,
                policy_reason=policy_reason,
                result_chars=len(content),
                needs_confirmation=needs_confirmation,
                arguments=arguments,
                diff_preview=diff_preview,
                permission_lock=permission_lock,
                rule_suggestion=rule_suggestion,
            )
            return result, report

        # 1. Resolution
        try:
            tool = self.get(name, capabilities=capabilities)
        except ToolNotFoundError as exc:
            # The name is whatever the model wrote. It must not become a metrics label (every
            # distinct value would be a new time series, kept for the life of the process), nor an
            # unbounded string in the audit log or in the reply.
            shown = name if len(name) <= _MAX_NAME_SHOWN else name[:_MAX_NAME_SHOWN] + "..."
            self._observe(_UNKNOWN_TOOL_LABEL, outcome="not_found")
            await self._audit_call(shown, context, "denied", arguments_digest, "tool_not_found")
            return finish(
                ok=False,
                content=f"Tool '{shown}' is not available. Available tools: "
                        f"{', '.join(s.name for s in self.available(capabilities=capabilities))}.",
                error_kind=exc.kind,
                allowed=False,
                policy_reason="tool_not_found",
            )

        spec = tool.spec

        # 2. Argument validation against the declared schema
        try:
            arguments = validate_arguments(spec, call.arguments)
        except ValidationError as exc:
            self._observe(name, outcome="invalid_arguments")
            await self._audit_call(name, context, "denied", arguments_digest, "invalid_arguments")
            # Argument values are not logged (they can carry user content); the keys and the
            # validator's own message are enough to tell a bad name from a bad value.
            logger.warning(
                "tool arguments rejected",
                extra={"tool": name, "argument_keys": sorted(map(str, call.arguments)) if isinstance(call.arguments, Mapping) else None,
                       "reason": exc.message[:300]},
            )
            return finish(
                ok=False,
                # The model needs to know precisely what was wrong to correct itself.
                content=f"Invalid arguments for '{name}': {exc.message}. "
                        f"Expected schema: {json.dumps(spec.json_schema())}",
                error_kind=exc.kind,
                policy_reason="invalid_arguments",
            )

        # An approval covers a prepared call only when the person saw all of it. A plan approved before the
        # server filled its call in (``review``, "approve the plan") is asked about once more, complete.
        confirmed = confirmed and spec.is_prepared(arguments)

        # 3. Policy
        # Where the call runs and what policy is told are two questions (tool audit T-02).
        # ``on_desktop`` is routing: it sizes the timeout and keeps the call off the sandbox
        # semaphore. A server-side confirmation does not change it -- the daemon still applies
        # its own command policy and may hold the call for a local human's approval, so a
        # confirmed call needs the approval window as much as any other (otherwise FSA-041
        # reopens: the server gives up at 15 s while the daemon keeps waiting). The policy input
        # keeps its old meaning, False once confirmed, so no decision or audit record changes.
        on_desktop = bool(
            self._host_routed is not None
            and spec.workspace_local
            and spec.side_effecting
            and await self._host_routed(context)
        )
        host_routed = on_desktop and not confirmed
        preapproval = await self._honoured_preapproval(spec, context)
        verdict = None
        if self._permissions is not None and not confirmed:
            try:
                verdict = await self._permissions.decide(spec, arguments, context, host_routed=host_routed,
                                                         plan_step=plan_permitted)
            except Exception:  # noqa: BLE001 -- a decider fault leaves today's decision in place
                logger.warning("permission check failed; deciding as usual", exc_info=True)
                verdict = None
        if verdict is not None and verdict.effect == "deny":
            self._observe(name, outcome="denied", denied_reason="permission_rule_deny")
            await self._audit_call(name, context, "denied", arguments_digest, verdict.reason,
                                   extra={"rule_id": verdict.rule_id})
            await self._publish(name, context, allowed=False, ok=False, duration_ms=0.0,
                                error_kind="permission_rule_deny")
            return finish(
                ok=False,
                content=f"The '{name}' tool was not permitted: the user's own rule denies this call. "
                        "Do not try it another way; tell the user what you could not do.",
                error_kind="policy_denied",
                allowed=False,
                policy_reason=verdict.reason,
            )
        permitted = verdict.reason if verdict is not None and verdict.effect == "allow" else None
        decision: ToolPolicyDecision = self._policy.evaluate(
            spec, context=context, capabilities=capabilities, confirmed=confirmed,
            host_routed=host_routed, arguments=arguments, preapproved=preapproval is not None,
            permitted=permitted,
        )
        if (verdict is not None and verdict.effect == "ask" and decision.allowed
                and not decision.requires_confirmation and spec.side_effecting):
            decision = ToolPolicyDecision.confirm(verdict.reason, **dict(decision.audit_fields))
        if permitted and decision.allowed and not decision.requires_confirmation and decision.reason == permitted:
            if permitted != "read_only_command":
                self._permissions.note_allowed(getattr(context, "correlation_id", None))
            await self._audit_call(
                name, context, "honoured", arguments_digest, decision.reason, decision=decision,
                action=f"tool.{name}.permitted", extra={"rule_id": verdict.rule_id if verdict else None})
        if not decision.allowed:
            self._observe(name, outcome="denied", denied_reason=decision.reason)
            await self._audit_call(name, context, "denied", arguments_digest, decision.reason,
                                   decision=decision)
            await self._publish(name, context, allowed=False, ok=False, duration_ms=0.0,
                                error_kind=decision.reason)
            return finish(
                ok=False,
                content=f"The '{name}' tool was not permitted: {decision.reason}.",
                error_kind="policy_denied",
                allowed=False,
                policy_reason=decision.reason,
            )
        if decision.reason == PREAPPROVED_ON_TAINTED_RUN and preapproval is not None:
            # DATA-TL-01: in addition to the normal `tool.<name>` rows, say which approval let a tainted call
            # through, for which agent and run, and what tainted the run. Never the arguments.
            await self._audit_call(
                name, context, "honoured", arguments_digest, decision.reason, decision=decision,
                action=f"tool.{name}.preapproved",
                extra={
                    "preapproval_id": preapproval.id, "agent": context.agent_id, "approved_by": preapproval.approved_by,
                    "run_id": (context.metadata or {}).get("run_id") or (context.metadata or {}).get("task_id"),
                    "tainted": True,
                    "taint_source": list(context.taint_sources) or ["context"],
                })
        if decision.requires_confirmation and not confirmed:
            if spec.prepare is not None:
                try:
                    arguments = validate_arguments(spec, await asyncio.wait_for(
                        spec.prepare(arguments, context), timeout=PREPARE_TIMEOUT_S))
                    problem = None if spec.is_prepared(arguments) else "it could not be prepared"
                except asyncio.TimeoutError:
                    problem = "it took too long to look at what is there now"
                except (ToolExecutionError, ValidationError) as exc:
                    problem = await self._guard_failure_text(name, exc.message, context)
                except Exception as exc:  # noqa: BLE001 -- nothing to ask about, so nothing is asked
                    logger.exception("tool prepare hook failed", extra={"tool": name})
                    problem = type(exc).__name__
                if problem is not None:
                    self._observe(name, outcome="error")
                    await self._audit_call(name, context, "denied", arguments_digest, "prepare_failed",
                                           decision=decision)
                    return finish(ok=False, content=f"The '{name}' tool failed: {problem}",
                                  error_kind="tool_execution_error", policy_reason="prepare_failed")
            self._observe(name, outcome="needs_confirmation")
            # A held call is an attempt like a refused one: "a tainted turn tried to write and was
            # stopped for confirmation" is the event a reviewer looks for, and until now it left
            # only a metric and a same-user response.
            await self._audit_call(name, context, "needs_confirmation", arguments_digest,
                                   decision.reason, decision=decision)
            # D6: give the human something to review beyond the raw arguments, when the tool can
            # produce one. A preview failure must never block confirmation itself -- the call is
            # already going to sit in confirm-required limbo either way, so this degrades to "no
            # diff" rather than turning a working confirmation flow into an error.
            diff_preview: str | None = None
            if spec.preview is not None:
                try:
                    diff_preview = await asyncio.wait_for(
                        spec.preview(arguments, context), timeout=PREVIEW_TIMEOUT_S
                    )
                except Exception:
                    logger.exception("tool preview hook failed", extra={"tool": name})
            return finish(
                ok=False,
                content=f"The '{name}' tool requires the user's explicit confirmation before it "
                        f"can run ({decision.reason}). Ask the user to confirm.",
                error_kind="confirmation_required",
                policy_reason=decision.reason,
                needs_confirmation=True,
                arguments=arguments,
                diff_preview=diff_preview,
                permission_lock=verdict.lock if verdict is not None else None,
                rule_suggestion=verdict.suggestion if verdict is not None else None,
            )

        # 3b. The day's allowance (FR-TL-02). After the policy and the confirmation (a call that is
        # refused or held used nothing) and before the tool runs. Counting and deciding are one step
        # in the counter, so two racing calls cannot both take the last unit.
        cap, now, admitted = await self._take_daily_use(name, context)
        if cap is not None and now is not None and not admitted:
            self._observe(name, outcome="daily_cap")
            await self._audit_call(name, context, "denied", arguments_digest, DAILY_CAP_KIND)
            await self._publish(name, context, allowed=False, ok=False, duration_ms=0.0,
                                error_kind=DAILY_CAP_KIND)
            reset = next_reset(now)
            return finish(
                ok=False,
                content=(f"The daily limit for '{name}' ({cap} calls per person per day) has been "
                         f"reached. It resets at {reset.strftime('%H:%M')} UTC. Tell the person "
                         "plainly that the limit is reached and answer without this tool."),
                error_kind=DAILY_CAP_KIND,
                allowed=False,
                policy_reason=DAILY_CAP_KIND,
            )

        # 4. Sandboxed execution
        context.take_use = functools.partial(self._take_one_more, context)
        timeout = self.call_timeout(spec, context, host_routed=on_desktop)
        target = audit_target_of(spec, arguments) if spec.side_effecting else None
        if spec.side_effecting:
            await mark_side_effect(name)  # a task that fails now must not be replayed (KAN-192)
            # Written *before* the tool runs (KAN-204): whatever happens next -- a crash, a
            # timeout, a withheld result -- the log already says a call to change the world was
            # let through, on what, and under which decision. Audit trouble is made visible
            # (warning + counter) but does not stop the call: the policy already allowed it.
            await self._audit_call(name, context, "attempted", arguments_digest, decision.reason,
                                   decision=decision, target=target, effect="pending")
        confirmed_token = TOOL_CALL_CONFIRMED.set(bool(confirmed))
        try:
            if spec.warm_up is not None and not on_desktop:
                await self._warm_up(spec, context)
            if on_desktop or NESTED_DISPATCH_TAG in spec.tags:
                # The work happens on the user's own machine, and most of the wait is a human
                # deciding. Holding one of this process's few sandbox slots for that would let a
                # handful of pending approvals stall every other user's tool calls here.
                # A tool that dispatches further calls through this registry (delegation) is held
                # to the same rule for a different reason: its children need slots, and each
                # parent holding one while it waits is a deadlock once `max_parallel` of them run.
                raw = await asyncio.wait_for(tool.execute(arguments, context), timeout=timeout)
            else:
                # The user's own share first, then a shared slot: a user over their share waits
                # here, holding nothing, so it cannot crowd other users out of the pool. The
                # timeout covers execution only, as before.
                async with self._user_slot(context.user_id):
                    async with self._semaphore:
                        raw = await asyncio.wait_for(tool.execute(arguments, context), timeout=timeout)
        except asyncio.TimeoutError:
            duration = (time.perf_counter() - started) * 1000.0
            self._observe(name, outcome="timeout", duration_ms=duration)
            await self._audit_done(name, context, spec, "timeout", arguments_digest, "timeout",
                                   effect="unknown", target=target)
            await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                error_kind="timeout")
            return finish(
                ok=False,
                content=f"The '{name}' tool timed out after {timeout:.0f}s.",
                error_kind=ToolTimeoutError.kind,
                policy_reason=decision.reason,
            )
        except ToolExecutionError as exc:
            settle_side_effect(name)  # a clean failure: it is known not to have taken effect
            duration = (time.perf_counter() - started) * 1000.0
            self._observe(name, outcome="error", duration_ms=duration)
            await self._audit_done(name, context, spec, "error", arguments_digest, exc.kind,
                                   effect="failed", target=target)
            await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                error_kind=exc.kind)
            if "untrusted_content" in spec.tags:
                # The failure message is returned to the model, and for an external tool it can carry
                # the server's own text (an MCP `isError` result), which is as attacker-influenceable
                # as a success. Taint here too, or a later side-effecting call would skip its
                # confirmation after a tool that "only failed".
                context.tainted = True
                _note_taint(context, f"tool:{name}")
            message = await self._guard_failure_text(name, exc.message, context)
            return finish(ok=False, content=f"The '{name}' tool failed: {message}",
                          error_kind=exc.kind, policy_reason=decision.reason)
        except Exception as exc:
            # A tool implementation bug must not end the turn. It is reported to the model as a
            # failure and logged with a stack trace for the operator.
            duration = (time.perf_counter() - started) * 1000.0
            logger.exception("tool raised an unexpected exception", extra={"tool": name})
            # It reported back, as a failure, so it is not still running: a later cancel must not list
            # it as in flight. Whether it took effect stays unknown, which the audit row below says.
            settle_side_effect(name)
            self._observe(name, outcome="error", duration_ms=duration)
            await self._audit_done(name, context, spec, "error", arguments_digest,
                                   "tool_execution_error", effect="unknown", target=target)
            await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                error_kind=type(exc).__name__)
            return finish(
                ok=False,
                content=f"The '{name}' tool failed unexpectedly ({type(exc).__name__}).",
                error_kind="tool_execution_error",
                policy_reason=decision.reason,
            )
        finally:
            TOOL_CALL_CONFIRMED.reset(confirmed_token)

        settle_side_effect(name)  # it answered; a cancel after this point loses nothing
        content = str(raw)
        # ADR-030 Phase 4: tool output is whatever the tool reached -- a calendar, a file, a
        # connected system -- so from here on this turn's generations are SENSITIVE and stay
        # off any provider that may not see that. Every tool, not a list of the private ones: a
        # list is the thing that goes stale when the next tool is added.
        # The one exception is a tool that only returns what the public web answered (ADR-030,
        # amendment 2): its output is held at the person's own message's level, INTERNAL.
        if PUBLIC_WEB_OUTPUT_TAG in spec.tags:
            escalate(DataClassification.INTERNAL, "public_web_output")
        else:
            escalate(DataClassification.SENSITIVE, "tool_output")
        if spec.output_schema is not None:
            # ADR-025: a result that claims a shape is held to it before the model or a UI sees it.
            problems = _output_problems(spec.output_schema, content)
            if problems:
                duration = (time.perf_counter() - started) * 1000.0
                self._observe(name, outcome="invalid_output", duration_ms=duration)
                await self._audit_done(name, context, spec, "error", arguments_digest,
                                       "invalid_output", effect="executed", target=target)
                await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                    error_kind="invalid_output")
                return finish(
                    ok=False,
                    content=f"The '{name}' tool returned a result that does not match its declared "
                            f"output schema ({'; '.join(problems)}).",
                    error_kind="invalid_output",
                    policy_reason=decision.reason,
                )
        truncation: dict[str, Any] | None = None
        if len(content) > spec.max_result_chars and spec.output_schema is not None:
            # A result that claims a shape cannot be cut mid-JSON: the model, a UI view and the
            # AP8 gate would all receive something that no longer parses. Drop whole list items
            # instead -- the schema subset has no minItems, so a shorter list still matches it --
            # and flag it (ADR-025): in the result itself when its schema admits a `truncated`
            # field, and always in the ToolResult metadata.
            try:
                fitted = _fit_json(content, spec.max_result_chars, spec.output_schema)
            except RecursionError:
                fitted = None  # nested past what the interpreter can walk: too large, not a crash
            if fitted is None:
                duration = (time.perf_counter() - started) * 1000.0
                self._observe(name, outcome="result_too_large", duration_ms=duration)
                await self._audit_done(name, context, spec, "error", arguments_digest,
                                       "result_too_large", effect="executed", target=target)
                await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                    error_kind="result_too_large")
                return finish(
                    ok=False,
                    content=f"The '{name}' tool's result is larger than {spec.max_result_chars} "
                            "characters even with its lists shortened; narrow the request.",
                    error_kind="result_too_large",
                    policy_reason=decision.reason,
                )
            content, truncation = fitted
            if truncation:
                logger.info("structured tool result shortened to fit", extra={"tool": name, **truncation})
        elif len(content) > spec.max_result_chars:
            # Truncation is marked so the model knows the result is partial rather than
            # believing it saw everything.
            content = (
                content[: spec.max_result_chars]
                + f"\n[…truncated at {spec.max_result_chars} characters]"
            )

        if self._result_guard is not None:
            try:
                verdict = await self._result_guard(content, name, context)
            except Exception:
                # Fails CLOSED, like every exfiltration guard (ADR-006): output that could not be
                # checked for credentials is not handed on.
                logger.exception("tool result guard failed", extra={"tool": name})
                duration = (time.perf_counter() - started) * 1000.0
                self._observe(name, outcome="guard_error", duration_ms=duration)
                await self._audit_done(name, context, spec, "error", arguments_digest,
                                       "output_guard_error", effect="executed", target=target)
                await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                    error_kind="output_withheld")
                return finish(
                    ok=False,
                    content=f"The '{name}' tool's output could not be checked and was withheld.",
                    error_kind="output_withheld",
                    policy_reason=decision.reason,
                )
            if not verdict.allowed:
                reasons = ", ".join(verdict.report.reasons()) or "safety guard"
                if getattr(verdict, "tainted", False):
                    context.tainted = True  # suspected injection: later side effects need confirmation
                    _note_taint(context, f"output_guard:{name}")
                duration = (time.perf_counter() - started) * 1000.0
                self._observe(name, outcome="output_withheld", duration_ms=duration)
                await self._audit_done(name, context, spec, "error", arguments_digest,
                                       "output_withheld", effect="executed", target=target)
                await self._publish(name, context, allowed=True, ok=False, duration_ms=duration,
                                    error_kind="output_withheld")
                return finish(
                    ok=False,
                    content=f"The '{name}' tool's output was withheld by a safety guard ({reasons}).",
                    error_kind="output_withheld",
                    policy_reason=decision.reason,
                )
            if getattr(verdict, "tainted", False):
                # Let through without the lines that looked like instructions: still a suspected
                # injection, so later side effects need confirmation all the same.
                context.tainted = True
                _note_taint(context, f"output_guard:{name}")
            if verdict.text != content:
                logger.info("tool result redacted by the output guard", extra={"tool": name})
                if spec.output_schema is not None:
                    # The shape check ran before the guard, and the guard rewrites text: NFKC
                    # folds a full-width quote into a real one (a string value then closes itself
                    # and adds keys), and the size guard cuts mid-document. What goes on has to
                    # still be the result that was checked, so check again, and fail closed.
                    problems = _rewrite_problems(spec.output_schema, content, verdict.text)
                    if problems:
                        duration = (time.perf_counter() - started) * 1000.0
                        self._observe(name, outcome="invalid_output", duration_ms=duration)
                        await self._audit_done(name, context, spec, "error", arguments_digest,
                                               "invalid_output", effect="executed", target=target)
                        await self._publish(name, context, allowed=True, ok=False,
                                            duration_ms=duration, error_kind="invalid_output")
                        return finish(
                            ok=False,
                            content=f"The '{name}' tool's result no longer matches its declared "
                                    "output schema after safety processing "
                                    f"({'; '.join(problems)}), so it was withheld.",
                            error_kind="invalid_output",
                            policy_reason=decision.reason,
                        )
                content = verdict.text

        if "untrusted_content" in spec.tags:
            # This tool's output is attacker-influenceable external content that
            # deps.safety.guard_context_items never scanned (that only covers RAG
            # retrieval, run once up front) -- taint the shared ToolContext so any
            # PERSONAL-sensitivity side-effecting tool called later in this same
            # plan requires confirmation instead of auto-approving (M4). A call
            # scheduled concurrently with this one would run its policy check
            # before this mutation lands; the two batch schedulers
            # (`execute_many` below and `ExecutionEngine._taint_ordered`) defer
            # taint-gated calls until a tainting call in the same batch has
            # finished, so the check always observes it
            # (tests/security/test_concurrent_taint.py).
            context.tainted = True
            _note_taint(context, f"tool:{name}")

        duration = (time.perf_counter() - started) * 1000.0
        self._observe(name, outcome="ok", duration_ms=duration)
        await self._audit_done(name, context, spec, "success", arguments_digest, decision.reason,
                               effect="executed", target=target, decision=decision)
        await self._publish(name, context, allowed=True, ok=True, duration_ms=duration)
        return finish(ok=True, content=content, policy_reason=decision.reason, truncation=truncation)

    async def _guard_failure_text(self, name: str, message: str, context: ToolContext) -> str:
        """A failure message after the same output guard a success goes through (AG-009).

        The text of a ``ToolExecutionError`` is free text -- for an external tool the server's own
        words -- and it travels to the model and the replanner exactly like a result does, so it is
        redacted, withheld and tainted by the same rules. Fails closed: text that could not be
        checked is not handed on. The structured ``error_kind`` is untouched, so recovery still
        sees what kind of failure it was.
        """
        if self._result_guard is None:
            return message
        try:
            verdict = await self._result_guard(message, name, context)
        except Exception:
            logger.exception("tool failure guard failed", extra={"tool": name})
            return "(error text withheld: it could not be checked)"
        if getattr(verdict, "tainted", False):
            context.tainted = True
            _note_taint(context, f"output_guard:{name}")
        if not verdict.allowed:
            reasons = ", ".join(verdict.report.reasons()) or "safety guard"
            return f"(error text withheld by a safety guard: {reasons})"
        return verdict.text

    async def execute_many(
        self,
        calls: Sequence[ToolCall],
        context: ToolContext,
        *,
        capabilities: Sequence[str] = (),
        confirmed: bool = False,
    ) -> list[tuple[ToolResult, ToolExecutionReport]]:
        """Run independent calls concurrently.

        Concurrency is bounded by the registry semaphore, so a model requesting twenty tools at
        once cannot exhaust the process. Ordering of results matches the input.
        """
        if not calls:
            return []

        async def run(batch: Sequence[ToolCall]) -> list[tuple[ToolResult, ToolExecutionReport]]:
            return list(await asyncio.gather(
                *(
                    self.execute(call, context, capabilities=capabilities, confirmed=confirmed)
                    for call in batch
                )
            ))

        # A taint-gated call (side-effecting, not workspace-local) must not share a concurrent
        # batch with an `untrusted_content` call: the taint lands when that call *returns*, after
        # the gated call's own policy check has already auto-approved it. Run everything else
        # concurrently first, then the gated calls one at a time, so each one's policy check
        # observes any taint produced before it. Only the mix is split; a clean batch keeps its
        # full concurrency. Mirrors `ExecutionEngine._taint_ordered`.
        specs = [self._spec_or_none(call.name) for call in calls]
        gated = [
            i for i, spec in enumerate(specs)
            if spec is not None and spec.side_effecting and not spec.workspace_local
        ]
        tainting = any(spec is not None and may_taint(spec) for spec in specs)
        if context.tainted or not tainting or not gated:
            return await run(calls)

        results: list[tuple[ToolResult, ToolExecutionReport] | None] = [None] * len(calls)
        first = [i for i in range(len(calls)) if i not in set(gated)]
        for index, outcome in zip(first, await run([calls[i] for i in first])):
            results[index] = outcome
        for index in gated:
            (results[index],) = await run([calls[index]])
        return [outcome for outcome in results if outcome is not None]

    def _spec_or_none(self, name: str) -> ToolSpec | None:
        tool = self._tools.get(name)
        return tool.spec if tool is not None and self._is_visible(tool.spec) else None

    # -- observation -------------------------------------------------------------------

    def _observe(
        self, name: str, *, outcome: str, duration_ms: float = 0.0, denied_reason: str = ""
    ) -> None:
        if self._metrics is None:
            return
        self._metrics.tool_calls_total.labels(tool=name, outcome=outcome).inc()
        if duration_ms:
            self._metrics.tool_duration.labels(tool=name).observe(duration_ms / 1000.0)
        if outcome == "denied":
            self._metrics.tool_denied_total.labels(tool=name, reason=denied_reason or "policy").inc()

    async def _publish(
        self, name: str, context: ToolContext, *, allowed: bool, ok: bool,
        duration_ms: float, error_kind: str | None = None,
    ) -> None:
        if self._events is None:
            return
        event = ToolInvoked(
            tool=name,
            allowed=allowed,
            ok=ok,
            duration_ms=duration_ms,
            error_kind=error_kind,
            user_id=context.user_id,
            tainted_context=context.tainted,
        )
        if self._record_sink is not None and context.journal is not None:
            context.journal.add_invoked(event)  # written once, with the rest of the pass
            return
        try:
            if self._record_sink is not None:
                await self._record_sink(ToolCallsRecorded(invoked=(event.as_dict(),)))
            else:
                await self._events.publish(event)
        except Exception:  # pragma: no cover - defensive
            logger.debug("tool event publication failed", exc_info=True)

    async def _audit_done(
        self, name: str, context: ToolContext, spec: ToolSpec, outcome: str, digest: str,
        reason: str, *, effect: str, target: Mapping[str, str] | None,
        decision: ToolPolicyDecision | None = None,
    ) -> None:
        """Audit how a call that was allowed to run ended (KAN-204).

        For a side-effecting tool the row also says whether the effect happened, because the
        outcome of what the *caller* got is not the same thing: a ``git_push`` whose output was
        then withheld by the result guard did push. ``effect`` is ``executed`` (the tool returned,
        so its effect happened), ``failed`` (the tool reported that it did not complete) or
        ``unknown`` (it timed out or crashed part-way). A result that was withheld after the tool
        ran is ``executed_withheld`` rather than ``error`` for the same reason. A read-only tool's
        rows are unchanged.
        """
        if not spec.side_effecting:
            await self._audit_call(name, context, outcome, digest, reason, decision=decision,
                                   batchable=True)
            return
        if outcome == "error" and effect == "executed":
            outcome = "executed_withheld"
        await self._audit_call(name, context, outcome, digest, reason, decision=decision,
                               target=target, effect=effect, batchable=True)

    async def _honoured_preapproval(self, spec: ToolSpec, context: ToolContext) -> Any:
        """The owner's pre-approval that applies to this call, or ``None``. ADR-077, SEC-TL-06.

        Every condition is checked here, live, so a revoke is effective on the next call; any doubt
        (no store, a failed lookup, a team run, no agent) is a refusal, never a pass:

        * the run is unattended (``context.unattended``: only a runner sets it) **and** tainted **and** the
          tool changes something; otherwise there is nothing to waive and the store is not asked;
        * the tool is one that may be pre-approved at all (section 5), checked again now, so a row stored
          before the rule changed (or by hand) is not honoured;
        * an approval is in force for exactly this person, this agent and this tool.
        """
        if (self._preapprovals is None or context.unattended is not True or not context.tainted
                or not spec.side_effecting or context.team_scoped or not context.agent_id):
            return None
        if preapproval_refusal(spec) is not None:
            return None
        agent_ref = context.agent_id
        if agent_ref.startswith(CUSTOM_SPEC_PREFIX):
            agent_ref = agent_ref[len(CUSTOM_SPEC_PREFIX):]
        try:
            return await self._preapprovals.active(context.user_id.value, agent_ref, spec.name)
        except Exception:  # noqa: BLE001
            logger.warning("tool pre-approval lookup failed; the call is held", extra={"tool": spec.name},
                           exc_info=True)
            return None

    async def _audit_call(
        self, name: str, context: ToolContext, outcome: str, digest: str, reason: str,
        decision: ToolPolicyDecision | None = None, *,
        target: Mapping[str, str] | None = None, effect: str | None = None,
        batchable: bool = False, action: str | None = None, extra: Mapping[str, Any] | None = None,
    ) -> None:
        """Audit every attempt.

        Arguments are recorded as a digest, never verbatim: they can contain the user's private
        data, and an audit log is a long-lived, widely-readable artefact. The one exception is
        ``target`` -- the few arguments a side-effecting tool declares as what it acts on (see
        ``ToolSpec.audit_target``), shortened and stripped of credentials.

        A sink that cannot be written is never silent: it is logged at warning and counted
        (``tool_audit_failures_total``). It does not stop the call -- the policy already decided --
        so an audit outage shows up as a rate to alert on rather than as every tool failing.
        """
        if self._audit is None:
            return
        from ..ports.runtime import AuditEvent

        detail: dict[str, Any] = {"arguments_digest": digest, "reason": reason,
                                  "tainted": context.tainted}
        if target:
            detail["target"] = dict(target)
        if effect is not None:
            detail["effect"] = effect
        if extra:
            detail.update(extra)
        if decision is not None:
            # Which declarative rule fired and under which review profile (ADR-041); the rule's
            # id and the profile name are operator-authored, never argument values.
            for key in ("rule", "autonomy"):
                if key in decision.audit_fields:
                    detail[key] = decision.audit_fields[key]
        event = AuditEvent(
            action=action or f"tool.{name}",
            actor=context.user_id.value,
            resource=name,
            outcome=outcome,
            correlation_id=context.correlation_id,
            detail=detail,
        )
        if self._record_sink is not None and context.journal is not None and effect != "pending":
            # Buffered on the agent pass's journal: the recorder writes it, with everything else,
            # once (KAN-14 problem 7). A side-effecting call's "attempted" row (effect="pending")
            # is the exception: it must be on disk *before* the tool runs (KAN-204), so it goes
            # out now, below.
            context.journal.add_audit(event)
            return
        held = _AUDIT_BATCH.get() if batchable else None
        if held is not None:
            # Held for the end of the pass (KAN-51): one write for all of them. The time is fixed
            # now, so batching does not move the row.
            if event.at is None:
                event.at = datetime.now(timezone.utc)
            held.append(event)
            return
        await self._write_audit([event])

    async def _write_audit(self, events: list[Any]) -> None:
        """Write audit rows; a failure is logged and counted per row, never raised.

        With a ``record_sink`` the rows go out as one ``ToolCallsRecorded`` outbox entry; without
        one they are written straight to the audit sink (one ``record_many`` call when it has it).
        """
        if not events or self._audit is None:
            return
        try:
            if self._record_sink is not None:
                await self._record_sink(
                    ToolCallsRecorded(audit=tuple(audit_to_record(event) for event in events))
                )
            else:
                many = getattr(self._audit, "record_many", None)
                if many is not None and len(events) > 1:
                    await many(events)
                else:
                    for event in events:
                        await self._audit.record(event)
        except Exception:
            logger.warning(
                "tool audit write failed",
                extra={"rows": len(events), "tool": events[0].resource,
                       "outcome": events[0].outcome,
                       "correlation_id": events[0].correlation_id},
                exc_info=True,
            )
            for event in events:
                self._count_audit_failure(event.resource, event.outcome)

    @contextlib.asynccontextmanager
    async def audit_batch(self) -> AsyncIterator[None]:
        """Hold the completion audit rows of one execution pass and write them together (KAN-51).

        Safety: nothing that must survive a crash is held. The row written *before* a
        side-effecting tool runs (KAN-204) and the denied / needs-confirmation rows are still
        written at once; only "how it ended" is deferred, and it is flushed in ``finally`` so an
        exception or cancellation in the pass still writes it. Nested use joins the outer pass.
        """
        if _AUDIT_BATCH.get() is not None or self._audit is None:
            yield
            return
        held: list[Any] = []
        token = _AUDIT_BATCH.set(held)
        try:
            yield
        finally:
            _AUDIT_BATCH.reset(token)
            await self._write_audit(held)

    def open_journal(self) -> tuple[ToolCallJournal, Callable[[ToolCallsRecorded], Awaitable[None]]] | None:
        """A fresh journal and the sink that writes what it buffers, or ``None`` when this
        registry still writes each call's audit row and event directly (no ``record_sink``)."""
        if self._record_sink is None:
            return None
        return ToolCallJournal(), self._record_sink

    def _count_audit_failure(self, name: str, outcome: str) -> None:
        counter = getattr(self._metrics, "tool_audit_failures_total", None)
        if counter is None:
            return
        try:
            counter.labels(tool=name, outcome=outcome).inc()
        except Exception:  # pragma: no cover - a broken metrics backend must not fail a call
            logger.debug("tool audit failure counter failed", exc_info=True)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "category": str(spec.category),
                "sensitivity": spec.sensitivity.name,
                "side_effecting": spec.side_effecting,
                "requires_confirmation": spec.requires_confirmation,
                "required_capability": spec.required_capability,
                "timeout_s": spec.timeout_s,
                "version": spec.version,
                "parameters": [p.name for p in spec.parameters],
            }
            for spec in sorted((t.spec for t in self._tools.values()), key=lambda s: s.name)
        ]


_TARGET_VALUE_MAX = 200
_TARGET_ITEMS_MAX = 5
_TARGET_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_TARGET_URL_USERINFO = re.compile(r"(?<=://)[^/@\s]*@")
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _target_text(value: Any, limit: int = _TARGET_VALUE_MAX) -> str:
    """One argument value as a short, single-line, credential-free string."""
    text = _TARGET_CONTROL.sub(" ", str(value)).strip()
    text = _TARGET_URL_USERINFO.sub("", text)
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def _program_of(command: Any) -> str | None:
    """The program a shell command runs and nothing else: its arguments can carry tokens,
    passwords and file contents. Leading ``NAME=value`` assignments are skipped for the same reason."""
    for token in str(command).split():
        if _ENV_ASSIGNMENT.match(token):
            continue
        return _target_text(token.rsplit("/", 1)[-1], 64) or None
    return None


def audit_target_of(spec: ToolSpec, arguments: Mapping[str, Any]) -> dict[str, str] | None:
    """What a side-effecting call acts on, for the audit row (``ToolSpec.audit_target``).

    Only the arguments the tool declared are read. A list gives its first few items (an item that
    is an object gives its ``path``), a mapping its first few keys -- never values, which are
    file contents -- and ``command`` gives only the program name.
    """
    found: dict[str, str] = {}
    for key in spec.audit_target:
        value = arguments.get(key)
        if value is None or value == "":
            continue
        if key == "command":
            text = _program_of(value)
        elif isinstance(value, Mapping):
            keys = [_target_text(k) for k in list(value)[:_TARGET_ITEMS_MAX]]
            text = ", ".join(keys) + (f" (+{len(value) - len(keys)} more)" if len(value) > len(keys) else "")
        elif isinstance(value, (list, tuple)):
            items = [
                _target_text(item.get("path") if isinstance(item, Mapping) else item)
                for item in value[:_TARGET_ITEMS_MAX]
            ]
            text = ", ".join(i for i in items if i) + (
                f" (+{len(value) - len(items)} more)" if len(value) > len(items) else ""
            )
        else:
            text = _target_text(value)
        if text:
            found[key] = text
    return found or None


#: What a model-chosen tool name is cut to before it is logged, audited or echoed back, and the
#: one metrics label every unknown name shares.
_MAX_NAME_SHOWN = 120
_UNKNOWN_TOOL_LABEL = "_unknown"


def _arguments_digest(arguments: Any) -> str:
    """Digest of the call's arguments for the audit log; never raises.

    Computed before anything else in ``execute``, so a value that cannot be serialized (not an
    object, keys of mixed types, nesting past the interpreter's recursion limit) used to escape
    as an exception ahead of validation, audit and the reply -- the model's own malformed call
    ending the turn. It is digested as unserializable instead and refused by validation.
    """
    try:
        encoded = json.dumps(dict(arguments), sort_keys=True, default=str)
    except (TypeError, ValueError, RecursionError):
        encoded = f"<unserializable {type(arguments).__name__}>"
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def _output_problems(schema: Mapping[str, Any], content: str) -> list[str]:
    """Why ``content`` is not a JSON value matching ``schema`` (empty when it is)."""
    try:
        value = json.loads(content)
    except RecursionError:
        # `RecursionError` is not a `ValueError`. A connected system's result nested a few
        # thousand levels deep used to escape `execute` here, after the tool had already acted.
        return ["result is nested too deeply"]
    except ValueError:
        return ["result is not JSON"]
    return output_errors(schema, value)


def _rewrite_problems(schema: Mapping[str, Any], before: str, after: str) -> list[str]:
    """Why ``after`` (``before`` rewritten by the output guard) may not stand in for it.

    Empty when ``after`` still matches ``schema`` *and* has the same structure as ``before``
    (same keys, same list lengths, strings still strings): a guard may redact or normalise a
    string value, never add a key or cut the document.
    """
    problems = _output_problems(schema, after)
    if problems:
        return problems
    try:
        same = _same_shape(json.loads(before), json.loads(after))
    except (ValueError, RecursionError):
        return ["result could not be compared after safety processing"]
    return [] if same else ["its structure was changed"]


def _same_shape(before: Any, after: Any) -> bool:
    """Whether two parsed JSON values differ at most in their string contents (iterative)."""
    stack: list[tuple[Any, Any]] = [(before, after)]
    while stack:
        left, right = stack.pop()
        if isinstance(left, dict):
            if not isinstance(right, dict) or left.keys() != right.keys():
                return False
            stack.extend((left[key], right[key]) for key in left)
        elif isinstance(left, list):
            if not isinstance(right, list) or len(left) != len(right):
                return False
            stack.extend(zip(left, right))
        elif isinstance(left, str):
            if not isinstance(right, str):
                return False
        elif type(left) is not type(right) or not (left == right or left != left):
            return False  # (``left != left``: a NaN is the same NaN)
    return True


#: Work budget for shortening one structured result: how many lists may be shortened before it
#: is declared too large. Generous -- each pass empties or shortens a whole list -- but bounded,
#: since the result came from a connected system and its shape is not ours to trust.
_FIT_PASSES = 256
#: How deep into a result lists are looked for. Deeper than any accepted output schema (6), so a
#: declared shape is always fully reachable; the bound only stops a pathological payload.
_FIT_DEPTH = 32


def _fit_json(content: str, limit: int, schema: Mapping[str, Any]) -> tuple[str, dict[str, Any] | None] | None:
    """``content`` with trailing list items dropped until it serializes within ``limit``.

    The largest list (by serialized size) is shortened first -- the rows of a search, not the
    envelope around them -- and a binary search finds how many of its items still fit. A top-level
    object whose schema admits it gets ``"truncated": true``. Returns the text and a summary
    (``truncated``, items ``kept`` and ``total`` across the shortened lists), or ``None`` when the
    result is not JSON or cannot fit even with every list emptied. A result that fits once
    re-serialized compactly is returned whole, with no summary: nothing was dropped.
    """
    try:
        value = json.loads(content)
    except ValueError:
        return None

    def dump(data: Any) -> str:
        return json.dumps(data, ensure_ascii=False)

    whole = dump(value)
    if len(whole) <= limit:
        return whole, None
    if isinstance(value, dict) and _admits_truncated_flag(schema):
        value["truncated"] = True

    kept = total = 0
    for _ in range(_FIT_PASSES):
        text = dump(value)
        if len(text) <= limit:
            return text, {"truncated": True, "kept": kept, "total": total}
        target = _largest_list(value)
        if target is None:
            return None
        items = list(target)
        keep_low, keep_high = 0, len(items) - 1  # at least one item goes, or this pass did nothing
        while keep_low < keep_high:
            middle = (keep_low + keep_high + 1) // 2
            target[:] = items[:middle]
            if len(dump(value)) <= limit:
                keep_low = middle
            else:
                keep_high = middle - 1
        target[:] = items[:keep_low]
        kept += keep_low
        total += len(items)
    return None


def _admits_truncated_flag(schema: Mapping[str, Any]) -> bool:
    declared = (schema.get("properties") or {}).get("truncated")
    if declared is not None:
        types = declared.get("type")
        return types == "boolean" or (isinstance(types, (list, tuple)) and "boolean" in types)
    return schema.get("additionalProperties") is not False


def _largest_list(value: Any) -> list | None:
    """The non-empty list with the longest serialization in ``value`` (``value`` itself included)."""
    best: list | None = None
    best_size = -1
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        node, level = stack.pop()
        if isinstance(node, list):
            if node:
                size = len(json.dumps(node, ensure_ascii=False))
                if size > best_size:
                    best, best_size = node, size
            children = node
        elif isinstance(node, dict):
            children = list(node.values())
        else:
            continue
        if level < _FIT_DEPTH:
            stack.extend((child, level + 1) for child in children if isinstance(child, (list, dict)))
    return best
