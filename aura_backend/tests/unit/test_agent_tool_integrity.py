"""Tool registry and permission integrity (agent audit, Phase 2; ADR-058).

* A persona's grant is a ceiling, not a promise: every granted tool is registered by default or is
  explicitly classified as conditional, with the condition that registers it.
* ``GET /api/v3/agents`` advertises only what the caller can use.
* A persona's risk ceiling covers its tools and is exactly their maximum, or is waived in writing.
* A capability bound to one persona (the Engineer's) is not reachable from another persona's turn.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aura_core.agents.registry import CONDITIONAL_TOOLS, RISK_CEILING_WAIVERS
from aura_core.api import Principal, build_app
from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.domain.tools import PERSONA_BOUND_CAPABILITIES, ToolSensitivity
from aura_core.kernel import TurnRequest
from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.ports.runtime import ToolContext

CORE = Path(__file__).resolve().parents[2] / "aura_core"
ENGINEER_CAPS = ("engineer_agent",)


def _restricted(container):
    return [s for s in container.agents if s.allowed_tools is not None]


# Every opt-in the CONDITIONAL_TOOLS table names, set at once, to check each claim.
OPT_INS = {
    "AURA_TOOLS_HTTP_ALLOWED_HOSTS": "example.com",
    "AURA_WEB_SEARCH_URL": "http://localhost:8080",
    "AURA_OPEN_EXEC_TOOLS_ENABLED": "true",
    "AURA_OPS_PLATFORM_ORIGINS": "https://example.com",
    "AURA_PERSONAL_OS_HIDDEN_KINDS": "none",
}


@pytest.fixture
def opted_in(tmp_path, monkeypatch):
    monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", str(tmp_path))
    for key, value in OPT_INS.items():
        monkeypatch.setenv(key, value)
    # ``ocr_image`` also needs an OCR engine, and ``Container._build_ocr_engine`` builds one only when
    # the host has the ``tesseract`` binary. Pin "absent" so this fixture means the same on a laptop
    # and on CI's image (which installs tesseract); the engine-present case has its own test below.
    monkeypatch.setattr("aura_core.adapters.tesseract_ocr.tesseract_available", lambda: False)
    # The open-exec tools also need a server-side sandbox to register (KAN-201); stand one in.
    from aura_core.adapters.coding_fakes import InMemorySandboxRunner

    monkeypatch.setattr(Container, "server_sandbox_runner", property(lambda self: InMemorySandboxRunner()))
    return Container(load_settings(refresh=True, validate=False))


class TestEveryGrantedToolIsRegisteredOrClassified:
    async def test_no_granted_tool_is_silently_missing(self, container) -> None:
        await container.startup()
        registered = set(container.tools.names())
        unclassified = {
            spec.id: sorted(
                t for t in spec.allowed_tools if t not in registered and t not in CONDITIONAL_TOOLS
            )
            for spec in _restricted(container)
        }
        unclassified = {k: v for k, v in unclassified.items() if v}
        assert not unclassified, (
            f"granted but neither registered nor in CONDITIONAL_TOOLS: {unclassified}"
        )

    async def test_the_table_has_no_stale_or_misspelt_entries(self, container) -> None:
        await container.startup()
        registered = set(container.tools.names())
        granted = {t for s in _restricted(container) for t in s.allowed_tools}
        source = "\n".join(
            p.read_text(encoding="utf-8") for p in (CORE / "tools").rglob("*.py")
        )
        for name in CONDITIONAL_TOOLS:
            assert name in granted, f"{name} is classified conditional but no persona is granted it"
            assert name not in registered, f"{name} is registered by default, so not conditional"
            assert re.search(rf'["\']{re.escape(name)}["\']', source), f"{name}: no such tool in tools/"

    async def test_the_documented_conditions_really_register_the_tools(self, opted_in) -> None:
        await opted_in.startup()
        registered = set(opted_in.tools.names())
        by_condition = {
            "fetch_url": "AURA_TOOLS_HTTP_ALLOWED_HOSTS", "web_search": "AURA_WEB_SEARCH_URL",
            "generate_and_run_tests": "OPEN_EXEC", "analyze_test_quality": "OPEN_EXEC",
            "compare_images": "FILES_ROOT", "inspect_spreadsheet": "FILES_ROOT",
            "parse_document": "FILES_ROOT", "transcribe_audio": "FILES_ROOT",
            "search_repository": "FILES_ROOT", "read_notebook": "FILES_ROOT",
            "check_platform_health": "OPS_PLATFORM_ORIGINS",
            "verify_release_health": "HTTP hosts + analysis",
            "propose_event": "PERSONAL_OS_HIDDEN_KINDS", "create_calendar_event": "PERSONAL_OS_HIDDEN_KINDS",
            "propose_expense": "PERSONAL_OS_HIDDEN_KINDS", "propose_income": "PERSONAL_OS_HIDDEN_KINDS",
            "create_finance_record": "PERSONAL_OS_HIDDEN_KINDS",
            "propose_health_log": "PERSONAL_OS_HIDDEN_KINDS", "create_health_record": "PERSONAL_OS_HIDDEN_KINDS",
        }
        missing = sorted(t for t in by_condition if t not in registered)
        assert not missing, f"documented opt-in did not register: {missing}"
        # The conditions that need more than a setting stay unregistered here, as documented.
        for t in ("ocr_image", "analyze_image_requirements", "clone_repository", "deploy_release"):
            assert t not in registered and t in CONDITIONAL_TOOLS

    @pytest.mark.parametrize("engine_present", [False, True])
    async def test_ocr_image_is_registered_exactly_when_an_ocr_engine_is_built(
        self, tmp_path, monkeypatch, engine_present
    ) -> None:
        # The documented condition is "a files root AND an OCR engine". Both halves are exercised
        # without depending on the host: availability is pinned, and a stand-in engine replaces
        # ``TesseractOcrEngine`` (whose constructor would otherwise need the real binary).
        monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", str(tmp_path))
        monkeypatch.setattr(
            "aura_core.adapters.tesseract_ocr.tesseract_available", lambda: engine_present
        )
        monkeypatch.setattr(
            "aura_core.adapters.tesseract_ocr.TesseractOcrEngine", lambda **_: object()
        )
        container = Container(load_settings(refresh=True, validate=False))
        await container.startup()
        assert ("ocr_image" in set(container.tools.names())) is engine_present
        assert "ocr_image" in CONDITIONAL_TOOLS


def _app(container, caps=()):
    async def authenticator(request):
        return Principal(user_id=UserId("u"), email="", role="User", capabilities=caps,
                         email_verified=True)

    return build_app(container, authenticator=authenticator)


def _agents(container, caps=()):
    from fastapi.testclient import TestClient

    with TestClient(_app(container, caps)) as client:
        response = client.get("/api/v3/agents", headers={"authorization": "Bearer u"})
    assert response.status_code == 200, response.text
    return {a["id"]: a for a in response.json()["agents"]}


class TestAgentsEndpointAdvertisesOnlyUsableTools:
    async def test_research_agent_does_not_advertise_fetch_url_by_default(self, container) -> None:
        research = _agents(container)["research_agent"]
        assert "fetch_url" not in research["allowed_tools"]
        assert "web_search" not in research["allowed_tools"]
        gone = {u["name"]: u for u in research["unavailable_tools"]}
        assert gone["fetch_url"]["reason"] == "not_registered"
        assert "AURA_TOOLS_HTTP_ALLOWED_HOSTS" in gone["fetch_url"]["condition"]

    async def test_every_advertised_tool_is_registered(self, container) -> None:
        await container.startup()
        registered = set(container.tools.names())
        for agent_id, agent in _agents(container, ENGINEER_CAPS).items():
            assert set(agent["available_tools"]) <= registered, agent_id
            if agent["allowed_tools"] is not None:
                assert set(agent["allowed_tools"]) == set(agent["available_tools"]), agent_id

    async def test_the_tool_appears_once_a_deployment_opts_in(self, opted_in) -> None:
        research = _agents(opted_in)["research_agent"]
        assert "fetch_url" in research["allowed_tools"]
        assert "fetch_url" not in {u["name"] for u in research["unavailable_tools"]}

    async def test_a_caller_without_the_capability_is_not_offered_engineer_tools(self, container) -> None:
        engineer = _agents(container, caps=())["engineer"]
        assert "edit_file" not in engineer["available_tools"]
        assert engineer["usable"] is False

    async def test_the_orchestrator_is_not_offered_engineer_tools(self, container) -> None:
        agents = _agents(container, ENGINEER_CAPS)
        assert "edit_file" in agents["engineer"]["available_tools"]
        assert "edit_file" not in agents["orchestrator"]["available_tools"]
        assert agents["orchestrator"]["allowed_tools"] is None  # still "unrestricted by grant"


class TestRiskCeilings:
    async def test_every_ceiling_covers_its_tools_and_is_exact_or_waived(self, opted_in) -> None:
        await opted_in.startup()
        registered = set(opted_in.tools.names())
        for spec in _restricted(opted_in):
            granted = [t for t in spec.allowed_tools if t in registered]
            ceiling_needed = max(
                (opted_in.tools.spec(t).sensitivity for t in granted), default=ToolSensitivity.PUBLIC
            )
            assert spec.risk_ceiling >= ceiling_needed, (
                f"{spec.id}: ceiling {spec.risk_ceiling.name} is below its tools' "
                f"{ceiling_needed.name}, so a granted tool is silently unusable"
            )
            if spec.id not in RISK_CEILING_WAIVERS:
                assert spec.risk_ceiling == ceiling_needed, (
                    f"{spec.id}: ceiling {spec.risk_ceiling.name} is above its tools' maximum "
                    f"{ceiling_needed.name}; lower it or add a waiver with the reason"
                )

    def test_the_research_agent_ceiling_is_personal(self) -> None:
        from aura_core.agents import build_default_agent_registry

        assert build_default_agent_registry().get("research_agent").risk_ceiling is (
            ToolSensitivity.PERSONAL
        )

    def test_every_waiver_names_a_persona_and_a_reason(self, container) -> None:
        ids = {s.id for s in container.agents}
        assert set(RISK_CEILING_WAIVERS) <= ids
        assert all(len(reason) > 40 for reason in RISK_CEILING_WAIVERS.values())


def _gated(container) -> set[str]:
    return {
        n for n in container.tools.names()
        if container.tools.spec(n).required_capability in PERSONA_BOUND_CAPABILITIES
    }


class TestEngineerToolsDoNotRideOnTheOrchestrator:
    """Option A (ADR-058): the Engineer's consent, workload, memory scope and loop budget are fixed
    from the resolved persona at turn start, so its tools are not reachable from another persona."""

    async def test_the_orchestrator_is_not_advertised_engineer_tools(self, container) -> None:
        await container.startup()
        gated = _gated(container)
        assert gated, "the default registry has engineer-gated tools for this to mean anything"
        for agent, expect_visible in (("orchestrator", False), ("engineer", True)):
            request = TurnRequest(message="x", user_id=UserId("u"), agent=agent,
                                  capabilities=ENGINEER_CAPS)
            names = {d["name"] for d in await container.kernel._tool_declarations(request)}
            assert bool(names & gated) is expect_visible, agent

    async def test_policy_refuses_the_call_even_if_it_were_requested(self, container) -> None:
        await container.startup()
        from aura_core.domain.messages import ToolCall
        from aura_core.domain.identifiers import ToolCallId

        orchestrator = TurnRequest(message="x", user_id=UserId("u"), agent="orchestrator",
                                   capabilities=ENGINEER_CAPS)
        context = container.kernel._tool_context(orchestrator, False)
        assert context.withheld_capabilities == PERSONA_BOUND_CAPABILITIES
        result, report = await container.tools.execute(
            ToolCall(id=ToolCallId("c1"), name="edit_file",
                     arguments={"path": "a.txt", "find": "a", "replace": "b"}),
            context, capabilities=ENGINEER_CAPS,
        )
        assert not report.allowed and report.policy_reason == "capability_bound_to_persona"
        assert not result.ok

    async def test_the_engineer_itself_is_not_withheld_anything(self, container) -> None:
        await container.startup()
        request = TurnRequest(message="x", user_id=UserId("u"), agent="engineer",
                              capabilities=ENGINEER_CAPS)
        assert container.kernel._tool_context(request, False).withheld_capabilities == frozenset()

    async def test_a_turn_that_plans_an_engineer_tool_on_the_orchestrator_is_refused(self, container) -> None:
        await container.startup()

        async def plan(goal, *, available_tools=(), **_kw):
            step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="delete_file",
                            description="delete", arguments={"path": "x.txt"})
            return Plan(id=PlanId.new(), goal=goal, steps=(step,))

        container.kernel._deps.planner.plan = plan
        result = await container.kernel.run(TurnRequest(
            message="delete x.txt", user_id=UserId("bypass-user"), agent="orchestrator",
            capabilities=ENGINEER_CAPS, plan=True,
        ))
        tools = result.telemetry.tools
        assert tools and not tools[0].allowed and not tools[0].ok

    async def test_delegating_to_the_engineer_keeps_the_engineers_tools(self, container) -> None:
        """The supported route to Engineer work stays open: the sub-turn *is* the Engineer, so its
        consent and workload checks run (``_require_engineer_consent`` keys on the resolved persona)."""
        await container.startup()
        # With neither a paired desktop nor a server sandbox the kernel hides write tools (audit
        # T-13); this container has one, as a deployment that runs Engineer work does.
        container.kernel._deps.sandbox_runner = InMemorySandboxRunner()
        sub = TurnRequest(message="x", user_id=UserId("u"), agent="engineer",
                          capabilities=ENGINEER_CAPS, delegation_depth=1)
        names = {d["name"] for d in await container.kernel._tool_declarations(sub)}
        assert "edit_file" in names
        assert container.kernel._workload_hint(sub).workload.value == "engineer"


class TestCodingAgentIsHonestAboutWhatItCanDo:
    """Audit F10: the persona's prompt and description must match its tools. It holds code analysis
    tools over text it is given; it has no file, command, test or repository tool."""

    FILE_OR_COMMAND = {
        "read_file", "write_file", "write_files", "edit_file", "delete_file", "rename_file",
        "list_files", "run_command", "clone_repository", "git_status", "git_diff", "git_commit",
        "git_push", "git_checkout_branch", "open_workspace", "generate_and_run_tests",
    }

    def test_it_holds_no_file_command_or_repository_tool(self) -> None:
        from aura_core.agents import build_default_agent_registry

        granted = build_default_agent_registry().get("coding_agent").allowed_tools
        assert not (granted & self.FILE_OR_COMMAND), sorted(granted & self.FILE_OR_COMMAND)
        assert not any(t.startswith("github_") for t in granted)

    def test_it_holds_no_engineer_bound_tool(self, container) -> None:
        spec = container.agents.get("coding_agent")
        registered = {n for n in container.tools.names()
                      if container.tools.spec(n).required_capability in PERSONA_BOUND_CAPABILITIES}
        assert not (set(spec.allowed_tools) & registered)

    def test_the_prompt_states_the_limit_and_points_to_the_engineer(self) -> None:
        from aura_core.prompts import build_default_registry

        registry = build_default_registry()
        template = registry.get("system.coding_agent")
        text = template.render({"fence_rules": "", "capabilities": "calculator"}).text
        assert template.version == "1.3.0"
        assert "cannot open files, run code or use a repository" in text
        assert "Engineer" in text
        assert "No files, commands or repository access" in template.description

    def test_the_description_is_what_the_agents_endpoint_shows(self, container) -> None:
        coding = _agents(container)["coding_agent"]
        assert "No files, commands or repository access" in coding["description"]
        assert "Engineer" in coding["description"]
        assert coding["allowed_tools"] and "analyze_python_ast" in coding["allowed_tools"]

    def test_the_previous_prompt_stays_registered_for_rollback(self) -> None:
        from aura_core.prompts import build_default_registry

        assert "1.2.0" in build_default_registry().versions("system.coding_agent")
