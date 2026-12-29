"""SaaS P1-E: the customer Engineer switch, what it refuses to run beside, and the desktop role cap."""

from __future__ import annotations

from dataclasses import replace

import pytest

from aura_core.config.settings import AuraSettings
from aura_core.domain.errors import ConfigurationError


_RAILWAY_IDS = {
    "railway_project_id": "11111111-1111-1111-1111-111111111111",
    "railway_service_id": "22222222-2222-2222-2222-222222222222",
    "railway_environment_id": "33333333-3333-3333-3333-333333333333",
}


def _on(**sections):
    settings = AuraSettings.from_env()
    settings = replace(settings, security=replace(settings.security, engineer_for_customers=True))
    for name, changes in sections.items():
        settings = replace(settings, **{name: replace(getattr(settings, name), **changes)})
    return settings


def _accepted(settings) -> None:
    """``validate()``, naming what it refused: the exception's own text does not, and a failure
    here that happens only in one environment is otherwise undiagnosable."""
    try:
        settings.validate()
    except ConfigurationError as exc:
        pytest.fail(f"refused: {exc.details['problems']}")


def _refused(settings, word: str) -> None:
    with pytest.raises(ConfigurationError) as exc:
        settings.validate()
    assert any(word in problem for problem in exc.value.details["problems"]), exc.value.details


def test_switch_defaults_off(monkeypatch) -> None:
    monkeypatch.delenv("AURA_ENGINEER_FOR_CUSTOMERS", raising=False)
    assert AuraSettings.from_env().security.engineer_for_customers is False
    monkeypatch.setenv("AURA_ENGINEER_FOR_CUSTOMERS", "true")
    assert AuraSettings.from_env().security.engineer_for_customers is True


def test_switch_alone_is_valid() -> None:
    _accepted(_on())


def test_switch_no_longer_refuses_the_server_sandbox() -> None:
    """ADR-072 decision 2: the sandbox clause is replaced by the per-request gate
    (``tools/cloud_gate.py``, ``tests/unit/test_cloud_gate.py``). Only this clause moved."""
    _accepted(_on(sandbox={"enabled": True}))


def test_customer_sandbox_flag_defaults_off(monkeypatch) -> None:
    monkeypatch.delenv("AURA_SANDBOX_CUSTOMERS_ENABLED", raising=False)
    assert AuraSettings.from_env().sandbox.customers_enabled is False
    monkeypatch.setenv("AURA_SANDBOX_CUSTOMERS_ENABLED", "true")
    assert AuraSettings.from_env().sandbox.customers_enabled is True


def test_test_accounts_default_to_nobody_and_reach_the_gate(monkeypatch) -> None:
    from aura_core.container import Container

    monkeypatch.delenv("AURA_SANDBOX_TEST_ACCOUNTS", raising=False)
    assert AuraSettings.from_env().sandbox.test_accounts == ()
    monkeypatch.setenv("AURA_SANDBOX_TEST_ACCOUNTS", " 1234567890123456 , aBcDeFgHiJkLmNoPqRsTuVwXyZ12,, ")
    settings = AuraSettings.from_env()
    assert settings.sandbox.test_accounts == ("1234567890123456", "aBcDeFgHiJkLmNoPqRsTuVwXyZ12")
    assert settings.sandbox.customers_enabled is False  # naming a tester never opens it to customers
    assert Container(settings).cloud_gate._test_accounts == frozenset(settings.sandbox.test_accounts)


@pytest.mark.parametrize("entry", ["someone@example.com", "*", "two words", "a/b", "'quoted'"])
def test_a_test_account_that_is_not_an_id_is_refused_without_repeating_it(entry) -> None:
    settings = _on(sandbox={"test_accounts": ("1234567890123456", entry)})
    _refused(settings, "SANDBOX_TEST_ACCOUNTS")
    with pytest.raises(ConfigurationError) as exc:
        settings.validate()
    assert entry not in str([p for p in exc.value.details["problems"] if "TEST_ACCOUNTS" in p])


