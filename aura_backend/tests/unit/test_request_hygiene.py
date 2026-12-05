"""A NUL byte in the path or query is refused with a 422 at the edge, not turned into a 500 by the
database (release-gate ZAP finding: ``?agent=%00`` on the agent-run routes)."""

from __future__ import annotations

import pytest

from aura_core.api.request_hygiene import has_nul
from aura_core.api.security_headers import DEFAULT_HEADERS
from aura_core.domain.identifiers import UserId


def _client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app

    async def authenticator(request):
        return Principal(user_id=UserId("nul-caller"), role="Admin")

    return TestClient(build_app(container, authenticator=authenticator), raise_server_exceptions=False)


@pytest.mark.parametrize("url", [
    "/api/v3/agents/runs/search?q=&agent=%00&status=&limit=20",
    "/api/v3/agents/runs/timeline?agent=%00",
    "/api/v3/capabilities?x=a%00b",
    "/api/v3/agents/runs/search?agent=%2500%00",
    "/api/v3/capabilities%00",
])
def test_a_nul_byte_is_a_422_in_the_normal_envelope(container, url) -> None:
    with _client(container) as client:
        response = client.get(url)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == "validation_error" or "validation" in str(response.json())
    for header in DEFAULT_HEADERS:  # still behind the security headers
        assert header.lower() in response.headers


def test_ordinary_requests_and_a_literal_percent_00_text_are_untouched(container) -> None:
    with _client(container) as client:
        assert client.get("/api/v3/capabilities").status_code == 200
        # "%2500" decodes to the three characters %00, not a NUL.
        assert client.get("/api/v3/capabilities?x=%2500").status_code == 200
        assert client.get("/api/v3/agents/runs/search?q=caf%C3%A9").status_code == 200


def test_has_nul_reads_path_raw_path_and_query_only() -> None:
    assert has_nul({"path": "/a\x00", "query_string": b""})
    assert has_nul({"path": "/a", "query_string": b"x=%00"})
    assert has_nul({"path": "/a", "raw_path": b"/a%00", "query_string": b""})
    assert not has_nul({"path": "/a", "query_string": b"x=%2500&y=1"})
