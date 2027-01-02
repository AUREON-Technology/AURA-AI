"""Execution engine: runs a plan's steps under budget, with retries and progress events.

Executes the DAG produced by the planning engine. Ready steps -- those whose dependencies have
all succeeded -- run concurrently; the engine loops until the plan is complete, blocked, or out
of budget.

Three properties that make this safe to run unattended:

**Bounded.** Every loop has a wall-clock deadline, a step-execution ceiling, and a generation
budget shared with the rest of the turn. An agent loop without all three is how a runaway task
consumes a day's API quota in ten minutes.

**Idempotent on retry only where safe.** A failed step retries up to ``max_attempts`` -- but a
side-effecting tool that failed *after* acting would be re-run, so retry is refused for
side-effecting steps unless the failure happened before dispatch.

**Progress is observable.** Each transition emits an event, so a long-running plan can be
streamed to the client rather than appearing to hang.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import replace
from typing import Any, AsyncIterator, Callable, Collection, Iterable, Mapping, Sequence

from ..domain.engineer_output import COMMAND_TOOLS, DIFF_TOOLS, run_detail
from ..domain.errors import BudgetExceededError, ExecutionError
from ..domain.failure_kinds import FailureKind
from ..domain.identifiers import ToolCallId
from ..domain.messages import ToolCall
from ..domain.parts import PartFailed
from ..domain.planning import Plan, PlanStep, StepKind, StepStatus
from ..domain.step_values import (
    FOUND_PATHS_KEY, NoValue, command_ending, ending_words, fill_command, one_file, one_line, one_record_value,
    own_text, value_kind,
)
from ..domain.telemetry import tool_outcome
from ..domain.tools import may_taint
from ..domain.web_reads import failure_words
from ..llm.deadline import paused_generation_budget
from ..observability.logging import get_logger
from ..ports.runtime import ToolContext
from .confirmations import NEEDS_CONFIRMATION, ConfirmationGrant, PendingCall
from .recovery import RecoveryPolicy

__all__ = ["ExecutionEngine", "ExecutionOutcome", "StepEvent"]

logger = get_logger("execution")

# Returned as the 4th `_run_step` slot when a kind has no handler. Not a tool report.
#: The tools whose successful steps carry structured output on the live frame.
_OUTPUT_TOOLS = COMMAND_TOOLS | DIFF_TOOLS | {"git_diff"}

_NO_HANDLER = object()

#: What a held step tells the person. The approval card under it says what is asked.
WAITS_FOR_APPROVAL = "It waits for your approval."

# Returned as the 4th `_run_step` slot when a `${step_id.output}` reference in the step's
# arguments could not be resolved against an actually-succeeded step -- the dispatch never
# happened, so this is not a tool report either. See `_resolve_output_tokens`.
_UNRESOLVED_REFERENCE = object()


class _PartReport:
    """The 4th ``_run_step`` slot of a step another agent did not finish: why, in the vocabulary a
    replan reads. Not a tool report either."""

    __slots__ = ("error_kind",)

    def __init__(self, error_kind: str) -> None:
        self.error_kind = error_kind


def _agents_at_once(handler: Any) -> int:
    """How many steps of this handler may run at the same moment when each is another agent's work
    (ADR-090), or 0 for an ordinary handler.

    A handler says so with ``agents_at_once``. It is then called ``handler(step, plan, progress)``,
    where ``await progress({...})`` puts data on the step's live frame; it is asked of the gate like a
    generate step; it is never retried in place, since it may have written files; and it counts as a
    step that taints, because nobody knows beforehand what the agent will read."""
    return int(getattr(handler, "agents_at_once", 0) or 0)

#: Mirrors `planning/engine.py`'s `_STEP_OUTPUT_TOKEN` -- the same token syntax, resolved here
#: against real step results instead of merely being detected at parse time. Kept as a separate
#: compiled pattern (rather than imported) so `execution/` does not import from `planning/`: the
#: two engines are peers in the layering, and the convention itself is documented in both
#: docstrings rather than shared code.
_OUTPUT_TOKEN = re.compile(r"\$\{\s*([A-Za-z0-9_.\-]+)\.output\s*\}")

#: How deep into an array/object argument references are resolved. Real arguments are one or two
#: levels (`operations[].content`); the cap exists only so a pathologically nested value cannot
#: exhaust the stack.
_MAX_RESOLVE_DEPTH = 32


def _within_agent_limit(
    ready: Sequence[PlanStep], agents: Mapping[StepKind, int], in_flight: Iterable[tuple[int, PlanStep]],
) -> list[PlanStep]:
    """``ready`` without the agent steps that would exceed their limit now; they stay ready."""
    if not agents:
        return list(ready)
    room = dict(agents)
    for _, step in in_flight:
        if step.kind in room:
            room[step.kind] -= 1
    out: list[PlanStep] = []
    for step in ready:
        if step.kind in room:
            if room[step.kind] <= 0:
                continue
            room[step.kind] -= 1
        out.append(step)
    return out


def _resolve_output_tokens(
    arguments: Mapping[str, Any], plan: Plan, tool: str | None = None, *,
    problems: list[str] | None = None, paths: set[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Replace every ``${step_id.output}`` token in ``arguments`` with what that step produced.

    This is what stops a dependent step from ever calling its tool with LLM-fabricated content
    standing in for "whatever the earlier step produced": a token that names a step which never
    ran, is not yet SUCCEEDED, or produced no result is left unresolved and reported back, so the
    caller can fail the step instead of dispatching it. Strings are resolved wherever they sit --
    top level, or as a value inside an array or object argument (``write_files.operations``,
    ``github_commit_files.files``) -- because a reference there is just as much a placeholder and
    would otherwise be written into the file verbatim. Numbers, booleans and dictionary keys pass
    through unchanged.

    What a token becomes depends on the argument (``domain/step_values.py``): a path or a branch gets one
    checked name, a command gets it as one quoted word, and neither ever gets raw output. When the earlier
    step has no such value the token stays unresolved and ``problems`` says why. ``paths`` collects the file
    names that came from an earlier step, so a tool can insist that the file is there.
    """
    unresolved: list[str] = []
    by_id = {s.id.value: s for s in plan.steps}

    def done(ref: str) -> PlanStep | None:
        dep = by_id.get(ref)
        return dep if dep is not None and dep.status is StepStatus.SUCCEEDED and dep.result is not None else None

    def source_arguments(dep: PlanStep, seen: frozenset[str]) -> Mapping[str, Any]:
        """The arguments ``dep`` ran with, for the ones that say which file it was about."""
        path = (dep.arguments or {}).get("path")
        if not isinstance(path, str) or not _OUTPUT_TOKEN.search(path):
            return dep.arguments or {}
        return {**dep.arguments, "path": _OUTPUT_TOKEN.sub(
            lambda m: single(m.group(1), one_file, seen | {dep.id.value}), path)}

    def single(ref: str, pick: Callable[..., str], seen: frozenset[str] = frozenset()) -> str:
        dep = done(ref)
        if dep is None or ref in seen:
            raise NoValue(f"step {ref} has no result")
        return pick(ref, dep.tool, source_arguments(dep, seen), dep.result)

    def fill(value: str, argument: str) -> str:
        if not _OUTPUT_TOKEN.search(value):
            return value
        missing = [ref for ref in _OUTPUT_TOKEN.findall(value) if done(ref) is None]
        kind = value_kind(tool, argument)
        if kind == "whole" or missing:
            unresolved.extend(missing)
            return _OUTPUT_TOKEN.sub(
                lambda m: m.group(0) if (dep := done(m.group(1))) is None else dep.result, value)
        try:
            if kind == "command":
                return fill_command(value, _OUTPUT_TOKEN, lambda ref: single(ref, one_line))
            if kind == "text":
                return _OUTPUT_TOKEN.sub(lambda m: own_text(done(m.group(1)).tool, done(m.group(1)).result), value)
            if kind == "record":
                return _OUTPUT_TOKEN.sub(lambda m: one_record_value(argument, m.group(1), done(m.group(1)).result), value)
            filled = _OUTPUT_TOKEN.sub(lambda m: single(m.group(1), one_file if kind == "path" else one_line), value)
        except NoValue as exc:
            unresolved.extend(_OUTPUT_TOKEN.findall(value))
            if problems is not None:
                problems.append(str(exc))
            return value
        if kind == "path" and paths is not None:
            paths.add(filled)
        return filled

    def resolve(value: Any, argument: str, depth: int = 0) -> Any:
        if isinstance(value, str):
            return fill(value, argument)
        # Past the cap a value is left as it is; the schema check scans iteratively and refuses a
        # reference that survives there, so deep nesting cannot smuggle a placeholder through.
        if depth >= _MAX_RESOLVE_DEPTH:
            return value
        if isinstance(value, Mapping):
            return {key: resolve(item, str(key), depth + 1) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item, argument, depth + 1) for item in value]
        if isinstance(value, tuple):
            return tuple(resolve(item, argument, depth + 1) for item in value)
        return value

    resolved = {key: resolve(value, str(key)) for key, value in arguments.items()}
    return resolved, unresolved