def test_test_accounts_need_per_person_github() -> None:
    listed = {"enabled": True, "test_accounts": ("1234567890123456",)}
    _refused(_on(sandbox=listed, github={"enabled": False, "oauth_enabled": False}), "SANDBOX_TEST_ACCOUNTS")
    _accepted(_on(sandbox=listed, github={"enabled": False, "oauth_enabled": True}))


def test_customer_sandbox_needs_per_person_github() -> None:
    """A customer's cloud session uses their own GitHub; without OAuth they could never connect."""
    _refused(_on(sandbox={"enabled": True, "customers_enabled": True},
                 github={"enabled": False, "oauth_enabled": False}), "SANDBOX_CUSTOMERS_ENABLED")
    _accepted(_on(sandbox={"enabled": True, "customers_enabled": True},
                  github={"enabled": False, "oauth_enabled": True}))


@pytest.mark.parametrize("sections, word", [
    ({"github": {"enabled": True, "oauth_enabled": False}}, "GITHUB"),
    ({"mcp": {"enabled": True}}, "MCP"),
    ({"tools": {"require_confirmation_for_side_effects": False}}, "CONFIRMATION"),
    ({"security": {"engineer_for_customers": True, "engineer_agent_roles": ("User",)}}, "ENGINEER_AGENT_ROLES"),
    ({"ops": {"loki_url": "https://loki.example"}}, "OPS_"),
    ({"ops": {"prometheus_url": "https://prom.example"}}, "OPS_"),
    ({"ops": {"tempo_url": "https://tempo.example"}}, "OPS_"),
    ({"ops": _RAILWAY_IDS}, "OPS_RAILWAY"),
    ({"open_tools": {"exec_enabled": True}}, "OPEN_EXEC_TOOLS_ENABLED"),
    ({"tools": {"files_root": "/srv/operator-files"}}, "AURA_TOOLS_FILES_ROOT"),
])
def test_every_other_clause_still_refuses_with_the_customer_sandbox_open(sections, word) -> None:
    """The narrowing must not loosen anything else: with the sandbox on AND opened to customers,
    each remaining startup refusal still fires (shared GitHub token, MCP, `User` in the engineer
    roles, side-effect confirmation, operator telemetry, in-gateway code execution, files root)."""
    base = {"sandbox": {"enabled": True, "customers_enabled": True}}
    if "github" not in sections:
        base["github"] = {"enabled": False, "oauth_enabled": True}
    _refused(_on(**{**base, **sections}), word)


def test_switch_refuses_shared_github_token() -> None:
    _refused(_on(github={"enabled": True, "oauth_enabled": False}), "GITHUB")
    _accepted(_on(github={"enabled": False, "oauth_enabled": True}))


def test_switch_refuses_mcp() -> None:
    _refused(_on(mcp={"enabled": True}), "MCP")


def test_switch_refuses_relaxed_confirmation() -> None:
    _refused(_on(tools={"require_confirmation_for_side_effects": False}), "CONFIRMATION")


def test_consumer_desktop_is_capped_at_user(monkeypatch) -> None:
    from services.rbac import CONSUMER_CHANNELS, CONSUMER_DESKTOP_CHANNEL, get_user_role

    monkeypatch.setenv("SUPERADMIN_EMAILS", "boss@example.com")
    identity = {"uid": "u", "email": "boss@example.com", "email_verified": True, "sign_in_provider": "google.com"}
    assert get_user_role(dict(identity)) == "SuperAdmin"
    assert get_user_role({**identity, "channel": CONSUMER_DESKTOP_CHANNEL}) == "User"
    assert CONSUMER_DESKTOP_CHANNEL == "consumer_desktop" and "consumer_web" in CONSUMER_CHANNELS


