"""Models a person picks by name (``llm/choices.py``), owner decision 2026-12-24.

What these hold: a model that costs more than the line is not on offer and cannot be reached; one offered
in the picker serves nobody who did not pick it; its money comes out of its provider's daily cap, and picks
can never use it up; and a chat with the person's documents or memories stays with the models trusted
with them. Echo providers, a ``FrozenClock`` and in-memory stores; nothing is sent.
"""

from __future__ import annotations

import pytest

from aura_core.adapters.model_choices import InMemoryModelChoiceStore
from aura_core.adapters.runtime import FrozenClock, InMemoryAuditSink
from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.errors import (
    ModelNotOfferedError,
    ModelOverrideRequiredError,
    ModelUnavailableError,
    ProviderError,
    ValidationError,
)
from aura_core.domain.llm import DataClassification, SamplingParams, WorkloadClass, WorkloadHint
from aura_core.llm import ChatBackups, DailySpend, InMemoryCache, ModelChoices, ProviderRouter, QuotaTracker
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn

CHAT = WorkloadHint(workload=WorkloadClass.INTERACTIVE)
CODING = WorkloadHint(workload=WorkloadClass.ENGINEER)
_CODING_ONLY = frozenset({WorkloadClass.ENGINEER})
SENSITIVE, INTERNAL = DataClassification.SENSITIVE, DataClassification.INTERNAL


def _provider(name: str, per_m: tuple[float, float] = (0.0, 0.0), **caps) -> EchoProvider:
    base = dict(
        model_id=name, context_window=8192, max_output_tokens=100, third_party=True, supports_tools=True,
        max_data_classification=SENSITIVE,
        cost_per_1k_input_usd=per_m[0] / 1000, cost_per_1k_output_usd=per_m[1] / 1000,
    )
    base.update(caps)
    return EchoProvider(name=name, capabilities=ProviderCapabilities(**base))


class _Bed:
    """The fleet as the owner runs it: a main model, a costly coding model, and picker models that share
    the coding model's account."""

    def __init__(self, *, share: float = 0.5, cap: float = 1.0, store=None, cache=None, **router) -> None:
        self.clock = FrozenClock()
        wall = lambda: self.clock.now().timestamp()  # noqa: E731
        self.main = _provider("main", (0.33, 0.71), quality_tier=3)
        self.opus = _provider("opus", (4, 20), workloads=_CODING_ONLY)
        self.haiku = _provider("haiku", (0.1, 0.5), workloads=_CODING_ONLY, pick_only=True)
        self.sonnet = _provider("sonnet", (2, 10), workloads=_CODING_ONLY, pick_only=True)
        self.small = _provider("small", (0.17, 0.36), pick_only=True)
        self.own = _provider("own", third_party=False)
        self.vps = _provider("vps", third_party=False)
        self.spend = DailySpend(
            {"opus": cap}, wall=wall, store=cache, accounts={"haiku": "opus", "sonnet": "opus"}, picks_share=share,
        )
        self.audit = InMemoryAuditSink()
        self.choices = ModelChoices(store=store, audit=self.audit, clock=self.clock, ttl_s=15)
        self.quota = QuotaTracker({}, wall=wall, default_cooldown_s=60.0)
        self.router = ProviderRouter(
            [self.main, self.opus, self.haiku, self.sonnet, self.small, self.own, self.vps],
            clock=self.clock.monotonic, quota=self.quota, spend=self.spend,
            backups=ChatBackups(("vps",), spend=self.spend), choices=self.choices, **router,
        )


def _ask(pick: str | None = None, *, hint=CHAT, level=INTERNAL, **kwargs) -> CompletionRequest:
    return CompletionRequest(
        conversation=Conversation.of([Message.user("hello there")]),
        sampling=SamplingParams(temperature=0.0, max_output_tokens=100),
        pinned_provider=pick, workload=hint, data_classification=level, **kwargs,
    )


async def _answer(bed: _Bed, request: CompletionRequest, mode: str) -> str:
    if mode == "complete":
        return (await bed.router.complete(request)).provider
    provider = ""
    async for chunk in bed.router.stream(request):
        provider = chunk.provider or provider
    return provider


