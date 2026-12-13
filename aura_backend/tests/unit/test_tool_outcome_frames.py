"""UX-TL-01 (owner decision R16): a tool chip says what became of the call, in four states.

Backend half: the execution engine's step frames carry ``tool`` and ``outcome`` (``running``, then one of
``done``, ``failed``, ``refused``, ``awaiting_approval``), read from the registry's own report. The
frames are additive: a step that is not a tool call has none of the new keys. Real engine, real
registry and policy, real tools that succeed, fail, are refused and are held.
"""

from __future__ import annotations

import pytest

from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.domain.telemetry import TOOL_OUTCOMES, ToolTelemetry, tool_outcome
from aura_core.domain.tools import ToolSensitivity
from aura_core.execution import ExecutionEngine
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry


@tool("reads", "ok", sensitivity=ToolSensitivity.PUBLIC)
async def reads() -> str:
    return "fine"


@tool("breaks", "fails", sensitivity=ToolSensitivity.PUBLIC)
async def breaks() -> str:
    raise ToolExecutionError("disk exploded", tool="breaks")


@tool("gated", "needs a grant nobody has", sensitivity=ToolSensitivity.PUBLIC, required_capability="special")
async def gated() -> str:
    return "never"


@tool("writes", "changes state", sensitivity=ToolSensitivity.PERSONAL, side_effecting=True)
async def writes() -> str:
    return "written"


def registry() -> ToolRegistry:
    r = ToolRegistry(policy=ToolPolicy())
    for t in (reads, breaks, gated, writes):
        r.register(t)
    return r


def plan(*steps: PlanStep) -> Plan:
    return Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)


def step(name: str, tool_name: str | None = None, kind: StepKind = StepKind.TOOL) -> PlanStep:
    return PlanStep(id=StepId(name), kind=kind, tool=tool_name, description=name, arguments={}, max_attempts=1)


async def frames_for(tool_name: str, *, tainted: bool = False) -> list[dict]:
    frames: list[dict] = []

    async def on_event(event) -> None:
        frames.append(event.as_dict())

    context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0, tainted=tainted)
    await ExecutionEngine(tools=registry()).execute(
        plan(step("s1", tool_name)), context=context, capabilities=(), on_event=on_event)
    return frames


@pytest.mark.parametrize("tool_name, tainted, expected, kind", [
    ("reads", False, "done", None),
    ("breaks", False, "failed", "tool_execution_error"),
    ("gated", False, "refused", "policy_denied"),
    ("writes", True, "awaiting_approval", None),  # a side effect in a tainted turn is held
])
async def test_each_of_the_four_states_reaches_the_frame(tool_name, tainted, expected, kind) -> None:
    frames = await frames_for(tool_name, tainted=tainted)
    assert frames[0]["status"] == "running" and frames[0]["tool"] == tool_name
    assert frames[0]["outcome"] == "running"
    last = frames[-1]
    assert last["tool"] == tool_name and last["outcome"] == expected, last
    assert expected in TOOL_OUTCOMES
    if kind:
        assert last["error_kind"] == kind
    else:
        assert "error_kind" not in last


async def test_a_step_that_is_not_a_tool_call_has_none_of_the_new_keys() -> None:
    frames: list[dict] = []

    async def on_event(event) -> None:
        frames.append(event.as_dict())

    context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0)
    handler_plan = plan(step("s1", None, StepKind.RESPOND))
    await ExecutionEngine(tools=registry()).execute(
        handler_plan, context=context, capabilities=(), on_event=on_event)
    for frame in frames:
        assert not {"tool", "outcome", "error_kind"} & set(frame), frame


def test_the_outcome_rule_is_total_and_held_wins() -> None:
    assert tool_outcome(ok=True) == "done"
    assert tool_outcome(ok=False) == "failed"
    assert tool_outcome(ok=False, allowed=False) == "refused"
    assert tool_outcome(ok=False, error_kind="validation_error") == "refused"
    assert tool_outcome(ok=False, needs_confirmation=True) == "awaiting_approval"
    assert tool_outcome(ok=False, allowed=False, needs_confirmation=True) == "awaiting_approval"
    assert tool_outcome(ok=False, error_kind="confirmation_required") == "awaiting_approval"


def test_turn_telemetry_exposes_the_same_outcome_for_the_non_stream_response() -> None:
    held = ToolTelemetry(name="delete_task", ok=False, duration_ms=0.0, needs_confirmation=True)
    refused = ToolTelemetry(name="query_telemetry", ok=False, duration_ms=0.0, allowed=False)
    assert (held.outcome, refused.outcome) == ("awaiting_approval", "refused")