def _step_output(step: Any, report: Any, text: str) -> dict[str, Any] | None:
    """The structured output of a successful tool step for the live frame, or ``None`` when the tool
    has none (``blocks`` empty and no file facts). Bounded: each stream is cut to 4 KB."""
    tool = getattr(step, "tool", None) or ""
    if tool not in _OUTPUT_TOOLS:
        return None
    arguments = getattr(report, "arguments", None) or getattr(step, "arguments", None) or {}
    detail = run_detail(tool, arguments, text, ok=True)
    out: dict[str, Any] = {}
    if detail["blocks"]:
        out["blocks"] = detail["blocks"]
    for key in ("path", "added", "removed"):
        if detail[key] is not None:
            out[key] = detail[key]
    return out or None


def _running_output(step: Any) -> dict[str, Any] | None:
    """What a tool step is about to do, for its ``running`` frame: the command it runs or the file it
    writes, so the person sees it before the step ends. Only plain text the model wrote as the
    argument -- never a reference still waiting for another step's output -- and bounded like the
    finished frame (a command to 500 characters)."""
    tool = getattr(step, "tool", None) or ""
    arguments = getattr(step, "arguments", None) or {}
    if not isinstance(arguments, Mapping):
        return None

    def plain(value: Any, limit: int) -> str | None:
        if not isinstance(value, str) or not value.strip() or "${" in value or "{{" in value:
            return None
        return value[:limit]

    if tool in COMMAND_TOOLS:
        command = plain(arguments.get("command"), 500)
        return {"command": command} if command else None
    if tool in ("write_file", "edit_file"):
        path = plain(arguments.get("path"), 1024)
        return {"path": path} if path else None
    if tool == "write_files":
        for op in arguments.get("operations") or ():
            if isinstance(op, Mapping):
                path = plain(op.get("path"), 1024)
                if path:
                    return {"path": path}
    return None


