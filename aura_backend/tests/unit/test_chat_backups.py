"""Chat backups: who answers a chat when the main provider cannot (``llm/backups.py``).

Owner decision 2026-12-24. The day the main provider's request limit ran out, every chat failed
although two other providers were configured: both were fenced to coding work. These tests hold the
rules that let them stand in without opening them to anything else:

* the order is main, then the paid backups sharing their cost, then AURA's own small model;
* only a person's chat, and only the answer, reaches a backup, and never private content;
* a paid one needs a daily cap, and the caps set how chats divide between them (the caps themselves,
  over all of a provider's work, are in ``test_daily_spend.py``);
* helper steps leave the main provider's last requests to answers;
* when nothing can answer, the error says so and when to try again.

Echo providers, a ``FrozenClock`` and the in-memory cache; nothing is mocked and nothing is sent.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.errors import AllProvidersFailedError, CapabilityUnavailableError, ProviderError
from aura_core.domain.llm import (
    DataClassification,
    RoutingPolicy,
    SamplingParams,
    WorkloadClass,
    WorkloadHint,
)
from aura_core.llm import ChatBackups, DailySpend, InMemoryCache, ProviderRouter, QuotaTracker, TurnBudget
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn
from aura_core.llm.quota import rate_limit_kind
from aura_core.llm.workload import workload_scope

CHAT = WorkloadHint(workload=WorkloadClass.INTERACTIVE)
VOICE = WorkloadHint(workload=WorkloadClass.VOICE)
CODING = WorkloadHint(workload=WorkloadClass.ENGINEER)
_CODING_ONLY = frozenset({WorkloadClass.ENGINEER})


def _caps(name: str, **overrides) -> ProviderCapabilities:
    base = dict(model_id=name, context_window=8192, max_output_tokens=100, quality_tier=2)
    base.update(overrides)
    return ProviderCapabilities(**base)


def _hosted(name: str, usd: float, **overrides) -> EchoProvider:
    """A third party as the owner configured it: coding work only, and allowed private code."""
    caps = dict(
        third_party=True, workloads=_CODING_ONLY,
        max_data_classification=DataClassification.SENSITIVE,
        cost_per_1k_input_usd=usd, cost_per_1k_output_usd=usd,
    )
    caps.update(overrides)
    return EchoProvider(name=name, capabilities=_caps(name, **caps))


def _main(**overrides) -> EchoProvider:
    caps = dict(third_party=True, max_data_classification=DataClassification.INTERNAL, quality_tier=3)
    caps.update(overrides)
    return EchoProvider(name="main", capabilities=_caps("main", **caps))


def _own(**overrides) -> EchoProvider:
    return EchoProvider(name="vps", capabilities=_caps("vps", quality_tier=1, **overrides))


class _Bed:
    """A router with its providers and clock. ``cheap`` costs a fifth of ``dear``, as in life."""

    def __init__(self, *, caps=(1.0, 1.0), store=None, clock=None, main=None, own=True, names=None,
                 processes=1, **router):
        self.clock = clock or FrozenClock()
        wall = lambda: self.clock.now().timestamp()  # noqa: E731
        self.main = main or _main()
        self.cheap = _hosted("cheap", 0.001)
        self.dear = _hosted("dear", 0.005)
        self.vps = _own()
        self.spend = DailySpend(
            {"cheap": caps[0], "dear": caps[1]}, wall=wall, store=store, processes=processes,
        )
        self.backups = ChatBackups(
            names if names is not None else ("cheap", "dear", "vps"),
            spend=self.spend, timeouts={"vps": 180.0},
        )
        self.quota = QuotaTracker({}, wall=wall, default_cooldown_s=60.0, store=store)
        self.router = ProviderRouter(
            [self.main, self.cheap, self.dear, *([self.vps] if own else [])],
            default_policy=RoutingPolicy.QUALITY_FIRST, clock=self.clock.monotonic,
            quota=self.quota, backups=self.backups, spend=self.spend, **router,
        )

    def main_is_out(self, seconds: float = 3600.0) -> None:
        self.quota.cooldown("main", seconds)


def _request(text="hello there", *, level=DataClassification.INTERNAL, **kwargs) -> CompletionRequest:
    return CompletionRequest(
        conversation=Conversation.of([Message.user(text)]),
        sampling=SamplingParams(temperature=0.0, max_output_tokens=100),
        data_classification=level, **kwargs,
    )


def _error(status: int, *, retryable: bool, **details) -> ProviderError:
    return ProviderError(str(status), provider="x", details={"status": status, **details},
                         retryable=retryable)


async def _answer(router, request, budget=None):
    """The turn's answer, as the kernel asks for it: charged to an explicit budget. A call without
    one is an engine's own (a helper), which never reaches a backup."""
    return await router.complete(request, budget=budget or TurnBudget())


