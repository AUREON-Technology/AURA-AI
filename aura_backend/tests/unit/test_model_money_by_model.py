"""Tokens and money are counted under the model that used them (system care plan, 2027-01-01).

A turn Claude planned and Groq answered used to book the whole turn under Groq: in 14 days the counter
showed $0.61 for Groq where its own calls came to $0.30.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import CorrelationId, TurnId
from aura_core.domain.llm import (
    CompletionRequest, GenerationTiming, ProviderCapabilities, TokenUsage, WorkloadHint,
)
from aura_core.domain.messages import Conversation, Message
from aura_core.domain.telemetry import TurnTelemetry
from aura_core.llm.providers.echo import EchoProvider
from aura_core.llm.router import ProviderRouter
from aura_core.observability.metrics import PROMETHEUS_AVAILABLE, Metrics

pytestmark = pytest.mark.skipif(not PROMETHEUS_AVAILABLE, reason="prometheus_client not installed")


def _cost(metrics: Metrics, provider: str) -> float:
    return metrics.registry.get_sample_value(
        "aura_llm_cost_usd_total", {"provider": provider, "model": f"{provider}-m"}) or 0.0


def _tokens(metrics: Metrics, provider: str, direction: str) -> float:
    return metrics.registry.get_sample_value(
        "aura_llm_tokens_total",
        {"provider": provider, "model": f"{provider}-m", "direction": direction}) or 0.0


def _provider(name: str, price: float) -> EchoProvider:
    return EchoProvider(name=name, model=f"{name}-m", capabilities=ProviderCapabilities(
        model_id=f"{name}-m", context_window=8192, max_output_tokens=512,
        cost_per_1k_input_usd=price, cost_per_1k_output_usd=price * 5))


def _request() -> CompletionRequest:
    return CompletionRequest(conversation=Conversation.of([Message.user("hello there, how are you?")]))


async def test_each_model_is_charged_for_its_own_generations() -> None:
    metrics = Metrics(enabled=True)
    planner = ProviderRouter([_provider("claude", 0.004)], metrics=metrics)
    answerer = ProviderRouter([_provider("groq", 0.0003)], metrics=metrics)

    planned = await planner.complete(_request())
    usage = None
    async for chunk in answerer.stream(_request()):
        usage = chunk.usage or usage

    assert _cost(metrics, "claude") == pytest.approx(planned.cost_usd)
    assert _cost(metrics, "claude") > 0
    assert _tokens(metrics, "claude", "input") == planned.usage.prompt_tokens
    assert _cost(metrics, "groq") == pytest.approx(usage.cost_usd(0.0003, 0.0015))
    assert _tokens(metrics, "groq", "output") == usage.completion_tokens


def test_a_turns_total_is_not_booked_again_under_the_answering_model() -> None:
    metrics = Metrics(enabled=True)
    metrics.observe_turn(TurnTelemetry(
        correlation_id=CorrelationId("c"), turn_id=TurnId("t"), provider="groq", model="groq-m", prompt_tokens=900, completion_tokens=90,
        cost_usd=0.2))
    assert _cost(metrics, "groq") == 0.0
    assert _tokens(metrics, "groq", "input") == 0.0


def _timing(**changes) -> GenerationTiming:
    return GenerationTiming(**{**dict(
        provider="claude", model="claude-m", pool="reasoning", priority=2, outcome="cancelled",
        streamed=True, queue_wait_ms=0.0, service_ms=10.0, prompt_tokens=100, completion_tokens=5,
        cost_usd=0.01), **changes})


def test_a_stream_its_reader_left_still_counts() -> None:
    metrics = Metrics(enabled=True)
    metrics.observe_generation(_timing())
    assert _cost(metrics, "claude") == pytest.approx(0.01)
    assert _tokens(metrics, "claude", "input") == 100


def test_what_the_provider_billed_wins_over_the_list_price() -> None:
    router = ProviderRouter([_provider("claude", 0.004)])
    timing = router._timing("claude", WorkloadHint(), outcome="success", streamed=False, queue_wait_ms=0.0,
                            service_ms=1.0,
                            usage=TokenUsage(prompt_tokens=1000, completion_tokens=0, billed_usd=0.0002))
    assert timing.cost_usd == pytest.approx(0.0002)
