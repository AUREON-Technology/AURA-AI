"""A project task's delivery intent and its agent branch name (owner decisions D-2, D-4)."""

from __future__ import annotations

import re

import pytest

from aura_core.domain.delivery import BRANCH_PATTERN, REPO_PATTERN, Delivery, agent_branch_name


class TestAgentBranchName:
    def test_branch_from_uuid_and_goal(self) -> None:
        assert (
            agent_branch_name("3F2A9C1E-77aa-4b1c-9d2e-000000000000", "Build a Todo API!\nmore detail")
            == "aura/3f2a9c1e-build-a-todo-api"
        )

    def test_a_goal_with_no_latin_letters_gets_task(self) -> None:
        assert agent_branch_name("3f2a9c1e-x", "ابنِ لي تطبيق") == "aura/3f2a9c1e-task"
        assert agent_branch_name("3f2a9c1e", "   ") == "aura/3f2a9c1e-task"

    def test_long_goal_is_cut_to_40_without_a_trailing_dash(self) -> None:
        name = agent_branch_name("abcdef12", "a" * 39 + " b" + "c" * 30)
        assert name == "aura/abcdef12-" + "a" * 39

    def test_only_the_first_line_of_the_goal_is_used(self) -> None:
        assert agent_branch_name("abcdef12", "\n\nFix login\nthen everything else") == "aura/abcdef12-fix-login"

    def test_the_name_is_always_a_valid_branch(self) -> None:
        for goal in ("../../etc", "a..b", "-x-", "émoji 🚀 app", "x" * 500):
            assert re.fullmatch(BRANCH_PATTERN, agent_branch_name("ab12cd34", goal)), goal

    def test_a_task_id_with_nothing_usable_is_refused(self) -> None:
        with pytest.raises(ValueError):
            agent_branch_name("---", "goal")


class TestDelivery:
    def test_modes(self) -> None:
        assert Delivery("o/r", "main", "cloud").mode == "pull_request"
        assert Delivery("o/r", None, "desktop").mode == "pull_request"
        assert Delivery(None, None, "cloud").mode == "zip"
        assert Delivery(None, None, "desktop").mode == "folder"

    def test_an_unknown_target_is_refused(self) -> None:
        with pytest.raises(ValueError):
            Delivery(None, None, "moon")

    def test_to_dict_round_trips_and_names_the_branch_only_with_a_repo(self) -> None:
        d = Delivery("o/r", "develop", "desktop").to_dict("abcdef12-9", "Fix login")
        assert d == {
            "repo": "o/r", "base": "develop", "target": "desktop",
            "mode": "pull_request", "agent_branch": "aura/abcdef12-fix-login",
        }
        assert "agent_branch" not in Delivery(None, None, "cloud").to_dict("abcdef12", "x")
        assert Delivery.from_dict(d) == Delivery("o/r", "develop", "desktop")

    def test_patterns(self) -> None:
        assert re.fullmatch(REPO_PATTERN, "acme/app.web")
        for bad in ("acme", "a/b/c", "/x", "a/"):
            assert not re.fullmatch(REPO_PATTERN, bad), bad
        assert re.fullmatch(BRANCH_PATTERN, "release/1.2")
        for bad in ("-x", "a..b", "x/", "x.", "a b"):
            assert not re.fullmatch(BRANCH_PATTERN, bad), bad
