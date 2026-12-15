"""Paymob configuration: chosen by ``AURA_PAYMENT_PROVIDER``, secrets only from the environment,
and production refuses Paymob test keys the way it refuses Fawry's sandbox (SEC-001)."""

from __future__ import annotations

import json

import pytest

from aura_core.config.settings import AuraSettings
from aura_core.domain.errors import ConfigurationError

TEST_SECRET = "egy_sk_test_not-a-real-key"
LIVE_SECRET = "egy_sk_live_not-a-real-key"


@pytest.fixture
def env(monkeypatch):
    import os

    for key in [k for k in os.environ if k.startswith("AURA_")]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("TESTING", raising=False)
    return monkeypatch


def _problems(settings: AuraSettings) -> list[str]:
    try:
        settings.validate()
    except ConfigurationError as exc:
        return exc.details["problems"]
    return []


def _paymob(env, environment: str = "staging", *, secret: str = TEST_SECRET, public: str = "egy_pk_test_x", **extra) -> AuraSettings:
    env.setenv("AURA_ENVIRONMENT", environment)
    env.setenv("AURA_BILLING_ENABLED", "true")
    env.setenv("AURA_PAYMENT_PROVIDER", "paymob")
    env.setenv("AURA_PAYMOB_PUBLIC_KEY", public)
    env.setenv("AURA_PAYMOB_SECRET_KEY", secret)
    env.setenv("AURA_PAYMOB_API_KEY", "api-key-value")
    env.setenv("AURA_PAYMOB_HMAC_SECRET", "hmac-secret-value")
    env.setenv("AURA_PAYMOB_INTEGRATION_IDS", "4000001, 4000002")
    for key, value in extra.items():
        env.setenv(key, value)
    return AuraSettings.from_env()


def test_fawry_stays_the_default(env) -> None:
    settings = AuraSettings.from_env()
    assert settings.billing.payment_provider == "fawry" and not settings.billing.paymob_configured


def test_paymob_settings_are_read(env) -> None:
    billing = _paymob(env, AURA_PAYMOB_MOTO_INTEGRATION_ID="4000003",
                      AURA_PAYMOB_NOTIFICATION_URL="https://api.example.test/api/v3/billing/paymob/notify").billing
    assert billing.payment_provider == "paymob" and billing.paymob_configured and billing.provider_configured
    assert billing.paymob_integration_ids == (4000001, 4000002) and billing.paymob_moto_integration_id == 4000003
    assert billing.paymob_test_mode and billing.paymob_notification_url.endswith("/paymob/notify")
    assert billing.paymob_secret_key == TEST_SECRET and billing.paymob_hmac_secret == "hmac-secret-value"


def test_no_paymob_secret_appears_in_settings_output(env) -> None:
    settings = _paymob(env)
    for redact in (True, False):
        text = json.dumps(settings.as_dict(redact=redact))
        assert TEST_SECRET not in text and "api-key-value" not in text and "hmac-secret-value" not in text


def test_an_unknown_provider_is_refused(env) -> None:
    env.setenv("AURA_PAYMENT_PROVIDER", "stripe")
    with pytest.raises(ConfigurationError):
        AuraSettings.from_env()


def test_integration_ids_must_be_numbers(env) -> None:
    with pytest.raises(ConfigurationError):
        _paymob(env, AURA_PAYMOB_INTEGRATION_IDS="card,wallet")


def test_billing_with_paymob_needs_every_credential(env) -> None:
    env.setenv("AURA_ENVIRONMENT", "staging")
    env.setenv("AURA_BILLING_ENABLED", "true")
    env.setenv("AURA_PAYMENT_PROVIDER", "paymob")
    env.setenv("AURA_PAYMOB_PUBLIC_KEY", "egy_pk_test_x")
    problems = _problems(AuraSettings.from_env())
    assert any("AURA_PAYMOB_HMAC_SECRET" in p for p in problems)
    # Fawry's credentials are not asked for when Paymob is the provider.
    assert not any("AURA_FAWRY_MERCHANT_CODE" in p for p in problems)


def test_staging_uses_test_keys_freely(env) -> None:
    assert not any("Paymob" in p for p in _problems(_paymob(env, "staging")))


def test_production_refuses_paymob_test_keys_by_default(env) -> None:
    assert any("Paymob test keys" in p for p in _problems(_paymob(env, "production")))
    assert any("Paymob test keys" in p for p in _problems(_paymob(env, "production", secret=LIVE_SECRET)))  # pk is test


def test_production_may_use_test_keys_when_told_to(env) -> None:
    settings = _paymob(env, "production", AURA_PAYMOB_ALLOW_TEST="true")
    assert not any("Paymob test keys" in p for p in _problems(settings))


def test_production_accepts_live_keys(env) -> None:
    settings = _paymob(env, "production", secret=LIVE_SECRET, public="egy_pk_live_x")
    assert not settings.billing.paymob_test_mode
    assert not any("Paymob" in p for p in _problems(settings))


def test_the_container_builds_the_paymob_provider(env) -> None:
    from aura_core.container import Container

    env.setenv("TESTING", "true")
    settings = _paymob(env, "local")
    container = Container(settings)
    provider = container.billing.provider
    assert provider.name == "paymob" and provider.saves_cards is False
    assert TEST_SECRET not in repr(provider)