def _tool_frame(step: Any, report: Any = None, *, running: bool = False) -> dict[str, Any]:
    """The ``tool``/``outcome``/``error_kind`` keys of a tool step's frame, or ``{}`` for any other step
    (UX-TL-01). The outcome is read from the registry's own report of the call, never guessed."""
    tool = getattr(step, "tool", None)
    if not tool:
        # Another agent's part has no tool, but how it ended matters: failed, or stopped by the person.
        return {"error_kind": report.error_kind} if isinstance(report, _PartReport) else {}
    if running or report is None:
        return {"tool": tool, "outcome": "running"}
    ok = bool(getattr(report, "ok", False))
    kind = getattr(report, "error_kind", None)
    outcome = tool_outcome(
        ok=ok, allowed=bool(getattr(report, "allowed", True)),
        needs_confirmation=bool(getattr(report, "needs_confirmation", False)), error_kind=kind)
    # A held call is waiting for the person, not broken: it carries no error kind.
    return {"tool": tool, "outcome": outcome,
            "error_kind": kind if outcome in ("failed", "refused") else None}


def _failure_detail(step: PlanStep, text: str, context: Any) -> str:
    """What a failed step's row says. A page that could not be read says so in words: the registry's own
    line ("The 'fetch_url' tool failed: HTTP 403") is for the model."""
    if step.tool == "fetch_url" and "' tool failed: " in text:
        return failure_words(text, (getattr(context, "metadata", None) or {}).get("language"))
    return text[:200]


def _shown_ending(step: PlanStep, report: Any, text: str, context: Any) -> tuple[str, str, dict[str, Any]]:
    """``(status, detail, tool keys)`` a successful step is shown with.

    A command's step is done for the plan whatever the command said: its output is what the next step reads.
    The person is shown how it ended: a search that found nothing did only part of what its row says, and
    one that ended with an error did not do it."""
    frame = _tool_frame(step, report)
    if step.tool not in COMMAND_TOOLS:
        return "succeeded", "", frame
    ending = command_ending(str((step.arguments or {}).get("command") or ""), text)
    if ending == "ok":
        return "succeeded", "", frame
    words = ending_words(ending, text, (getattr(context, "metadata", None) or {}).get("language"))
    if ending == "nothing":
        return "degraded", words, frame
    return "failed", words, {**frame, "outcome": "failed"}


class StepEvent:
    """A plan-progress notification, streamed to the caller."""

    __slots__ = ("step_id", "kind", "status", "description", "detail", "elapsed_ms", "output",
                 "tool", "outcome", "error_kind")

    def __init__(
        self, *, step_id: str, kind: str, status: str, description: str,
        detail: str = "", elapsed_ms: float = 0.0, output: Mapping[str, Any] | None = None,
        tool: str | None = None, outcome: str | None = None, error_kind: str | None = None,
    ) -> None:
        self.step_id = step_id
        self.kind = kind
        self.status = status
        self.description = description
        self.detail = detail
        self.elapsed_ms = elapsed_ms
        #: What a successful Engineer tool did, as data (``domain/engineer_output.py``): ``blocks``
        #: (command / test / diff output) and, for edit tools, ``path``, ``added`` and ``removed``.
        #: ``None`` for every other step, so their frames are unchanged.
        self.output = output
        #: For a tool step only (UX-TL-01): which tool, and what became of the call as one of
        #: ``domain.telemetry.TOOL_OUTCOMES`` (``running`` while in flight). Additive: a frame
        #: for any other step is unchanged, and a client that does not know the keys ignores them.
        self.tool = tool
        self.outcome = outcome
        self.error_kind = error_kind

    def as_dict(self) -> dict[str, Any]:
        frame = {
            "step_id": self.step_id,
            "kind": self.kind,
            "status": self.status,
            "description": self.description,
            "detail": self.detail,
            "elapsed_ms": round(self.elapsed_ms, 2),
        }
        if self.output:
            frame.update(self.output)
        if self.tool:
            frame["tool"] = self.tool
            frame["outcome"] = self.outcome or "running"
            if self.error_kind:
                frame["error_kind"] = self.error_kind
        elif self.error_kind:
            frame["error_kind"] = self.error_kind
        return frame


