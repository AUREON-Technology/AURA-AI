"""``GET /tools`` and the "tool unavailable" reply apply what the turn applies (audit AG-023).

The turn offers a caller only the tools their *real* grants allow: role capabilities plus the
Engineer a customer's plan carries, minus the tools the deployment hides when no runner exists.
``GET /tools`` used the role grants alone, so a Pro customer's Engineer tools were missing from it
(fixed). It deliberately does NOT drop the tools the turn hides for want of a runner: it is the app's
display catalog (INT-002), so hiding them would break chips and cards. And the reply to a call for an
unknown tool listed tools for a caller with no grants at all (fixed).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.domain.identifiers import ToolCallId
from aura_core.domain.messages import ToolCall

pytest.importorskip("fastapi")

ENGINEER_TOOL = "run_command"  # required_capability == "engineer_agent"; needs a runner to be offered
ENGINEER_ONLY_NO_RUNNER = "analyze_python_ast"  # engineer-gated, pure analysis: always offered


def _app(container, *, capabilities: tuple[str, ...] = ()):
    async def authenticator(request):
        user = request.headers.get("authorization", "Bearer u")[7:]
        return Principal(user_id=UserId(user), email="", role="User",
                         capabilities=capabilities, email_verified=True)

    return build_app(container, authenticator=authenticator)


def _names(client, user: str) -> set[str]:
    response = client.get("/api/v3/tools", headers={"authorization": f"Bearer {user}"})
    assert response.status_code == 200
    return {t["name"] for t in response.json()["tools"]}


async def _engineer_gated(container) -> str:
    """An engineer-gated tool a turn would offer here (not one hidden for want of a runner)."""
    hidden = await container.kernel.hidden_tool_names(UserId("anyone"))
    gated = sorted(s.name for s in container.tools.available(capabilities=("engineer_agent",))
                   if s.required_capability == "engineer_agent" and s.name not in hidden)
    assert gated, "the fixture container should register an engineer-gated tool a turn offers"
    return gated[0]


@pytest.fixture
def customers_on(container):
    container.settings = replace(container.settings, security=replace(
        container.settings.security, engineer_for_customers=True))


async def test_a_pro_customers_engineer_tools_are_listed(no_engineer_free, customers_on) -> None:
    from fastapi.testclient import TestClient

    container = no_engineer_free  # a Free plan without the Engineer, as AURA_PLAN_CATALOGUE can set

    ws = (await container.tenancy.ensure_personal("pro-user")).id
    await container.plans.set_plan("sa", ws, "pro", 1)
    gated = await _engineer_gated(container)
    with TestClient(_app(container)) as client:
        assert gated in _names(client, "pro-user")
        # ...and a customer with no plan still does not get them.
        assert gated not in _names(client, "free-user")


async def test_a_role_engineer_still_sees_them(container) -> None:
    from fastapi.testclient import TestClient

    gated = await _engineer_gated(container)
    with TestClient(_app(container, capabilities=("engineer_agent",))) as client:
        assert gated in _names(client, "staff")


async def test_tools_the_turn_hides_for_want_of_a_runner_are_still_cataloged(container) -> None:
    """The default test container has neither a paired desktop nor a server sandbox, so the turn
    never offers ``run_command``. ``GET /tools`` still lists it, deliberately (INT-002): the app uses
    the catalog to decorate tool chips and confirmation cards, including for a call made when a
    runner was present, so it stays a catalog of what the caller's grants allow, not of what this
    turn can run right now."""
    from fastapi.testclient import TestClient

    await container.startup()
    offered = {d["name"] for d in await container.kernel._tool_declarations(
        _turn(container, "staff"))}
    assert ENGINEER_TOOL not in offered
    with TestClient(_app(container, capabilities=("engineer_agent",))) as client:
        listed = _names(client, "staff")
    assert ENGINEER_TOOL in listed
    assert ENGINEER_ONLY_NO_RUNNER in listed


def _turn(container, user: str):
    from aura_core.kernel import TurnRequest

    return TurnRequest(message="hi", user_id=UserId(user), session_id="s",
                       capabilities=("engineer_agent",), agent="engineer")


class TestUnknownToolReplyFollowsTheCallersGrants:
    def _call(self, container, capabilities):
        return container.tools.execute(
            ToolCall(id=ToolCallId("1"), name="no_such_tool", arguments={}),
            ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0),
            capabilities=capabilities,
        )

    async def test_the_message_lists_what_the_caller_may_use(self, container) -> None:
        gated = await _engineer_gated(container)
        without, _ = await self._call(container, ())
        with_grant, _ = await self._call(container, ("engineer_agent",))
        assert gated not in without.content
        assert gated in with_grant.content

    async def test_the_error_details_follow_the_same_grants(self, container) -> None:
        from aura_core.domain.errors import ToolNotFoundError

        gated = await _engineer_gated(container)
        for caps, expected in (((), False), (("engineer_agent",), True)):
            with pytest.raises(ToolNotFoundError) as caught:
                container.tools.get("no_such_tool", capabilities=caps)
            assert (gated in caught.value.details["available"]) is expected


# --- UX-TL-03 / WP-TL-11: what Settings lists ---------------------------------------------------


def _catalog(client, user: str) -> dict[str, dict]:
    response = client.get("/api/v3/tools", headers={"authorization": f"Bearer {user}"})
    assert response.status_code == 200
    return {t["name"]: t for t in response.json()["tools"]}


def test_a_plain_users_list_omits_ops_tools_and_a_developers_includes_them() -> None:
    """The listing is built from the caller's grants, so the ops gate (SEC-TL-01) decides it."""
    from fastapi.testclient import TestClient

    from aura_core.config.settings import load_settings
    from aura_core.container import Container
    from aura_core.security.role_capabilities import capabilities_for_role

    base = load_settings(refresh=True, validate=False)
    settings = replace(base, ops=replace(base.ops, loki_url="https://loki.example.com",
                                         platform_origins=("https://aura.example.com",)))
    container = Container(settings)
    ops = {"query_telemetry", "check_platform_health"}
    assert ops <= set(container.tools.names()), "the fixture must register the tools it then hides"
    with TestClient(_app(container, capabilities=capabilities_for_role(settings.security, "User"))) as client:
        listed = set(_catalog(client, "plain"))
        assert not ops & listed
        assert not {n for n, t in _catalog(client, "plain").items() if n in ("run_command", "git_push")}
    with TestClient(_app(container, capabilities=capabilities_for_role(settings.security, "Developer"))) as client:
        assert ops <= set(_catalog(client, "dev"))


