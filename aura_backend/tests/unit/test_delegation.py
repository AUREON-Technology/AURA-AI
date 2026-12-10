"""delegate_to_agent (aura_core/tools/delegation.py): one persona handing a self-contained
sub-task to another through a recursive AIKernel.run() call.

Unit tests here exercise the tool handler directly against a fake kernel (a plain object with an
async `.run()`), the same style test_agentic_loop.py uses for its fake planner/scripted executor
-- deterministic and independent of what a real LLM would plan. The one end-to-end test at the
bottom goes through the real, fully-wired `container` fixture to prove the whole path (real
AgentRegistry, real ToolRegistry/ToolPolicy, real recursive AIKernel.run()) actually composes.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain import ToolCall, ToolCallId
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.domain.tools import ToolSensitivity
from aura_core.ports.runtime import ToolContext
from aura_core.tools.delegation import build_delegation_tools


def _context(**overrides) -> ToolContext:
    base = dict(
        user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0,
        agent_id="orchestrator", capabilities=(), delegation_depth=0,
    )
    base.update(overrides)
    return ToolContext(**base)


class _FakeKernel:
    """A stand-in for AIKernel: records the child TurnRequest it was called with and returns a
    canned result. delegate_to_agent only reads `.text`/`.needs_confirmation`/
    `.pending_tool_calls` off the result, so a SimpleNamespace is enough -- no real TurnResult
    (and its required TurnTelemetry) needed."""

    def __init__(self, result: SimpleNamespace) -> None:
        self._result = result
        self.received_request = None

    async def run(self, request):
        self.received_request = request
        return self._result


def _ok_result(text: str = "ok") -> SimpleNamespace:
    return SimpleNamespace(text=text, needs_confirmation=(), pending_tool_calls=())


def _delegate_tool(fake_kernel: _FakeKernel, agents=None, **kwargs):
    agents = agents or build_default_agent_registry()
    tools = build_delegation_tools(agents=agents, kernel=lambda: fake_kernel, **kwargs)
    by_name = {t.spec.name: t for t in tools}
    return by_name["delegate_to_agent"], agents


class TestDepthCeiling:
    async def test_refuses_once_the_depth_ceiling_is_reached(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel, max_depth=1)
        with pytest.raises(ToolExecutionError):
            await delegate.execute(
                {"target_agent_id": "finance_advisor", "subtask": "x"},
                _context(delegation_depth=1),  # already at the default ceiling
            )
        assert fake_kernel.received_request is None, "must refuse before recursing"

    async def test_allows_the_first_hop_and_stamps_the_childs_depth(self) -> None:
        fake_kernel = _FakeKernel(_ok_result("the answer"))
        delegate, _ = _delegate_tool(fake_kernel, max_depth=1)
        result = await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "x"}, _context(delegation_depth=0),
        )
        assert result == "the answer"
        assert fake_kernel.received_request.delegation_depth == 1
        assert fake_kernel.received_request.agent == "finance_advisor"


class TestGrantIntersection:
    """The child TurnRequest's grant must never be broader than either the caller's or the
    target persona's own declared grant -- verified against the real default registry so this
    tracks whatever finance_advisor's grant actually is, rather than a hand-picked fixture."""

    async def test_narrower_caller_grant_wins_over_the_targets_own(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "x"},
            # propose_health_log is health_companion's, not finance_advisor's -- naming it in the
            # caller's own grant must not smuggle it into the child's.
            _context(allowed_tools=frozenset({"calculator", "propose_health_log"})),
        )
        # finance_advisor's own grant includes calculator but not propose_health_log -- the
        # intersection keeps only what both sides allow.
        assert fake_kernel.received_request.delegated_tool_grant == frozenset({"calculator"})

    async def test_unrestricted_caller_gets_exactly_the_targets_own_grant(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, agents = _delegate_tool(fake_kernel)
        await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "x"},
            _context(allowed_tools=None),  # orchestrator's own grant
        )
        assert (
            fake_kernel.received_request.delegated_tool_grant
            == agents.get("finance_advisor").allowed_tools
        )

    async def test_risk_ceiling_is_the_minimum_of_the_two(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        # finance_advisor's own ceiling is PERSONAL; a narrower caller ceiling must win.
        await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "x"},
            _context(max_sensitivity=ToolSensitivity.PUBLIC),
        )
        assert fake_kernel.received_request.delegated_risk_ceiling == ToolSensitivity.PUBLIC


