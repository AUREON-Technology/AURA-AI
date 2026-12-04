"""A bridged MCP tool's audit row says what the call acts on, never what it carried."""

from __future__ import annotations

from types import SimpleNamespace

from aura_core.tools.coding import build_mcp_bridge_tools
from aura_core.tools.registry import audit_target_of


class _Client:
    def __init__(self, *descriptors) -> None:
        self._descriptors = descriptors

    async def list_tools(self):
        return list(self._descriptors)


def _descriptor(name: str, props: dict) -> SimpleNamespace:
    return SimpleNamespace(
        server="srv", name=name, description="d", output_schema=None,
        input_schema={"type": "object", "properties": props},
    )


async def test_a_side_effecting_mcp_tool_names_its_target_but_not_its_payload() -> None:
    tools = await build_mcp_bridge_tools(_Client(_descriptor("put", {
        "path": {"type": "string"}, "content": {"type": "string"}, "flag": {"type": "boolean"},
    })))
    spec = tools[0].spec
    assert spec.side_effecting
    assert spec.audit_target == ("path",)
    row = audit_target_of(spec, {"path": "/a/b", "content": "SECRET BODY"})
    assert row == {"path": "/a/b"}


async def test_an_mcp_tool_with_no_target_like_argument_has_none() -> None:
    tools = await build_mcp_bridge_tools(_Client(_descriptor("run", {"script": {"type": "string"}})))
    assert tools[0].spec.audit_target == ()


async def test_a_safe_listed_tool_is_not_side_effecting_so_it_needs_no_target() -> None:
    tools = await build_mcp_bridge_tools(
        _Client(_descriptor("read", {"path": {"type": "string"}})), safe_tools=["mcp_srv_read"])
    assert tools[0].spec.audit_target == ()
