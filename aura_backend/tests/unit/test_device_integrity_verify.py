"""Device integrity glue: Android fail-closed + iOS App Attest mocks.

Does not import ``main`` (that process boots the full app). These tests call
``verify_device_integrity`` directly with Play Integrity / Apple clients mocked.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from config import settings
from services.security import (
    _local_nonce_cache,
    attestation_failure_reason,
    store_nonce,
    verify_device_integrity,
)


@pytest.fixture(autouse=True)
def _restore_security_flags():
    orig_debug = settings.debug_mode
    orig_mock = settings.allow_mock_attestation
    yield
    settings.debug_mode = orig_debug
    settings.allow_mock_attestation = orig_mock


def _production_mode():
    settings.debug_mode = False
    settings.allow_mock_attestation = False


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service", return_value=None)
def test_android_unsigned_or_missing_api_is_rejected(_service, _bypass):
    _production_mode()
    assert verify_device_integrity("valid.jws.token", "android") is False
    assert attestation_failure_reason.get() == "play_integrity_unavailable"
    assert verify_device_integrity("aura_attestation_unsupported", "android") is False


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service")
def test_android_play_integrity_mock_accepted(mock_get_service, _bypass):
    _production_mode()
    mock_service = MagicMock()
    mock_get_service.return_value = mock_service
    mock_service.v1().decodeIntegrityToken().execute.return_value = {
        "tokenPayloadExternal": {
            "requestDetails": {"requestPackageName": settings.android_package_name, "nonce": "n"},
            "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
        }
    }
    assert verify_device_integrity("header.payload.sig", "android") is True


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.attestation.app_attest.verify_app_attest", return_value=True)
def test_ios_valid_envelope_accepted_when_verifier_agrees(mock_verify, _bypass):
    _production_mode()
    token = json.dumps(
        {
            "format": "apple-appattest",
            "key_id": "abc",
            "attestation": "dGVzdA==",
            "challenge": "n",
        }
    )
    assert verify_device_integrity(token, "ios") is True
    mock_verify.assert_called_once()
    _, kwargs = mock_verify.call_args
    assert kwargs["bundle_id"] == settings.ios_bundle_id


@patch("services.security.debug_bypass_allowed", return_value=False)
def test_ios_fake_tokens_rejected(_bypass):
    _production_mode()
    assert verify_device_integrity("ios_app_attest_mock_assertion_token_string", "ios") is False
    assert verify_device_integrity("aura_attestation_unsupported", "ios") is False
    assert verify_device_integrity("not-an-attestation", "ios") is False


@patch("services.security.debug_bypass_allowed", return_value=False)
def test_nonce_rejected_when_never_issued(_bypass):
    """H1: an expected_nonce that store_nonce() never wrote must fail closed —
    this is the check that was previously dead code because nothing ever
    called store_nonce() in production."""
    _production_mode()
    _local_nonce_cache.discard("never-issued")
    assert verify_device_integrity("token", "android", expected_nonce="never-issued") is False
    assert attestation_failure_reason.get() == "nonce_replay"


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service")
def test_nonce_is_single_use(mock_get_service, _bypass):
    _production_mode()
    _local_nonce_cache.discard("n1")
    store_nonce("n1")

    mock_service = MagicMock()
    mock_get_service.return_value = mock_service
    mock_service.v1().decodeIntegrityToken().execute.return_value = {
        "tokenPayloadExternal": {
            "requestDetails": {"requestPackageName": settings.android_package_name, "nonce": "n1"},
            "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
        }
    }

    assert verify_device_integrity("header.payload.sig", "android", expected_nonce="n1") is True
    # Replaying the same nonce must fail even though the attestation token
    # itself is still otherwise valid -- the whole point of single-use.
    assert verify_device_integrity("header.payload.sig", "android", expected_nonce="n1") is False
    assert attestation_failure_reason.get() == "nonce_replay"


def _play_payload(*, package=None, nonce="n1", verdicts=("MEETS_DEVICE_INTEGRITY",)):
    """Play Integrity's decoded answer to a classic request, with the field names of Google's
    published schema (playintegrity v1, ``TokenPayloadExternal``)."""
    package = settings.android_package_name if package is None else package
    return {
        "tokenPayloadExternal": {
            "requestDetails": {
                "requestPackageName": package,
                "nonce": nonce,
                "timestampMillis": "1798585239000",
            },
            "appIntegrity": {
                "appRecognitionVerdict": "UNRECOGNIZED_VERSION",
                "packageName": package,
                "certificateSha256Digest": ["Y2VydA"],
                "versionCode": "1",
            },
            "deviceIntegrity": {"deviceRecognitionVerdict": list(verdicts)},
            "accountDetails": {"appLicensingVerdict": "UNLICENSED"},
        }
    }


def test_the_schema_names_the_field_the_check_reads():
    """The first real token was refused because the check read ``requestDetails.packageName``,
    which Google never sends, while every mock used the same wrong name. This reads the name
    from the schema shipped with Google's own client library instead of from a mock."""
    from importlib.resources import files

    schema = json.loads(
        files("googleapiclient")
        .joinpath("discovery_cache/documents/playintegrity.v1.json")
        .read_text(encoding="utf-8")
    )["schemas"]
    details = schema["RequestDetails"]["properties"]
    assert {"requestPackageName", "nonce"} <= set(details)
    assert "packageName" not in details
    assert "deviceRecognitionVerdict" in schema["DeviceIntegrity"]["properties"]


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service")
@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (_play_payload(), "ok"),
        (_play_payload(package="com.someone.else"), "package_mismatch"),
        # The old, wrong field name alone must not count as the app's name.
        (
            {
                "tokenPayloadExternal": {
                    "requestDetails": {"packageName": "com.auraai.aura_client", "nonce": "n1"},
                    "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
                }
            },
            "package_mismatch",
        ),
        (_play_payload(nonce="another"), "nonce_mismatch"),
        (_play_payload(verdicts=()), "device_verdict"),
        (_play_payload(verdicts=("MEETS_BASIC_INTEGRITY",)), "device_verdict"),
    ],
)
def test_every_check_after_google_answers(mock_get_service, _bypass, payload, reason):
    _production_mode()
    store_nonce("n1")
    mock_get_service.return_value.v1().decodeIntegrityToken().execute.return_value = payload
    accepted = verify_device_integrity("header.payload.sig", "android", expected_nonce="n1")
    assert accepted is (reason == "ok")
    assert attestation_failure_reason.get() == reason


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service")
@pytest.mark.parametrize("nonce", ["secret-nonce", "another-secret"])
def test_the_log_holds_googles_labels_and_no_token_or_nonce(
    mock_get_service, _bypass, caplog, nonce
):
    _production_mode()
    store_nonce("secret-nonce")
    mock_get_service.return_value.v1().decodeIntegrityToken().execute.return_value = _play_payload(
        nonce=nonce
    )
    with caplog.at_level("INFO", logger="aura_backend.security"):
        verify_device_integrity("secret-token", "android", expected_nonce="secret-nonce")
    assert "MEETS_DEVICE_INTEGRITY" in caplog.text
    assert "UNRECOGNIZED_VERSION" in caplog.text
    assert "UNLICENSED" in caplog.text
    assert "secret" not in caplog.text


@patch("services.security.debug_bypass_allowed", return_value=False)
@patch("services.security._get_play_integrity_service")
@pytest.mark.parametrize("platform", ["android", "ios"])
def test_the_unsupported_marker_is_refused_without_asking_google(
    mock_get_service, _bypass, platform
):
    """A phone that could not get a token sends this marker. It is not a token, so it costs no
    call to Google, and its reason tells the log apart from a token Google turned down."""
    _production_mode()
    assert verify_device_integrity("aura_attestation_unsupported", platform) is False
    assert attestation_failure_reason.get() == "unsupported_marker"
    mock_get_service.assert_not_called()