async def _streamed(router, request, **kwargs) -> tuple[str, str]:
    text, provider = "", ""
    kwargs.setdefault("budget", TurnBudget())
    async for chunk in router.stream(request, **kwargs):
        text += chunk.delta or ""
        provider = chunk.provider or provider
    return text, provider


# -- the order ---------------------------------------------------------------------------


class TestOrder:
    async def test_the_main_provider_answers_while_it_can(self) -> None:
        bed = _Bed()
        with workload_scope(CHAT):
            assert (await _answer(bed.router, _request())).provider == "main"
        assert bed.router.plan(_request()).candidates[0] == "main"

    async def test_backups_follow_the_main_provider_and_our_own_model_is_last(self) -> None:
        bed = _Bed(names=("vps", "cheap", "dear"))
        with workload_scope(CHAT):
            decision = bed.router.plan(_request())
        assert decision.candidates == ("main", "cheap", "dear", "vps")
        assert decision.backups == ("cheap", "dear", "vps")
        assert decision.last_resort == ("vps",)

    async def test_every_backup_is_tried_even_past_max_fallbacks(self) -> None:
        bed = _Bed(max_fallbacks=2)
        for provider in (bed.main, bed.cheap, bed.dear):
            provider.queue(ScriptedTurn(raise_error=_error(503, retryable=True)))
        budget = TurnBudget()
        with workload_scope(CHAT):
            response = await _answer(bed.router, _request(), budget)
        assert response.provider == "vps"
        assert budget.backup == "own"

    async def test_a_streamed_chat_takes_the_same_route(self) -> None:
        bed = _Bed()
        bed.main_is_out()
        budget = TurnBudget()
        with workload_scope(CHAT):
            text, provider = await _streamed(bed.router, _request(), budget=budget)
        assert provider == "cheap" and text
        assert budget.backup == "paid"

    async def test_a_request_one_provider_refuses_is_offered_to_the_backups(self) -> None:
        """A 400 used to end the turn: 'malformed everywhere'. Providers differ in what they refuse."""
        bed = _Bed()
        bed.main.queue(ScriptedTurn(raise_error=_error(400, retryable=False)))
        with workload_scope(CHAT):
            assert (await _answer(bed.router, _request())).provider == "cheap"

    async def test_without_backups_a_refused_request_still_ends_the_turn(self) -> None:
        bed = _Bed(names=(), own=False)
        bed.main.queue(ScriptedTurn(raise_error=_error(400, retryable=False)))
        with workload_scope(CHAT), pytest.raises(AllProvidersFailedError):
            await _answer(bed.router, _request())
        assert not bed.cheap.calls and not bed.dear.calls

    async def test_a_backup_answers_with_its_own_model(self) -> None:
        bed = _Bed()
        bed.main_is_out()
        with workload_scope(CHAT):
            await _answer(bed.router, _request(model="main-large"))
        assert bed.cheap.calls[0].model is None

    async def test_our_own_model_keeps_its_own_longer_deadline(self) -> None:
        bed = _Bed(caps=(0.0, 0.0))
        bed.main_is_out()
        with workload_scope(CHAT):
            await _answer(bed.router, _request(timeout_s=20.0))
        assert bed.vps.calls[0].timeout_s == 180.0


