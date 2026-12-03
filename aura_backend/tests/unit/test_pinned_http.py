"""``pinned_transport`` connects only to addresses an SSRF check already approved.

Driven over a real socket on purpose: it replaces httpx's connection pool to give it a network
backend (httpx has no public hook for that), so an httpx/httpcore upgrade that changes those
internals must fail here rather than silently resolve the name again in production.
"""

from __future__ import annotations

import asyncio
import socket

import httpx
import pytest

from aura_core.security.pinned_http import pinned_transport

_pinned_transport = pinned_transport


class TestPinnedTransport:
    async def test_the_pinned_transport_connects_to_the_pinned_address_not_a_fresh_lookup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Over a real socket: the request names ``example.com`` (Host header kept), the TCP
        connection goes to the pinned 127.0.0.1, and no DNS lookup of the name happens at all."""
        seen: list[bytes] = []

        async def serve(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            seen.append(head)
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        real_getaddrinfo = socket.getaddrinfo

        def no_name_lookups(host, *a, **k):
            if isinstance(host, str) and "example" in host:
                raise AssertionError(f"{host!r} was resolved again at connect time")
            return real_getaddrinfo(host, *a, **k)

        monkeypatch.setattr(socket, "getaddrinfo", no_name_lookups)
        try:
            async with httpx.AsyncClient(transport=_pinned_transport("example.com", ["127.0.0.1"])) as client:
                response = await client.get(f"http://example.com:{port}/x")
        finally:
            server.close()
            await server.wait_closed()
        assert response.status_code == 200 and response.text == "ok"
        assert b"host: example.com" in seen[0].lower()

    async def test_the_pinned_transport_refuses_any_other_host(self) -> None:
        async with httpx.AsyncClient(transport=_pinned_transport("example.com", ["127.0.0.1"])) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("http://internal.example.org/")
