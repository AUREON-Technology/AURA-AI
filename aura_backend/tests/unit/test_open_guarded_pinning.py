"""``open_guarded`` connects to the addresses it checked (backlog item 16).

``check_url`` resolves a name and refuses a private answer; ``urllib`` used to resolve it again to
connect, so a DNS server could answer a public address to the check and a private one to the
connection. These tests make the resolver do exactly that and look at where the socket goes.
"""

from __future__ import annotations

import socket
import urllib.error

import pytest

from aura_core.tools.open import _ops_common as ops

PUBLIC = "93.184.216.34"
PRIVATE = "10.0.0.5"


def _answers(addresses: list[str]):
    """A ``getaddrinfo`` that gives each call the next address, then the last one for ever."""
    calls: list[str] = []

    def fake(host, port, *args, **kwargs):
        try:
            socket.inet_aton(host)  # an IP literal resolves to itself, like the real thing
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, port or 0))]
        except OSError:
            pass
        calls.append(host)
        address = addresses[min(len(calls) - 1, len(addresses) - 1)]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]

    return fake, calls


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(key, raising=False)


def _record_connections(monkeypatch):
    seen: list[tuple] = []

    def refuse(self, address):
        seen.append(address)
        raise ConnectionRefusedError("test: no real connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    return seen


def test_a_rebinding_dns_answer_cannot_redirect_the_connection(monkeypatch) -> None:
    # The check sees a public address; any later lookup would see a private one.
    fake, _calls = _answers([PUBLIC, PRIVATE])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    seen = _record_connections(monkeypatch)
    with pytest.raises((ops.UrlRefused, urllib.error.URLError, OSError)):
        ops.open_guarded("http://rebind.example.com/status", timeout=2.0)
    # Refused at the second answer, or dialled at the checked one: never at the private one.
    assert PRIVATE not in {address[0] for address in seen}


def test_https_dials_the_checked_address_and_keeps_the_host_name(monkeypatch) -> None:
    fake, _calls = _answers([PUBLIC, PRIVATE])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    seen = _record_connections(monkeypatch)
    with pytest.raises((ops.UrlRefused, urllib.error.URLError, OSError)):
        ops.open_guarded("https://rebind.example.com/status", timeout=2.0)
    assert PRIVATE not in {address[0] for address in seen}


def test_the_connection_uses_the_address_the_handler_checked(monkeypatch) -> None:
    """Two public answers, then a private one: the dial is the checked public address, over TLS."""
    fake, _calls = _answers([PUBLIC, PUBLIC, PRIVATE])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    seen = _record_connections(monkeypatch)
    with pytest.raises((urllib.error.URLError, OSError)):
        ops.open_guarded("https://rebind.example.com/status", timeout=2.0)
    assert seen and all(address[:2] == (PUBLIC, 443) for address in seen)


def test_a_private_answer_is_still_refused_before_any_connection(monkeypatch) -> None:
    fake, _calls = _answers([PRIVATE])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    seen = _record_connections(monkeypatch)
    with pytest.raises(ops.UrlRefused):
        ops.open_guarded("http://internal.example.com/", timeout=2.0)
    assert seen == []


def test_an_ip_literal_is_dialled_as_is_without_a_lookup(monkeypatch) -> None:
    fake, calls = _answers([PRIVATE])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    seen = _record_connections(monkeypatch)
    with pytest.raises((urllib.error.URLError, OSError)):
        ops.open_guarded(f"http://{PUBLIC}/", timeout=2.0)
    assert calls == [] and {address[0] for address in seen} == {PUBLIC}


def test_behind_a_proxy_the_request_is_left_to_the_proxy(monkeypatch) -> None:
    """A rewritten request (host is the proxy's) cannot be pinned to the target; it is not touched."""
    import urllib.request

    request = urllib.request.Request("http://example.com/")
    request.set_proxy("proxy.internal:3128", "http")
    assert not ops._pinnable(request)
    assert ops._pinnable(urllib.request.Request("http://example.com/"))


def test_check_url_still_returns_the_url_unchanged(monkeypatch) -> None:
    fake, _calls = _answers([PUBLIC])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    assert ops.check_url("https://example.com/x?y=1") == "https://example.com/x?y=1"
