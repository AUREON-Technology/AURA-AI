"""Per-language model slots (a LoRA adapter for Arabic, another for English, on one GPU).

``AURA_PROVIDER_<NAME>_LANGUAGES`` already existed and the router already honoured it, but no turn
ever set the hint's language, so declaring it did nothing. The kernel now sets the hint's language
to the language the reply will be written in. A provider that declares no languages is untouched.
"""

from __future__ import annotations

import pytest

from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import RoutingPolicy, SamplingParams
from aura_core.kernel.kernel import TurnRequest
from aura_core.llm import ProviderRouter
from aura_core.llm.providers.echo import EchoProvider
from aura_core.llm.workload import workload_for_turn, workload_scope


def _p(name: str, tier: int, languages: tuple[str, ...] = ()) -> EchoProvider:
    return EchoProvider(name=name, capabilities=ProviderCapabilities(
        model_id=name, context_window=8192, max_output_tokens=512, supports_tools=True,
        quality_tier=tier, languages=languages))


def _plan(router: ProviderRouter, language: str | None):
    hint = workload_for_turn(route="chat", agent=None, user_key="u", language=language)
    req = CompletionRequest(conversation=Conversation.of([Message.user("q")]),
                            sampling=SamplingParams(temperature=0.0, max_output_tokens=64))
    with workload_scope(hint):
        return router.plan(req)


# quality_tier tops out at 3, so an adapter slot only outranks another slot that is lowered to 2 or 1
# (docs/deployment/inference-plane.md, multi-LoRA). Equal tiers are broken by load, not by language.
@pytest.mark.parametrize("policy", [RoutingPolicy.QUALITY_FIRST, RoutingPolicy.BALANCED])
def test_each_language_prefers_its_own_adapter_and_falls_back_to_the_rest(policy):
    router = ProviderRouter(
        [_p("hosted1", 2), _p("hfspace_ar", 3, ("ar",)), _p("hfspace_en", 3, ("en",))],
        default_policy=policy)
    ar, en, none = _plan(router, "ar"), _plan(router, "en"), _plan(router, None)
    assert ar.candidates[0] == "hfspace_ar" and "hfspace_en" not in ar.candidates
    assert ar.excluded["hfspace_en"] == "language_unsupported"
    assert en.candidates[0] == "hfspace_en" and "hfspace_ar" not in en.candidates
    assert set(none.candidates) == {"hosted1", "hfspace_ar", "hfspace_en"}  # nothing to judge


def test_a_provider_declaring_no_languages_serves_every_language():
    router = ProviderRouter([_p("hosted1", 3)])
    for lang in ("ar", "en", None):
        assert _plan(router, lang).candidates == ("hosted1",)


def test_the_only_adapter_down_means_the_base_model_answers():
    router = ProviderRouter([_p("hfspace", 1), _p("hfspace_ar", 3, ("ar",))])
    assert _plan(router, "en").candidates == ("hfspace",)  # the Arabic adapter never sees English


async def test_the_kernel_sets_the_language_from_the_message(container) -> None:
    def hint(message, preferred=None):
        return container.kernel._compute_workload_hint(
            TurnRequest(message=message, user_id=UserId("u"), preferred_language=preferred)).language
    assert hint("اشرح لي الـ recursion بالتفصيل من فضلك") == "ar"
    assert hint("Explain recursion in detail please") == "en"
    assert hint("https://example.com/12345", "ar") == "ar"  # no language in the message: the app's
    assert hint("12345") is None                            # nothing at all: no requirement


def test_the_documented_env_block_builds_two_adapter_slots_on_one_space(monkeypatch):
    """The exact variables docs/deployment/inference-plane.md §10 tells the owner to set."""
    from aura_core.config.settings import ProviderConfig
    from aura_core.llm import capabilities_from_config

    monkeypatch.setenv("AURA_ALLOW_REMOTE_INFERENCE", "true")
    base = {"KIND": "openai_compatible", "BASE_URL": "https://owner-space.hf.space/v1",
            "API_KEY_ENV": "AURA_PROVIDER_HFSPACE_API_KEY", "CAPACITY_GROUP": "hfspace",
            "MAX_DATA_CLASSIFICATION": "sensitive", "CONTEXT_WINDOW": "8192", "QUALITY_TIER": "3"}
    for name, model, lang in (("HFSPACE_AR", "alexu-cds-ar-v1", "ar"),
                              ("HFSPACE_EN", "alexu-cds-en-v1", "en")):
        for key, value in {**base, "MODEL": model, "LANGUAGES": lang}.items():
            monkeypatch.setenv(f"AURA_PROVIDER_{name}_{key}", value)
    ar, en = ProviderConfig.from_env("hfspace_ar"), ProviderConfig.from_env("hfspace_en")
    assert (ar.model, ar.languages, ar.capacity_group) == ("alexu-cds-ar-v1", ("ar",), "hfspace")
    assert (en.model, en.languages) == ("alexu-cds-en-v1", ("en",))
    assert capabilities_from_config(ar).serves_language("ar-EG")
    assert not capabilities_from_config(ar).serves_language("en")