def test_switch_refuses_user_in_engineer_roles() -> None:
    """Plan E review #6: a role grant to every User would skip every entitlement gate."""
    _refused(_on(security={"engineer_for_customers": True, "engineer_agent_roles": ("User",)}), "ENGINEER_AGENT_ROLES")


# -- operator-only tools (audit AG-006) ----------------------------------------------------------
#
# With the switch on, a customer's plan grants `engineer_agent`, and the Engineer persona's grant
# names tools that exist only because the operator configured them. Each is a way for a paying
# customer to reach something that belongs to the operator, and `validate()` let the combination
# boot (the checks above cover the sandbox, GitHub, MCP, roles and confirmation, but not these).

_RAILWAY = {
    "railway_project_id": "11111111-1111-1111-1111-111111111111",
    "railway_service_id": "22222222-2222-2222-2222-222222222222",
    "railway_environment_id": "33333333-3333-3333-3333-333333333333",
}


@pytest.mark.parametrize("field", ["loki_url", "prometheus_url", "tempo_url"])
def test_switch_refuses_the_operators_telemetry_endpoints(field) -> None:
    """`query_telemetry` reads the operator's stack with the operator's token: other tenants' logs."""
    _refused(_on(ops={field: "https://telemetry.operator.example"}), "OPS_")


def test_switch_refuses_the_operators_railway_logs() -> None:
    _refused(_on(ops=_RAILWAY), "OPS_RAILWAY")


def test_switch_refuses_code_execution_inside_the_gateway() -> None:
    """`generate_and_run_tests` runs in a child of the gateway process, as the gateway's user."""
    _refused(_on(open_tools={"exec_enabled": True}), "OPEN_EXEC_TOOLS_ENABLED")


def test_switch_refuses_an_operator_wide_files_root() -> None:
    """`list_files`/`read_file` and the workspace readers see this one directory for everyone."""
    _refused(_on(tools={"files_root": "/srv/operator-files"}), "AURA_TOOLS_FILES_ROOT")


def test_the_refusal_names_every_offender_at_once() -> None:
    settings = _on(ops={"loki_url": "https://loki.example"}, open_tools={"exec_enabled": True},
                   tools={"files_root": "/srv/x"})
    with pytest.raises(ConfigurationError) as exc:
        settings.validate()
    text = " ".join(exc.value.details["problems"])
    assert "OPS_" in text and "OPEN_EXEC_TOOLS_ENABLED" in text and "AURA_TOOLS_FILES_ROOT" in text


def test_the_same_settings_are_fine_when_the_switch_is_off() -> None:
    settings = _on(ops={"loki_url": "https://loki.example", **_RAILWAY},
                   open_tools={"exec_enabled": True}, tools={"files_root": "/srv/x"})
    settings = replace(settings, security=replace(settings.security, engineer_for_customers=False))
    settings.validate()


@pytest.mark.parametrize("sections", [
    {"ops": {"platform_origins": ("https://aureon-ai.tech",)}},      # public /health probes only
    {"open_tools": {"analysis_enabled": True}},                       # analyses what it is handed
    {"open_tools": {"desktop_ops_enabled": True}},                    # runs on the customer's own computer
])
def test_settings_that_hand_customers_nothing_of_the_operators_stay_valid(sections) -> None:
    _on(**sections).validate()


def test_a_customer_engineer_turn_is_offered_none_of_them_under_a_valid_config(monkeypatch) -> None:
    """End to end on the config the switch alone allows: nothing operator-only is even offered."""
    import asyncio

    from aura_core.container import Container
    from aura_core.domain import UserId
    from aura_core.kernel import TurnRequest

    container = Container(_on())
    request = TurnRequest(message="hi", user_id=UserId("customer"), agent="engineer",
                          capabilities=("engineer_agent",))
    offered = {d["name"] for d in asyncio.run(container.kernel._tool_declarations(request))}
    assert not offered & {"query_telemetry", "generate_and_run_tests", "analyze_test_quality",
                          "list_files", "read_file"}
