"""open_guarded connects only to the public address it resolved itself (DNS rebinding, KAN-205 follow-up)."""
from __future__ import annotations

import socket
import urllib.request

import pytest

from aura_core.tools.open import _ops_common as ops


def _fake_getaddrinfo(answers):
    """Answers the first lookup with a public address and every later one with a private address."""
    calls = []

    def fake(host, port, *args, **kwargs):
        calls.append(host)
        ip = answers[min(len(calls) - 1, len(answers) - 1)]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    return fake, calls


def test_a_name_that_rebinds_to_a_private_address_is_refused_at_connect(monkeypatch):
    fake, calls = _fake_getaddrinfo(["93.184.216.34", "169.254.169.254"])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    connected = []
    monkeypatch.setattr(ops.socket, "create_connection", lambda addr, *a, **k: connected.append(addr))
    with pytest.raises(ops.UrlRefused):
        ops.open_guarded("http://rebind.example.test/", timeout=2)
    assert len(calls) == 2  # the policy check, then the connection's own lookup
    assert connected == []  # nothing was ever dialled


def test_the_connection_goes_to_the_address_that_was_checked(monkeypatch):
    fake, _ = _fake_getaddrinfo(["93.184.216.34"])
    monkeypatch.setattr(ops.socket, "getaddrinfo", fake)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    dialled = []

    def refuse(addr, *a, **k):
        dialled.append(addr)
        raise OSError("stop here")

    monkeypatch.setattr(ops.socket, "create_connection", refuse)
    with pytest.raises(Exception):
        ops.open_guarded("http://example.test:8080/x", timeout=2)
    assert dialled == [("93.184.216.34", 8080)]  # the IP, not the hostname


def test_a_proxy_still_works_as_before(monkeypatch):
    # With a proxy configured the proxy resolves the name; the handler must not intercept.
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": "http://proxy.example.test:3128"})
    assert ops._proxied("http") is True


def _resolver(plan):
    """``plan[host]`` is the list of answers (each a list of IPs) for successive lookups of ``host``."""
    seen: dict[str, int] = {}

    def fake(host, port, *args, **kwargs):
        n = seen.get(host, 0)
        seen[host] = n + 1
        answers = plan[host]
        ips = answers[min(n, len(answers) - 1)]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    return fake


def test_a_mixed_answer_public_then_loopback_never_dials_loopback(monkeypatch):
    monkeypatch.setattr(
        ops.socket, "getaddrinfo", _resolver({"mixed.example.test": [["93.184.216.34", "127.0.0.1"]]})
    )
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    dialled = []
    monkeypatch.setattr(ops.socket, "create_connection", lambda addr, *a, **k: dialled.append(addr))
    with pytest.raises(ops.UrlRefused):
        ops.open_guarded("http://mixed.example.test/", timeout=2)
    assert all(addr[0] != "127.0.0.1" for addr in dialled)
    assert dialled == []


def test_first_lookup_public_second_loopback_never_dials_loopback(monkeypatch):
    monkeypatch.setattr(
        ops.socket,
        "getaddrinfo",
        _resolver({"flip.example.test": [["93.184.216.34"], ["127.0.0.1"]]}),
    )
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    dialled = []
    monkeypatch.setattr(ops.socket, "create_connection", lambda addr, *a, **k: dialled.append(addr))
    with pytest.raises(ops.UrlRefused):
        ops.open_guarded("http://flip.example.test/", timeout=2)
    assert dialled == []


def test_a_redirect_hop_that_rebinds_to_loopback_is_never_dialled(monkeypatch):
    monkeypatch.setattr(
        ops.socket,
        "getaddrinfo",
        _resolver(
            {
                "first.example.test": [["93.184.216.34"]],
                # public for the redirect policy check, loopback for the connection's own lookup
                "hop.example.test": [["93.184.216.35"], ["127.0.0.1"]],
            }
        ),
    )
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    dialled = []

    def fake_connect(addr, *a, **k):
        dialled.append(addr)
        client, server = socket.socketpair()
        server.sendall(
            b"HTTP/1.1 302 Found\r\nLocation: http://hop.example.test/x\r\n"
            b"Content-Length: 0\r\nConnection: close\r\n\r\n"
        )
        server.close()
        return client

    monkeypatch.setattr(ops.socket, "create_connection", fake_connect)
    with pytest.raises(Exception):
        ops.open_guarded("http://first.example.test/", timeout=2)
    assert dialled == [("93.184.216.34", 80)]  # the first hop only; the rebound hop was refused
