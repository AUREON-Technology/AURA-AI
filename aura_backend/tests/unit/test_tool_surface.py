"""The model-facing tool surface: description length and field names (audit T-18, KAN-56).

Every registered tool is checked, not a sample, so a new tool cannot reintroduce a second naming
convention or a description the planner prompt pays for twice. The Engineer tools -- the ones a
model drives without a human reading each call -- are held to the stricter shape KAN-56 asks for:
purpose, arguments, return value, and when *not* to use the tool.
"""

from __future__ import annotations

import dataclasses

import re

import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient, InMemorySandboxRunner
from aura_core.adapters.memory_stores import InMemoryWorkspaceStore
from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.tools import ToolSpec
from aura_core.tools.coding import build_github_tools, build_sandbox_tools
from aura_core.tools.workspaces import WorkspaceManager

#: Longest description any registered tool may have. The planner prompt lists every granted tool
#: (KAN-14), so this is a budget, not a style rule; the longest today is about 700.
MAX_DESCRIPTION_CHARS = 800
#: The Engineer tools carry more to say (return value, when not to use) in less room.
MAX_ENGINEER_DESCRIPTION_CHARS = 650

_SNAKE_CASE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
#: One spelling per concept for Engineer fields. A path field is `path`, `paths` or `*_path`
#: (plus `path_prefix`); the aliases below are what it used to be spelled as.
_BANNED_ENGINEER_FIELDS = {
    "file", "filename", "filepath", "file_path", "dir", "directory", "folder",
    "destination", "dest", "dest_path", "target_path",
    "text", "contents", "body_text", "data",
    "timeout", "timeout_seconds", "timeout_ms", "max_seconds",
}


def _engineer_tools() -> list:
    """The file, command, git, workspace, dev and GitHub tools, built with every optional group on
    (a workspace manager and a code host), so the workspace and push tools are covered too."""
    runner = InMemorySandboxRunner()
    manager = WorkspaceManager(runner=runner, store=InMemoryWorkspaceStore(), min_free_memory_mb=0)

    async def code_host(_user_id):
        return InMemoryGitHubClient()

    sandbox = build_sandbox_tools(
        runner, workspace_manager=manager, code_host_resolver=code_host, host_git=object(),
        token_resolver=None,
    )
    return [*sandbox, *build_github_tools(InMemoryGitHubClient())]


@pytest.fixture(scope="module")
def specs() -> dict[str, ToolSpec]:
    """Every tool the default container registers, plus the GitHub tools it only registers when a
    token is configured, and the record-creating tools it withholds while their screens are hidden
    (``AURA_PERSONAL_OS_HIDDEN_KINDS``)."""
    settings = load_settings(refresh=True, validate=False)
    settings = dataclasses.replace(
        settings, tools=dataclasses.replace(settings.tools, personal_os_hidden_kinds=())
    )
    container = Container(settings)
    found = {name: container.tools.get(name).spec for name in container.tools.names()}
    for tool in _engineer_tools():
        found.setdefault(tool.spec.name, tool.spec)
    return found


@pytest.fixture(scope="module")
def engineer_specs() -> dict[str, ToolSpec]:
    return {t.spec.name: t.spec for t in _engineer_tools()}


def test_the_surface_is_not_empty(specs, engineer_specs) -> None:
    # Guards the checks below against passing over nothing.
    assert len(specs) > 90
    assert {"write_file", "git_push", "github_create_draft_pull_request", "propose_task"} <= set(specs)
    assert len(engineer_specs) >= 29
    assert {"open_workspace", "clone_repository", "lint_code"} <= set(engineer_specs)


def test_every_description_fits_the_budget(specs) -> None:
    too_long = {n: len(s.description) for n, s in specs.items() if len(s.description) > MAX_DESCRIPTION_CHARS}
    assert not too_long, f"over {MAX_DESCRIPTION_CHARS} characters: {too_long}"


def test_every_field_name_is_snake_case(specs) -> None:
    bad = [(n, p.name) for n, s in specs.items() for p in s.parameters if not _SNAKE_CASE.match(p.name)]
    assert not bad, f"fields must be snake_case, as create_task's are (T-18): {bad}"


def test_propose_and_create_tools_spell_the_same_fields_the_same_way(specs) -> None:
    shared = {
        "propose_task": ("create_task", {"due_date"}),
        "propose_event": ("create_calendar_event", {"start_time", "end_time"}),
        # KAN-143: the health metrics were the one family still spelled two ways
        # (water_intake_ml / calories_consumed / weight against water_ml / calories / weight_kg).
        "propose_health_log": (
            "create_health_record",
            {"water_ml", "sleep_minutes", "calories", "exercise_minutes", "weight_kg"},
        ),
    }
    for propose, (create, fields) in shared.items():
        proposed = {p.name for p in specs[propose].parameters}
        created = {p.name for p in specs[create].parameters}
        assert fields <= proposed, f"{propose} lacks {fields - proposed}"
        assert fields <= created, f"{create} lacks {fields - created}"


def test_no_description_points_the_model_to_cat(specs) -> None:
    pointing = [n for n, s in specs.items() if re.search(r"\bcat\b", s.description)]
    assert not pointing, f"descriptions that name `cat`: {pointing}"


class TestEngineerTools:
    def test_each_description_fits_the_tighter_budget(self, engineer_specs) -> None:
        too_long = {
            n: len(s.description) for n, s in engineer_specs.items()
            if len(s.description) > MAX_ENGINEER_DESCRIPTION_CHARS
        }
        assert not too_long, f"over {MAX_ENGINEER_DESCRIPTION_CHARS} characters: {too_long}"

    def test_each_description_says_what_it_returns(self, engineer_specs) -> None:
        missing = [n for n, s in engineer_specs.items() if "Return" not in s.description]
        assert not missing, f"no stated return value: {missing}"

    def test_each_description_says_when_not_to_use_it(self, engineer_specs) -> None:
        missing = [n for n, s in engineer_specs.items() if "Not for" not in s.description]
        assert not missing, f"no 'Not for ...' guidance: {missing}"

    def test_each_description_names_its_required_arguments(self, engineer_specs) -> None:
        missing = {
            n: [p.name for p in s.parameters if p.required and f"`{p.name}`" not in s.description]
            for n, s in engineer_specs.items()
        }
        missing = {n: m for n, m in missing.items() if m}
        assert not missing, f"required arguments the description does not mention: {missing}"

    def test_every_argument_has_its_own_description(self, engineer_specs) -> None:
        bare = [(n, p.name) for n, s in engineer_specs.items() for p in s.parameters if not p.description.strip()]
        assert not bare, bare

    def test_one_spelling_per_concept(self, engineer_specs) -> None:
        banned = [
            (n, p.name) for n, s in engineer_specs.items() for p in s.parameters
            if p.name in _BANNED_ENGINEER_FIELDS
        ]
        assert not banned, f"use the agreed spelling (path/paths/*_path, content, timeout_s): {banned}"

    def test_seconds_are_always_spelled_with_an_s_suffix(self, engineer_specs) -> None:
        wrong = [
            (n, p.name) for n, s in engineer_specs.items() for p in s.parameters
            if re.search(r"(timeout|seconds|duration)", p.name) and not p.name.endswith("_s")
        ]
        assert not wrong, wrong
