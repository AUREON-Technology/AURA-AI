"""A provider's daily dollar cap over everything AURA uses it for (``llm/spend.py``).

Owner decision 2026-12-24: OpenRouter at most $2 and Claude at most $3 a day, "in all usage". So the cap
is checked on every request the router sends, coding work included, and counted once for every process.

Echo providers, a ``FrozenClock`` and the in-memory cache; nothing is mocked and nothing is sent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import ProviderConfig
from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.errors import AllProvidersFailedError, ProviderError
from aura_core.domain.llm import (
    DataClassification,
    RoutingPolicy,
    SamplingParams,
    TokenUsage,
    WorkloadClass,
    WorkloadHint,
)
from aura_core.llm import DailySpend, InMemoryCache, ProviderRouter, TurnBudget
from aura_core.llm.providers.claude import ClaudeProvider, THINKING_HEADROOM_TOKENS
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn
from aura_core.llm.providers.openai_compatible import OpenAICompatibleProvider
from aura_core.llm.workload import workload_scope

CODING = WorkloadHint(workload=WorkloadClass.ENGINEER)
_START_DAY_S = 86_400


def _caps(name: str, **overrides) -> ProviderCapabilities:
    base = dict(
        model_id=name, context_window=8192, max_output_tokens=100, quality_tier=2,
        third_party=True, cost_per_1k_input_usd=0.001, cost_per_1k_output_usd=0.001,
    )
    base.update(overrides)
    return ProviderCapabilities(**base)


def _provider(name: str, **overrides) -> EchoProvider:
    return EchoProvider(name=name, capabilities=_caps(name, **overrides))


def _bed(cap: float, *others, clock=None, store=None, processes=1, **caps):
    clock = clock or FrozenClock()
    provider = _provider("coder", quality_tier=3, **caps)
    spend = DailySpend(
        {"coder": cap}, wall=lambda: clock.now().timestamp(), store=store, processes=processes,
    )
    router = ProviderRouter(
        [provider, *others], default_policy=RoutingPolicy.QUALITY_FIRST, clock=clock.monotonic,
        spend=spend,
    )
    return SimpleNamespace(clock=clock, provider=provider, spend=spend, router=router)


def _request(level=DataClassification.INTERNAL) -> CompletionRequest:
    """About 1,000 tokens in and at most 100 out: a tenth of a cent."""
    return CompletionRequest(
        conversation=Conversation.of([Message.user("word" * 900)]),
        sampling=SamplingParams(temperature=0.0, max_output_tokens=100),
        data_classification=level,
    )


async def _until_refused(bed, limit=100, *, stream=False, budget=True) -> int:
    for served in range(limit):
        bed.provider._script[:] = [ScriptedTurn(text="word" * 95)]
        bed.provider._cursor = 0
        kwargs = {"budget": TurnBudget()} if budget else {}
        try:
            with workload_scope(CODING):
                if stream:
                    async for _ in bed.router.stream(_request(), **kwargs):
                        pass
                else:
                    await bed.router.complete(_request(), **kwargs)
        except AllProvidersFailedError:
            return served
        await bed.spend.flush()
        bed.clock.advance(2)
    return limit


class TestTheCap:
    @pytest.mark.parametrize("stream", [False, True])
    async def test_coding_work_stops_at_the_cap(self, stream) -> None:
        bed = _bed(0.01)
        served = await _until_refused(bed, stream=stream)
        assert 5 <= served <= 10
        assert bed.spend.snapshot()["providers"]["coder"]["spent_today_usd"] <= 0.01

    async def test_a_helper_call_counts_too(self) -> None:
        """No explicit budget: a planner, a summary, a background job."""
        assert 5 <= await _until_refused(_bed(0.01), budget=False) <= 10

    async def test_the_next_provider_allowed_takes_over(self) -> None:
        other = _provider("other", quality_tier=1)
        bed = _bed(0.003, other)
        assert await _until_refused(bed, 12) == 12
        assert bed.provider.call_count and other.call_count

    async def test_a_provider_that_may_not_see_private_code_does_not_take_over(self) -> None:
        other = _provider("other", max_data_classification=DataClassification.INTERNAL)
        bed = _bed(0.0001, other)
        with workload_scope(CODING), pytest.raises(AllProvidersFailedError) as excinfo:
            await bed.router.complete(_request(DataClassification.SENSITIVE), budget=TurnBudget())
        assert not other.calls
        assert excinfo.value.details["reason"] == "limit_reached"
        assert excinfo.value.details["retry_after"] <= _START_DAY_S + 1

    async def test_it_starts_again_at_midnight_utc(self) -> None:
        bed = _bed(0.004)
        await _until_refused(bed)
        bed.clock.advance(_START_DAY_S)
        assert await _until_refused(bed) > 0

    async def test_no_cap_changes_nothing(self) -> None:
        bed = _bed(0.0)
        assert await _until_refused(bed, 15) == 15
        assert bed.spend.snapshot()["providers"] == {}

    async def test_a_refused_request_costs_nothing(self) -> None:
        bed = _bed(1.0)
        error = ProviderError("429", provider="coder", details={"status": 429}, retryable=True)
        bed.provider.queue(ScriptedTurn(raise_error=error))
        with pytest.raises(AllProvidersFailedError):
            await bed.router.complete(_request())
        assert bed.spend.snapshot()["providers"]["coder"]["spent_today_usd"] == 0

    @pytest.mark.parametrize("usd", [0.0, 1.0])
    async def test_a_cap_with_no_usable_price_refuses(self, usd) -> None:
        """1.0 per 1,000 tokens is $1,000 per million: a per-million price in the wrong unit."""
        bed = _bed(5.0, cost_per_1k_input_usd=usd, cost_per_1k_output_usd=usd)
        with pytest.raises(AllProvidersFailedError):
            await bed.router.complete(_request())
        assert not bed.provider.calls
        assert "coder" in bed.spend.problems


class TestSharedByEveryProcess:
    async def test_the_gateway_and_a_worker_share_one_cap(self) -> None:
        store, clock = InMemoryCache(), FrozenClock()
        gateway, worker = (_bed(0.01, clock=clock, store=store) for _ in range(2))
        total = await _until_refused(gateway, 3)
        total += await _until_refused(worker)
        total += await _until_refused(gateway)
        assert 5 <= total <= 10
        await worker.spend.refresh()
        assert worker.spend.snapshot()["providers"]["coder"]["spent_today_usd"] <= 0.01

    async def test_an_unreachable_store_leaves_each_process_its_part(self) -> None:
        class _Down(InMemoryCache):
            async def incr(self, *args, **kwargs):
                raise ConnectionError("down")

        assert 1 <= await _until_refused(_bed(0.01, store=_Down(), processes=2)) <= 5

    async def test_spending_while_the_store_was_down_is_added_when_it_returns(self) -> None:
        store = InMemoryCache()
        real, store.incr = store.incr, None
        clock = FrozenClock()
        spend = DailySpend({"coder": 1.0}, wall=lambda: clock.now().timestamp(), store=store)
        spend.bind({"coder": _caps("coder")})
        spend.settle(await spend.reserve("coder", 0.3), 0.2)
        store.incr = real
        spend.settle(await spend.reserve("coder", 0.1), 0.1)
        await spend.flush()
        other = DailySpend({"coder": 1.0}, wall=lambda: clock.now().timestamp(), store=store)
        await other.refresh()
        assert other.share_used("coder") == pytest.approx(0.3)


class TestWhatACallReallyCost:
    def test_a_charge_the_provider_reports_is_used(self) -> None:
        usage = OpenAICompatibleProvider._usage(
            {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.0042}
        )
        assert usage.billed_usd == 0.0042
        assert OpenAICompatibleProvider._usage({"prompt_tokens": 1, "cost": 0}).billed_usd is None

    async def test_the_reported_charge_is_what_counts(self) -> None:
        bed = _bed(1.0)

        async def complete(request, _real=bed.provider.complete):
            from dataclasses import replace

            return replace(await _real(request), usage=TokenUsage(1000, 100, billed_usd=0.25))

        bed.provider.complete = complete
        await bed.router.complete(_request())
        assert bed.spend.share_used("coder") == pytest.approx(0.25)

    def test_cached_input_is_priced_as_cached(self) -> None:
        provider = self._claude()
        message = SimpleNamespace(content=[], stop_reason="end_turn", usage=SimpleNamespace(
            input_tokens=1_000, cache_read_input_tokens=100_000, cache_creation_input_tokens=10_000,
            output_tokens=1_000,
        ))
        _, _, usage, _ = provider._parse(message)
        assert usage.prompt_tokens == 111_000
        # $4 and $20 per million: 0.004 fresh + 0.04 read + 0.05 written + 0.02 out.
        assert usage.billed_usd == pytest.approx(0.114)

    def test_a_declined_request_counts_both_attempts(self) -> None:
        """The top-level counts leave the declined attempt out, but it is billed too."""
        def attempt(kind, output):
            return SimpleNamespace(type=kind, input_tokens=1_000, cache_read_input_tokens=0,
                                   cache_creation_input_tokens=0, output_tokens=output)

        final = attempt("fallback_message", 200)
        final.iterations = [attempt("message", 100), attempt("fallback_message", 200)]
        message = SimpleNamespace(content=[], stop_reason="end_turn", usage=final)
        _, _, usage, _ = self._claude()._parse(message)
        assert usage.total_tokens == 1_200
        # $4/$20 per million declined, then $5/$25 for the model that answered.
        assert usage.billed_usd == pytest.approx(0.006 + 0.010)

    def test_the_estimate_covers_thinking(self) -> None:
        most = self._claude().most_it_can_cost_usd(_request(), 1_000)
        assert most == pytest.approx((1_000 * 0.004 + (100 + THINKING_HEADROOM_TOKENS) * 0.02) / 1000)

    @staticmethod
    def _claude() -> ClaudeProvider:
        return ClaudeProvider(
            name="coder", model="m", api_key="x",
            capabilities=_caps("coder", context_window=200_000, max_output_tokens=32_000,
                               cost_per_1k_input_usd=0.004, cost_per_1k_output_usd=0.02),
        )


def test_the_setting(monkeypatch) -> None:
    monkeypatch.setenv("AURA_PROVIDER_CODER_KIND", "echo")
    assert ProviderConfig.from_env("coder").daily_usd == 0.0
    monkeypatch.setenv("AURA_PROVIDER_CODER_DAILY_USD", "3")
    assert ProviderConfig.from_env("coder").daily_usd == 3.0


class TestAModelThatStandsIn:
    """A coding turn is told when another model does the work only because the usual one is at its limit
    (Dec 31): the person can then wait for the usual one."""

    async def _served(self, bed, *, stream: bool) -> TurnBudget:
        budget = TurnBudget()
        with workload_scope(CODING):
            if stream:
                async for _ in bed.router.stream(_request(), budget=budget):
                    pass
            else:
                await bed.router.complete(_request(), budget=budget)
        return budget

    @pytest.mark.parametrize("stream", [False, True])
    async def test_it_is_said_with_the_time_the_usual_one_is_free(self, stream) -> None:
        bed = _bed(0.0001, _provider("small", quality_tier=1))
        bed.router._quota._wall = lambda: bed.clock.now().timestamp()
        budget = await self._served(bed, stream=stream)
        assert budget.served_by == "small"
        assert budget.stand_in["reason"] == "daily_budget"
        assert budget.stand_in["retry_at"].endswith("T00:00:00+00:00")

    @pytest.mark.parametrize("stream", [False, True])
    async def test_nothing_is_said_while_the_usual_one_answers(self, stream) -> None:
        budget = await self._served(_bed(3.0, _provider("small", quality_tier=1)), stream=stream)
        assert budget.served_by == "coder" and budget.stand_in is None

    async def test_a_limit_of_a_weaker_model_is_not_the_reason(self) -> None:
        bed = _bed(0.0001, _provider("better", quality_tier=3, cost_per_1k_input_usd=0.0))
        budget = await self._served(bed, stream=False)
        assert budget.served_by == "better" and budget.stand_in is None