class TestPrefixGrantCannotWiden:
    """Audit T-03: the engineer's `mcp_` prefix grant is intersected like any other grant -- a
    caller that lacks it cannot obtain MCP tools by delegating to the engineer."""

    _ENGINEER = dict(capabilities=("engineer_agent",))

    async def _child(self, **context):
        fake_kernel = _FakeKernel(_ok_result())
        delegate, agents = _delegate_tool(fake_kernel)
        await delegate.execute(
            {"target_agent_id": "engineer", "subtask": "x"}, _context(**self._ENGINEER, **context),
        )
        return fake_kernel.received_request, agents

    async def test_a_caller_without_the_prefix_does_not_hand_it_to_the_engineer(self) -> None:
        planner = build_default_agent_registry().get("task_planner")
        child, _ = await self._child(
            agent_id="task_planner", allowed_tools=planner.allowed_tools,
            allowed_tool_prefixes=planner.allowed_tool_prefixes,
        )
        assert child.delegated_tool_grant is not None
        assert child.delegated_tool_prefixes == frozenset()
        assert not any(n.startswith("mcp_") for n in child.delegated_tool_grant)

    async def test_and_the_engineer_sub_turn_cannot_reach_mcp(self, container, user) -> None:
        """The child request, as the real kernel resolves it: no `mcp_*` declared, none permitted."""
        from aura_core.adapters.coding_fakes import InMemoryMcpClient
        from aura_core.ports.coding import McpToolDescriptor
        from aura_core.tools.coding import build_mcp_bridge_tools

        await container.startup()
        client = InMemoryMcpClient(
            tools=[McpToolDescriptor(server="fs", name="list_dir", description="List.")],
            handlers={("fs", "list_dir"): lambda args: "a.txt"},
        )
        for t in await build_mcp_bridge_tools(client, safe_tools=["mcp_fs_list_dir"]):
            container.tools.register(t, overwrite=True)

        planner = container.agents.get("task_planner")
        child, _ = await self._child(
            user_id=user, agent_id="task_planner", allowed_tools=planner.allowed_tools,
            allowed_tool_prefixes=planner.allowed_tool_prefixes,
        )
        declared = {d["name"] for d in await container.kernel._tool_declarations(child)}
        assert "mcp_fs_list_dir" not in declared
        context = container.kernel._tool_context(child, tainted=False)
        assert context.agent_id == "engineer"
        assert not context.permits_tool("mcp_fs_list_dir")
        result, report = await container.tools.execute(
            ToolCall(id=ToolCallId("1"), name="mcp_fs_list_dir", arguments={}),
            context, capabilities=("engineer_agent",),
        )
        assert not result.ok and report.policy_reason == "outside_agent_grant"

    async def test_a_caller_naming_one_mcp_tool_passes_only_that_one(self) -> None:
        child, _ = await self._child(allowed_tools=frozenset({"mcp_fs_read", "calculator"}))
        assert child.delegated_tool_grant == frozenset({"mcp_fs_read", "calculator"})
        assert child.delegated_tool_prefixes == frozenset()

    async def test_an_unrestricted_caller_gets_exactly_the_engineers_own_grant(self) -> None:
        child, agents = await self._child(allowed_tools=None)
        engineer = agents.get("engineer")
        assert child.delegated_tool_grant == engineer.allowed_tools
        assert child.delegated_tool_prefixes == frozenset({"mcp_"})

    async def test_an_engineer_caller_keeps_its_prefix(self) -> None:
        engineer = build_default_agent_registry().get("engineer")
        child, _ = await self._child(
            agent_id="engineer", allowed_tools=engineer.allowed_tools,
            allowed_tool_prefixes=engineer.allowed_tool_prefixes,
        )
        assert child.delegated_tool_prefixes == frozenset({"mcp_"})