both = pytest.mark.parametrize("mode", ["complete", "stream"])


class TestWhichModelsAreOnOffer:
    def test_the_line_and_each_other_reason(self) -> None:
        bed = _Bed()
        assert {n: bed.choices.refusal(n) for n in ("main", "opus", "haiku", "sonnet", "small", "own", "vps")} == {
            "main": None, "haiku": None, "small": None, "own": None,
            "sonnet": None,  # exactly at the line, $2 in and $10 out
            "opus": "above_price_line", "vps": "backup_only",
        }
        assert bed.choices.refusal("nobody") == "not_configured"

    @pytest.mark.parametrize("prices,offered", [((2.0001, 1), False), ((1, 10.0001), False), ((2, 10), True)])
    def test_either_price_above_the_line_takes_it_off(self, prices, offered) -> None:
        choices = ModelChoices()
        ProviderRouter([_provider("m", prices)], choices=choices)
        assert (choices.refusal("m") is None) is offered

    def test_a_paid_model_with_no_price_cannot_be_called_cheap(self) -> None:
        choices = ModelChoices()
        ProviderRouter([_provider("m"), _provider("half", (1, 0))], choices=choices)
        assert choices.refusal("m") == choices.refusal("half") == "no_price"

    def test_a_model_kept_to_other_work_needs_a_daily_cap(self) -> None:
        choices = ModelChoices()
        ProviderRouter([_provider("m", (1, 1), workloads=_CODING_ONLY), _provider("open", (1, 1))], choices=choices)
        assert choices.refusal("m") == "no_daily_cap" and choices.refusal("open") is None

    def test_a_speech_or_embedding_model_is_not_a_chat_model(self) -> None:
        from aura_core.domain.llm import ModelPool

        choices = ModelChoices()
        ProviderRouter([_provider("m", (1, 1)), _provider("e", (1, 1), pools=(ModelPool("embedding"),))], choices=choices)
        assert choices.refusal("e") == "not_a_chat_model"


class TestTheConsolesLine:
    async def test_a_change_reaches_another_worker_within_the_ttl_and_is_audited(self) -> None:
        store = InMemoryModelChoiceStore()
        here, there = _Bed(store=store), _Bed(store=store)
        await there.choices.refresh()
        await here.choices.set_policy("sa", {"max_input_usd_per_m": 1.5, "max_output_usd_per_m": 5, "hidden": ["small"]})
        assert here.choices.refusal("sonnet") == "above_price_line" and here.choices.refusal("small") == "hidden"
        assert there.choices.refusal("sonnet") is None
        there.clock.advance(16)
        await there.choices.refresh()
        assert there.choices.refusal("sonnet") == "above_price_line"
        event = (await here.audit.query())[0]
        assert event.action == "models.choices" and event.actor == "sa"
        assert event.detail["max_input_usd_per_m"] == {"from": None, "to": 1.5}
        assert event.detail["hidden"] == ["small"]

    async def test_only_what_is_named_changes_and_null_returns_to_the_deployments_own(self) -> None:
        bed = _Bed(store=InMemoryModelChoiceStore())
        await bed.choices.set_policy("sa", {"hidden": ["haiku"]})
        await bed.choices.set_policy("sa", {"max_output_usd_per_m": 25})
        assert bed.choices.line == (2.0, 25.0) and bed.choices.policy.hidden == {"haiku"}
        await bed.choices.set_policy("sa", {"max_output_usd_per_m": None, "hidden": []})
        assert bed.choices.line == (2.0, 10.0) and bed.choices.refusal("haiku") is None

    async def test_saving_the_same_thing_is_not_a_change(self) -> None:
        bed = _Bed(store=InMemoryModelChoiceStore())
        await bed.choices.set_policy("sa", {"hidden": []})
        assert not await bed.audit.query() and bed.choices.policy.updated_at is None

    @pytest.mark.parametrize("bad", [
        {"max_input_usd_per_m": -1}, {"max_input_usd_per_m": float("nan")}, {"max_output_usd_per_m": 1e9},
        {"max_output_usd_per_m": True}, {"max_output_usd_per_m": "3"}, {"hidden": ["who"]},
    ])
    async def test_a_wrong_value_is_refused(self, bad) -> None:
        with pytest.raises(ValidationError):
            await _Bed(store=InMemoryModelChoiceStore()).choices.set_policy("sa", bad)

    async def test_with_the_store_down_the_last_line_known_stays(self) -> None:
        store = InMemoryModelChoiceStore()
        bed = _Bed(store=store)
        await bed.choices.set_policy("sa", {"hidden": ["small"]})

        async def down():
            raise ConnectionError("no database")

        store.get = down
        bed.clock.advance(60)
        await bed.choices.refresh()
        assert bed.choices.refusal("small") == "hidden" and bed.choices.refusal("opus") == "above_price_line"


