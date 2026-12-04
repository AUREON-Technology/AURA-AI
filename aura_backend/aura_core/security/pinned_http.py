"""HTTP connections pinned to addresses that were already checked (DNS-rebinding defence).

Every outbound fetch that guards against SSRF resolves the URL's host, refuses it if any answer is
private, and only then connects. If the HTTP client resolves the name *again* to connect, a record
with a zero TTL can answer publicly for the check and privately a moment later -- the check passes
and the request still reaches ``169.254.169.254``. :func:`pinned_transport` closes that window: the
connection may go only to the addresses the check approved, and the name is never looked up again.

Used by ``fetch_url`` (``tools/builtin.py``), the nightly HTTP knowledge-source fetch
(``learning/sources.py``) and the OpenAPI connector (``adapters/connectors/openapi.py``).
"""

from __future__ import annotations

from typing import Any, Sequence

__all__ = ["pinned_transport"]


def pinned_transport(host: str, addresses: Sequence[str]) -> Any:
    """An httpx transport that connects to ``host`` only at the already-checked ``addresses``.

    The request still names ``host``: the ``Host`` header, TLS SNI and certificate verification all
    use it (httpcore takes ``server_hostname`` from the request's origin, not from where the socket
    went), so a pinned connection to the wrong server fails the TLS handshake as it should. What
    changes is only the TCP connect: it goes to a pinned address instead of a fresh DNS answer, and
    a connect to any other host is refused outright (redirects are not followed, so there is none).
    """
    import httpcore
    import httpx

    pinned_host = host.lower().rstrip(".")

    class _PinnedBackend(httpcore.AsyncNetworkBackend):
        def __init__(self) -> None:
            self._inner = httpcore.AnyIOBackend()

        async def connect_tcp(self, host: str, port: int, timeout: float | None = None,
                              local_address: str | None = None, socket_options: Any = None) -> Any:
            if host.lower().rstrip(".") != pinned_host:
                raise httpcore.ConnectError(f"connection to {host!r} is not pinned; refused")
            last: Exception | None = None
            for address in addresses:
                try:
                    return await self._inner.connect_tcp(
                        address, port, timeout=timeout, local_address=local_address,
                        socket_options=socket_options,
                    )
                except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                    last = exc
            assert last is not None
            raise last

        async def connect_unix_socket(self, path: str, timeout: float | None = None,
                                      socket_options: Any = None) -> Any:
            raise httpcore.ConnectError("unix sockets are not permitted")

        async def sleep(self, seconds: float) -> None:
            await self._inner.sleep(seconds)

    # Passing a transport also stops httpx from routing through an environment proxy, which
    # would resolve the name itself -- the very second lookup this exists to prevent. The pool is
    # replaced because httpx offers no public way to give its transport a network backend;
    # tests/unit/test_pinned_http.py drives a real socket through it so an httpx upgrade that
    # breaks this fails there, not in production.
    transport = httpx.AsyncHTTPTransport()
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(),
        http1=True, http2=False, network_backend=_PinnedBackend(),
    )
    return transport