class TestGrantIntersectionHelper:
    """`intersect_tool_grants` is the one function both delegation and the kernel use."""

    def test_names_and_prefixes_from_both_sides(self) -> None:
        from aura_core.domain.tools import intersect_tool_grants

        tools, prefixes = intersect_tool_grants(
            frozenset({"a", "mcp_x_y"}), frozenset(), frozenset({"a", "b"}), frozenset({"mcp_"}),
        )
        assert tools == frozenset({"a", "mcp_x_y"}) and prefixes == frozenset()

    def test_a_narrower_prefix_survives_a_broader_one(self) -> None:
        from aura_core.domain.tools import intersect_tool_grants

        _, prefixes = intersect_tool_grants(
            frozenset(), frozenset({"mcp_fs_"}), frozenset(), frozenset({"mcp_"}),
        )
        assert prefixes == frozenset({"mcp_fs_"})

    def test_none_is_unrestricted_on_either_side(self) -> None:
        from aura_core.domain.tools import intersect_tool_grants

        assert intersect_tool_grants(None, frozenset(), None, frozenset()) == (None, frozenset())
        assert intersect_tool_grants(None, frozenset(), frozenset({"a"}), frozenset({"m_"})) == (
            frozenset({"a"}), frozenset({"m_"}),
        )
        assert intersect_tool_grants(frozenset({"a"}), frozenset({"m_"}), None, frozenset({"z_"})) == (
            frozenset({"a"}), frozenset({"m_"}),
        )