class TestPicking:
    @both
    async def test_the_picked_model_answers_a_chat_although_its_slot_is_for_coding(self, mode) -> None:
        bed = _Bed()
        for name in ("haiku", "sonnet", "small", "main", "own"):
            assert await _answer(bed, _ask(name), mode) == name

    @both
    @pytest.mark.parametrize("hint", [CHAT, CODING])
    async def test_a_model_not_on_offer_is_refused_and_nothing_is_sent(self, mode, hint) -> None:
        bed = _Bed()
        with pytest.raises(ModelNotOfferedError) as refused:
            await _answer(bed, _ask("opus", hint=hint), mode)
        assert refused.value.details == {"provider": "opus", "reason": "not_offered"}
        assert refused.value.http_status == 409 and refused.value.kind == "model_unavailable"
        assert all(p.call_count == 0 for p in (bed.opus, bed.main, bed.haiku))

    async def test_one_that_is_hidden_by_hand_is_refused_too(self) -> None:
        bed = _Bed(store=InMemoryModelChoiceStore())
        await bed.choices.set_policy("sa", {"hidden": ["haiku"]})
        with pytest.raises(ModelNotOfferedError):
            await _answer(bed, _ask("haiku"), "complete")

    def test_automatic_never_uses_a_picker_model_and_still_codes_on_the_costly_one(self) -> None:
        bed = _Bed()
        for hint in (CHAT, CODING, WorkloadHint(workload=WorkloadClass.BACKGROUND_INSIGHT)):
            decision = bed.router.plan(_ask(hint=hint))
            assert not {"haiku", "sonnet", "small"} & set(decision.candidates)
            assert decision.excluded["haiku"] == "pick_only"
        assert "opus" in bed.router.plan(_ask(hint=CODING)).candidates

    async def test_a_chat_with_private_content_stays_with_models_trusted_with_it(self) -> None:
        bed = _Bed(allow_classification_override=True)
        for confirmed in (False, True):
            with pytest.raises(ModelOverrideRequiredError) as refused:
                await _answer(bed, _ask("haiku", level=SENSITIVE, classification_override=confirmed), "complete")
            assert refused.value.details["ceiling"] == "internal"
            assert refused.value.details["override_allowed"] is False
        assert bed.haiku.call_count == 0
        assert await _answer(bed, _ask("small", level=SENSITIVE), "complete") == "small"
        assert bed.choices.reads_private_chat("small") and not bed.choices.reads_private_chat("haiku")

    async def test_coding_work_may_pick_it_within_its_slots_own_rules(self) -> None:
        bed = _Bed()
        assert bed.choices.writes_code("haiku")
        assert await _answer(bed, _ask("haiku", hint=CODING, level=SENSITIVE), "complete") == "haiku"

    async def test_a_model_promoted_for_everyone_does_not_replace_the_picked_one(self) -> None:
        bed = _Bed()
        await bed.router.complete(_ask("small", model="fine-tuned"))
        assert bed.small.calls[-1].model is None
        await bed.router.complete(_ask(model="fine-tuned"))
        assert any(p.calls and p.calls[-1].model == "fine-tuned" for p in (bed.main, bed.own))

    def test_a_deployment_that_offers_a_coding_model_checks_what_a_chat_holds(self) -> None:
        assert _Bed().router.restricts_data_classification
        plain = ProviderRouter([_provider("own", third_party=False)], choices=ModelChoices())
        assert not plain.restricts_data_classification


