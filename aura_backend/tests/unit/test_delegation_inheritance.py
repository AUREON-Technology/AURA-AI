"""What a delegated child inherits from the turn that started it (agents & tools audit AG-012, -028, -029).

A child is a second ``TurnRequest`` built by ``delegate_to_agent`` from its parent's ``ToolContext``.
Anything the builder does not copy is reset to the field's default, which for a restriction is a
widening. These pin what must cross the hop, on both the synchronous and the background path, using
a fake kernel that records the request it was handed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.agents.tasks import AgentTaskManager
from aura_core.domain.connectors import Credential, connector_token_key
from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import DataClassification, RoutingPolicy
from aura_core.kernel import TurnRequest
from aura_core.llm.cache import InMemoryCache
from aura_core.llm.sensitivity import data_scope
from aura_core.ports.runtime import ToolContext
from aura_core.tools.delegation import build_delegation_tools


def _context(**overrides) -> ToolContext:
    base = dict(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0, agent_id="orchestrator",
                capabilities=(), delegation_depth=0)
    base.update(overrides)
    return ToolContext(**base)


class _Kernel:
    def __init__(self) -> None:
        self.requests: list = []

    async def run(self, request):
        self.requests.append(request)
        return SimpleNamespace(text="ok", needs_confirmation=(), pending_tool_calls=(), tool_calls=(),
                               plan_summary=())


def _tools(kernel: _Kernel, *, background: bool = False):
    manager = AgentTaskManager(InMemoryCache(max_entries=64, default_ttl_s=60)) if background else None
    built = build_delegation_tools(
        agents=build_default_agent_registry(), kernel=lambda: kernel, tasks=manager)
    return {t.spec.name: t for t in built}, manager


async def _delegate(kernel: _Kernel, context: ToolContext, *, background: bool) -> TurnRequest:
    tools, manager = _tools(kernel, background=background)
    arguments = {"target_agent_id": "research_agent", "subtask": "look into X"}
    if background:
        arguments["background"] = True
    await tools["delegate_to_agent"].execute(arguments, context)
    if background:
        for _ in range(100):
            if kernel.requests:
                break
            await asyncio.sleep(0.01)
    assert kernel.requests, "the child turn never ran"
    return kernel.requests[0]


@pytest.mark.parametrize("background", [False, True], ids=["sync", "background"])
class TestRoutingConstraintsCrossTheHop:
    """AG-012: ``require_local`` and ``routing_policy`` are what keep a turn off a hosted provider."""

    async def test_a_local_only_parent_never_gets_a_child_that_may_go_hosted(self, background) -> None:
        context = _context(metadata={"require_local": True})
        child = await _delegate(_Kernel(), context, background=background)
        assert child.require_local is True

    async def test_the_parents_routing_policy_is_the_childs(self, background) -> None:
        context = _context(metadata={"routing_policy": RoutingPolicy.CHEAPEST})
        child = await _delegate(_Kernel(), context, background=background)
        assert child.routing_policy is RoutingPolicy.CHEAPEST

    async def test_a_parent_with_neither_leaves_the_child_unconstrained(self, background) -> None:
        child = await _delegate(_Kernel(), _context(), background=background)
        assert (child.require_local, child.routing_policy) == (False, None)

    async def test_the_parents_data_classification_is_carried(self, background) -> None:
        with data_scope(DataClassification.SENSITIVE, "documents"):
            child = await _delegate(_Kernel(), _context(), background=background)
        assert child.inherited_classification is DataClassification.SENSITIVE


class TestTheKernelHonoursWhatWasInherited:
    async def test_the_parents_context_exposes_its_routing_constraints_to_tools(self, container) -> None:
        await container.startup()
        request = TurnRequest(message="x", user_id=UserId("u"), agent="orchestrator",
                              require_local=True, routing_policy=RoutingPolicy.FASTEST)
        context = container.kernel._tool_context(request, False)
        assert context.metadata["require_local"] is True
        assert context.metadata["routing_policy"] is RoutingPolicy.FASTEST

    async def test_a_child_that_inherited_sensitive_content_starts_sensitive(self, container) -> None:
        await container.startup()
        request = TurnRequest(message="x", user_id=UserId("u"), agent="research_agent",
                              inherited_classification=DataClassification.SENSITIVE)
        level, reason = container.kernel._baseline_classification(request)
        assert level is DataClassification.SENSITIVE
        assert reason

    async def test_without_an_inherited_level_the_baseline_is_unchanged(self, container) -> None:
        await container.startup()
        request = TurnRequest(message="x", user_id=UserId("u"), agent="research_agent")
        level, _ = container.kernel._baseline_classification(request)
        assert level is DataClassification.INTERNAL


@pytest.mark.parametrize("background", [False, True], ids=["sync", "background"])
class TestTheDesktopWorkspaceCrossesTheHop:
    """AG-028: without it an Engineer child works in the daemon's first granted root."""

    async def test_the_childs_workspace_root_is_the_parents(self, background) -> None:
        context = _context(metadata={"workspace_root": "/work/app"})
        child = await _delegate(_Kernel(), context, background=background)
        assert child.workspace_root == "/work/app"

    async def test_no_open_workspace_stays_none(self, background) -> None:
        child = await _delegate(_Kernel(), _context(), background=background)
        assert child.workspace_root is None


class TestConnectorTokensDoNotOutliveTheRequest:
    """AG-029: a background child can run for up to 900 s, long after the request that carried the
    person's delegated connector sign-ins has ended. A task never stores them (tasks/runner.py)."""

    @staticmethod
    def _with_token() -> ToolContext:
        return _context(credentials={connector_token_key("gmail"): Credential("tok-123")})

    async def test_a_synchronous_child_still_reads_as_its_caller(self) -> None:
        child = await _delegate(_Kernel(), self._with_token(), background=False)
        assert set(child.connector_tokens or {}) == {"gmail"}

    async def test_a_background_child_is_given_none(self) -> None:
        child = await _delegate(_Kernel(), self._with_token(), background=True)
        assert not child.connector_tokens
