"""A person pins one named model for a chat (chat model picker, ADR-030 amendment).

The properties under test:

* a pinned turn is answered by that model and by no other, even when the router would have ranked
  another first, and a failure never fails over to a different model;
* every other exclusion (here the data ceiling) still applies, and says why: a turn whose content is
  above the pinned model's ceiling is refused with ``model_override_required``, not routed away;
* the ceiling is passed only when the operator switch is on, the person confirmed, and the model
  does not train on prompts -- with the switch off, a confirmation changes nothing;
* an unavailable pinned model is ``model_unavailable`` (no output, nothing else tried).

Echo providers only; "hosted" is an echo provider declaring ``third_party=True`` and an INTERNAL
ceiling, the shape the registry builds for a hosted base URL.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.errors import ModelOverrideRequiredError, ModelUnavailableError
from aura_core.domain.llm import DataClassification, RoutingPolicy, SamplingParams
from aura_core.llm import ProviderRouter
from aura_core.llm.providers.echo import EchoProvider

INTERNAL = DataClassification.INTERNAL
SENSITIVE = DataClassification.SENSITIVE


def _request(*, pinned: str | None = None, classification: DataClassification = INTERNAL,
             override: bool = False) -> CompletionRequest:
    return CompletionRequest(
        conversation=Conversation.of([Message.user("hello there")]),
        sampling=SamplingParams(temperature=0.0, max_output_tokens=64),
        data_classification=classification,
        pinned_provider=pinned,
        classification_override=override,
    )


def _hosted(*, trains: bool = False) -> EchoProvider:
    return EchoProvider(
        name="hosted",
        capabilities=ProviderCapabilities(
            model_id="openai/gpt-oss-120b", context_window=8192, max_output_tokens=512,
            supports_tools=True, quality_tier=3,
            max_data_classification=INTERNAL, third_party=True, may_train_on_prompts=trains,
        ),
    )


def _local() -> EchoProvider:
    return EchoProvider(
        name="local",
        capabilities=ProviderCapabilities(
            model_id="qwen2.5:3b", context_window=8192, max_output_tokens=512,
            supports_tools=True, quality_tier=1, is_local=True,
        ),
    )


def _router(*providers, allow_override: bool = False) -> ProviderRouter:
    return ProviderRouter(
        list(providers), default_policy=RoutingPolicy.QUALITY_FIRST,
        allow_classification_override=allow_override,
    )


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class TestPinning:
    def test_unpinned_routing_is_unchanged(self) -> None:
        decision = _router(_hosted(), _local()).plan(_request())
        assert decision.candidates[0] == "hosted"  # quality first, as before this feature

    def test_a_pinned_turn_is_answered_by_that_model_only(self) -> None:
        router = _router(_hosted(), _local())
        decision = router.plan(_request(pinned="local"))
        assert decision.candidates == ("local",)
        assert decision.excluded["hosted"] == "not_pinned"
        assert run(router.complete(_request(pinned="local"))).provider == "local"

    def test_a_pinned_turn_never_fails_over_to_another_model(self) -> None:
        router = _router(_hosted(), _local())
        for _ in range(10):
            router._stats["local"].breaker.record_failure()  # noqa: SLF001 - open the circuit
        with pytest.raises(ModelUnavailableError) as raised:
            run(router.complete(_request(pinned="local")))
        assert raised.value.details["provider"] == "local"
        assert raised.value.details["reason"] == "circuit_open"
        assert raised.value.retryable is False


class TestCeiling:
    def test_content_above_the_ceiling_is_refused_not_rerouted(self) -> None:
        router = _router(_hosted(), _local())
        with pytest.raises(ModelOverrideRequiredError) as raised:
            run(router.complete(_request(pinned="hosted", classification=SENSITIVE)))
        details = raised.value.details
        assert details["provider"] == "hosted"
        assert details["ceiling"] == "internal"
        assert details["data_classification"] == "sensitive"
        assert details["override_allowed"] is False  # the operator switch is off

    def test_a_confirmation_does_nothing_while_the_operator_switch_is_off(self) -> None:
        router = _router(_hosted(), _local(), allow_override=False)
        with pytest.raises(ModelOverrideRequiredError):
            run(router.complete(_request(pinned="hosted", classification=SENSITIVE, override=True)))

    def test_switch_on_but_not_confirmed_still_asks(self) -> None:
        router = _router(_hosted(), _local(), allow_override=True)
        with pytest.raises(ModelOverrideRequiredError) as raised:
            run(router.complete(_request(pinned="hosted", classification=SENSITIVE)))
        assert raised.value.details["override_allowed"] is True

    def test_switch_on_and_confirmed_sends_it_to_the_chosen_model(self) -> None:
        router = _router(_hosted(), _local(), allow_override=True)
        response = run(router.complete(_request(pinned="hosted", classification=SENSITIVE, override=True)))
        assert response.provider == "hosted"

    def test_confirming_one_model_does_not_open_another(self) -> None:
        other = EchoProvider(
            name="other",
            capabilities=ProviderCapabilities(
                model_id="other/model", context_window=8192, max_output_tokens=512,
                max_data_classification=INTERNAL, third_party=True,
            ),
        )
        router = _router(_hosted(), other, allow_override=True)
        decision = router.plan(_request(pinned="hosted", classification=SENSITIVE, override=True))
        assert decision.candidates == ("hosted",)
        assert decision.excluded["other"] == "not_pinned"

    def test_a_confirmation_without_a_pin_changes_nothing(self) -> None:
        router = _router(_hosted(), _local(), allow_override=True)
        decision = router.plan(_request(classification=SENSITIVE, override=True))
        assert decision.candidates == ("local",)  # the hosted provider is still excluded

    def test_a_model_that_trains_on_prompts_is_never_overridden(self) -> None:
        router = _router(_hosted(trains=True), _local(), allow_override=True)
        with pytest.raises(ModelOverrideRequiredError) as raised:
            run(router.complete(_request(pinned="hosted", classification=SENSITIVE, override=True)))
        assert raised.value.details["override_allowed"] is False

    def test_the_override_flag_reaches_no_other_exclusion(self) -> None:
        router = _router(_hosted(), _local(), allow_override=True)
        request = CompletionRequest(
            conversation=Conversation.of([Message.user("hello")]),
            sampling=SamplingParams(temperature=0.0, max_output_tokens=64),
            data_classification=SENSITIVE, pinned_provider="hosted", classification_override=True,
            require_local=True,
        )
        with pytest.raises(ModelUnavailableError) as raised:
            run(router.complete(request))
        assert raised.value.details["reason"] == "not_local"
