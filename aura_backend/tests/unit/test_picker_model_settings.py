"""``AURA_PICKER_MODELS``: more models on an account AURA already has, set up in a few variables."""

from __future__ import annotations

import json

import pytest

from aura_core.config.external_inference import HOSTED_OPEN_WEIGHT_HOSTS
from aura_core.config.settings import LLMSettings, load_settings
from aura_core.container import Container
from aura_core.llm.registry import admission_limits_from_settings, build_providers


@pytest.fixture
def env(monkeypatch):
    def put(**values: str) -> None:
        for key, value in values.items():
            monkeypatch.setenv(f"AURA_{key}", value)

    put(
        ALLOW_HOSTED_INFERENCE="true", LLM_PROVIDERS="hosted2",
        PROVIDER_HOSTED2_BASE_URL=f"https://{HOSTED_OPEN_WEIGHT_HOSTS[0]}/v1", PROVIDER_HOSTED2_MODEL="openai/gpt-oss-120b",
        PROVIDER_HOSTED2_API_KEY_ENV="AURA_TEST_KEY", PROVIDER_HOSTED2_WORKLOADS="engineer",
        PROVIDER_HOSTED2_MAX_DATA_CLASSIFICATION="sensitive", PROVIDER_HOSTED2_DAILY_USD="2",
        PROVIDER_HOSTED2_COST_INPUT="0.001", PROVIDER_HOSTED2_COST_OUTPUT="0.003",
        PROVIDER_HOSTED2_MAX_CONCURRENCY="4", PROVIDER_HOSTED2_POOLS="coder",
        PROVIDER_HOSTED2_EXTRA_BODY=json.dumps({"provider": {"data_collection": "deny"}, "reasoning": {"effort": "low"}}),
        TEST_KEY="k",
        PICKER_MODELS="flash", PROVIDER_FLASH_LIKE="hosted2", PROVIDER_FLASH_MODEL="deepseek/deepseek-v4-flash",
        PROVIDER_FLASH_LABEL="DeepSeek V4 Flash", PROVIDER_FLASH_GOOD_FOR="quick_writing,languages",
        PROVIDER_FLASH_COST_INPUT="0.00021", PROVIDER_FLASH_COST_OUTPUT="0.00056",
    )
    return put


def test_it_takes_the_account_and_its_rules_but_not_the_model_or_its_price(env) -> None:
    parent, model = LLMSettings.from_env().providers
    assert model.pick_only and not parent.pick_only and model.like == "hosted2"
    for shared in ("kind", "base_url", "api_key_env", "workloads", "max_data_classification", "allow_prompt_training",
                   "timeout_s", "max_concurrency", "supports_tools"):
        assert getattr(model, shared) == getattr(parent, shared), shared
    assert model.model == "deepseek/deepseek-v4-flash" and model.good_for == ("quick_writing", "languages")
    assert (model.cost_per_1k_input_usd, model.cost_per_1k_output_usd) == (0.00021, 0.00056)
    assert model.daily_usd == 0 and model.pools == () and model.capacity_group == "hosted2"


def test_a_price_left_out_is_not_the_other_models_price(env, monkeypatch) -> None:
    monkeypatch.delenv("AURA_PROVIDER_FLASH_COST_INPUT")
    assert LLMSettings.from_env().providers[1].cost_per_1k_input_usd == 0.0


def test_changing_one_body_field_keeps_the_no_training_one(env) -> None:
    assert LLMSettings.from_env().providers[1].extra_body_fields["provider"] == {"data_collection": "deny"}
    env(PROVIDER_FLASH_EXTRA_BODY='{"reasoning": null, "provider": {"sort": "price"}}')
    assert LLMSettings.from_env().providers[1].extra_body_fields == {
        "provider": {"data_collection": "deny", "sort": "price"}}


@pytest.mark.parametrize("wrong", [
    {"PROVIDER_FLASH_LIKE": "nobody"}, {"PROVIDER_FLASH_LIKE": ""}, {"PROVIDER_FLASH_MODEL": ""},
    {"PROVIDER_FLASH_MODEL": "some/closed-model"}, {"PROVIDER_FLASH_COST_INPUT": "cheap"},
    {"PROVIDER_FLASH_GOOD_FOR": "everything"}, {"PROVIDER_FLASH_EXTRA_BODY": "{"},
    {"PROVIDER_FLASH_CONTEXT_WINDOW": "1024", "PROVIDER_FLASH_MAX_OUTPUT_TOKENS": "4096"},
    {"PROVIDER_FLASH_API_KEY_ENV": "AURA_NOT_SET"}, {"PICKER_MODELS": "hosted2"},
])
def test_a_wrong_one_is_left_out_and_the_service_still_starts(env, wrong) -> None:
    env(**wrong)
    settings = LLMSettings.from_env()
    assert [p.name for p in settings.providers] == ["hosted2"]
    ((name, problem),) = settings.picker_problems
    assert name == wrong.get("PICKER_MODELS", "flash") and problem
    assert len(build_providers(settings)) == 1


def test_it_does_not_change_its_accounts_queue(env) -> None:
    env(PROVIDER_FLASH_MAX_CONCURRENCY="1")
    limits = admission_limits_from_settings(LLMSettings.from_env())
    assert set(limits) == {"hosted2"} and limits["hosted2"].max_concurrent == 4


def test_the_service_offers_it_on_the_accounts_cap(env) -> None:
    router = Container(load_settings(refresh=True, validate=False)).router
    assert router.choices.refusal("flash") is None and router.choices.refusal("hosted2") is None
    assert router.spend.capped("flash")
    assert router.spend.snapshot()["providers"]["hosted2"]["picks_cap_usd"] == 1.0
    assert router.provider_names == ("hosted2",)


def test_the_line_and_the_share_come_from_the_environment(env) -> None:
    assert LLMSettings.from_env().picker_max_input_usd_per_m == 2.0
    assert LLMSettings.from_env().picker_max_output_usd_per_m == 10.0
    env(PICKER_MAX_INPUT_USD_PER_M="0.2", PICKER_CAP_SHARE="0.25")
    router = Container(load_settings(refresh=True, validate=False)).router
    assert router.choices.refusal("flash") == "above_price_line"
    assert router.spend.snapshot()["providers"]["hosted2"]["picks_cap_usd"] == 0.5


def test_without_the_setting_nothing_changes(env, monkeypatch) -> None:
    monkeypatch.delenv("AURA_PICKER_MODELS")
    settings = LLMSettings.from_env()
    assert [p.name for p in settings.providers] == ["hosted2"] and not settings.picker_problems
