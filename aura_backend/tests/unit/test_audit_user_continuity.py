"""Audit W-06: the read-only continuity check finds users a web sign-in would not reach."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "audit_user_continuity.py"
A, B = "111111111111111111111", "222222222222222222222"
FB_UID = "FirebaseUid0000000000000000028"


@pytest.fixture(scope="module")
def audit():
    spec = importlib.util.spec_from_file_location("audit_user_continuity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(spec.name, None)


def _row(subject, email):
    return {"auth_subject": subject, "email": email}


def _fb(uid, email, google=(), verified=True):
    return {"uid": uid, "email": email, "email_verified": verified, "google_uids": list(google)}


def codes(findings):
    return [(f.severity, f.code, f.subject) for f in findings]


def test_matching_uid_is_clean(audit) -> None:
    assert audit.analyze([_row(A, "a@x.com")], [_fb(A, "a@x.com", [A])]) == []


def test_not_in_firebase_is_medium(audit) -> None:
    assert codes(audit.analyze([_row(A, "a@x.com")], [])) == [("MEDIUM", "not-in-firebase", A)]


def test_other_uid_same_email_is_high(audit) -> None:
    f = audit.analyze([_row(A, "a@x.com")], [_fb(FB_UID, "A@x.com", verified=False)])
    assert codes(f) == [("HIGH", "uid-differs-from-subject", A)]
    assert "UNVERIFIED" in f[0].detail


def test_other_uid_with_own_account_is_split(audit) -> None:
    f = audit.analyze([_row(A, "a@x.com"), _row(FB_UID, f"{FB_UID}@unknown.local")], [_fb(FB_UID, "a@x.com", [A])])
    assert ("HIGH", "split-account", A) in codes(f)


def test_google_identity_match_without_email(audit) -> None:
    f = audit.analyze([_row(A, f"{A}@unknown.local")], [_fb(FB_UID, None, [A])])
    assert codes(f) == [("HIGH", "uid-differs-from-subject", A)] or ("HIGH", "uid-differs-from-subject", A) in codes(f)


def test_duplicate_email_case_insensitive(audit) -> None:
    f = audit.analyze([_row(A, "a@x.com"), _row(B, "A@X.com")])
    assert [x.code for x in f] == ["duplicate-email"] and f[0].severity == "HIGH"


def test_non_person_subjects_ignored_and_no_firebase_skips_comparison(audit) -> None:
    rows = [_row("service:abc", "s@x.com"), _row(A, "a@x.com")]
    assert audit.analyze(rows, None) == []
    assert codes(audit.analyze(rows, [])) == [("MEDIUM", "not-in-firebase", A)]


def test_report_masks_addresses_and_shows_verdict(audit) -> None:
    f = audit.analyze([_row(A, "alice@x.com"), _row(B, "alice@x.com")])
    out = audit.render(f, 2, False)
    assert "alice@x.com" not in out and "a***@x.com" in out
    assert "do not invite" in out and "NO (database-only" in out


def test_main_requires_env_and_never_echoes_it(audit, monkeypatch, capsys) -> None:
    monkeypatch.delenv("AURA_DATABASE_URL", raising=False)
    assert audit.main([]) == 1
    monkeypatch.setenv("AURA_DATABASE_URL", "postgresql://u:SECRETPW@127.0.0.1:1/db")
    assert audit.main([]) == 1
    assert "SECRETPW" not in capsys.readouterr().err
