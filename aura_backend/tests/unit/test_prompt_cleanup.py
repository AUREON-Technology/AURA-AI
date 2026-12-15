"""KAN-148: the built-in prompts do not contradict themselves or name tools that do not exist."""

from __future__ import annotations

import re

from aura_core.agents.registry import build_default_agent_registry
from aura_core.prompts import build_default_registry

_PLAN = {"goal": "g", "tools": "", "max_steps": "12"}


def _plan_text(authoring: bool) -> str:
    registry = build_default_registry()
    variables = {**_PLAN, **({"authoring": "true"} if authoring else {})}
    return registry.render("task.plan_decomposition", variables).text


def test_the_planner_prompt_does_not_forbid_the_step_kind_it_teaches() -> None:
    """With authoring on, the prompt both said "kind is exactly tool or respond" and taught a
    ``generate`` step. It now says the exception out loud; without authoring it never mentions it."""
    plain, authoring = _plan_text(False), _plan_text(True)
    assert "generate" not in plain
    assert 'Exception on this turn: "generate" is also a valid kind' in authoring
    assert authoring.index("Exception on this turn") < authoring.index("To create or replace a file")


def test_the_paired_engineer_prompt_does_not_claim_the_model_runs_commands_itself() -> None:
    """The kernel's planner runs tools; a model's own tool-call frames execute nothing (ADR-006).
    The paired-desktop paragraph said "run commands in it directly" while the closing line said
    "planning runs tools, not you"."""
    body = " ".join(build_default_registry().get("system.engineer").body.split())
    assert "directly" not in body.split("{{#desktop_paired}}")[1].split("{{/desktop_paired}}")[0]
    assert "(the plan runs them)" in body
    assert "Planning runs tools, not you" in body


def test_every_tool_a_persona_prompt_names_is_one_the_platform_defines() -> None:
    """A stale tool name in a prompt makes a model ask for something that cannot run."""
    prompts = build_default_registry()
    known: set[str] = set()
    for agent in build_default_agent_registry():
        known |= set(agent.allowed_tools or ())
    for prompt_id in ("system.engineer", "task.plan_decomposition"):
        body = prompts.get(prompt_id).body
        named = set(re.findall(r"`([a-z_]+)`", body)) | set(re.findall(r'"tool": "([a-z_]+)"', body))
        missing = {n for n in named if n not in known}
        assert not missing, f"{prompt_id} names tools no persona is granted: {sorted(missing)}"
