"""ADR-030 amendment 2: only public-web readers may hold a turn's tool output at INTERNAL.

``PUBLIC_WEB_OUTPUT_TAG`` lets a tool's output raise the turn to INTERNAL instead of SENSITIVE.
That is right for a tool that returns nothing but what the public web answered, and wrong for any
tool that can also reach the person's own data -- ``research_topic`` reads their documents too, a
calendar tool their day. So the set that carries the tag is pinned here, by reading every
``@tool(...)`` declaration in ``aura_core``: adding the tag anywhere else fails this test, and the
person adding it has to come and change the set on purpose.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.llm import DataClassification
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import PUBLIC_WEB_OUTPUT_TAG, ToolSpec
from aura_core.llm.sensitivity import data_scope
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import FunctionTool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry

_SOURCE = Path(__file__).resolve().parents[2] / "aura_core"
_ALLOWED = {"web_search", "fetch_url", "get_weather"}


def _tagged_tools() -> dict[str, str]:
    """Every ``tool("name", ..., tags=(...PUBLIC_WEB_OUTPUT_TAG...))`` call, name -> file."""
    found: dict[str, str] = {}
    for path in _SOURCE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            tags = next((k.value for k in node.keywords if k.arg == "tags"), None)
            if tags is None:
                continue
            names = {n.id for n in ast.walk(tags) if isinstance(n, ast.Name)}
            literals = {n.value for n in ast.walk(tags) if isinstance(n, ast.Constant)}
            if "PUBLIC_WEB_OUTPUT_TAG" not in names and PUBLIC_WEB_OUTPUT_TAG not in literals:
                continue
            first = node.args[0] if node.args else None
            name = first.value if isinstance(first, ast.Constant) else f"<dynamic in {path.name}>"
            found[str(name)] = str(path.relative_to(_SOURCE))
    return found


def test_only_public_web_readers_carry_the_tag() -> None:
    assert set(_tagged_tools()) == _ALLOWED


def test_the_tag_is_never_spelled_out_where_the_scan_cannot_see_it() -> None:
    """A tag built at run time (an MCP server's own metadata, a blueprint) would slip past the
    scan above, so the literal may appear only where the constant is defined."""
    holders = sorted(
        str(p.relative_to(_SOURCE)) for p in _SOURCE.rglob("*.py")
        if f'"{PUBLIC_WEB_OUTPUT_TAG}"' in p.read_text(encoding="utf-8")
    )
    assert holders == ["domain/tools.py", "tools/registry.py"]


@pytest.fixture
def registry() -> ToolRegistry:
    from aura_core.adapters.runtime import InMemoryAuditSink

    return ToolRegistry(policy=ToolPolicy(), audit=InMemoryAuditSink())


def _context() -> ToolContext:
    return ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=10.0)


async def test_public_web_output_keeps_the_turn_internal(registry: ToolRegistry) -> None:
    async def handler() -> str:
        return "Central Bank of Egypt: 1 USD = 47.9 EGP"

    registry.register(FunctionTool(
        ToolSpec("web_search", "Search.", tags=("untrusted_content", PUBLIC_WEB_OUTPUT_TAG)), handler,
    ))
    with data_scope(DataClassification.INTERNAL) as scope:
        result, _ = await registry.execute(ToolCall(ToolCallId("c1"), "web_search", {}), _context())
    assert result.ok
    assert scope.level is DataClassification.INTERNAL
    assert "public_web_output" in scope.reasons


async def test_it_never_lowers_a_turn_that_is_already_sensitive(registry: ToolRegistry) -> None:
    async def handler() -> str:
        return "a page"

    registry.register(FunctionTool(
        ToolSpec("fetch_url", "Read a page.", tags=(PUBLIC_WEB_OUTPUT_TAG,)), handler,
    ))
    with data_scope(DataClassification.SENSITIVE, "memory") as scope:
        await registry.execute(ToolCall(ToolCallId("c1"), "fetch_url", {}), _context())
    assert scope.level is DataClassification.SENSITIVE


async def test_a_web_read_then_a_private_tool_is_sensitive(registry: ToolRegistry) -> None:
    async def web() -> str:
        return "a page"

    async def calendar() -> str:
        return "Dentist at 4pm"

    registry.register(FunctionTool(ToolSpec("web_search", "Search.", tags=(PUBLIC_WEB_OUTPUT_TAG,)), web))
    registry.register(FunctionTool(ToolSpec("calendar_today", "Today's events."), calendar))
    with data_scope(DataClassification.INTERNAL) as scope:
        await registry.execute(ToolCall(ToolCallId("c1"), "web_search", {}), _context())
        await registry.execute(ToolCall(ToolCallId("c2"), "calendar_today", {}), _context())
    assert scope.level is DataClassification.SENSITIVE
