"""``adapters/secrets_crypto.py`` -- the only place a third-party credential (a per-user GitHub
OAuth token) is ever written to Postgres in the clear-on-read, encrypted-at-rest form."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from aura_core.adapters.secrets_crypto import decrypt_secret, encrypt_secret
from aura_core.domain.errors import ConfigurationError

_KEY_ENV = "AURA_SECRETS_ENCRYPTION_KEY"


@pytest.fixture(autouse=True)
def _clear_key(monkeypatch):
    monkeypatch.delenv(_KEY_ENV, raising=False)


def test_round_trips(monkeypatch) -> None:
    monkeypatch.setenv(_KEY_ENV, Fernet.generate_key().decode())
    ciphertext = encrypt_secret("ghu_supersecrettoken")
    assert ciphertext != "ghu_supersecrettoken"
    assert decrypt_secret(ciphertext) == "ghu_supersecrettoken"


def test_missing_key_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match=_KEY_ENV):
        encrypt_secret("x")


def test_invalid_key_raises_configuration_error(monkeypatch) -> None:
    monkeypatch.setenv(_KEY_ENV, "not-a-valid-fernet-key")
    with pytest.raises(ConfigurationError, match=_KEY_ENV):
        encrypt_secret("x")


def test_ciphertext_from_a_different_key_fails_to_decrypt(monkeypatch) -> None:
    monkeypatch.setenv(_KEY_ENV, Fernet.generate_key().decode())
    ciphertext = encrypt_secret("ghu_supersecrettoken")

    monkeypatch.setenv(_KEY_ENV, Fernet.generate_key().decode())
    with pytest.raises(ConfigurationError):
        decrypt_secret(ciphertext)


def test_several_keys_newest_first_rotate_without_locking_anything_out(monkeypatch) -> None:
    """The vault reads this variable as a list (newest first) for rotation; the GitHub-token path
    used to reject that value as "not a valid Fernet key", so a documented rotation broke it."""
    from aura_core.adapters.secrets_crypto import needs_rotation, rotate_secret

    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv(_KEY_ENV, old)
    sealed_old = encrypt_secret("ghu_token")

    monkeypatch.setenv(_KEY_ENV, f"{new}, {old}")
    assert decrypt_secret(sealed_old) == "ghu_token"          # the old key still opens it
    assert needs_rotation(sealed_old) is True
    rotated = rotate_secret(sealed_old)
    assert needs_rotation(rotated) is False
    assert decrypt_secret(encrypt_secret("fresh")) == "fresh"  # new writes use the first key

    monkeypatch.setenv(_KEY_ENV, new)                          # the old key can now be dropped
    assert decrypt_secret(rotated) == "ghu_token"
    with pytest.raises(ConfigurationError):
        decrypt_secret(sealed_old)


def test_a_key_nothing_configured_can_open_is_an_error_not_a_rotation(monkeypatch) -> None:
    from aura_core.adapters.secrets_crypto import needs_rotation

    monkeypatch.setenv(_KEY_ENV, Fernet.generate_key().decode())
    sealed = encrypt_secret("x")
    monkeypatch.setenv(_KEY_ENV, Fernet.generate_key().decode())
    with pytest.raises(ConfigurationError):
        needs_rotation(sealed)
