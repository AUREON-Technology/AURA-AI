"""Prompt templates have a consumer (agent audit, Phase 4).

* ``system.orchestrator`` 1.3.0 dropped ``user_profile``: nothing ever supplied it, and a profile
  written from memory would put memory text on the SYSTEM channel (ADR-006).
* Four ``task.*`` templates (intent classification, memory extraction, query expansion, reflection)
  had no consumer and were removed; this keeps new dead templates and unfed variables out.
"""

from __future__ import annotations

import re
from pathlib import Path

from aura_core.prompts import build_default_registry

CORE = Path(__file__).resolve().parents[2] / "aura_core"
REMOVED = ("task.intent_classification", "task.memory_extraction",
           "task.query_expansion", "task.reflection")


def _source() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in CORE.rglob("*.py"))


class TestNoDeadTemplates:
    def test_the_four_unused_templates_are_gone(self) -> None:
        assert not set(REMOVED) & set(build_default_registry().ids())

    def test_every_template_is_referenced_by_code(self) -> None:
        source = _source()
        unused = []
        for template_id in build_default_registry().ids():
            # one occurrence is the template's own `id="..."`; any other is a consumer
            if len(re.findall(re.escape(f'"{template_id}"'), source)) < 2:
                unused.append(template_id)
        assert not unused, f"templates nothing renders or maps to a persona: {unused}"

    def test_every_optional_system_variable_is_supplied_by_the_kernel(self) -> None:
        kernel = (CORE / "kernel" / "kernel.py").read_text(encoding="utf-8")
        registry = build_default_registry()
        unfed = []
        for template_id in registry.ids():
            if not template_id.startswith("system."):
                continue
            for variable in registry.get(template_id).variables:
                if f'"{variable.name}"' not in kernel:
                    unfed.append(f"{template_id}:{variable.name}")
        assert not unfed, f"declared but never supplied: {unfed}"


class TestOrchestratorPrompt:
    def test_user_profile_is_gone_from_the_current_version(self) -> None:
        template = build_default_registry().get("system.orchestrator")
        assert template.version == "1.3.0"
        assert "user_profile" not in {v.name for v in template.variables}
        assert "user_profile" not in template.body

    def test_the_previous_version_stays_registered_for_rollback(self) -> None:
        registry = build_default_registry()
        assert "1.2.0" in registry.versions("system.orchestrator")
        assert registry.get("system.orchestrator", version="1.2.0").version == "1.2.0"

    def test_the_orchestrator_prompt_carries_no_delegation_text(self) -> None:
        """Pinned prompt text is reserved before packing, so on the 400-token default cap every token
        competes with tool output. The planner, not this prompt, chooses `delegate_to_agent`; its
        guidance lives in the tool's description (see ``TestDelegationGuidance``)."""
        template = build_default_registry().get("system.orchestrator")
        text = template.render({"fence_rules": "", "capabilities": "delegate_to_agent"}).text
        assert "delegate_to_agent" in text  # only the tool list names it
        assert "read-only" not in text

    def test_the_prompt_is_no_larger_than_before_the_audit(self) -> None:
        registry = build_default_registry()
        values = {"fence_rules": "", "capabilities": "delegate_to_agent, calculator"}
        before = registry.get("system.orchestrator", version="1.2.0").render(values).text
        now = registry.get("system.orchestrator").render(values).text
        assert len(now) <= len(before)


class TestDelegationGuidance:
    def test_the_limit_leads_the_tool_description_so_a_clipped_line_still_shows_it(self, container) -> None:
        description = container.tools.spec("delegate_to_agent").description
        assert description.startswith("Read-only sub-tasks only")
        head = description[:100]  # the planner's per-tool line is clipped to ~100 characters
        assert "refused" in head and "confirmation" in head

    def test_it_still_says_to_write_a_standalone_instruction(self, container) -> None:
        assert "standalone instruction" in container.tools.spec("delegate_to_agent").description
