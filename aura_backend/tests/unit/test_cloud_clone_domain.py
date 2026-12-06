"""Clone/push rules of ADR-072 WP-10 that need no git: the branch-ownership matrix, limits, reason
codes, status round trip, progress parsing and secret scrubbing."""

from __future__ import annotations

import pytest

from aura_core.domain.cloud_clone import (
    CloneLimits, CloneStatus, PushRefused, REASONS, check_push_branch, scrub_secrets, session_branch_name,
    session_branch_prefix,
)
from aura_core.tools.cloud_clone import parse_progress

SID = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
DEFAULTS = {"main"}


def _own(name: str = "fix-login") -> str:
    return session_branch_name(SID, name)


class TestBranchOwnership:
    def test_a_branch_in_the_sessions_namespace_is_allowed(self) -> None:
        assert check_push_branch(_own(), session_id=SID, default_branches=DEFAULTS) == _own()
        assert _own().startswith("aura/cs-0123456789ab/")

    def test_the_refs_heads_spelling_is_accepted_and_normalised(self) -> None:
        assert check_push_branch(f"refs/heads/{_own()}", session_id=SID, default_branches=DEFAULTS) == _own()

    @pytest.mark.parametrize("branch", ["main", "master", "develop", "refs/heads/main"])
    def test_the_default_branch_is_refused(self, branch: str) -> None:
        with pytest.raises(PushRefused) as caught:
            check_push_branch(branch, session_id=SID, default_branches={"develop"} | DEFAULTS)
        assert caught.value.code == "push_default_branch"

    @pytest.mark.parametrize("branch", ["feature/x", "someone-elses-branch", "aura/cs-other/x", f"aura/cs-{OTHER[:12]}/x",
                                        "aura/cs-0123456789ab", "aura/cs-0123456789abc/x"])
    def test_another_branch_is_refused_as_not_owned(self, branch: str) -> None:
        with pytest.raises(PushRefused) as caught:
            check_push_branch(branch, session_id=SID, default_branches=DEFAULTS)
        assert caught.value.code == "push_branch_not_owned"
        assert "aura/cs-0123456789ab/" in str(caught.value)

    @pytest.mark.parametrize("branch", ["+" + _own(), "--force", "-f", "+main"])
    def test_force_is_refused_before_anything_else(self, branch: str) -> None:
        with pytest.raises(PushRefused) as caught:
            check_push_branch(branch, session_id=SID, default_branches=DEFAULTS)
        assert caught.value.code == "push_force_refused"

    def test_the_force_flag_is_refused_even_for_an_owned_branch(self) -> None:
        with pytest.raises(PushRefused) as caught:
            check_push_branch(_own(), session_id=SID, default_branches=DEFAULTS, force=True)
        assert caught.value.code == "push_force_refused"

    @pytest.mark.parametrize("branch", ["", "aura/cs-0123456789ab/", "a..b", "HEAD:main", f"{_own()}:main", "aura//x", "x.lock", "a b"])
    def test_a_name_that_is_not_a_plain_branch_is_refused(self, branch: str) -> None:
        with pytest.raises(PushRefused) as caught:
            check_push_branch(branch, session_id=SID, default_branches=DEFAULTS)
        assert caught.value.code == "push_branch_invalid"

    def test_a_refspec_aimed_at_the_default_cannot_pass_as_owned(self) -> None:
        with pytest.raises(PushRefused):
            check_push_branch(f"{_own()}:refs/heads/main", session_id=SID, default_branches=DEFAULTS)

    def test_two_sessions_have_different_namespaces(self) -> None:
        assert session_branch_prefix(SID) != session_branch_prefix(OTHER)
        with pytest.raises(PushRefused):
            check_push_branch(session_branch_name(OTHER, "x"), session_id=SID, default_branches=DEFAULTS)

    def test_the_branch_name_helper_sanitises(self) -> None:
        name = session_branch_name(SID, "Fix the login!! ../x")
        check_push_branch(name, session_id=SID, default_branches=DEFAULTS)

    def test_every_refusal_has_a_code_and_a_message(self) -> None:
        for code in ("push_default_branch", "push_branch_not_owned", "push_force_refused", "push_branch_invalid"):
            assert code in REASONS
            try:
                check_push_branch({"push_default_branch": "main", "push_branch_not_owned": "x", "push_force_refused": "+x",
                                   "push_branch_invalid": "a..b"}[code], session_id=SID, default_branches=DEFAULTS)
            except PushRefused as refusal:
                assert refusal.details["reason_code"] == code and refusal.reason and f"[{code}]" in str(refusal)


class TestLimitsAndStatus:
    def test_defaults_are_stated_and_positive(self) -> None:
        limits = CloneLimits().validated()
        assert limits.max_repo_bytes == 500 * 1024 * 1024 and limits.max_push_bytes == 100 * 1024 * 1024
        assert limits.depth == 50 and limits.max_clone_s == 600

    @pytest.mark.parametrize("field", ["max_repo_bytes", "max_files", "depth", "max_push_bytes", "max_clone_s"])
    def test_a_zero_limit_is_rejected_rather_than_meaning_unlimited(self, field: str) -> None:
        with pytest.raises(ValueError):
            CloneLimits(**{field: 0}).validated()

    def test_status_round_trips_and_unknown_state_reads_as_none(self) -> None:
        status = CloneStatus(state="failed", phase="failed", reason_code="clone_timeout", message="m", attempts=3)
        assert CloneStatus.from_mapping(status.as_dict()) == status
        assert CloneStatus.from_mapping({"state": "weird"}) is None and CloneStatus.from_mapping({}) is None

    def test_settings_read_the_environment(self, monkeypatch) -> None:
        from aura_core.config.settings import CloudCloneSettings

        assert CloudCloneSettings.from_env().max_repo_mb == 500
        monkeypatch.setenv("AURA_CLOUD_CLONE_MAX_REPO_MB", "7")
        monkeypatch.setenv("AURA_CLOUD_CLONE_MAX_FILES", "9")
        got = CloudCloneSettings.from_env()
        assert (got.max_repo_mb, got.max_files) == (7, 9)


class TestProgress:
    @pytest.mark.parametrize("line,expected", [
        ("Receiving objects:  45% (450/1000), 12.00 MiB | 3.00 MiB/s", ("receiving", 8 + 62 * 45 // 100)),
        ("Resolving deltas: 100% (10/10), done.", ("resolving", 85)),
        ("remote: Counting objects:  50% (5/10)", ("counting", 4)),
        ("Updating files:  10% (1/10)", ("checkout", 85 + 14 * 10 // 100)),
    ])
    def test_git_lines_become_a_phase_and_percent(self, line, expected) -> None:
        assert parse_progress(line) == expected

    def test_noise_is_ignored(self) -> None:
        assert parse_progress("Cloning into 'x'...") is None and parse_progress("") is None


class TestScrub:
    def test_removes_the_secret_and_url_credentials(self) -> None:
        text = "fatal: https://x-access-token:ghp_ABCDEF123456@github.com/a/b failed; token ghp_ABCDEF123456"
        out = scrub_secrets(text, "ghp_ABCDEF123456")
        assert "ghp_ABCDEF123456" not in out and "x-access-token" not in out
