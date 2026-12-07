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


async def test_a_pro_customers_engineer_tools_are_listed(container, customers_on) -> None:
    from fastapi.testclient import TestClient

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