class TestCapabilityGatedTarget:
    async def test_missing_capability_refuses_rather_than_silently_redirecting(self) -> None:
        """AgentRegistry.resolve() falls back to orchestrator when the caller lacks a target's
        required_capabilities. Delegation must not inherit that silently -- the caller asked for
        `engineer` specifically and should see a clear refusal, not an unexplained substitution.
        """
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        with pytest.raises(ToolExecutionError):
            await delegate.execute(
                {"target_agent_id": "engineer", "subtask": "x"},
                _context(capabilities=()),  # lacks "engineer_agent"
            )
        assert fake_kernel.received_request is None

    async def test_the_capability_actually_reaches_the_target(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        result = await delegate.execute(
            {"target_agent_id": "engineer", "subtask": "x"},
            _context(capabilities=("engineer_agent",)),
        )
        assert result == "ok"
        assert fake_kernel.received_request.agent == "engineer"


class TestTargetsFollowTheLiveRegistry:
    """Audit 2026-11-16 F6: the target enum used to be computed once, at container build, so a
    blueprint agent deployed later (ActiveBlueprint.swap) sat in the registry but could never be
    named as a target -- and ADR-021's "delegate_to_agent sub-turns carry the same person's
    tokens" had no generated agent to carry them to."""

    @staticmethod
    def _blueprint_registry():
        from aura_core.adaptation.runtime import ActiveBlueprint, BLUEPRINT_AGENT_PROMPT
        from aura_core.agents.registry import AgentSpec

        live = ActiveBlueprint(build_default_agent_registry())
        generated = AgentSpec(
            id="bp_orders", name="Orders", prompt_template_id=BLUEPRINT_AGENT_PROMPT,
            allowed_tools=frozenset({"orders_lookup"}),
            required_capabilities=frozenset({"project_data"}),
            risk_ceiling=ToolSensitivity.PERSONAL, memory_scope="bp_orders",
        )
        return live, generated

    @staticmethod
    def _targets(delegate) -> tuple[str, ...]:
        [target] = [p for p in delegate.spec.parameters if p.name == "target_agent_id"]
        return target.enum

    async def test_a_blueprint_deployed_after_boot_becomes_a_target(self) -> None:
        live, generated = self._blueprint_registry()
        fake_kernel = _FakeKernel(_ok_result("from orders"))
        delegate, _ = _delegate_tool(fake_kernel, agents=live)
        assert "bp_orders" not in self._targets(delegate)

        live.swap([generated], version=1, digest="d1")

        assert "bp_orders" in self._targets(delegate)
        result = await delegate.execute(
            {"target_agent_id": "bp_orders", "subtask": "x"},
            _context(capabilities=("project_data",)),
        )
        assert result == "from orders"
        assert fake_kernel.received_request.agent == "bp_orders"
        assert fake_kernel.received_request.delegated_tool_grant == frozenset({"orders_lookup"})

    async def test_a_reset_blueprint_stops_being_a_target(self) -> None:
        live, generated = self._blueprint_registry()
        delegate, _ = _delegate_tool(_FakeKernel(_ok_result()), agents=live)
        live.swap([generated], version=1, digest="d1")
        live.reset()
        assert "bp_orders" not in self._targets(delegate)

    async def test_the_registry_validates_against_the_live_targets(self, container) -> None:
        """Through the real ToolRegistry: argument validation reads the spec at call time, so a
        blueprint agent swapped in after boot passes the schema check rather than being refused
        as 'must be one of' the boot-time list."""
        from aura_core.adaptation.runtime import ActiveBlueprint

        live, generated = self._blueprint_registry()
        fake_kernel = _FakeKernel(_ok_result("ok"))
        delegate, _ = _delegate_tool(fake_kernel, agents=live)
        live.swap([generated], version=1, digest="d1")
        assert isinstance(live, ActiveBlueprint)
        container.tools.register(delegate, overwrite=True)
        result, _ = await container.tools.execute(
            ToolCall(id=ToolCallId("t1"), name="delegate_to_agent",
                     arguments={"target_agent_id": "bp_orders", "subtask": "x"}),
            _context(capabilities=("project_data",)),
            capabilities=("project_data",),
        )
        assert result.ok, result.content
        assert fake_kernel.received_request.agent == "bp_orders"

    async def test_an_unknown_target_is_refused_by_name(self) -> None:
        """Called directly (no schema check in front), an unknown id must not reach
        AgentRegistry.resolve(), whose fallback would turn it into an orchestrator sub-turn."""
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        with pytest.raises(ToolExecutionError, match="unknown agent"):
            await delegate.execute(
                {"target_agent_id": "no_such_agent", "subtask": "x"}, _context(),
            )
        assert fake_kernel.received_request is None


class TestNestedConfirmation:
    async def test_a_sub_turn_needing_confirmation_fails_cleanly_instead_of_dropping_it(self) -> None:
        fake_kernel = _FakeKernel(
            SimpleNamespace(text="", needs_confirmation=("propose_expense",), pending_tool_calls=())
        )
        delegate, _ = _delegate_tool(fake_kernel)
        with pytest.raises(ToolExecutionError) as caught:
            await delegate.execute(
                {"target_agent_id": "finance_advisor", "subtask": "log $10 for lunch"}, _context(),
            )
        # G-23: the refusal names what was held and says why, so the model can tell the person it
        # needs their own confirmation instead of reporting a bare failure.
        message = str(caught.value)
        assert "propose_expense" in message
        assert "nested confirmation" in message
        assert caught.value.tool == "delegate_to_agent"
        # The child did run (it is what reported the held action); nothing was returned as an answer.
        assert fake_kernel.received_request is not None


class TestDepthLimits:
    """BR-004 / G-24: delegation depth stays at one hop. The ceiling is a number checked against the
    caller's own depth, so these pin it from both sides and at the edges. There is no cycle detection:
    a cycle (A -> B -> A) is bounded only by this ceiling, which the last test shows."""

    async def test_a_depth_above_the_ceiling_is_refused_before_anything_runs(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel, max_depth=1)
        with pytest.raises(ToolExecutionError, match="depth exceeded"):
            await delegate.execute(
                {"target_agent_id": "finance_advisor", "subtask": "x"}, _context(delegation_depth=2),
            )
        assert fake_kernel.received_request is None

    async def test_a_ceiling_of_zero_refuses_even_the_first_hop(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel, max_depth=0)
        with pytest.raises(ToolExecutionError, match="depth exceeded"):
            await delegate.execute(
                {"target_agent_id": "finance_advisor", "subtask": "x"}, _context(delegation_depth=0),
            )
        assert fake_kernel.received_request is None

    async def test_the_default_ceiling_is_one_hop(self) -> None:
        from aura_core.config import load_settings

        assert load_settings(refresh=True, validate=False).reasoning.max_delegation_depth == 1

    async def test_a_cycle_stops_at_the_ceiling(self) -> None:
        """A kernel whose child turn delegates straight back to the persona that called it. Every
        hop stamps depth + 1, so the loop ends at ``max_depth`` hops and not before or after."""
        agents = build_default_agent_registry()
        hops: list[str] = []

        class Cycling:
            def __init__(self) -> None:
                self.delegate = None

            async def run(self, request):
                hops.append(request.agent)
                other = "research_agent" if request.agent == "finance_advisor" else "finance_advisor"
                try:
                    inner = await self.delegate.execute(
                        {"target_agent_id": other, "subtask": "bounce"},
                        _context(delegation_depth=request.delegation_depth, agent_id=request.agent),
                    )
                except ToolExecutionError as exc:
                    inner = f"stopped: {exc}"
                return SimpleNamespace(text=inner, needs_confirmation=(), pending_tool_calls=())

        kernel = Cycling()
        tools = build_delegation_tools(agents=agents, kernel=lambda: kernel, max_depth=3)
        kernel.delegate = next(t for t in tools if t.spec.name == "delegate_to_agent")
        text = await kernel.delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "start"}, _context(delegation_depth=0),
        )
        assert hops == ["finance_advisor", "research_agent", "finance_advisor"], hops
        assert "depth exceeded (max 3)" in text


