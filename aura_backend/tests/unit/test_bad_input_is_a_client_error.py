"""Input a caller got wrong must answer 4xx, never 5xx.

Found by API fuzzing the real stack (AURA Assurance, PR 352): each of these answered as if the
server had failed -- two with a 500, two with a 503 that invites a retry.
"""

from __future__ import annotations

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.identifiers import UserId

pytest.importorskip("fastapi")


def _client(container):
    from fastapi.testclient import TestClient

    async def authenticate(request):
        return Principal(user_id=UserId("fuzzed"), email="f@example.com")

    return TestClient(build_app(container, authenticator=authenticate), raise_server_exceptions=False)


@pytest.mark.parametrize("memory_id", [";", "a b", "x" * 300])
def test_deleting_a_malformed_memory_id_is_not_found(container, memory_id) -> None:
    with _client(container) as client:
        response = client.delete(f"/api/v3/memory/{memory_id}")
    assert response.status_code == 404, response.text


def test_an_offset_no_database_can_hold_is_refused(container) -> None:
    with _client(container) as client:
        response = client.get("/api/v3/knowledge/documents", params={"offset": 2**63})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("field", ["content", "title"])
def test_a_nul_character_is_refused(container, field) -> None:
    body = {"title": "Notes", "content": "ordinary text", field: "bad\x00value"}
    with _client(container) as client:
        response = client.post("/api/v3/knowledge/documents", json=body)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("metadata", [
    {"note": "a\x00b"},
    {"a\x00b": 1},
    {"nested": {"list": [1, {"deep": "\x00"}]}},
])
def test_a_nul_character_anywhere_in_metadata_is_refused(container, metadata) -> None:
    body = {"title": "Notes", "content": "ordinary text", "metadata": metadata}
    with _client(container) as client:
        response = client.post("/api/v3/knowledge/documents", json=body)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("data", [b"", b"%PDF-1.7 cut short before its pages"])
def test_an_unreadable_pdf_is_the_callers_error(container, data) -> None:
    pytest.importorskip("pypdf")
    with _client(container) as client:
        response = client.post("/api/v3/knowledge/documents/upload", data={"title": "broken"},
                               files={"file": ("broken.pdf", data, "application/pdf")})
    assert response.status_code == 422, response.text


def test_a_text_file_named_like_a_pdf_is_read_as_the_text_it_is(container) -> None:
    """The content decides, not the name (ADR-095): this used to be refused as a broken PDF."""
    with _client(container) as client:
        response = client.post("/api/v3/knowledge/documents/upload", data={"title": "notes"},
                               files={"file": ("notes.pdf", b"this is not a pdf", "application/pdf")})
    assert response.status_code == 200, response.text
    assert response.json()["file"]["type"] == "text"
