"""F30: the per-turn cost ceiling is configurable (``AURA_LLM_MAX_COST_PER_TURN_USD``) and off by default."""

from __future__ import annotations

import pytest

from aura_core.config.settings import LLMSettings
from aura_core.domain.errors import ConfigurationError

_VAR = "AURA_LLM_MAX_COST_PER_TURN_USD"


def test_the_cost_ceiling_is_on_by_default(monkeypatch) -> None:
    # KAN-194: a background task on a paid provider had no ceiling at all.
    monkeypatch.delenv(_VAR, raising=False)
    assert LLMSettings.from_env().max_cost_per_turn_usd > 0.0


def test_an_explicit_zero_turns_the_cost_ceiling_off(monkeypatch) -> None:
    monkeypatch.setenv(_VAR, "0")
    assert LLMSettings.from_env().max_cost_per_turn_usd == 0.0


def test_a_token_ceiling_stands_in_for_a_provider_that_reports_no_cost(monkeypatch) -> None:
    monkeypatch.delenv("AURA_LLM_MAX_TOKENS_PER_TURN", raising=False)
    assert LLMSettings.from_env().max_tokens_per_turn > 0
    monkeypatch.setenv("AURA_LLM_MAX_TOKENS_PER_TURN", "0")
    assert LLMSettings.from_env().max_tokens_per_turn == 0


def test_the_cost_ceiling_reads_its_variable(monkeypatch) -> None:
    monkeypatch.setenv(_VAR, "0.25")
    assert LLMSettings.from_env().max_cost_per_turn_usd == 0.25


def test_a_negative_ceiling_is_refused(monkeypatch) -> None:
    monkeypatch.setenv(_VAR, "-1")
    with pytest.raises(ConfigurationError):
        LLMSettings.from_env()