# -- who may use them ----------------------------------------------------------------------


class TestWhatReachesABackup:
    async def test_coding_work_keeps_its_own_routing(self) -> None:
        bed = _Bed()
        with workload_scope(CODING):
            decision = bed.router.plan(_request())
        assert decision.backups == ()
        assert set(decision.candidates) >= {"cheap", "dear"}
        assert decision.excluded["vps"] == "backup_only"

    async def test_background_work_never_uses_a_backup(self) -> None:
        bed = _Bed()
        bed.main_is_out()
        with workload_scope(WorkloadHint(workload=WorkloadClass.RAG_INDEXING)):
            decision = bed.router.plan(_request())
        assert "cheap" not in decision.candidates and "vps" not in decision.candidates

    @pytest.mark.parametrize("purpose", ["planner", "reasoning", "engine"])
    async def test_a_helper_step_never_uses_a_backup(self, purpose) -> None:
        bed = _Bed()
        bed.main_is_out()
        with workload_scope(CHAT):
            decision = bed.router.plan(_request(), purpose=purpose)
        assert decision.candidates == ()
        assert decision.excluded["cheap"] == "backup_answers_only"

    async def test_private_content_never_reaches_a_paid_backup(self) -> None:
        """Whatever the slot was given for coding work, a private chat goes to AURA's own model."""
        bed = _Bed()
        bed.main_is_out()
        with workload_scope(CHAT):
            decision = bed.router.plan(_request(level=DataClassification.SENSITIVE))
            response = await _answer(bed.router, _request(level=DataClassification.SENSITIVE))
        assert decision.excluded["cheap"] == decision.excluded["dear"] == "data_classification"
        assert response.provider == "vps"
        assert not bed.cheap.calls and not bed.dear.calls
        assert bed.router.restricts_data_classification

    async def test_voice_does_not_wait_for_the_small_model(self) -> None:
        bed = _Bed(caps=(0.0, 0.0))
        bed.main_is_out()
        with workload_scope(VOICE):
            assert bed.router.plan(_request()).excluded["vps"] == "backup_text_only"

    async def test_a_chat_that_requires_a_local_model_gets_no_paid_backup(self) -> None:
        bed = _Bed()
        with workload_scope(CHAT):
            decision = bed.router.plan(_request(require_local=True))
        assert not {"cheap", "dear"} & set(decision.candidates)


# -- the split -------------------------------------------------------------------------------


async def _chat(bed: _Bed) -> str:
    """One chat of about 1,000 tokens: $0.001 at ``cheap``, $0.005 at ``dear``."""
    for provider in (bed.cheap, bed.dear):
        provider._script[:] = [ScriptedTurn(text="word" * 95)]
        provider._cursor = 0
    with workload_scope(CHAT):
        response = await _answer(bed.router, _request("word" * 900))
    await bed.spend.flush()
    bed.clock.advance(2)
    return response.provider


def _spent(bed: _Bed) -> dict[str, float]:
    return {n: p["spent_today_usd"] for n, p in bed.spend.snapshot()["providers"].items()}


