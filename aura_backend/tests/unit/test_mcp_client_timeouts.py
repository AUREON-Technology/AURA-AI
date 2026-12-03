"""MCP client handshake and per-call timeouts: one hung server must not wedge the rest.

Same approach as ``test_mcp_client_failure.py``: the real ``McpClient`` / ``_ServerSession`` run,
and only the SDK connection (``session_factory``) is replaced by a fake that can hang.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from aura_core.adapters.mcp_client import McpClient, McpConnectionError
from aura_core.config.settings import ConfigurationError, McpServerConfig, _parse_mcp_servers

SHORT = 0.05
FAST = 2.0  # outer guard: a missing timeout fails the test instead of hanging the suite


class _Conn:
    def __init__(self, *, hang_handshake: bool, hang_calls: bool, tag: str) -> None:
        self._hang_handshake = hang_handshake
        self._hang_calls = hang_calls
        self._tag = tag

    async def __aenter__(self):
        if self._hang_handshake:
            await asyncio.Event().wait()
        return _Session(self._hang_calls, self._tag)

    async def __aexit__(self, *exc) -> bool:
        return False


class _Session:
    def __init__(self, hang_calls: bool, tag: str) -> None:
        self._hang_calls = hang_calls
        self._tag = tag

    async def list_tools(self):
        if self._hang_calls:
            await asyncio.Event().wait()
        return SimpleNamespace(tools=[SimpleNamespace(
            name=f"{self._tag}_tool", description="", inputSchema={}, outputSchema=None)])

    async def call_tool(self, name, arguments):
        if self._hang_calls:
            await asyncio.Event().wait()
        return SimpleNamespace(isError=False, structuredContent=None,
                               content=[SimpleNamespace(text=f"{self._tag}:{name}")])


class _Factory:
    """Per-server behaviour; ``hang_*`` can be flipped between connections."""

    def __init__(self) -> None:
        self.hang_handshake: set[str] = set()
        self.hang_calls: set[str] = set()
        self.connections: dict[str, int] = {}

    def __call__(self, config: McpServerConfig) -> _Conn:
        self.connections[config.name] = self.connections.get(config.name, 0) + 1
        return _Conn(
            hang_handshake=config.name in self.hang_handshake,
            hang_calls=config.name in self.hang_calls,
            tag=config.name,
        )


def _cfg(name: str) -> McpServerConfig:
    return McpServerConfig(name=name, command="x", connect_timeout_s=SHORT, call_timeout_s=SHORT)


async def test_hung_handshake_fails_with_connection_error() -> None:
    factory = _Factory()
    factory.hang_handshake.add("a")
    client = McpClient(servers=[_cfg("a")], session_factory=factory)
    try:
        with pytest.raises(McpConnectionError, match="handshake"):
            await asyncio.wait_for(client.call_tool("a", "t", {}), FAST)
        # Not cached: once the server behaves, the next call connects.
        factory.hang_handshake.clear()
        assert await asyncio.wait_for(client.call_tool("a", "t", {}), FAST) == "a:t"
    finally:
        await client.close()


async def test_discovery_skips_a_hung_server_and_keeps_the_others() -> None:
    factory = _Factory()
    factory.hang_handshake.add("bad")
    client = McpClient(servers=[_cfg("bad"), _cfg("good")], session_factory=factory)
    try:
        tools = await asyncio.wait_for(client.list_tools(), FAST)
        assert [(t.server, t.name) for t in tools] == [("good", "good_tool")]
    finally:
        await client.close()


async def test_a_hung_handshake_does_not_block_connecting_to_another_server() -> None:
    factory = _Factory()
    factory.hang_handshake.add("bad")
    slow = McpServerConfig(name="bad", command="x", connect_timeout_s=FAST, call_timeout_s=FAST)
    client = McpClient(servers=[slow, _cfg("good")], session_factory=factory)
    try:
        stuck = asyncio.create_task(client.call_tool("bad", "t", {}))
        await asyncio.sleep(0)
        # "bad" is still inside its (long) handshake; "good" must not wait on it.
        assert await asyncio.wait_for(client.call_tool("good", "t", {}), SHORT * 10) == "good:t"
        stuck.cancel()
    finally:
        await client.close()


async def test_hung_call_times_out_and_the_next_call_reconnects() -> None:
    factory = _Factory()
    client = McpClient(servers=[_cfg("a")], session_factory=factory)
    try:
        assert await asyncio.wait_for(client.call_tool("a", "t", {}), FAST) == "a:t"
        factory.hang_calls.add("a")
        # Replace the live (healthy) session so the next one hangs on calls.
        await client._sessions["a"].stop()

        first = asyncio.create_task(client.call_tool("a", "t", {}))
        with pytest.raises(McpConnectionError, match="did not answer"):
            await asyncio.wait_for(first, FAST)

        factory.hang_calls.clear()
        assert await asyncio.wait_for(client.call_tool("a", "t", {}), FAST) == "a:t"
        assert factory.connections["a"] == 3
    finally:
        await client.close()


async def test_calls_queued_behind_a_hung_call_fail_instead_of_waiting() -> None:
    factory = _Factory()
    factory.hang_calls.add("a")
    client = McpClient(servers=[_cfg("a")], session_factory=factory)
    try:
        calls = [asyncio.create_task(client.call_tool("a", "t", {})) for _ in range(3)]
        results = await asyncio.wait_for(asyncio.gather(*calls, return_exceptions=True), FAST)
        assert all(isinstance(r, McpConnectionError) for r in results)
    finally:
        await client.close()


async def test_a_caller_deadline_shorter_than_call_timeout_does_not_wedge_the_server() -> None:
    """The registry's tool deadline (30s) is shorter than ``call_timeout_s`` (120s by default).

    Call 1 hangs and its caller gives up; calls 2 and 3 are queued behind it with their own
    deadlines; call 4 comes after the server has recovered. Before the fix 2 and 3 each waited out
    their deadline and 4 failed when the connection was finally dropped at ``call_timeout_s``.
    """
    factory = _Factory()
    factory.hang_calls.add("a")
    config = McpServerConfig(name="a", command="x", connect_timeout_s=SHORT, call_timeout_s=60.0)
    client = McpClient(servers=[config], session_factory=factory)
    deadline = 0.2
    try:
        first = asyncio.create_task(asyncio.wait_for(client.call_tool("a", "t", {}), deadline))
        await asyncio.sleep(0.05)  # call 1 is now the one in flight
        queued = [asyncio.create_task(asyncio.wait_for(client.call_tool("a", "t", {}), deadline))
                  for _ in range(2)]
        factory.hang_calls.discard("a")  # the server recovers for later connections

        started = asyncio.get_running_loop().time()
        results = await asyncio.wait_for(
            asyncio.gather(first, *queued, return_exceptions=True), FAST)
        assert isinstance(results[0], asyncio.TimeoutError)
        # Calls 2 and 3 fail at once because the hung connection was dropped, not after 30s of waiting.
        assert all(isinstance(r, McpConnectionError) for r in results[1:])
        assert asyncio.get_running_loop().time() - started < deadline + 0.15

        # Call 4 reconnects and succeeds.
        assert await asyncio.wait_for(client.call_tool("a", "t", {}), FAST) == "a:t"
        assert factory.connections["a"] == 2
    finally:
        await client.close()


class TestConfig:
    def test_defaults_are_bounded(self) -> None:
        cfg = McpServerConfig(name="a", command="x")
        assert cfg.connect_timeout_s == 30.0
        assert cfg.call_timeout_s == 120.0

    def test_json_entries_can_set_both(self) -> None:
        (cfg,) = _parse_mcp_servers(json.dumps(
            [{"name": "a", "command": "x", "connect_timeout_s": 5, "call_timeout_s": "9.5"}]))
        assert (cfg.connect_timeout_s, cfg.call_timeout_s) == (5.0, 9.5)

    @pytest.mark.parametrize("value", [0, -1, "soon", float("inf")])
    def test_non_positive_or_non_numeric_is_refused(self, value) -> None:
        raw = json.dumps([{"name": "a", "command": "x", "call_timeout_s": value}]).replace(
            "Infinity", "1e999")
        with pytest.raises(ConfigurationError):
            _parse_mcp_servers(raw)