def test_each_entry_carries_its_group_approval_marker_and_availability(container) -> None:
    from fastapi.testclient import TestClient

    with TestClient(_app(container)) as client:
        catalog = _catalog(client, "u")
    assert catalog, "the default container lists tools"
    for name, entry in catalog.items():
        assert entry["category"] and entry["approval"] in ("always", "untrusted_content", "never"), name
        assert isinstance(entry["available"], bool), name
    assert catalog["calculator"]["approval"] == "never"          # a read
    assert catalog["create_task"]["approval"] == "untrusted_content"  # a side effect
    assert all(e["approval"] == "always" for e in catalog.values() if e["requires_confirmation"])


async def test_a_tool_the_turn_would_hide_is_listed_but_marked_unavailable(container) -> None:
    """The chip catalog still lists it (INT-002); Settings can filter on `available`."""
    from fastapi.testclient import TestClient

    hidden = await container.kernel.hidden_tool_names(UserId("anyone"))
    with TestClient(_app(container, capabilities=("engineer_agent",))) as client:
        catalog = _catalog(client, "anyone")
    present = [n for n in hidden if n in catalog]
    assert present, "the default container hides sandbox tools for want of a runner"
    assert all(catalog[n]["available"] is False for n in present)
    assert catalog["calculator"]["available"] is True
