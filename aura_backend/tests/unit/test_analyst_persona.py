"""The ``analyst`` persona (owner decision D-6): it reads and plans, and cannot act.

It studies a submitted project and writes the plan the user approves before any Engineer work
starts, so a tool that changes anything would defeat the approval it exists to ask for.
"""

from __future__ import annotations

from aura_core.agents import build_default_agent_registry
from aura_core.domain.tools import ToolSensitivity
from aura_core.prompts.library import AGENT_PROMPT_IDS, BUILTIN_PROMPTS

PLAN_SECTIONS = (
    "## Summary", "## Milestones", "## Acceptance criteria", "## Assumptions", "## Questions",
    "## Complexity",
)


def _analyst():
    spec = build_default_agent_registry().get("analyst")
    assert spec is not None and spec.id == "analyst"
    return spec


def test_the_analyst_holds_no_side_effecting_tool(container) -> None:
    spec = _analyst()
    assert spec.allowed_tools, "an empty grant would make this test vacuous"
    registered = set(container.tools.names())
    granted = sorted(n for n in spec.allowed_tools if n in registered)
    assert granted, "none of the analyst's tools is registered; the check below would be vacuous"
    acting = [n for n in granted if container.tools.spec(n).side_effecting]
    assert acting == [], f"the analyst could act without approval: {acting}"
    assert not spec.permits_tool("write_file") and not spec.permits_tool("github_create_draft_pull_request")


def test_the_analyst_ceiling_is_personal_and_it_needs_no_engineer_capability() -> None:
    spec = _analyst()
    assert spec.risk_ceiling == ToolSensitivity.PERSONAL
    assert "engineer_agent" not in spec.required_capabilities


def test_the_analyst_prompt_names_the_plan_sections() -> None:
    template = next(t for t in BUILTIN_PROMPTS if t.id == AGENT_PROMPT_IDS["analyst"])
    values = {v.name: "x" for v in template.variables if v.required}
    values["fence_rules"] = ""
    text = template.render(values).text
    for heading in PLAN_SECTIONS:
        assert heading in text, heading
    assert "Engineer" in text  # it is told the implementation is someone else's job