class TestWhatPicksMayCost:
    async def test_picks_stop_at_their_share_and_coding_keeps_the_rest(self) -> None:
        bed = _Bed(cap=0.01, share=0.5)
        await bed.spend.reserve("haiku", 0.0049, pick=True)
        with pytest.raises(ModelUnavailableError) as refused:
            await _answer(bed, _ask("sonnet"), "complete")
        details = refused.value.details
        assert details["reason"] == "limit_reached" and details["retry_at"].startswith("2026-01-02T00:00:00")
        assert details["provider"] == "sonnet"
        assert await _answer(bed, _ask(hint=CODING, level=SENSITIVE), "complete") in {"opus", "main", "own"}
        assert bed.spend.refusal("opus", 0.004) is None

    async def test_a_day_of_coding_stops_picks_on_the_same_account(self) -> None:
        bed = _Bed(cap=0.01)
        await bed.spend.reserve("opus", 0.00999)
        assert bed.spend.refusal("haiku", 0.001, pick=True) == "daily_budget"
        assert bed.router.pick_limit("haiku")["retry_at"] and bed.router.pick_limit("small") is None

    async def test_both_counts_end_at_the_real_cost(self) -> None:
        for cache in (None, InMemoryCache()):
            bed = _Bed(cache=cache)
            await _answer(bed, _ask("haiku"), "complete")
            await bed.spend.flush()
            seen = bed.spend.snapshot()["providers"]["opus"]
            usage = bed.haiku.calls and seen["spent_today_usd"]
            assert 0 < usage < 0.0001 and seen["picks_spent_today_usd"] == usage
            assert seen["picks_cap_usd"] == 0.5 and "opus:picks" not in bed.spend.snapshot()["providers"]

    async def test_a_pick_refused_for_its_share_gives_the_whole_back(self) -> None:
        for cache in (None, InMemoryCache()):
            bed = _Bed(cap=1.0, cache=cache)
            assert await bed.spend.reserve("haiku", 0.6, pick=True) is None
            await bed.spend.flush()
            assert bed.spend.snapshot()["providers"]["opus"]["spent_today_usd"] == 0

    async def test_the_share_holds_across_workers(self) -> None:
        cache = InMemoryCache()
        here, there = _Bed(cache=cache), _Bed(cache=cache)
        assert await here.spend.reserve("haiku", 0.4, pick=True)
        assert await there.spend.reserve("sonnet", 0.2, pick=True) is None
        assert await there.spend.reserve("opus", 0.5)

    async def test_a_model_out_of_requests_says_until_when(self) -> None:
        bed = _Bed()
        bed.small.queue(ScriptedTurn(raise_error=ProviderError(
            "429", provider="small", details={"status": 429, "retry_after_s": 90}, retryable=True)))
        with pytest.raises(ModelUnavailableError) as refused:
            await _answer(bed, _ask("small"), "complete")
        assert refused.value.details["reason"] == "limit_reached"
        assert bed.router.pick_limit("small")["retry_at"] == refused.value.details["retry_at"]
        assert bed.main.call_count == 0, "another model never answers for the one that was picked"


class TestAPickerModelStaysOutOfTheWay:
    async def test_readiness_and_the_provider_list_leave_it_out(self) -> None:
        bed = _Bed()
        assert not {"haiku", "sonnet", "small"} & set(await bed.router.health())
        assert "haiku" not in bed.router.provider_names and bed.router.get("haiku") is bed.haiku

    async def test_claude_does_not_swap_in_another_model_for_a_pick(self) -> None:
        from aura_core.llm.providers.claude import ClaudeProvider

        claude = ClaudeProvider(
            name="haiku", model="claude-haiku-5-5", api_key="k",
            capabilities=ProviderCapabilities(model_id="claude-haiku-5-5", context_window=8192, max_output_tokens=512),
        )
        assert "fallbacks" in claude._kwargs(_ask())
        picked = claude._kwargs(_ask("haiku"))
        assert "fallbacks" not in picked and "betas" not in picked

    def test_a_router_with_no_price_line_lets_any_model_be_pinned(self) -> None:
        router = ProviderRouter([_provider("dear", (50, 90)), _provider("x", (1, 1))])
        assert router.plan(_ask("dear")).candidates == ("dear",)


