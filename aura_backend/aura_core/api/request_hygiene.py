"""Refuse a request whose path or query carries a NUL byte, before any route sees it.

``?agent=%00`` decodes to a string holding U+0000. PostgreSQL text cannot hold one, so the first
query that binds it fails with asyncpg's ``invalid byte sequence for encoding "UTF8": 0x00`` -- an
error no route expects, which reached the caller as a 500. The ZAP scan in the release gate found
27 such routes. The value can never be meaningful (no id, name, date or search term contains a
NUL), so one check at the edge answers every route the same way: a 422 in the normal error
envelope, never a 500 and never a database round trip.

Only the path and query string are read; a request body is not buffered here. A JSON body that
carries ``\\u0000`` is a separate door to the same failure and is not closed by this: a body field
that is stored as text takes ``Field(pattern=NO_NUL)``, which answers the same 422.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import unquote_to_bytes

from ..domain.errors import ValidationError

__all__ = ["NO_NUL", "RejectNulMiddleware"]

#: For a request body's stored text: any characters but NUL, which Postgres text cannot hold.
NO_NUL = r"^[^\x00]*$"

_MESSAGE = "the request path and query may not contain a NUL (0x00) character"


def has_nul(scope: dict[str, Any]) -> bool:
    if "\x00" in str(scope.get("path", "")):
        return True
    raw_path = scope.get("raw_path") or b""
    query = scope.get("query_string") or b""
    return any(b"\x00" in unquote_to_bytes(part) for part in (raw_path, query))


class RejectNulMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not has_nul(scope):
            await self.app(scope, receive, send)
            return
        body = json.dumps(ValidationError(_MESSAGE).to_dict()).encode()
        await send({"type": "http.response.start", "status": 422,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
