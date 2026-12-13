"""TL-001 / SEC-TL-01 / SEC-TL-02 (owner decision D-2): the operator read tools are staff-only.

``query_telemetry``, ``check_platform_health`` and ``list_workflow_runs`` read the operator's own logs,
metrics and CI with the operator's tokens, and that data covers every tenant. With an ops source
configured, a plain user must be neither offered the tools nor able to run them, on every persona,
including the unrestricted orchestrator. The real container and kernel, a real registry and policy;
no network is reached (every denial comes before a tool body runs).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from aura_core.adapters.runtime import InMemoryAuditSink
from aura_core.agents.registry import build_default_agent_registry
from aura_core.config.settings import AuraSettings, load_settings
from aura_core.container import Container
from aura_core.domain.errors import ConfigurationError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.kernel import TurnRequest
from aura_core.ports.runtime import ToolContext
from aura_core.security.role_capabilities import OPS_READ, capabilities_for_role
from aura_core.tools.policy import ToolPolicy

OPS_TOOLS = ("query_telemetry", "check_platform_health", "list_workflow_runs")
PERSONAS = [spec.id for spec in build_default_agent_registry()]


@pytest.fixture
def ops_container() -> Container:
    base = load_settings(refresh=True, validate=False)
    ops = replace(
        base.ops, loki_url="https://loki.example.com", platform_origins=("https://aura.example.com",),
        deploy_workflows=("deploy-backend.yml",),
    )
    github = replace(base.github, enabled=True, default_owner="o", default_repo="r") \
        if hasattr(base, "github") else None
    settings = replace(base, ops=ops, **({"github": github} if github is not None else {}))
    return Container(settings)


def caps_for(role: str) -> tuple[str, ...]:
    return capabilities_for_role(AuraSettings.from_env().security, role)


def request(agent: str, caps: tuple[str, ...]) -> TurnRequest:
    return TurnRequest(message="hi", user_id=UserId("u-1"), agent=agent, capabilities=caps)


def test_the_ops_tools_are_registered_so_the_denials_below_are_not_vacuous(ops_container) -> None:
    missing = [name for name in OPS_TOOLS[:2] if name not in ops_container.tools]
    assert not missing, f"the fixture must register the tools it then proves are hidden: {missing}"


@pytest.mark.parametrize("persona", PERSONAS)
@pytest.mark.parametrize("role", ["User", "Premium", "Moderator", "Admin"])
async def test_a_non_staff_caller_is_not_offered_the_tools_on_any_persona(ops_container, persona, role) -> None:
    await ops_container.startup()
    offered = {d["name"] for d in await ops_container.kernel._tool_declarations(request(persona, caps_for(role)))}
    assert not offered & set(OPS_TOOLS), (persona, role, offered & set(OPS_TOOLS))


@pytest.mark.parametrize("role", ["SuperAdmin", "Developer"])
async def test_staff_are_offered_the_tools_on_the_orchestrator(ops_container, role) -> None:
    await ops_container.startup()
    offered = {d["name"] for d in await ops_container.kernel._tool_declarations(
        request("orchestrator", caps_for(role)))}
    registered = {n for n in OPS_TOOLS if n in ops_container.tools}
    assert registered and registered <= offered


@pytest.mark.parametrize("persona", PERSONAS)
async def test_policy_denies_a_caller_without_ops_read_with_a_capability_reason(ops_container, persona) -> None:
    for name in (n for n in OPS_TOOLS if n in ops_container.tools):
        spec = ops_container.tools.get(name, capabilities=(OPS_READ,)).spec
        context = ToolContext(user_id=UserId("u-1"), correlation_id="c", deadline_s=30.0, agent_id=persona)
        decision = ToolPolicy().evaluate(spec, context=context, capabilities=())
        assert not decision.allowed, (persona, name)
        assert "capab" in decision.reason, decision.reason


async def test_a_crafted_plan_step_is_denied_and_audited_and_reaches_nothing(ops_container) -> None:
    """Acceptance 3: bypass the declarations and call the registry the way a plan step would."""
    audit = InMemoryAuditSink()
    registry = ops_container.tools
    registry._audit = audit  # the real registry, with an audit sink this test can read
    registry._record_sink = None
    for name in (n for n in OPS_TOOLS if n in registry):
        context = ToolContext(user_id=UserId("plain-user"), correlation_id=f"c-{name}", deadline_s=30.0,
                              agent_id="orchestrator")
        result, _ = await registry.execute(
            ToolCall(id=ToolCallId.new(), name=name, arguments={}), context, capabilities=(), confirmed=True)
        assert not result.ok, name
    denied = [e for e in audit._events if e.action in {f"tool.{n}" for n in OPS_TOOLS}]
    assert denied and all(e.outcome == "denied" for e in denied), [(e.action, e.outcome) for e in audit._events]
    assert all(e.actor == "plain-user" for e in denied)


def test_only_staff_roles_carry_the_capability_and_this_is_the_one_place_it_is_granted() -> None:
    granted = {role for role in ("User", "Premium", "Moderator", "Developer", "Admin", "SuperAdmin", "")
               if OPS_READ in caps_for(role)}
    assert granted == {"Developer", "SuperAdmin"}


# --- SEC-TL-02: boot refuses a configuration that would expose telemetry -------------------------


def _with(roles: tuple[str, ...], **ops) -> AuraSettings:
    settings = AuraSettings.from_env()
    return replace(settings, security=replace(settings.security, ops_read_roles=roles),
                   ops=replace(settings.ops, **ops))


def _problems(settings: AuraSettings) -> list[str]:
    try:
        settings.validate()
    except ConfigurationError as exc:
        return list(exc.details["problems"])
    return []


@pytest.mark.parametrize("role", ["User", "Premium", "Moderator", "Guest"])
def test_a_non_staff_role_in_the_list_is_refused_at_boot(role) -> None:
    assert any("AURA_OPS_READ_ROLES" in p and role in p for p in _problems(_with(("SuperAdmin", role))))


def test_an_empty_list_with_a_source_configured_is_refused_at_boot() -> None:
    problems = _problems(_with((), loki_url="https://loki.example.com"))
    assert any("AURA_OPS_READ_ROLES is empty" in p for p in problems)


def test_an_empty_list_with_no_source_is_fine_and_so_are_the_staff_defaults() -> None:
    assert not [p for p in _problems(_with(())) if "AURA_OPS_READ_ROLES" in p]
    assert not [p for p in _problems(_with(("SuperAdmin", "Developer"), loki_url="https://loki.example.com"))
                if "AURA_OPS_READ_ROLES" in p]
    assert not [p for p in _problems(_with(("Admin",))) if "AURA_OPS_READ_ROLES" in p]
