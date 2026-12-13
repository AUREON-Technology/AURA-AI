"""NFR-TL-01 / TL-002: a tool call is counted once, and a call held for confirmation is not an error.

Before, ``ToolRegistry._observe`` counted each call and ``Metrics.observe_turn`` counted it again from
the turn's telemetry, so every series read double and a held call (``ok=False, allowed=True``) was
filed under ``error``. Real metrics (``Metrics(enabled=True)``), the real registry and kernel.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import CorrelationId, ToolCallId, TurnId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.telemetry import ToolTelemetry, TurnTelemetry
from aura_core.observability.metrics import PROMETHEUS_AVAILABLE, Metrics
from aura_core.ports.runtime import ToolContext

pytestmark = pytest.mark.skipif(not PROMETHEUS_AVAILABLE, reason="prometheus_client is not installed")


def sample(metrics: Metrics, tool: str, outcome: str) -> float:
    return metrics.registry.get_sample_value(
        "aura_tool_calls_total", {"tool": tool, "outcome": outcome}) or 0.0


def ctx(**kw) -> ToolContext:
    return ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0, **kw)


@pytest.fixture
def wired(container):
    metrics = Metrics(enabled=True)
    container.metrics = metrics
    container.tools._metrics = metrics
    container.kernel._metrics = metrics
    return container, metrics


async def run(container, name: str, arguments: dict, context: ToolContext):
    return await container.tools.execute(
        ToolCall(id=ToolCallId.new(), name=name, arguments=arguments), context)


def turn_record(*tools: ToolTelemetry) -> TurnTelemetry:
    return TurnTelemetry(correlation_id=CorrelationId.new(), turn_id=TurnId.new(), tools=tuple(tools))


async def test_one_calculator_call_in_one_turn_counts_once(wired) -> None:
    container, metrics = wired
    result, _ = await run(container, "calculator", {"expression": "2+2"}, ctx())
    assert result.ok
    # The turn then reports its telemetry, exactly as the kernel does after every turn.
    metrics.observe_turn(turn_record(ToolTelemetry(name="calculator", ok=True, duration_ms=3.0)))
    assert sample(metrics, "calculator", "ok") == 1.0


async def test_a_held_call_has_its_own_outcome_and_adds_no_error(wired) -> None:
    container, metrics = wired
    _, report = await run(container, "create_task", {"title": "x"}, ctx(tainted=True))
    assert report.needs_confirmation
    metrics.observe_turn(turn_record(
        ToolTelemetry(name="create_task", ok=False, duration_ms=0.0, allowed=True)))  # a held call's shape
    assert sample(metrics, "create_task", "needs_confirmation") == 1.0
    assert sample(metrics, "create_task", "error") == 0.0


async def test_a_denied_call_counts_once_as_denied(wired) -> None:
    container, metrics = wired
    context = ctx(allowed_tools=frozenset({"current_datetime"}))
    result, _ = await run(container, "calculator", {"expression": "1+1"}, context)
    assert not result.ok
    metrics.observe_turn(turn_record(
        ToolTelemetry(name="calculator", ok=False, duration_ms=0.0, allowed=False)))
    assert sample(metrics, "calculator", "denied") == 1.0