class ExecutionOutcome:
    __slots__ = ("plan", "results", "tool_reports", "succeeded", "duration_ms", "steps_run",
                 "blocked_reason", "run_id", "pending_calls", "tainted", "failure_messages",
                 "loop", "tools_ms", "replan_ms")

    def __init__(
        self,
        *,
        plan: Plan,
        results: Mapping[str, str],
        tool_reports: Sequence[Any] = (),
        succeeded: bool = False,
        duration_ms: float = 0.0,
        steps_run: int = 0,
        blocked_reason: str | None = None,
        run_id: str | None = None,
        pending_calls: Sequence[PendingCall] = (),
        tainted: bool = False,
        tools_ms: float | None = None,
        replan_ms: float = 0.0,
        failure_messages: Mapping[str, str] | None = None,
    ) -> None:
        self.plan = plan
        self.results = dict(results)
        self.tool_reports = list(tool_reports)
        self.succeeded = succeeded
        self.duration_ms = duration_ms
        self.steps_run = steps_run
        self.blocked_reason = blocked_reason
        #: The durable ``AgentRun`` this outcome belongs to, when the agent loop recorded one
        #: (``execution/agentic_loop.py``); ``None`` otherwise.
        self.run_id = run_id
        #: Each confirm-gated call exactly as it would have been dispatched (resolved arguments),
        #: which is what a confirmation is bound to (``execution/confirmations.py``).
        self.pending_calls = list(pending_calls)
        #: Whether the tool context ended this execution tainted -- an untrusted tool that
        #: already ran taints it, and a resumed turn must start from that, not from clean.
        self.tainted = tainted
        #: Wall-clock milliseconds the engine spent executing, summed over every pass of an agent
        #: loop (``AgenticExecutor`` accumulates it); one pass's ``duration_ms`` otherwise.
        self.tools_ms = float(duration_ms if tools_ms is None else tools_ms)
        #: Milliseconds the agent loop spent generating revised plans.
        self.replan_ms = float(replan_ms)

        #: Each failed step's tool message (cut to 400 characters), by step id. ``PlanStep`` keeps
        #: only the machine-readable ``error_kind``; the message is what a validator said about a
        #: bad argument, and is what a replan needs to fix it (``RecoveryPolicy``, ADR-039).
        self.failure_messages = dict(failure_messages or {})
        #: The agent loop's account of itself (``execution/loop_events.py::LoopReport``): why it
        #: stopped, the states it visited, any stuck verdict, critic findings. ``None`` for an
        #: outcome that did not come through ``AgenticExecutor``.
        self.loop = None

    def summary_for_context(self) -> list[tuple[str, str]]:
        """Step results as ``(label, text)`` pairs for the context engine.

        Only successful steps: feeding a failed step's error text back as context invites the
        model to treat the error message as information about the user's question.
        """
        return [
            (step.tool or step.kind.value, self.results[step.id.value])
            for step in self.plan.steps
            if step.status is StepStatus.SUCCEEDED and step.id.value in self.results
        ]