class TestTargets:
    """BR-004: custom agents are not delegation targets, and neither is the orchestrator."""

    async def test_a_custom_agent_id_is_an_unknown_target(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        with pytest.raises(ToolExecutionError, match="unknown agent"):
            await delegate.execute(
                {"target_agent_id": "custom:someone-elses-agent", "subtask": "x"}, _context(),
            )
        assert fake_kernel.received_request is None

    async def test_no_custom_id_is_offered_and_the_orchestrator_is_not_a_target(self) -> None:
        delegate, agents = _delegate_tool(_FakeKernel(_ok_result()))
        enum = next(p for p in delegate.spec.parameters if p.name == "target_agent_id").enum
        assert "orchestrator" not in enum
        assert not [t for t in enum if str(t).startswith("custom:")]
        assert set(enum) == {spec.id for spec in agents if spec.id != "orchestrator"}


class TestEndToEndDelegation:
    """Through the real, fully-wired container: real AgentRegistry, real ToolRegistry/ToolPolicy,
    a real recursive AIKernel.run() call -- proving the whole path composes, not just the tool's
    own logic in isolation."""

    async def test_orchestrator_can_delegate_to_finance_advisor_through_the_real_kernel(
        self, container, user
    ) -> None:
        await container.startup()
        context = ToolContext(
            user_id=user, correlation_id="c-e2e", deadline_s=30.0,
            agent_id="orchestrator", allowed_tools=None, capabilities=(), delegation_depth=0,
        )
        result, report = await container.tools.execute(
            ToolCall(
                id=ToolCallId("1"), name="delegate_to_agent",
                arguments={"target_agent_id": "finance_advisor", "subtask": "What is 2+2?"},
            ),
            context,
        )
        assert result.ok, result.content
        assert report.allowed
        assert result.content


class TestTaintInheritance:
    """ADR-006 across the hop (audit FSA-001): a parent turn whose context was quarantined
    must not be able to launder that by delegating to a persona whose own inputs look clean."""

    async def test_a_tainted_caller_taints_the_child_turn(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "summarise my spending"},
            _context(tainted=True),
        )
        assert fake_kernel.received_request.inherited_taint is True

    async def test_a_clean_caller_leaves_the_child_untainted(self) -> None:
        fake_kernel = _FakeKernel(_ok_result())
        delegate, _ = _delegate_tool(fake_kernel)
        await delegate.execute(
            {"target_agent_id": "finance_advisor", "subtask": "summarise my spending"},
            _context(tainted=False),
        )
        assert fake_kernel.received_request.inherited_taint is False


async def test_a_delegated_sub_turn_counts_tokens_against_the_same_person() -> None:
    """Plan & usage: a sub-turn's tokens are the caller's, so the child request carries the same
    plan-token counter the parent turn had (ToolContext.metadata["on_tokens"])."""

    async def counter(tokens: int) -> None:
        return None

    fake_kernel = _FakeKernel(_ok_result())
    delegate, _ = _delegate_tool(fake_kernel)
    await delegate.execute(
        {"target_agent_id": "finance_advisor", "subtask": "x"},
        _context(metadata={"on_tokens": counter}),
    )
    assert fake_kernel.received_request.on_tokens is counter