class TestTheSplit:
    async def test_the_money_divides_as_the_caps_do(self) -> None:
        """The owner's $2 and $3, scaled down: two dollars on the first for every three on the second."""
        bed = _Bed(caps=(0.2, 0.3))
        bed.main_is_out(80_000)
        served = [await _chat(bed) for _ in range(60)]
        spent = _spent(bed)
        assert served[0] == "cheap"
        assert spent["dear"] / spent["cheap"] == pytest.approx(1.5, rel=0.15)

    async def test_the_other_takes_every_chat_while_one_is_down(self) -> None:
        bed = _Bed()
        bed.main_is_out(80_000)
        bed.quota.cooldown("cheap", 80_000)
        assert {await _chat(bed) for _ in range(10)} == {"dear"}

    async def test_coding_work_counts_towards_the_split(self) -> None:
        """A provider that has already done a lot of coding today gets the chats last."""
        bed = _Bed()
        bed.main_is_out(80_000)
        bed.spend.settle(await bed.spend.reserve("cheap", 0.5), 0.5)
        assert await _chat(bed) == "dear"

    async def test_at_both_caps_our_own_model_is_what_is_left(self) -> None:
        bed = _Bed(caps=(0.004, 0.004))
        bed.main_is_out(80_000)
        served = [await _chat(bed) for _ in range(12)]
        assert served[0] == "cheap" and served[-1] == "vps"

    async def test_no_cap_keeps_a_paid_backup_off(self) -> None:
        bed = _Bed(caps=(0.0, 0.0))
        bed.main_is_out()
        with workload_scope(CHAT):
            assert (await _answer(bed.router, _request())).provider == "vps"
        assert "DAILY_USD" in bed.backups.problems["cheap"]

    async def test_an_unknown_name_is_reported_and_harmless(self) -> None:
        bed = _Bed(names=("chaep", "dear"))
        assert "chaep" in bed.backups.problems
        with workload_scope(CHAT):
            assert bed.router.plan(_request()).backups == ("dear",)


# -- the main provider's last requests -------------------------------------------------------


def _headers(remaining: int, *, limit: int = 100, reset: str = "60m") -> dict[str, str]:
    return {
        "x-ratelimit-limit-requests": str(limit),
        "x-ratelimit-remaining-requests": str(remaining),
        "x-ratelimit-reset-requests": reset,
    }


class TestLastRequests:
    async def test_helpers_leave_the_last_requests_to_answers(self) -> None:
        bed = _Bed()
        bed.quota.observe_headers("main", _headers(8))
        with workload_scope(CHAT):
            helper = bed.router.plan(_request(), purpose="planner")
            answer = bed.router.plan(_request(), purpose="answer")
        assert helper.excluded["main"] == "kept_for_answers"
        assert answer.candidates[0] == "main"

    async def test_with_plenty_left_helpers_run_as_before(self) -> None:
        bed = _Bed()
        bed.quota.observe_headers("main", _headers(60))
        with workload_scope(CHAT):
            assert bed.router.plan(_request(), purpose="planner").candidates == ("main",)

    async def test_a_provider_that_said_it_has_none_left_is_not_asked(self) -> None:
        bed = _Bed()
        bed.quota.observe_headers("main", _headers(0))
        with workload_scope(CHAT):
            assert bed.router.plan(_request()).excluded["main"] == "no_requests_left"
        bed.clock.advance(120)  # 100 requests return evenly over the hour: one is back by now
        with workload_scope(CHAT):
            assert "main" in bed.router.plan(_request()).candidates

    async def test_one_worker_learns_of_anothers_cooldown(self) -> None:
        store, clock = InMemoryCache(), FrozenClock()
        first, second = (_Bed(store=store, clock=clock) for _ in range(2))
        with workload_scope(CHAT):
            await _answer(second.router, _request())
            first.main_is_out()
            await first.quota.flush()
            clock.advance(2)
            assert (await _answer(second.router, _request())).provider == "cheap"

    @pytest.mark.parametrize(("body", "kind"), [
        ("Rate limit reached for model on requests per day (RPD): Limit 100", "requests_per_day"),
        ("on tokens per minute (TPM): Limit 8000", "tokens_per_minute"),
        ("slow down", None),
    ])
    def test_the_limit_a_429_names_is_kept_as_a_fixed_word(self, body, kind) -> None:
        assert rate_limit_kind(body) == kind


# -- what the person is told -----------------------------------------------------------------


