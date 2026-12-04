"""Allowlist of hosts the platform may send test traffic to.

An allowlist, not a production denylist: an unknown host is refused, so a new production domain
is safe by default. Load, DAST, red-team and chaos suites all pass their target through here.
"""

from __future__ import annotations

from urllib.parse import urlsplit

_LOCAL = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "10.0.2.2"}


class UnsafeTarget(ValueError):
    pass


def check_target(url: str, extra_hosts: tuple[str, ...] = ()) -> str:
    parts = urlsplit(url if "://" in url else f"http://{url}")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeTarget(f"no host in target {url!r}")
    if (
        host in _LOCAL
        or host.endswith((".localhost", ".test"))
        or "." not in host and ":" not in host  # a compose service name
        or host in {h.lower() for h in extra_hosts}
    ):
        return url
    raise UnsafeTarget(
        f"refusing to test against {host!r}: not a local, disposable-stack or declared staging host"
    )
