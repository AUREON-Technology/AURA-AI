"""``python -m aura_file_reader``: serve, on IPv4 and IPv6 alike.

Railway's private network speaks IPv6 and a health check may come over IPv4. uvicorn's own
``--host ::`` takes IPv6 only, so the socket is made here. One process: the files being read live in
it.
"""

from __future__ import annotations

import os
import socket


def listening(port: int) -> socket.socket:
    if socket.has_dualstack_ipv6():
        return socket.create_server(("::", port), family=socket.AF_INET6, dualstack_ipv6=True, backlog=512)
    return socket.create_server(("0.0.0.0", port), backlog=512)


def main() -> None:
    import uvicorn

    config = uvicorn.Config("aura_file_reader.app:create_app", factory=True, access_log=False, timeout_graceful_shutdown=20)
    uvicorn.Server(config).run(sockets=[listening(int(os.environ.get("PORT") or 8080))])


if __name__ == "__main__":
    main()
