"""ADR-074: FieldCipher seals binary content in the text envelope's format."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from aura_core.adapters.field_crypto import ENVELOPE_PREFIX, FieldCipher
from aura_core.domain.errors import ConfigurationError, DataIntegrityError

KEY_A = Fernet.generate_key().decode()
KEY_B = Fernet.generate_key().decode()
BLOB = b"%PDF-1.7\n" + bytes(range(256)) * 20 + b"\x00\xff\n%%EOF\n"


def test_round_trip_is_exact_for_arbitrary_bytes_and_unicode_context() -> None:
    cipher = FieldCipher([KEY_A])
    sealed = cipher.encrypt_bytes(BLOB, context="gendoc:ألف:doc_1:content")
    assert sealed.startswith(ENVELOPE_PREFIX.encode()) and BLOB not in sealed
    assert cipher.decrypt_bytes(sealed, context="gendoc:ألف:doc_1:content") == BLOB


def test_empty_content_and_empty_context_round_trip() -> None:
    cipher = FieldCipher([KEY_A])
    assert cipher.decrypt_bytes(cipher.encrypt_bytes(b"")) == b""
    assert cipher.decrypt_bytes(cipher.encrypt_bytes(BLOB)) == BLOB


def test_a_different_context_is_refused() -> None:
    cipher = FieldCipher([KEY_A])
    sealed = cipher.encrypt_bytes(BLOB, context="row-1")
    with pytest.raises(DataIntegrityError) as err:
        cipher.decrypt_bytes(sealed, context="row-2")
    assert err.value.details["reason"] == "context_mismatch"
    # a context that is a prefix of the real one is not the real one
    with pytest.raises(DataIntegrityError):
        cipher.decrypt_bytes(sealed, context="row-")


def test_a_flipped_byte_fails_authentication() -> None:
    cipher = FieldCipher([KEY_A])
    sealed = bytearray(cipher.encrypt_bytes(BLOB, context="c"))
    sealed[len(sealed) // 2] ^= 0x01
    with pytest.raises(DataIntegrityError):
        cipher.decrypt_bytes(bytes(sealed), context="c")


def test_rotation_reads_old_keys_and_writes_with_the_first() -> None:
    old = FieldCipher([KEY_A]).encrypt_bytes(BLOB, context="c")
    rotated = FieldCipher([KEY_B, KEY_A])
    assert rotated.decrypt_bytes(old, context="c") == BLOB
    fresh = rotated.encrypt_bytes(BLOB, context="c")
    assert fresh != old and FieldCipher([KEY_B]).decrypt_bytes(fresh, context="c") == BLOB
    with pytest.raises(DataIntegrityError) as err:
        FieldCipher([KEY_B]).decrypt_bytes(old, context="c")
    assert err.value.details["reason"] == "unknown_key"


def test_without_keys_it_is_a_passthrough_and_a_sealed_value_is_refused() -> None:
    plain = FieldCipher.disabled()
    assert plain.encrypt_bytes(BLOB, context="c") == BLOB
    assert plain.decrypt_bytes(BLOB, context="c") == BLOB
    sealed = FieldCipher([KEY_A]).encrypt_bytes(BLOB, context="c")
    with pytest.raises(ConfigurationError):
        plain.decrypt_bytes(sealed, context="c")


def test_a_legacy_unsealed_value_is_returned_as_it_is_and_counted_when_a_key_exists() -> None:
    cipher = FieldCipher([KEY_A])
    assert cipher.decrypt_bytes(BLOB, context="c") == BLOB
    assert cipher.legacy_plaintext_reads == 1


def test_a_damaged_envelope_is_refused() -> None:
    cipher = FieldCipher([KEY_A])
    with pytest.raises(DataIntegrityError):
        cipher.decrypt_bytes(ENVELOPE_PREFIX.encode() + b"\xff\xfe", context="c")
    with pytest.raises(DataIntegrityError):
        cipher.decrypt_bytes(ENVELOPE_PREFIX.encode() + b"nokeyid", context="c")


def test_text_encryption_is_unchanged_by_the_shared_helper() -> None:
    cipher = FieldCipher([KEY_A])
    sealed = cipher.encrypt("مرحبا", context="ctx")
    assert cipher.decrypt(sealed, context="ctx") == "مرحبا"
    with pytest.raises(DataIntegrityError):
        cipher.decrypt(sealed, context="other")
