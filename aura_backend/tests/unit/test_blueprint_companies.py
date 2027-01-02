"""Companies (ADR-019 amended): named blueprint projects, each with its own members.

No database, no network, no model. Blueprints are the committed HR pilot golden, renumbered into
two companies that are live at the same time; every request goes through the real gateway app and
the real ``AIKernel`` on the in-memory substrate. The Postgres half (the migration, the stores) is
``tests/load``.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

from aura_core.adaptation.access import expand_capabilities, tool_capability
from aura_core.adaptation.runtime import ActiveBlueprint, generated_agent_prefix, generated_agent_spec
from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.blueprint import BlueprintState, generated_tool_name
from aura_core.domain.companies import (
    Company,
    CompanyState,
    company_capability,
    company_role_prefix,
    company_tag,
    normalize_email,
)
from aura_core.domain.compilation import BlueprintRecord
from aura_core.domain.connectors import (
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorKind,
    Credential,
    HealthStatus,
    IdentityMode,
)
from aura_core.domain.errors import ConflictError, NotFoundError, ValidationError
from aura_core.domain.identifiers import UserId

BACKEND = Path(__file__).resolve().parents[2]


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, BACKEND / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HR = _script("pilot_twin_goldens").compile_pilot("hr")


def _blueprint(company: str, version: int = 1):
    bp = HR.blueprint
    return dataclasses.replace(bp, project=dataclasses.replace(bp.project, id=company, version=version))


# ------------------------------------------------------------------------- names and capabilities


class TestNamespacing:
    def test_the_legacy_project_keeps_its_old_names(self) -> None:
        assert company_tag("p0") == "" and company_capability("p0") == "project_data"
        assert generated_tool_name(3, "list_orders") == "bp3_list_orders"
        assert generated_tool_name(3, "list_orders", "p0") == "bp3_list_orders"
        assert generated_agent_prefix("p0") == "bp_"
        assert company_role_prefix("p0") == "project_role:"

    def test_two_companies_never_share_a_registered_name(self) -> None:
        names = {generated_tool_name(1, "list_orders", c) for c in ("velvet", "acme", "p0")}
        assert len(names) == 3
        assert generated_tool_name(1, "list_orders", "velvet") != generated_tool_name(2, "list_orders", "velvet")
        # the company prefix cannot be read as the legacy ``bp<digits>_`` (and the reverse)
        assert not re.match(r"^bp\d+_", generated_tool_name(1, "x", "velvet"))
        assert generated_agent_prefix("velvet") != generated_agent_prefix("acme")

    def test_a_company_tool_name_fits_a_provider_function_name_at_the_worst_case(self) -> None:
        worst = generated_tool_name(999, "x" * 48, "a" + "b" * 30)
        assert len(worst) <= 64 and re.fullmatch(r"[a-z][a-z0-9_]*", worst)

    def test_a_name_that_would_pass_the_provider_limit_is_refused_here_not_by_the_provider(self) -> None:
        with pytest.raises(ValidationError, match="function-name limit") as refused:
            generated_tool_name(1000, "x" * 48, "velvet")
        assert refused.value.details["length"] == 65
        assert len(generated_tool_name(1000, "x" * 47, "velvet")) == 64  # one character shorter still fits
        assert len(generated_tool_name(1000, "x" * 48)) <= 64  # the legacy format has room to spare

    def test_capabilities_are_qualified_by_company_and_the_legacy_ones_are_unchanged(self) -> None:
        legacy, velvet = _blueprint("p0"), _blueprint("velvet")
        assert {tool_capability(legacy, t) for t in legacy.tools} == {"project_data"}
        assert {tool_capability(velvet, t) for t in velvet.tools} == {"project:velvet"}

    def test_expanding_grants_strips_only_this_companys_look_alikes(self) -> None:
        grants = {"HR": frozenset({"project_role@velvet:velvet-db:role:hr", "project:velvet:entity.lookup"})}
        held = ("project:velvet", "project:acme:entity.lookup", "project:velvet:entity.lookup")
        expanded = expand_capabilities(held, "HR", grants, project_id="velvet")
        assert "project:acme:entity.lookup" in expanded  # not this company's: left alone
        assert expanded.count("project:velvet:entity.lookup") == 1  # the sent one was stripped, then granted
        # without the company's base capability nothing is added
        assert expand_capabilities(("project:acme",), "HR", grants, project_id="velvet") == ("project:acme",)

    def test_the_agent_overlay_swaps_one_company_without_touching_another(self) -> None:
        agents = ActiveBlueprint(build_default_agent_registry())
        core = len(agents)

        def specs(company: str):
            bp = _blueprint(company)
            names = {t.name: generated_tool_name(1, t.name, company) for t in bp.tools}
            return [generated_agent_spec(a, names, blueprint=bp) for a in bp.agents]

        velvet, acme = specs("velvet"), specs("acme")
        agents.swap(velvet, version=1, digest="sha256:" + "a" * 64, project_id="velvet")
        agents.swap(acme, version=1, digest="sha256:" + "b" * 64, project_id="acme")
        assert len(agents) == core + len(velvet) + len(acme)
        agents.reset("velvet")
        assert len(agents) == core + len(acme) and agents.loaded("velvet") is None and agents.loaded("acme")
        assert all(s.required_capabilities == {"project:acme"} for s in agents.generated("acme"))
        with pytest.raises(ValidationError):  # another company's agent id cannot be taken over
            agents.swap([acme[0]], version=1, digest="sha256:" + "a" * 64, project_id="velvet")


class TestCompanyModel:
    def test_names_and_emails_are_validated(self) -> None:
        for bad in ("", "Velvet", "1abc", "has space", "x" * 33, "admin"):
            with pytest.raises(ValidationError):
                Company(id=bad, name="x", state=CompanyState.ACTIVE, created_by="sa",
                        created_at="2026-12-22T00:00:00+00:00")
        assert normalize_email("  Ann@Velvet.Example ") == "ann@velvet.example"
        for bad in ("", "no-at-sign", "a@b", "two@@x.com", "sp ace@x.com"):
            with pytest.raises(ValidationError):
                normalize_email(bad)


# ---------------------------------------------------------------------------------------- services


@pytest.fixture
def enabled(monkeypatch):
    from cryptography.fernet import Fernet

    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_ADAPTATION_ENABLED", "true")
    monkeypatch.setenv("AURA_SECRETS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    container = Container(load_settings(refresh=True, validate=False))

    class Factory:
        async def open(self, descriptor, credential):
            class Open:
                def __init__(self) -> None:
                    self.descriptor = descriptor

                async def health(self) -> ConnectorHealth:
                    return ConnectorHealth(HealthStatus.HEALTHY, write_capable=False)

                async def aclose(self) -> None:
                    return None

            return Open()

    container.connectors.register_factory(ConnectorKind.POSTGRES, Factory())
    return container


def _descriptor(connector_id: str) -> ConnectorDescriptor:
    return ConnectorDescriptor(
        id=connector_id, kind=ConnectorKind.POSTGRES, identity_mode=IdentityMode.SERVICE_ACCOUNT,
        display_name=connector_id, endpoint="postgresql://db.example.invalid:5432/x",
        options={"user": "ro", "sslmode": "require"})


class TestCompanyRegistry:
    async def test_create_rename_disable_and_the_reserved_names(self, enabled) -> None:
        registry = enabled.companies
        company = await registry.create("velvet", " VELVET ", by="sa@example.com")
        assert company.name == "VELVET" and company.state is CompanyState.ACTIVE and company.tag
        with pytest.raises(ConflictError):
            await registry.create("velvet", "again", by="sa@example.com")
        with pytest.raises(ValidationError):
            await registry.create("p0", "legacy", by="sa@example.com")  # the legacy project is not creatable
        assert (await registry.rename("velvet", "Velvet Group", by="sa@example.com")).name == "Velvet Group"
        assert (await registry.set_enabled("velvet", False, by="sa@example.com")).state is CompanyState.DISABLED
        assert (await registry.set_enabled("velvet", True, by="sa@example.com")).state is CompanyState.ACTIVE

    async def test_members_are_idempotent_and_matched_case_insensitively(self, enabled) -> None:
        registry = enabled.companies
        await registry.create("velvet", "Velvet", by="sa@example.com")
        first, added = await registry.add_member("velvet", "Ann@Velvet.Example", by="sa@example.com")
        again, added_again = await registry.add_member("velvet", "ann@velvet.example", by="sa@example.com")
        assert added and not added_again and first.email == again.email == "ann@velvet.example"
        assert [m.email for m in await registry.members("velvet")] == ["ann@velvet.example"]
        assert await registry.remove_member("velvet", "ANN@velvet.example", by="sa@example.com")
        assert not await registry.remove_member("velvet", "ann@velvet.example", by="sa@example.com")

    async def test_access_is_one_gate_and_every_refusal_is_the_same_not_found(self, enabled) -> None:
        registry = enabled.companies
        await registry.create("velvet", "Velvet", by="sa@example.com")
        await registry.add_member("velvet", "ann@velvet.example", by="sa@example.com")
        ok = await registry.access("velvet", email="Ann@Velvet.Example", email_verified=True, super_admin=False)
        assert ok.company.id == "velvet" and ok.workspace is None
        root = await registry.access("velvet", email="", email_verified=False, super_admin=True)
        assert root.company.id == "velvet" and root.workspace is None
        for kwargs in (
            dict(email="ann@velvet.example", email_verified=False, super_admin=False),  # unverified proves nothing
            dict(email="zed@example.com", email_verified=True, super_admin=False),      # not a member
            dict(email="not-an-email", email_verified=True, super_admin=False),
            dict(email="", email_verified=True, super_admin=False),
        ):
            with pytest.raises(NotFoundError) as refused:
                await registry.access("velvet", **kwargs)
            assert refused.value.message == "company not found"
        with pytest.raises(NotFoundError):
            await registry.access("nope", email="ann@velvet.example", email_verified=True, super_admin=True)
        await registry.set_enabled("velvet", False, by="sa@example.com")
        with pytest.raises(NotFoundError):  # switched off: even a Super Admin gets the member route's 404
            await registry.access("velvet", email="ann@velvet.example", email_verified=True, super_admin=True)

    async def test_the_legacy_project_is_always_answerable(self, enabled) -> None:
        legacy = await enabled.companies.find("p0")
        assert legacy is not None and legacy.state is CompanyState.LEGACY and legacy.serves


class TestScopedConnectors:
    async def test_a_company_sees_only_its_own_connectors(self, enabled) -> None:
        velvet, acme = enabled.connectors.scoped("velvet"), enabled.connectors.scoped("acme")
        for scope, connector_id in ((velvet, "velvet-db"), (acme, "acme-db")):
            await scope.register(_descriptor(connector_id), secret=Credential("test-password-not-a-real-one"), requested_by="sa@example.com")
        assert [r.id for r in await velvet.list()] == ["velvet-db"]
        assert [r.id for r in await acme.list()] == ["acme-db"]
        assert [r.id for r in await enabled.connectors.list()] == ["acme-db", "velvet-db"]
        with pytest.raises(NotFoundError):  # a wrong company reads exactly like a wrong id
            await velvet.get("acme-db")
        with pytest.raises(NotFoundError):
            await velvet.health("acme-db")
        with pytest.raises(NotFoundError):
            await velvet.open_active("acme-db")
        assert await velvet.remove("acme-db", by="sa@example.com") is False
        assert [r.id for r in await acme.list()] == ["acme-db"]  # untouched
        with pytest.raises(ConflictError):  # ids stay globally unique
            await acme.register(_descriptor("velvet-db"), secret=Credential("test-password-not-a-real-one"), requested_by="sa@example.com")

    async def test_an_approval_granted_for_one_company_does_not_activate_anothers_connector(self, enabled) -> None:
        velvet = enabled.connectors.scoped("velvet")
        _, approval = await velvet.register(_descriptor("velvet-db"), secret=Credential("test-password-not-a-real-one"), requested_by="sa@example.com")
        assert approval.payload["project_id"] == "velvet"
        with pytest.raises(NotFoundError):
            await enabled.connectors.scoped("acme").activate("velvet-db", approval_id=approval.id, by="sa@example.com")


# ---------------------------------------------------------------------------------------- over HTTP

USERS = {
    "root": ("SuperAdmin", "root@example.com", True),
    "ann": ("User", "ann@velvet.example", True),     # a member of velvet
    "bob": ("User", "bob@acme.example", True),       # a member of acme
    "eve": ("User", "eve@velvet.example", False),    # listed for velvet, but her email is unverified
    "zed": ("User", "zed@example.com", True),        # a member of nothing
}


@pytest.fixture
def world(enabled):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.errors import AuthenticationError

    async def authenticator(request):
        who = request.headers.get("x-who", "")
        if who not in USERS:
            raise AuthenticationError("a bearer token is required")
        role, email, verified = USERS[who]
        return Principal(user_id=UserId(who), email=email, role=role, capabilities=(), email_verified=verified)

    async def go_live(company: str) -> None:
        runtime = await enabled.runtimes.get(company)
        bp = _blueprint(company)
        await enabled.blueprint_store.append(BlueprintRecord(
            project_id=company, version=1, state=BlueprintState.APPROVED, digest=bp.digest,
            created_at="2026-12-22T00:00:00+00:00", created_by="sa@example.com",
            plan_digest="sha256:" + "1" * 64, registry_digest="sha256:" + "2" * 64,
            blueprint=bp, suites=HR.suites, dropped=HR.dropped, gate="ungated", approval_id="apr_test"))
        await enabled.blueprint_store.activate(company, 1, by="sa@example.com", at="2026-12-22T00:00:00+00:00")
        await runtime.deployment.sync()

    with TestClient(build_app(enabled, authenticator=authenticator)) as client:
        def call(who: str, method: str, path: str, **kwargs: Any):
            return getattr(client, method)(path, headers={"x-who": who}, **kwargs)

        call("root", "post", "/api/v3/admin/companies", json={"slug": "velvet", "name": "Velvet"})
        call("root", "post", "/api/v3/admin/companies", json={"slug": "acme", "name": "Acme"})
        call("root", "put", "/api/v3/admin/companies/velvet/members/ann@velvet.example")
        call("root", "put", "/api/v3/admin/companies/velvet/members/eve@velvet.example")
        call("root", "put", "/api/v3/admin/companies/acme/members/bob@acme.example")
        client.portal.call(go_live, "velvet")
        client.portal.call(go_live, "acme")
        yield type("World", (), dict(client=client, call=call, container=enabled, go_live=go_live))


def _agents(response) -> dict[str, dict]:
    return {a["id"]: a for a in response.json()["agents"]}


class TestAdminRoutes:
    def test_only_a_super_admin_manages_companies(self, world) -> None:
        for who in ("ann", "zed"):
            assert world.call(who, "get", "/api/v3/admin/companies").status_code == 403
            assert world.call(who, "post", "/api/v3/admin/companies", json={"slug": "x1", "name": "X"}).status_code == 403
            assert world.call(who, "put", "/api/v3/admin/companies/velvet/members/zed@example.com").status_code == 403
        assert world.client.get("/api/v3/admin/companies").status_code == 401

    def test_list_create_and_validation(self, world) -> None:
        listed = world.call("root", "get", "/api/v3/admin/companies").json()
        assert [c["id"] for c in listed["companies"]] == ["acme", "velvet"]
        velvet = next(c for c in listed["companies"] if c["id"] == "velvet")
        assert velvet["slug"] == "velvet" and velvet["state"] == "active" and velvet["capability"] == "project:velvet"
        assert world.call("root", "post", "/api/v3/admin/companies", json={"slug": "velvet", "name": "x"}).status_code == 409
        assert world.call("root", "post", "/api/v3/admin/companies", json={"slug": "Bad Name", "name": "x"}).status_code == 422
        assert world.call("root", "post", "/api/v3/admin/companies", json={"slug": "ok1", "name": "x", "x": 1}).status_code == 422

    def test_members_can_be_listed_added_twice_and_removed(self, world) -> None:
        listed = world.call("root", "get", "/api/v3/admin/companies/velvet/members").json()["members"]
        assert [m["email"] for m in listed] == ["ann@velvet.example", "eve@velvet.example"]
        again = world.call("root", "put", "/api/v3/admin/companies/velvet/members/ANN@velvet.example")
        assert again.status_code == 200 and again.json()["added"] is False
        assert world.call("root", "delete", "/api/v3/admin/companies/velvet/members/eve@velvet.example").json() == {"removed": True}
        assert world.call("root", "get", "/api/v3/admin/companies/nope/members").status_code == 404
        assert world.call("root", "put", "/api/v3/admin/companies/velvet/members/not-an-email").status_code == 422

    def test_the_company_admin_routes_see_only_that_company(self, world) -> None:
        for company in ("velvet", "acme"):
            live = world.call("root", "get", f"/api/v3/admin/blueprint/{company}/blueprints/active").json()
            assert live["active"]["project_id"] == company and live["state"] == "active"
            summary = world.call("root", "get", f"/api/v3/admin/blueprint/{company}/blueprints/1").json()["summary"]
            assert summary["state"] == "active"
        assert world.call("root", "get", "/api/v3/admin/blueprint/nope/blueprints/active").status_code == 404
        assert world.call("ann", "get", "/api/v3/admin/blueprint/velvet/blueprints/active").status_code == 403
        assert world.client.get("/api/v3/admin/blueprint/velvet/blueprints/active").status_code == 401
        overview = world.call("root", "get", "/api/v3/admin/blueprint/acme/adaptation/overview").json()
        assert overview["active"]["project_id"] == "acme"

    def test_connectors_registered_under_one_company_are_invisible_to_the_other(self, world) -> None:
        body = {"id": "velvet-db", "kind": "postgres", "identity_mode": "service_account", "display_name": "V",
                "secret": "test-password-not-a-real-one",
                "endpoint": "postgresql://db.example.invalid:5432/x", "options": {"user": "ro", "sslmode": "require"}}
        assert world.call("root", "post", "/api/v3/admin/blueprint/velvet/connectors", json=body).status_code == 201
        listed = world.call("root", "get", "/api/v3/admin/blueprint/velvet/connectors").json()["connectors"]
        assert [c["id"] for c in listed] == ["velvet-db"]
        assert world.call("root", "get", "/api/v3/admin/blueprint/acme/connectors").json()["connectors"] == []
        assert world.call("root", "get", "/api/v3/admin/blueprint/acme/connectors/velvet-db").status_code == 404
        approvals = world.call("root", "get", "/api/v3/admin/blueprint/velvet/approvals").json()["approvals"]
        assert [a["payload"]["project_id"] for a in approvals] == ["velvet"]
        assert world.call("root", "get", "/api/v3/admin/blueprint/acme/approvals").json()["approvals"] == []

    def test_the_unscoped_admin_paths_still_work_for_the_default_company(self, world) -> None:
        # two companies and no setting: the default is the legacy project, as before companies existed
        assert world.call("root", "get", "/api/v3/admin/connectors").status_code == 200
        assert world.call("root", "get", "/api/v3/admin/adaptation/overview").json()["active"] is None


class TestCompanyRoutes:
    def test_agents_and_tools_are_the_members_own_company(self, world) -> None:
        prefix = generated_agent_prefix("velvet")
        agents = _agents(world.call("ann", "get", "/api/v3/blueprint/velvet/agents"))
        assert "project" in agents and agents["project"]["registered_id"] == f"{prefix}project"
        assert agents["project"]["available"] is True
        assert all(t.startswith(f"bpc_{company_tag('velvet')}_v1_") for a in agents.values() for t in a["tools"])
        tools = world.call("ann", "get", "/api/v3/blueprint/velvet/tools").json()["tools"]
        assert tools and all(t["name"].startswith(f"bpc_{company_tag('velvet')}_v1_") for t in tools)
        acme_tools = {t["name"] for t in world.call("bob", "get", "/api/v3/blueprint/acme/tools").json()["tools"]}
        assert acme_tools and not acme_tools & {t["name"] for t in tools}

    def test_everyone_else_gets_the_same_404(self, world) -> None:
        refused = [
            world.call("bob", "get", "/api/v3/blueprint/velvet/agents"),    # a member of another company
            world.call("bob", "get", "/api/v3/blueprint/velvet/tools"),
            world.call("bob", "post", "/api/v3/blueprint/velvet/chat", json={"message": "hi"}),
            world.call("bob", "post", "/api/v3/blueprint/velvet/chat/stream", json={"message": "hi"}),
            world.call("ann", "get", "/api/v3/blueprint/acme/agents"),
            world.call("eve", "get", "/api/v3/blueprint/velvet/agents"),    # listed, but unverified
            world.call("zed", "get", "/api/v3/blueprint/velvet/tools"),     # a member of nothing
            world.call("zed", "post", "/api/v3/blueprint/velvet/chat", json={"message": "hi"}),
            world.call("zed", "post", "/api/v3/blueprint/velvet/chat/stream", json={"message": "hi"}),
            world.call("ann", "get", "/api/v3/blueprint/no-such/agents"),   # unknown
        ]
        assert {r.status_code for r in refused} == {404}
        assert len({r.text for r in refused}) == 1  # one body: nothing tells a company that exists from one that does not
        assert world.client.get("/api/v3/blueprint/velvet/agents").status_code == 401

    def test_a_super_admin_reaches_every_company(self, world) -> None:
        for company in ("velvet", "acme"):
            assert world.call("root", "get", f"/api/v3/blueprint/{company}/agents").status_code == 200

    def test_chat_runs_the_companys_agent_with_only_its_capability(self, world, monkeypatch) -> None:
        seen: list[Any] = []
        real = world.container.kernel.run

        async def run(turn):
            seen.append(turn)
            return await real(turn)

        monkeypatch.setattr(world.container.kernel, "run", run)
        reply = world.call("ann", "post", "/api/v3/blueprint/velvet/chat", json={"message": "hello", "use_tools": False})
        assert reply.status_code == 200, reply.text
        assert reply.json()["resolved_agent"] == f"{generated_agent_prefix('velvet')}project"
        assert "project:velvet" in seen[0].capabilities and "project:acme" not in seen[0].capabilities
        assert "project_data" not in seen[0].capabilities
        # the short name and the registered id both work
        named = world.call("ann", "post", "/api/v3/blueprint/velvet/chat",
                           json={"message": "hi", "agent": "project", "use_tools": False})
        assert named.status_code == 200 and named.json()["resolved_agent"] == reply.json()["resolved_agent"]
        full = f"{generated_agent_prefix('velvet')}project"
        assert world.call("ann", "post", "/api/v3/blueprint/velvet/chat",
                          json={"message": "hi", "agent": full, "use_tools": False}).status_code == 200

    def test_an_agent_that_is_not_the_companys_is_refused_not_silently_replaced(self, world) -> None:
        for agent in ("orchestrator", "auto", "coding_agent", f"{generated_agent_prefix('acme')}project", "nope"):
            response = world.call("ann", "post", "/api/v3/blueprint/velvet/chat", json={"message": "hi", "agent": agent})
            assert response.status_code == 422, (agent, response.text)
            assert "project" in response.json()["details"]["agents"]

    def test_the_stream_route_serves_the_same_turn(self, world) -> None:
        response = world.call("ann", "post", "/api/v3/blueprint/velvet/chat/stream",
                              json={"message": "hello", "use_tools": False})
        assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
        assert "done" in response.text

    def test_a_company_without_a_live_blueprint_says_so_to_its_members(self, world) -> None:
        world.call("root", "post", "/api/v3/admin/companies", json={"slug": "fresh", "name": "Fresh"})
        world.call("root", "put", "/api/v3/admin/companies/fresh/members/ann@velvet.example")
        response = world.call("ann", "post", "/api/v3/blueprint/fresh/chat", json={"message": "hi"})
        assert response.status_code == 409 and "no live blueprint" in response.json()["message"]

    def test_switching_a_company_off_removes_its_agents_and_its_routes_and_on_restores_them(self, world) -> None:
        registry = world.container.agents
        assert registry.generated("velvet")
        assert world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"enabled": False}).status_code == 200
        assert not registry.generated("velvet") and registry.generated("acme")  # acme untouched
        assert world.call("ann", "get", "/api/v3/blueprint/velvet/agents").status_code == 404
        assert world.call("root", "get", "/api/v3/blueprint/velvet/agents").status_code == 404
        # still inspectable by a Super Admin
        assert world.call("root", "get", "/api/v3/admin/blueprint/velvet/blueprints/active").status_code == 200
        assert world.call("bob", "get", "/api/v3/blueprint/acme/agents").status_code == 200
        assert world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"enabled": True}).status_code == 200
        assert registry.generated("velvet")
        assert world.call("ann", "get", "/api/v3/blueprint/velvet/agents").status_code == 200

    def test_a_company_can_be_switched_by_state_as_well_as_by_enabled(self, world) -> None:
        registry = world.container.agents
        off = world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"state": "disabled"})
        assert off.status_code == 200 and off.json()["company"]["state"] == "disabled"
        assert not registry.generated("velvet")
        on = world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"state": "active", "enabled": True})
        assert on.status_code == 200 and on.json()["company"]["state"] == "active" and registry.generated("velvet")
        clash = world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"state": "active", "enabled": False})
        assert clash.status_code == 422 and registry.generated("velvet")  # refused, nothing switched
        assert world.call("root", "patch", "/api/v3/admin/companies/velvet", json={"state": "legacy"}).status_code == 422

    def test_the_legacy_chat_route_does_not_open_a_company(self, world) -> None:
        # a member holds ``project:velvet`` only on the company route: on ``/chat`` they hold nothing
        agent = f"{generated_agent_prefix('velvet')}project"
        response = world.call("ann", "post", "/api/v3/chat", json={"message": "hi", "agent": agent, "use_tools": False})
        assert response.status_code == 200 and response.json()["resolved_agent"] == "orchestrator"

    def test_the_shared_agent_routes_never_name_a_company(self, world) -> None:
        """Every signed-in person reads ``/agents``: a company's agents, tools and capability must not
        be in it, whoever asks -- members use the company's own ``/agents`` and ``/tools``."""
        agent = f"{generated_agent_prefix('velvet')}project"
        tool = world.call("ann", "get", "/api/v3/blueprint/velvet/tools").json()["tools"][0]["name"]
        leaks = ("velvet", "acme", company_tag("velvet"), company_tag("acme"))
        for who in ("zed", "ann", "root"):
            listed = world.call(who, "get", "/api/v3/agents")
            assert listed.status_code == 200 and "orchestrator" in {a["id"] for a in listed.json()["agents"]}
            assert not [name for name in leaks if name in listed.text], who
            catalog = world.call(who, "get", "/api/v3/tools")
            assert catalog.status_code == 200 and not [name for name in leaks if name in catalog.text], who
        # what every model is offered: the delegation tool's list of agents
        assert not [name for name in leaks if name in str(world.container.tools.spec("delegate_to_agent"))]
        # asked for by its exact id, it answers as an id that does not exist
        gone = world.call("zed", "get", "/api/v3/agents/bp_nobody_project")
        assert gone.status_code == 404
        for method, path, body in (
            ("get", f"/api/v3/agents/{agent}", None), ("post", f"/api/v3/agents/{agent}/clone", {}),
            ("patch", f"/api/v3/agents/{agent}", {"name": "x"}), ("delete", f"/api/v3/agents/{agent}", None),
        ):
            refused = world.call("zed", method, path, **({} if body is None else {"json": body}))
            assert refused.status_code == 404 and refused.json()["message"] == gone.json()["message"], (method, refused.text)
        # and the error that lists what a custom agent may be built on does not name it either
        base = {"name": "mine", "base_agent": "nope"}
        unknown = world.call("zed", "post", "/api/v3/agents", json=base)
        assert unknown.status_code == 422 and not [name for name in leaks if name in unknown.text]
        copied = world.call("zed", "post", "/api/v3/agents", json={**base, "base_agent": agent})
        assert copied.status_code == 422 and copied.json()["message"] == unknown.json()["message"].replace("nope", agent)
        # nor does naming one of its tools tell it from a tool that does not exist
        answers = [world.call("zed", "post", "/api/v3/permissions/rules",
                              json={"effect": "ask", "tool": name, "scope": "chat", "session_id": "s1"})
                   for name in (tool, "no_such_tool")]
        assert [a.status_code for a in answers] == [404, 404]
        listed = [world.call("zed", "post", "/api/v3/agents", json={"name": "n", "base_agent": "orchestrator",
                                                                    "allowed_tools": [name]})
                  for name in (tool, "no_such_tool")]
        assert [a.status_code for a in listed] == [422, 422] and listed[0].json()["message"] == listed[1].json()["message"]

    def test_the_original_projects_agent_is_listed_only_for_people_who_may_use_it(self, world) -> None:
        world.client.portal.call(world.go_live, "p0")
        assert "bp_project" in world.container.agents
        listed = world.call("zed", "get", "/api/v3/agents")
        assert "bp_project" not in listed.text and "bp1_" not in listed.text and "project_data" not in listed.text
        assert world.call("zed", "get", "/api/v3/agents/bp_project").status_code == 404

    def test_public_readiness_counts_companies_but_never_names_them(self, world) -> None:
        # open to anyone, no sign-in: it must not let a stranger list the companies
        public = world.client.get("/health/ready")
        blueprint = public.json()["checks"]["blueprint"]
        assert blueprint["healthy"] is True and blueprint["companies"] == {"live": 2, "degraded": 0}
        for name in ("velvet", "acme", company_tag("velvet"), company_tag("acme")):
            assert name not in public.text
        # the same report as the container builds it, and the Super Admin view that carries the detail
        report = world.client.portal.call(world.container.runtimes.readiness)
        assert report["companies"] == {"live": 2, "degraded": 0} and report["healthy"] is True
        listed = world.call("root", "get", "/api/v3/admin/companies").json()["companies"]
        assert {c["id"]: c["blueprint"]["state"] for c in listed} == {"acme": "active", "velvet": "active"}
        assert all(c["blueprint"]["version"] == 1 and c["blueprint"]["digest"] for c in listed)
        assert world.call("ann", "get", "/api/v3/admin/companies").status_code == 403

    def test_a_company_that_was_never_used_has_no_blueprint_status_yet(self, world) -> None:
        world.call("root", "post", "/api/v3/admin/companies", json={"slug": "later", "name": "Later"})
        listed = {c["id"]: c for c in world.call("root", "get", "/api/v3/admin/companies").json()["companies"]}
        assert listed["later"]["blueprint"] is None and listed["velvet"]["blueprint"]["state"] == "active"