class TestLimitReached:
    async def test_the_error_says_it_is_a_limit_and_when_it_ends(self) -> None:
        bed = _Bed(names=(), own=False)
        bed.main_is_out(900)
        with workload_scope(CHAT), pytest.raises(AllProvidersFailedError) as excinfo:
            await _answer(bed.router, _request())
        details = excinfo.value.details
        assert excinfo.value.kind == "all_providers_failed"  # what installed apps already read
        assert details["reason"] == "limit_reached"
        assert details["retry_after"] == pytest.approx(900, abs=2)
        at = datetime.fromisoformat(details["retry_at"])
        assert (at - bed.clock.now().astimezone(timezone.utc)).total_seconds() == pytest.approx(900, abs=1)

    async def test_the_limit_is_reported_before_a_refusal_of_private_content(self) -> None:
        """'Not available for this content' was wrong: the main provider could take it, later."""
        bed = _Bed(own=False, main=_main(max_data_classification=DataClassification.SENSITIVE))
        bed.main_is_out(900)
        with workload_scope(CHAT), pytest.raises(AllProvidersFailedError) as excinfo:
            await _streamed(bed.router, _request(level=DataClassification.SENSITIVE))
        assert not isinstance(excinfo.value, CapabilityUnavailableError)
        assert excinfo.value.details["reason"] == "limit_reached"

    async def test_a_limit_met_during_the_attempt_counts_too(self) -> None:
        bed = _Bed(names=(), own=False)
        bed.main.queue(ScriptedTurn(raise_error=_error(429, retryable=True, retry_after_s=300.0)))
        with workload_scope(CHAT), pytest.raises(AllProvidersFailedError) as excinfo:
            await _streamed(bed.router, _request())
        assert excinfo.value.details["retry_after"] == pytest.approx(300, abs=2)

    async def test_an_outage_is_not_called_a_limit(self) -> None:
        bed = _Bed(names=(), own=False)
        bed.main.queue(ScriptedTurn(raise_error=_error(503, retryable=True)))
        with workload_scope(CHAT), pytest.raises(AllProvidersFailedError) as excinfo:
            await _answer(bed.router, _request())
        assert "reason" not in excinfo.value.details


# -- what the hosted adapter sends and learns --------------------------------------------------


class TestTheHostedAdapter:
    _LOOSE = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
              "required": ["a"]}

    def _provider(self, reply):
        httpx = pytest.importorskip("httpx")
        from aura_core.llm.providers.openai_compatible import OpenAICompatibleProvider

        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return reply(httpx)

        provider = OpenAICompatibleProvider(
            name="main", base_url="http://main.test/v1", model="m",
            capabilities=_caps("main", supports_json_mode=True),
        )
        provider._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), base_url="http://main.test/v1"
        )
        return provider, sent

    @staticmethod
    def _ok(httpx):
        return httpx.Response(200, headers=_headers(41), json={
            "model": "m", "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        })

    async def test_strict_is_sent_only_with_a_schema_that_meets_its_rules(self) -> None:
        provider, sent = self._provider(self._ok)
        strict = {**self._LOOSE, "required": ["a", "b"], "additionalProperties": False}
        for schema in (self._LOOSE, strict):
            await provider.complete(_request(response_schema=schema))
        assert [p["response_format"]["json_schema"]["strict"] for p in sent] == [False, True]

    async def test_the_router_learns_what_is_left_from_every_reply(self) -> None:
        provider, _ = self._provider(self._ok)
        clock = FrozenClock()
        quota = QuotaTracker({}, wall=lambda: clock.now().timestamp())
        router = ProviderRouter([provider], quota=quota, clock=clock.monotonic)
        await _answer(router, _request())
        assert quota.requests_left("main") == pytest.approx(41)

    async def test_a_429_names_its_limit_without_repeating_the_body(self) -> None:
        provider, _ = self._provider(lambda httpx: httpx.Response(429, headers={"retry-after": "9"}, json={
            "error": {"message": "Rate limit reached on requests per day (RPD): Limit 100"},
        }))
        with pytest.raises(ProviderError) as excinfo:
            await provider.complete(_request())
        assert excinfo.value.details["limit"] == "requests_per_day"
        assert excinfo.value.details["retry_after_s"] == 9.0
