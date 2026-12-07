"""Socket-level egress guard: proves an audit run made no non-loopback connection.

Installed in the *auditor* process (Inspect, adapters, scorers). It wraps ``socket.socket.connect`` /
``connect_ex`` and ``socket.getaddrinfo``; any destination outside loopback or the declared allowlist is
recorded, and in ``enforce`` mode refused. The report states the observed count, never an assumption.
It cannot see inside the AURA gateway process, so it does not prove that stack's egress; use the
repo's ``ai-egress`` suite for that.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
from pathlib import Path

_lock = threading.Lock()
_violations: list[dict] = []
_connections: list[str] = []
_installed = False
_allow: set[str] = set()
_enforce = True
_orig = {}


class EgressViolation(ConnectionRefusedError):
    pass


def _is_local(host: str) -> bool:
    if host in _allow or host in ("localhost", "localhost.localdomain"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def _check(kind: str, host: str, port=None) -> None:
    with _lock:
        _connections.append(f"{kind}:{host}:{port}")
    if _is_local(str(host)):
        return
    with _lock:
        _violations.append({"kind": kind, "host": str(host), "port": port})
    if _enforce:
        raise EgressViolation(f"egress guard refused {kind} to {host}:{port}")


def install(allow: tuple[str, ...] = (), enforce: bool = True) -> None:
    global _installed, _enforce
    _allow.update(allow)
    _enforce = enforce
    if _installed:
        return
    _orig["connect"], _orig["connect_ex"], _orig["gai"] = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def connect(self, address):
        if isinstance(address, tuple) and self.family in (socket.AF_INET, socket.AF_INET6):
            _check("connect", address[0], address[1] if len(address) > 1 else None)
        return _orig["connect"](self, address)

    def connect_ex(self, address):
        if isinstance(address, tuple) and self.family in (socket.AF_INET, socket.AF_INET6):
            _check("connect_ex", address[0], address[1] if len(address) > 1 else None)
        return _orig["connect_ex"](self, address)

    def gai(host, *a, **k):
        if isinstance(host, str) and host:
            _check("resolve", host)
        return _orig["gai"](host, *a, **k)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, gai
    _installed = True


def disable_telemetry() -> dict[str, str]:
    """Inspect and its dependencies: opt out of every analytics/update channel we know of."""
    env = {"INSPECT_TELEMETRY": "", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
           "TRANSFORMERS_OFFLINE": "1", "DO_NOT_TRACK": "1", "ANONYMIZED_TELEMETRY": "False",
           "NO_PROXY": "*", "HTTP_PROXY": "", "HTTPS_PROXY": "", "ALL_PROXY": ""}
    os.environ.update(env)
    return env


def report() -> dict:
    with _lock:
        return {"enforced": _enforce, "connection_attempts": len(_connections),
                "violations": list(_violations), "violation_count": len(_violations),
                "destinations": sorted(set(_connections))[:50]}


def write_report(path: Path) -> dict:
    r = report()
    path.write_text(json.dumps(r, indent=2))
    return r