class ExecutionEngine:
    @property
    def tools(self) -> Any:
        """The registry this engine dispatches to (read by the agent loop to open its journal)."""
        return self._tools

    def __init__(
        self,
        *,
        tools: Any,
        max_parallel: int = 4,
        max_steps_executed: int = 24,
        deadline_s: float = 120.0,
        metrics: Any = None,
        event_bus: Any = None,
        recovery: RecoveryPolicy | None = None,
        sleeper: Callable[[float], Any] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._tools = tools
        #: The clock the router charges the turn's generation budget with, so tool time can be
        #: taken off it (``paused_generation_budget``); real monotonic when not wired.
        self._budget_clock = clock or time.monotonic
        self._max_parallel = max(1, max_parallel)
        self._max_steps = max_steps_executed
        self._deadline_s = deadline_s
        self._metrics = metrics
        self._events = event_bus
        #: ``None`` keeps the original rule (retry any failed read-only step up to its
        #: ``max_attempts``); a policy decides per failure kind (ADR-039, ``recovery.py``).
        self._recovery = recovery
        self._sleep = sleeper or asyncio.sleep

    async def execute(self, plan: Plan, **kwargs: Any) -> ExecutionOutcome:
        """Run one pass (see ``_execute_pass``); its tool-completion audit rows are written
        together when it ends (KAN-51) instead of one awaited write per tool call."""
        batch = getattr(self._tools, "audit_batch", None)
        if batch is None:
            return await self._execute_pass(plan, **kwargs)
        async with batch():
            return await self._execute_pass(plan, **kwargs)

    async def _execute_pass(
        self,
        plan: Plan,
        *,
        context: ToolContext,
        capabilities: Sequence[str] = (),
        confirmations: ConfirmationGrant | None = None,
        handlers: Mapping[StepKind, Callable[[PlanStep], Any]] | None = None,
        on_event: Callable[[StepEvent], Any] | None = None,
        gate: Any = None,
        hold: Callable[[], Any] | None = None,
        deadline_s: float | None = None,
    ) -> ExecutionOutcome:
        """Run the plan to completion, blockage, or budget exhaustion.

        ``gate`` (optional; ``execution/agentic_loop.py``'s ``RunBudgetGate``) is asked
        ``admit(step, spec)`` before each tool step is dispatched and returns ``None`` to let it
        through or a reason string (``"tool_budget_exceeded"``, ``"risk_budget_exceeded"``) to
        refuse it. It only ever *removes* a dispatch: an admitted step still goes through
        ``ToolRegistry.execute`` and its policy exactly as it would without a gate.

        ``confirmations`` is the only way a call reaches the registry as user-confirmed: a
        :class:`~aura_core.execution.confirmations.ConfirmationGrant` for a resumed turn, which
        admits a call only if it is identical to the one the user approved, and only once. There
        is no name- or position-based confirmation (F-04).

        ``hold`` (optional, ADR-059) is awaited before each batch is dispatched -- never during one.
        It returns once the run is not paused, and a true result means "the person sent a new
        instruction": the pass then stops with ``blocked_reason="redirected"`` and nothing further runs.
        ``deadline_s`` overrides the engine's default wall-clock bound for this pass only. The
        agent loop passes the time it has left, so a long Engineer step cannot use up a flat
        default and leave its dependents ``deadline_exceeded`` while the loop still has time.
        """
        started = time.perf_counter()
        deadline = started + (self._deadline_s if deadline_s is None else max(0.0, deadline_s))
        results: dict[str, str] = {}
        tool_reports: list[Any] = []
        pending_calls: list[PendingCall] = []
        failure_messages: dict[str, str] = {}
        # Steps waiting out a retry backoff: step id -> (monotonic time it may relaunch, backoff).
        held: dict[str, tuple[float, float]] = {}
        steps_run = 0
        blocked_reason: str | None = None
        current = plan
        agents = {kind: n for kind, h in (handlers or {}).items() if (n := _agents_at_once(h))}
        # The last thing each agent step reported, so its final frame still says who did it.
        progress: dict[str, dict[str, Any]] = {}

        def _progress(step: PlanStep) -> Callable[[Mapping[str, Any]], Any]:
            async def report(output: Mapping[str, Any]) -> None:
                progress[step.id.value] = dict(output)
                await self._emit(on_event, StepEvent(
                    step_id=step.id.value, kind=str(step.kind), status="running",
                    description=step.description, output=progress[step.id.value],
                ))
            return report

        async def _settle(step: PlanStep, outcome: Any) -> list[PlanStep]:
            """Fold one finished step's outcome into the run state; returns the step updates."""
            nonlocal blocked_reason, steps_run
            updated: list[PlanStep] = []
            steps_run += 1
            if isinstance(outcome, BudgetExceededError):
                blocked_reason = "budget_exceeded"
                updated.append(step.failed("budget_exceeded", 0.0))
                return updated
            if isinstance(outcome, BaseException):
                logger.warning(
                    "step raised",
                    extra={"step": step.id.value, "error": type(outcome).__name__},
                )
                updated.append(step.failed(type(outcome).__name__, 0.0))
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status="failed",
                        description=step.description, detail=type(outcome).__name__,
                    ),
                )
                return updated

            text, ok, elapsed, report = outcome
            if report is _UNRESOLVED_REFERENCE:
                # The step's arguments named an earlier step's output via `${step_id.output}`
                # and it could not be resolved -- the tool was never dispatched. FAILED (not
                # BLOCKED) because this is the step's own argument that is bad, not a
                # dependency that failed; `error_kind="unresolved_reference"` is what item 5's
                # richer replan context and any test asserting "no false success" key off of.
                updated.append(step.failed(FailureKind.UNRESOLVED_REFERENCE, elapsed))
                failure_messages[step.id.value] = text[:400]
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status="failed",
                        description=step.description, detail=text[:200], elapsed_ms=elapsed,
                    ),
                )
                return updated
            if report is _NO_HANDLER:
                # Configuration gap: skip, do not fail or retry, and do not count as a
                # tool report. SKIPPED is terminal and treated as success for the plan.
                updated.append(step.skipped(text))
                if step.kind is StepKind.RESPOND:
                    # The answer is still to come: whoever writes it says this step is done.
                    return updated
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status="skipped",
                        description=step.description, detail=text[:200],
                        elapsed_ms=elapsed,
                    ),
                )
                return updated
            if report is not None and not isinstance(report, _PartReport):
                tool_reports.append(report)
            if report is not None and getattr(report, "needs_confirmation", False):
                # A confirm-gated call is not a failure a replan could work around -- it is
                # the turn correctly stopping to ask the user. Without this branch it falls
                # into the `else` below indistinguishably from a real error: marked FAILED,
                # which (for the agentic loop specifically, `AgenticExecutor`'s
                # `max_plan_iterations > 1` personas like `engineer`) triggers a replan that
                # overwrites this outcome -- silently discarding the very report the kernel
                # needs to surface `needs_confirmation`/`pending_tool_calls` to the caller.
                # BLOCKED plus `blocked_reason="needs_confirmation"` (in `_TERMINAL_BLOCKS`,
                # `agentic_loop.py`) stops the loop here instead, so this outcome -- and the
                # report on it -- is what the kernel actually sees.
                blocked_reason = NEEDS_CONFIRMATION
                if report.arguments is not None and self._is_prepared(step):
                    # The server filled the call in (`ToolSpec.prepare`): the plan that is stored, and
                    # carried on once the person says yes, holds the call they were shown.
                    step = replace(step, arguments=dict(report.arguments))
                updated.append(step.blocked(NEEDS_CONFIRMATION))
                # What the user will be asked to approve, exactly as it would be dispatched:
                # the same resolution `_run_step` just did, against the same plan state.
                resolved, _ = _resolve_output_tokens(step.arguments, current, step.tool)
                pending_calls.append(PendingCall(
                    step_id=step.id.value, call_id=getattr(report, "call_id", None)
                    or f"step_{step.id.value}",
                    tool=step.tool or "", arguments=resolved,
                ))
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status="blocked",
                        # The registry's own words are for the model. They name the tool and the rule,
                        # and the person read them on the screen (Dec 30).
                        description=step.description, detail=WAITS_FOR_APPROVAL, elapsed_ms=elapsed,
                        **_tool_frame(step, report),
                    ),
                )
                return updated
            if ok:
                results[step.id.value] = text
                updated.append(step.succeeded(text, elapsed))
                shown, words, frame = _shown_ending(step, report, text, context)
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status=shown,
                        description=step.description, detail=words, elapsed_ms=elapsed,
                        output=progress.get(step.id.value) or _step_output(step, report, text),
                        **frame,
                    ),
                )
            else:
                # Prefer the tool's own structured `error_kind` (e.g. "unresolved_argument",
                # "policy_denied", "timeout" -- see `domain/failure_kinds.py`) over the
                # truncated human-readable message: this `PlanStep.error_kind` is what
                # `PlanningEngine.replan()`'s context block surfaces to the model
                # ("Failed: ... (unresolved_argument)"), and a structured reason is something
                # a replanned attempt can actually act on, where free text is not.
                error_kind = getattr(report, "error_kind", None) or text[:120]
                failed = step.failed(error_kind, elapsed)
                failure_messages[step.id.value] = text[:400]
                # Retry only when the step can be safely repeated. A side-effecting tool that
                # failed may have already acted, so retrying could duplicate the effect.
                side_effecting = self._is_side_effecting(step) or step.kind in agents
                retry = failed.can_retry and not side_effecting
                delay = 0.0
                if retry and self._recovery is not None:
                    # ADR-039: the failure's kind decides. `max_attempts` stays the ceiling
                    # (`can_retry` above); the policy can only refuse a retry or delay it.
                    decision = self._recovery.decide(
                        error_kind, message=text, attempt=failed.attempts,
                        max_attempts=failed.max_attempts, side_effecting=side_effecting,
                    )
                    retry = decision.retry
                    delay = decision.backoff_s
                if retry:
                    # Back to PENDING so the next loop picks it up; `attempts` is already
                    # incremented, so `can_retry` will stop it at max_attempts.
                    failed = replace(
                        failed, status=StepStatus.PENDING, error_kind=None, finished_at=None
                    )
                    if delay > 0:
                        # Only this step waits out its backoff; the rest of the plan keeps
                        # running, and the scheduler will not relaunch it before this time.
                        held[step.id.value] = (time.perf_counter() + delay, delay)
                updated.append(failed)
                await self._emit(
                    on_event,
                    StepEvent(
                        step_id=step.id.value, kind=str(step.kind), status="failed",
                        description=step.description, detail=_failure_detail(step, text, context),
                        elapsed_ms=elapsed, output=progress.get(step.id.value),
                        **_tool_frame(step, report),
                    ),
                )
                if step.kind in agents and gate is not None:
                    # An agent that stopped because the whole run is at a limit leaves the run nothing
                    # to replan with: say the limit, not that the part failed.
                    # A reason the pass already stopped for (a message from the person) stands.
                    blocked_reason = blocked_reason or getattr(gate, "admit_generation", lambda _s: None)(step)

            return updated

        in_flight: dict[asyncio.Task, tuple[int, PlanStep]] = {}
        launched = 0
        stop = False  # no new launches once set; in-flight steps are still drained and settled

        try:
            while True:
                if not stop:
                    if time.perf_counter() > deadline:
                        blocked_reason = "deadline_exceeded"
                        stop = True
                    elif steps_run + len(in_flight) >= self._max_steps:
                        blocked_reason = "step_budget_exceeded"
                        stop = True

                if not stop and hold is not None and current.ready_steps():
                    # ADR-059: awaited between dispatches, never inside a tool call; steps already
                    # in flight keep running as tasks while the run waits here.
                    paused = hold()
                    if asyncio.iscoroutine(paused):
                        paused = await paused
                    if paused:
                        blocked_reason = "redirected"
                        stop = True

                if not stop:
                    slots = self._max_parallel - len(in_flight)
                    now = time.perf_counter()
                    ready = [
                        s for s in current.ready_steps()
                        if held.get(s.id.value, (0.0, 0.0))[0] <= now
                    ] if slots > 0 else []
                    # A step held for its backoff may be a tainting step that has not run yet:
                    # it counts as in flight for ordering, or a gated step could start before it.
                    candidates = await self._taint_ordered(
                        _within_agent_limit(ready, agents, in_flight.values())[:slots], context,
                        inflight=[
                            *(s for _, s in in_flight.values()),
                            *(s for s in current.steps if s.id.value in held),
                        ],
                        agents=agents,
                    ) if ready else []
                    if candidates:
                        admitted: list[PlanStep] = []
                        for step in candidates:
                            reason = None
                            if gate is not None and step.kind is StepKind.TOOL and step.tool:
                                reason = gate.admit(step, self._tool_spec(step))
                            elif gate is not None and (step.kind is StepKind.GENERATE or step.kind in agents):
                                # Only the token budget applies to a generate step (KAN-194).
                                reason = getattr(gate, "admit_generation", lambda _s: None)(step)
                            if reason is None:
                                admitted.append(step)
                                continue
                            # Refused before dispatch: the registry never sees it, so nothing
                            # acted. BLOCKED (not FAILED) with the budget as the reason, and a
                            # terminal `blocked_reason` so the agent loop stops rather than
                            # replanning into the same wall.
                            blocked_reason = reason
                            stop = True
                            current = current.with_steps([step.blocked(reason)])
                            await self._emit(
                                on_event,
                                StepEvent(
                                    step_id=step.id.value, kind=str(step.kind),
                                    status="blocked", description=step.description,
                                    detail=reason,
                                ),
                            )
                        for step in admitted:
                            held.pop(step.id.value, None)
                        running = [step.started() for step in admitted]
                        current = current.with_steps(running)
                        for step in running:
                            await self._emit(
                                on_event,
                                StepEvent(
                                    step_id=step.id.value, kind=str(step.kind),
                                    status="running", description=step.description,
                                    output=_running_output(step),
                                    **_tool_frame(step, running=True),
                                ),
                            )
                            task = asyncio.ensure_future(
                                self._run_step(
                                    step, context=context, capabilities=capabilities,
                                    confirmations=confirmations,
                                    handlers=handlers or {}, plan=current,
                                    progress=_progress(step),
                                )
                            )
                            in_flight[task] = (launched, step)
                            launched += 1
                    elif not in_flight and not current.is_complete:
                        backing_off = [
                            (held[s.id.value][0], s.id.value, held[s.id.value][1])
                            for s in current.ready_steps() if s.id.value in held
                        ]
                        if backing_off:
                            # Nothing is running and only backed-off steps remain: wait out the
                            # earliest one (never past the deadline). Nothing else runs while
                            # idle, so its backoff is its remaining wait. The entry is cleared
                            # explicitly, so a sleeper that does not advance the clock still
                            # makes progress.
                            _, sid, backoff = min(backing_off)
                            await self._sleep(max(0.0, min(backoff, deadline - time.perf_counter())))
                            held.pop(sid, None)
                            continue
                        # Nothing runnable, nothing running, plan not complete: every remaining
                        # step depends on something that failed. Mark them explicitly rather
                        # than spinning.
                        current = current.mark_blocked_steps()
                        if not current.ready_steps() and not current.is_complete:
                            blocked_reason = "dependencies_failed"
                            break
                        continue

                if not in_flight:
                    break
                if current.is_complete and not in_flight:
                    break

                # Wake as soon as ANY step finishes, so its dependents start now rather than
                # when the slowest step of a batch is done.
                done, _ = await asyncio.wait(in_flight, return_when=asyncio.FIRST_COMPLETED)
                updated_all: list[PlanStep] = []
                for task in sorted(done, key=lambda t: in_flight[t][0]):
                    _, step = in_flight.pop(task)
                    exc = task.exception()
                    outcome = exc if exc is not None else task.result()
                    updated_all.extend(await _settle(step, outcome))
                current = current.with_steps(updated_all)
                if blocked_reason:
                    stop = True
                if stop and not in_flight:
                    break
                if not stop and current.is_complete and not in_flight:
                    break
        finally:
            for task in in_flight:
                task.cancel()
            if in_flight:
                await asyncio.gather(*in_flight, return_exceptions=True)

        duration = (time.perf_counter() - started) * 1000.0
        return ExecutionOutcome(
            plan=current,
            results=results,
            tool_reports=tool_reports,
            succeeded=current.succeeded,
            duration_ms=duration,
            steps_run=steps_run,
            blocked_reason=blocked_reason,
            pending_calls=pending_calls,
            tainted=bool(getattr(context, "tainted", False)),
            failure_messages=failure_messages,
        )

    def spec_for(self, tool: str) -> Any:
        """The registered spec for a tool name, or ``None``. Public so the agent loop's critic
        can ask the same registry the executor dispatches through."""
        try:
            return self._tools.spec(tool)
        except Exception:
            return None

    def _tool_spec(self, step: PlanStep) -> Any:
        if step.kind is not StepKind.TOOL or not step.tool:
            return None
        try:
            return self._tools.spec(step.tool)
        except Exception:
            # Unknown tool: the registry refuses it at dispatch; it neither taints nor is gated.
            return None

    async def _taint_ordered(
        self, batch: Sequence[PlanStep], context: ToolContext,
        inflight: Sequence[PlanStep] = (), agents: Collection[StepKind] = (),
    ) -> Sequence[PlanStep]:
        """Keep a taint-gated step out of a batch that contains a tainting step.

        The registry taints the shared context when an ``untrusted_content`` tool *returns*. A
        side-effecting step dispatched concurrently in the same batch runs its policy check
        before that, against a still-clean context, and auto-approves -- so whether a step in a
        turn with untrusted content in scope needed confirmation depended on scheduling, not on
        policy (the residual gap the architecture audit recorded). Deferring the gated step to
        the next iteration makes its policy check observe the taint, which is the same answer a
        sequential run of the plan gives.

        Only the mix is split: a batch with no tainting step, or no step the taint rule can gate
        (side-effecting and not ``workspace_local``), runs exactly as before. If every step in
        the batch is gated and at least one is tainting (e.g. two MCP tools), the first tainting
        step runs alone.
        """
        if context.tainted:
            return batch
        # A `workspace_local` side effect is gated too when it would run on the person's own
        # computer, as policy rules (`tools/policy.py`, host-routed in a tainted context). Without
        # this, such a write could start beside a tainting step and pass against a still-clean
        # context (audit 2026-12-08, ENG-B07). Asked of the registry once per batch.
        ask = getattr(self._tools, "runs_on_user_machine", None)
        on_machine = bool(await ask(context)) if ask is not None else False

        def taint_gated(spec: Any) -> bool:
            return spec is not None and spec.side_effecting and (
                not spec.workspace_local or on_machine
            )

        if inflight:
            # Rolling scheduler: a tainting step already running will taint the context when it
            # returns, so a taint-gated step must not start until it has (same rule as a batch).
            running_tainting = any(
                s.kind in agents or ((spec := self._tool_spec(s)) is not None and may_taint(spec))
                for s in inflight
            )
            if running_tainting:
                return [step for step in batch if not taint_gated(self._tool_spec(step))]
        if len(batch) < 2:
            return batch
        specs = [self._tool_spec(step) for step in batch]
        tainting = [
            i for i, spec in enumerate(specs)
            if batch[i].kind in agents or (spec is not None and may_taint(spec))
        ]
        if not tainting:
            return batch
        gated = {i for i, spec in enumerate(specs) if taint_gated(spec)}
        if not gated:
            return batch
        ungated = [step for i, step in enumerate(batch) if i not in gated]
        if ungated:
            return ungated
        return [batch[tainting[0]]]

    def _is_prepared(self, step: PlanStep) -> bool:
        """Whether the tool of ``step`` fills its own call in before the person is asked."""
        try:
            return self._tools.spec(step.tool).prepare is not None
        except Exception:  # noqa: BLE001 -- a double without specs, or a tool that is gone
            return False

    def _is_side_effecting(self, step: PlanStep) -> bool:
        if step.kind is not StepKind.TOOL or not step.tool:
            return False
        try:
            return self._tools.spec(step.tool).side_effecting
        except Exception:
            # Unknown tool: assume the worst and do not retry.
            return True

    async def _run_step(
        self,
        step: PlanStep,
        *,
        context: ToolContext,
        capabilities: Sequence[str],
        confirmations: ConfirmationGrant | None,
        handlers: Mapping[StepKind, Callable[[PlanStep], Any]],
        plan: Plan,
        progress: Callable[[Mapping[str, Any]], Any] | None = None,
    ) -> tuple[str, bool, float, Any]:
        started = time.perf_counter()

        if step.kind is StepKind.TOOL and step.tool:
            problems: list[str] = []
            found: set[str] = set()
            arguments, unresolved = _resolve_output_tokens(
                step.arguments, plan, step.tool, problems=problems, paths=found)
            if unresolved:
                return (
                    "; ".join(dict.fromkeys(problems)) or
                    f"could not resolve reference(s) to an earlier step's output: "
                    f"{', '.join(sorted(set(unresolved)))}",
                    False,
                    (time.perf_counter() - started) * 1000.0,
                    _UNRESOLVED_REFERENCE,
                )
            if found:
                context.metadata[FOUND_PATHS_KEY] = {*context.metadata.get(FOUND_PATHS_KEY, ()), *found}
            call_id = f"step_{step.id.value}"
            call = ToolCall(
                id=ToolCallId(call_id),
                name=step.tool,
                arguments=arguments,
            )
            # Confirmed only by a grant for this exact call: same call id, same tool, same
            # resolved arguments as the user approved, consumed on first use. A different call
            # -- a re-planned target, changed arguments, a second dispatch -- is held again.
            confirmed = confirmations is not None and confirmations.admits(
                call_id, step.tool, arguments
            )
            # ADR-085 "approve the plan": a step of the plan the person approved whose arguments were filled
            # in from an earlier step's output runs as part of that plan, not as a fresh question -- still
            # through every always-asks check, which a plan approval never waives.
            plan_permitted = bool(
                not confirmed and confirmations is not None
                and (getattr(context, "metadata", None) or {}).get("permission_mode") == "plan"
                and getattr(confirmations, "plan_permits", None) is not None
                and confirmations.plan_permits(call_id, step.tool)
            )
            # The turn's generation budget bounds *model* time: a 40 s tool must not leave the
            # answer generation with nothing. Overlapping tools share one pause.
            with paused_generation_budget(self._budget_clock):
                result, report = await self._tools.execute(
                    call,
                    context,
                    capabilities=capabilities,
                    confirmed=confirmed,
                    **({"plan_permitted": True} if plan_permitted else {}),
                )
            return result.content, result.ok, (time.perf_counter() - started) * 1000.0, report

        handler = handlers.get(step.kind)
        if handler is None:
            # A step kind with no handler is a configuration gap, not a user-visible failure --
            # skip it with an explanation rather than failing the whole plan.
            return (
                f"No handler is configured for {step.kind} steps.",
                True,
                (time.perf_counter() - started) * 1000.0,
                _NO_HANDLER,
            )

        try:
            # The file author reads what earlier steps found (ADR-089), so it is given the plan so far.
            if _agents_at_once(handler):
                output = handler(step, plan, progress)
            else:
                output = handler(step, plan) if getattr(handler, "takes_plan", False) else handler(step)
            if asyncio.iscoroutine(output):
                output = await output
            return str(output), True, (time.perf_counter() - started) * 1000.0, None
        except BudgetExceededError:
            raise
        except PartFailed as exc:
            return exc.message, False, (time.perf_counter() - started) * 1000.0, _PartReport(exc.reason)
        except Exception as exc:
            raise ExecutionError(
                f"step {step.id.value} failed: {type(exc).__name__}",
                details={"step": step.id.value, "kind": str(step.kind)},
                cause=exc,
            ) from exc

    async def stream(
        self,
        plan: Plan,
        *,
        context: ToolContext,
        capabilities: Sequence[str] = (),
        confirmations: ConfirmationGrant | None = None,
        handlers: Mapping[StepKind, Callable[[PlanStep], Any]] | None = None,
        gate: Any = None,
        hold: Callable[[], Any] | None = None,
        deadline_s: float | None = None,
    ) -> AsyncIterator[StepEvent | ExecutionOutcome]:
        """Execute while yielding progress, then yield the final outcome.

        A bounded queue bridges the callback-style event emission to an async iterator: the
        alternative -- buffering every event until completion -- defeats the purpose, since the
        point is to show progress during a long plan.
        """
        queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        sentinel = object()

        async def emit(event: StepEvent) -> None:
            await queue.put(event)

        async def run() -> None:
            try:
                outcome = await self.execute(
                    plan,
                    context=context,
                    capabilities=capabilities,
                    confirmations=confirmations,
                    handlers=handlers,
                    on_event=emit,
                    gate=gate,
                    hold=hold,
                    deadline_s=deadline_s,
                )
                await queue.put(outcome)
            finally:
                await queue.put(sentinel)

        task = asyncio.create_task(run())
        try:
            while True:
                item = await queue.get()
                if item is sentinel:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _emit(self, on_event: Callable[[StepEvent], Any] | None, event: StepEvent) -> None:
        if on_event is None:
            return
        try:
            result = on_event(event)
            if asyncio.iscoroutine(result):
                await result
        except Exception:  # pragma: no cover - defensive
            logger.debug("step event handler failed", exc_info=True)
