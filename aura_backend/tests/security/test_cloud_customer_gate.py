"""ADR-072 decision 2 / WP-04: the per-request customer gate, tried adversarially.

The startup switch that kept customers off the server sandbox is gone; these tests are what stands
in its place. Two customers on different plans, a free and a downgraded one, and a staff member,
all against the real app, the real gate and the real in-memory workspace manager.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.cloud_gate_defaults import (  # noqa: E402
    CloudAllowanceLookups,
    InMemoryCloudConsent,
    InMemorySandboxAllowance,
    InMemorySandboxCapacity,
)
from aura_core.adapters.coding_fakes import InMemorySandboxRunner  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.domain.tenancy import WorkspaceContext  # noqa: E402
from aura_core.domain.messages import ToolCall  # noqa: E402
from aura_core.domain.identifiers import ToolCallId  # noqa: E402
from aura_core.ports.runtime import ToolContext  # noqa: E402
from aura_core.tools.cloud_gate import ENGINEER_VIA_PLAN, CloudGate  # noqa: E402
from aura_core.tools.coding import build_sandbox_tools  # noqa: E402
from aura_core.tools.policy import ToolPolicy  # noqa: E402
from aura_core.tools.registry import ToolRegistry  # noqa: E402
from aura_core.tools.workspaces import WorkspaceManager  # noqa: E402

STAFF, CAROL, DAN, ERIN, FRANK = "staff", "carol", "dan", "erin", "frank"
USERS = (STAFF, CAROL, DAN, ERIN, FRANK)
WS = "/api/v3/engineering/workspaces"


def hdr(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {user}"}


class _Github:
    def __init__(self, *users: str) -> None:
        self.users = set(users)

    async def is_connected(self, user_id: UserId) -> bool:
        return user_id.value in self.users


class World:
    """carol: Pro, GitHub, consent, hours.  dan: Team, GitHub, consent, hours (a different tenant).
    erin: Free.  frank: Pro, then downgraded.  staff: Engineer by role."""

    def __init__(self, container) -> None:
        self.container = container
        self.github = _Github(STAFF, CAROL, DAN, FRANK, ERIN)
        self.consent = InMemoryCloudConsent()
        self.allowance = InMemorySandboxAllowance()
        self.capacity = InMemorySandboxCapacity()
        for user in (STAFF, CAROL, DAN, ERIN, FRANK):
            self.consent.grant(UserId(user))
        for user in (CAROL, DAN, ERIN, FRANK):
            self.allowance.set_hours(UserId(user), 10.0)
        container.settings = replace(
            container.settings, security=replace(container.settings.security, engineer_for_customers=True))
        container.workspace_manager = WorkspaceManager(
            runner=InMemorySandboxRunner(), store=container.workspaces, min_free_memory_mb=0,
            max_running=4, max_workspaces=8, disk_quota_mb=64)
        self.set_customers(True)

    def set_customers(self, on: bool, *, sandbox: bool = True, testers: tuple[str, ...] = ()) -> None:
        self.container.cloud_gate = CloudGate(
            sandbox_available=lambda: sandbox, customers_enabled=on, test_accounts=testers,
            github=self.github,
            # The real plans, through the scope the workspace manager charges hours to.
            plan=CloudAllowanceLookups(self.container.cloud_allowance),
            consent=self.consent, allowance=self.allowance, capacity=self.capacity)

    async def plans(self) -> None:
        c = self.container
        for user, plan in ((CAROL, "pro"), (FRANK, "pro")):
            ws = (await c.tenancy.ensure_personal(user)).id
            await c.plans.set_plan("sa", ws, plan, 1)
        # A different tenant on a different plan; the Engineer follows the *active* workspace, so
        # dan's requests carry his team as the active one (the authenticator below).
        team = await c.tenancy.create_team(DAN, "Dan Co")
        await c.plans.set_plan("sa", team.id, "team", 3)
        self.dan_team = team.id
        await c.tenancy.ensure_personal(ERIN)
        await c.tenancy.ensure_personal(STAFF)

    async def downgrade_frank(self) -> None:
        ws = (await self.container.tenancy.ensure_personal(FRANK)).id
        await self.container.plans.set_plan("sa", ws, "free", 1)

    def app(self):
        async def authenticator(request):
            header = request.headers.get("authorization", "")
            user = header[7:]
            if user not in USERS:
                raise AuthenticationError("unknown principal")
            caps = ("engineer_agent",) if user == STAFF else ()
            role = "Developer" if user == STAFF else "User"  # staff are unmetered: the role decides
            caller = Principal(user_id=UserId(user), email=f"{user}@example.com", role=role,
                               capabilities=caps, email_verified=True)
            if user == DAN:
                workspace, membership = await self.container.tenancy.resolve(DAN, self.dan_team)
                caller.workspace = WorkspaceContext(
                    workspace_id=workspace.id, kind=workspace.kind, role=membership.role)
            return caller

        return build_app(self.container, authenticator=authenticator)


@pytest.fixture
async def world(no_engineer_free) -> World:
    # "Free" here stands for a plan without the Engineer: every built-in plan includes it since
    # 2026-12-15, and ``AURA_PLAN_CATALOGUE`` can still leave it out of one.
    w = World(no_engineer_free)
    await w.plans()
    return w


def _create(client, user: str, repo: str = "acme/web"):
    return client.post(WS, headers=hdr(user), json={"repo": repo})


def _kind(response) -> str | None:
    body = response.json()
    detail = body.get("detail", body)
    return detail.get("error") if isinstance(detail, dict) else None


# -- who can open a cloud workspace --------------------------------------------------------------


async def test_a_ready_customer_on_pro_and_a_team_member_can_each_open_one(world) -> None:
    with TestClient(world.app()) as client:
        assert _create(client, CAROL, "carol/app").status_code == 201
        assert _create(client, DAN, "dan/app").status_code == 201


async def test_the_customer_flag_off_keeps_every_customer_out_but_not_staff(world) -> None:
    world.set_customers(False)
    with TestClient(world.app()) as client:
        for customer in (CAROL, DAN):
            refused = _create(client, customer)
            assert refused.status_code == 503 and _kind(refused) == "cloud_unavailable", refused.text
        assert _create(client, STAFF).status_code == 201  # staff are never governed by the flag
        assert client.get(WS, headers=hdr(CAROL)).json()["workspaces"] == []


async def test_a_test_account_gets_in_and_every_other_customer_stays_out(world) -> None:
    """``AURA_SANDBOX_TEST_ACCOUNTS`` through the real routes: carol is on the list, dan is not."""
    world.set_customers(False, testers=(CAROL,))
    with TestClient(world.app()) as client:
        assert _execution(client, CAROL)["cloud_available"] is True
        assert _execution(client, CAROL)["customer"] is True
        assert _create(client, CAROL, "carol/app").status_code == 201
        assert _execution(client, DAN)["reason"] == "cloud_unavailable"
        refused = _create(client, DAN, "dan/app")
        assert (refused.status_code, _kind(refused)) == (503, "cloud_unavailable"), refused.text
        assert client.get(WS, headers=hdr(DAN)).json()["workspaces"] == []


async def test_a_test_account_gets_no_staff_standing(container) -> None:
    """On the list and on Free, or without GitHub: refused like any customer, and never the role."""
    world = World(container)
    await world.plans()
    world.set_customers(False, testers=(CAROL, ERIN))
    with TestClient(world.app()) as client:
        refused = _create(client, ERIN)
        assert (refused.status_code, _kind(refused)) == (403, "cloud_not_in_plan"), refused.text
        world.github.users.discard(CAROL)
        assert _kind(_create(client, CAROL)) == "github_not_connected"
        assert client.get("/api/v3/admin/users", headers=hdr(CAROL)).status_code in (403, 404)


async def test_a_free_customer_is_refused_server_side(world) -> None:
    with TestClient(world.app()) as client:
        refused = _create(client, ERIN)
        assert refused.status_code == 403
        assert client.get(WS, headers=hdr(ERIN)).json()["workspaces"] == []


async def test_a_free_plan_with_the_engineer_still_has_no_cloud(container) -> None:
    """The built-in Free plan has the Engineer (on the person's own computer) since 2026-12-15 and no
    cloud sessions: consent, GitHub and even hours on record do not open the server sandbox."""
    world = World(container)
    await world.plans()
    with TestClient(world.app()) as client:
        refused = _create(client, ERIN)
        assert (refused.status_code, _kind(refused)) == (403, "cloud_not_in_plan"), refused.text
        assert client.get(WS, headers=hdr(ERIN)).json()["workspaces"] == []
        block = _execution(client, ERIN)
        assert (block["cloud_available"], block["reason"]) == (False, "cloud_not_in_plan")
        assert _create(client, CAROL, "carol/app").status_code == 201  # Pro is unaffected
    assert await container._sandbox_scope(ERIN) is None  # nor any hours to charge
    assert (await container._sandbox_scope(CAROL)).seats == 1


async def test_a_downgrade_to_the_built_in_free_plan_ends_cloud_at_once(container) -> None:
    world = World(container)
    await world.plans()
    with TestClient(world.app()) as client:
        assert _create(client, FRANK, "frank/app").status_code == 201
        await world.downgrade_frank()
        refused = _create(client, FRANK, "frank/other")
        assert (refused.status_code, _kind(refused)) == (403, "cloud_not_in_plan")


async def test_a_downgrade_stops_new_workspaces_at_once_but_never_traps_what_they_own(world) -> None:
    with TestClient(world.app()) as client:
        made = _create(client, FRANK, "frank/app")
        assert made.status_code == 201
        wid = made.json()["workspace"]["id"]
        await world.downgrade_frank()
        assert _create(client, FRANK, "frank/other").status_code == 403
        assert client.post(f"{WS}/{wid}/start", headers=hdr(FRANK)).status_code == 403
        # Stopping, reading and deleting what they own stay open (cost and erasure).
        assert client.post(f"{WS}/{wid}/stop", headers=hdr(FRANK)).status_code == 200
        assert client.delete(f"{WS}/{wid}", headers=hdr(FRANK)).status_code == 200


@pytest.mark.parametrize("what, code, status", [
    ("github", "github_not_connected", 403),
    ("consent", "cloud_consent_required", 403),
    ("hours", "sandbox_hours_exhausted", 429),
    ("capacity", "sandbox_capacity", 503),
])
async def test_each_refusal_has_its_own_code_on_the_route(world, what, code, status) -> None:
    if what == "github":
        world.github.users.discard(CAROL)
    elif what == "consent":
        world.consent.revoke(UserId(CAROL))
    elif what == "hours":
        world.allowance.set_hours(UserId(CAROL), 0.0)
    else:
        world.capacity.room = False
    with TestClient(world.app()) as client:
        refused = _create(client, CAROL)
        assert (refused.status_code, _kind(refused)) == (status, code), refused.text
        assert client.get(WS, headers=hdr(CAROL)).json()["workspaces"] == []  # nothing was created


async def test_starting_a_stopped_workspace_is_a_cloud_request_too(world) -> None:
    with TestClient(world.app()) as client:
        wid = _create(client, CAROL, "carol/app").json()["workspace"]["id"]
        assert client.post(f"{WS}/{wid}/stop", headers=hdr(CAROL)).status_code == 200
        world.consent.revoke(UserId(CAROL))
        refused = client.post(f"{WS}/{wid}/start", headers=hdr(CAROL))
        assert (refused.status_code, _kind(refused)) == (403, "cloud_consent_required")
        assert client.post(f"{WS}/{wid}/stop", headers=hdr(CAROL)).status_code == 200  # stop stays open


# -- tenants cannot see each other ---------------------------------------------------------------


async def test_another_customers_workspace_answers_not_found_on_every_route(world) -> None:
    with TestClient(world.app()) as client:
        wid = _create(client, CAROL, "carol/private").json()["workspace"]["id"]
        assert client.get(WS, headers=hdr(DAN)).json()["workspaces"] == []
        for method, suffix in (("post", "/start"), ("post", "/stop"), ("post", "/restart"),
                               ("get", "/stats"), ("delete", "")):
            r = getattr(client, method)(f"{WS}/{wid}{suffix}", headers=hdr(DAN))
            assert r.status_code == 404, (method, suffix, r.status_code, r.text)
        assert [w["repo"] for w in client.get(WS, headers=hdr(CAROL)).json()["workspaces"]] == ["carol/private"]
        # Opening the same repository name is their own, separate workspace, not carol's.
        dans = _create(client, DAN, "carol/private").json()["workspace"]["id"]
        assert dans != wid


async def test_another_customers_connection_or_consent_never_counts_for_you(world) -> None:
    world.github.users.discard(DAN)
    world.consent.revoke(UserId(DAN))
    with TestClient(world.app()) as client:
        assert _kind(_create(client, DAN)) == "github_not_connected"  # carol being connected is irrelevant
        assert _create(client, CAROL).status_code == 201


async def test_a_customer_does_not_inherit_a_staff_members_standing(world) -> None:
    world.set_customers(False)
    with TestClient(world.app()) as client:
        assert _create(client, STAFF).status_code == 201
        assert _create(client, CAROL).status_code == 503


# -- the tool layer: a customer's turn cannot reach the shared server sandbox ----------------------


class _FakeRegistry:
    def __init__(self, with_desktop: set[str]) -> None:
        self.with_desktop = with_desktop

    async def resolve(self, user_id: UserId):
        return object() if user_id.value in self.with_desktop else None


def _tools(world, *, desktop_for: frozenset[str] = frozenset()):
    registry = ToolRegistry(policy=ToolPolicy(allow_autonomous=False))
    registry.register_all(build_sandbox_tools(
        world.container.workspace_manager._runner,
        workspace_manager=world.container.workspace_manager,
        host_agent_registry=_FakeRegistry(set(desktop_for)),
        server_gate=world.container._gate_server_sandbox,
    ))
    return registry


async def _call(registry, user: str, *, via_plan: bool, name: str = "run_command", **arguments):
    caps = ("engineer_agent", ENGINEER_VIA_PLAN) if via_plan else ("engineer_agent",)
    context = ToolContext(user_id=UserId(user), correlation_id=f"corr-{user}", deadline_s=60.0,
                          agent_id="engineer", capabilities=caps)
    return await registry.execute(
        ToolCall(id=ToolCallId.new(), name=name, arguments=arguments), context,
        capabilities=caps, confirmed=True)


async def test_a_customers_tool_call_is_refused_while_the_flag_is_off(world) -> None:
    world.set_customers(False)
    registry = _tools(world)
    result, _ = await _call(registry, CAROL, via_plan=True, command="echo hi")
    assert not result.ok and "not available" in result.content  # the gate's own words reach the model
    assert await world.container.workspace_manager.list_for_user(UserId(CAROL)) == []  # nothing opened


async def test_a_test_accounts_tool_call_runs_while_the_flag_is_off(world) -> None:
    world.set_customers(False, testers=(CAROL,))
    registry = _tools(world)
    allowed, _ = await _call(registry, CAROL, via_plan=True, command="echo hi")
    assert allowed.ok, allowed.content
    refused, _ = await _call(registry, DAN, via_plan=True, command="echo hi")
    assert not refused.ok
    assert await world.container.workspace_manager.list_for_user(UserId(DAN)) == []


async def test_the_same_call_for_staff_is_unchanged(world) -> None:
    world.set_customers(False)
    result, _ = await _call(_tools(world), STAFF, via_plan=False, command="echo hi")
    assert result.ok, result.content


async def test_a_ready_customers_tool_call_runs(world) -> None:
    result, _ = await _call(_tools(world), CAROL, via_plan=True, command="echo hi")
    assert result.ok, result.content


@pytest.mark.parametrize("break_it", ["github", "consent", "hours", "capacity"])
async def test_each_gate_input_also_stops_the_tool_path(world, break_it) -> None:
    {"github": lambda: world.github.users.discard(CAROL),
     "consent": lambda: world.consent.revoke(UserId(CAROL)),
     "hours": lambda: world.allowance.set_hours(UserId(CAROL), 0.0),
     "capacity": lambda: setattr(world.capacity, "room", False)}[break_it]()
    result, _ = await _call(_tools(world), CAROL, via_plan=True, command="echo hi")
    assert not result.ok
    assert await world.container.workspace_manager.list_for_user(UserId(CAROL)) == []  # nothing opened


async def test_a_customers_own_paired_computer_is_not_gated_but_is_theirs_alone(world) -> None:
    """Their own desktop is their own machine: no cloud rule applies. Another customer's pairing
    does nothing for them."""
    world.set_customers(False)
    registry = _tools(world, desktop_for=frozenset({CAROL}))
    # carol has a desktop: the call goes down the desktop path (the in-memory runner stands in for
    # the daemon here), so the gate is never consulted.
    result, _ = await _call(registry, CAROL, via_plan=True, command="echo hi")
    assert result.ok, result.content
    # dan has none, so he reaches for the server sandbox and is refused.
    refused, _ = await _call(registry, DAN, via_plan=True, command="echo hi")
    assert not refused.ok
    assert await world.container.workspace_manager.list_for_user(UserId(DAN)) == []


# -- the marker cannot be forged by a plan lookup, and downgrade strips it -------------------------


async def test_admit_turn_stamps_the_marker_on_a_plan_only_engineer_and_never_on_staff(world, monkeypatch) -> None:
    seen: dict[str, tuple] = {}
    original = world.container.kernel.run

    async def spy(turn):
        seen[str(turn.user_id)] = tuple(turn.capabilities)
        return await original(turn)

    monkeypatch.setattr(world.container.kernel, "run", spy)
    with TestClient(world.app()) as client:
        for user in (CAROL, STAFF, ERIN):
            r = client.post("/api/v3/chat", headers=hdr(user), json={"message": "hi", "use_tools": False})
            assert r.status_code == 200, r.text
    assert ENGINEER_VIA_PLAN in seen[CAROL] and "engineer_agent" in seen[CAROL]
    assert "engineer_agent" in seen[STAFF] and ENGINEER_VIA_PLAN not in seen[STAFF]
    assert "engineer_agent" not in seen[ERIN] and ENGINEER_VIA_PLAN not in seen[ERIN]


# -- /agents execution block ------------------------------------------------------------------------


def _execution(client, user):
    r = client.get("/api/v3/agents", headers=hdr(user))
    assert r.status_code == 200, r.text
    return r.json()["execution"]


async def test_agents_tells_each_caller_what_the_server_will_accept(world) -> None:
    world.github.users.discard(DAN)
    with TestClient(world.app()) as client:
        carol = _execution(client, CAROL)
        assert carol == {"cloud_available": True, "reason": None, "customer": True,
                         "consent_required": False, "github_connected": True, "hours_left": 10.0}
        dan = _execution(client, DAN)
        assert (dan["cloud_available"], dan["reason"], dan["github_connected"]) == (False, "github_not_connected", False)
        erin = _execution(client, ERIN)
        assert (erin["cloud_available"], erin["reason"]) == (False, "engineer_not_entitled")
        staff = _execution(client, STAFF)
        assert staff["cloud_available"] is True and staff["customer"] is False and staff["hours_left"] is None


async def test_the_block_never_offers_what_the_route_refuses(world) -> None:
    """The client trusts ``execution``; so the route must agree with it for every state."""
    with TestClient(world.app()) as client:
        for flip in (lambda: None, lambda: world.consent.revoke(UserId(CAROL)),
                     lambda: world.allowance.set_hours(UserId(CAROL), 0.0),
                     lambda: setattr(world.capacity, "room", False),
                     lambda: world.set_customers(False)):
            flip()
            block = _execution(client, CAROL)
            created = _create(client, CAROL, f"carol/app{id(flip) % 997}")
            assert (created.status_code in (200, 201)) == block["cloud_available"], (block, created.text)
            if not block["cloud_available"]:
                assert _kind(created) == block["reason"]


async def test_agents_is_additive_and_the_old_keys_are_unchanged(world) -> None:
    with TestClient(world.app()) as client:
        body = client.get("/api/v3/agents", headers=hdr(CAROL)).json()
    assert {"agents", "engineer_workspaces", "custom_agents", "execution"} <= set(body)
    engineer = next(a for a in body["agents"] if a["id"] == "engineer")
    assert {"usable", "consent_required", "servable", "allowed_tools"} <= set(engineer)
