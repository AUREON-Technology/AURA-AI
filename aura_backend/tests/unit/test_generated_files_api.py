"""``/api/v3/files`` and ``/api/v3/admin/generated-media`` (ADR-084), over the real in-memory stack."""

from __future__ import annotations

import asyncio

import pytest

from aura_core.domain.generated_documents import DocumentLimits, GeneratedDocument, new_document_id
from aura_core.domain.identifiers import UserId

pytest.importorskip("fastapi")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _client(container, role: str = "User"):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.errors import AuthenticationError

    async def authenticate(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            raise AuthenticationError("missing")
        user = header[7:]
        return Principal(user_id=UserId(user), email="", role="SuperAdmin" if user == "boss" else role)

    return TestClient(build_app(container, authenticator=authenticate))


def _as(user: str) -> dict:
    return {"Authorization": f"Bearer {user}"}


def _put(container, owner: str, title: str, *, media_type: str = "text/markdown", data: bytes = b"# hi\n",
         preview: bytes | None = None, kind: str = "") -> GeneratedDocument:
    doc = GeneratedDocument(
        id=new_document_id(), owner_id=owner, title=title, media_type=media_type, language="en",
        page_count=1, size_bytes=len(data), source_kind="chat", source_id="turn-1",
        created_at=container.clock.now(), kind=kind,
    )
    return asyncio.run(container.generated_documents.put(doc, data, DocumentLimits(), preview=preview))


def test_the_owner_lists_downloads_and_deletes_and_nobody_else_can(container) -> None:
    mine = _put(container, "alice", "تقرير المبيعات")
    _put(container, "bob", "Bob's")
    with _client(container) as client:
        listed = client.get("/api/v3/files", headers=_as("alice")).json()
        assert [f["id"] for f in listed["files"]] == [mine.id]
        assert listed["files"][0]["name"] == "تقرير المبيعات.md" and listed["usage"]["files"] == 1

        got = client.get(f"/api/v3/files/{mine.id}", headers=_as("alice"))
        assert got.status_code == 200 and got.content == b"# hi\n"
        assert "filename*=UTF-8''" in got.headers["content-disposition"]
        assert got.headers["cache-control"].startswith("private")

        assert client.get(f"/api/v3/files/{mine.id}", headers=_as("bob")).status_code == 404
        assert client.delete(f"/api/v3/files/{mine.id}", headers=_as("bob")).status_code == 404
        assert client.delete(f"/api/v3/files/{mine.id}", headers=_as("alice")).status_code == 204
        assert client.get(f"/api/v3/files/{mine.id}", headers=_as("alice")).status_code == 404


def test_a_listing_pages_and_filters_by_kind(container) -> None:
    for n in range(3):
        _put(container, "alice", f"Note {n}")
    chart = _put(container, "alice", "Chart", media_type="image/png", data=PNG, preview=PNG, kind="chart")
    with _client(container) as client:
        first = client.get("/api/v3/files?limit=2", headers=_as("alice")).json()
        assert len(first["files"]) == 2 and first["next_cursor"]
        rest = client.get(f"/api/v3/files?limit=2&before={first['next_cursor']}", headers=_as("alice")).json()
        assert len(rest["files"]) == 2 and rest["next_cursor"] is None
        charts = client.get("/api/v3/files?kind=chart", headers=_as("alice")).json()["files"]
        assert [f["id"] for f in charts] == [chart.id] and charts[0]["has_preview"] is True
        assert client.get("/api/v3/files?kind=nonsense", headers=_as("alice")).status_code == 422
        preview = client.get(f"/api/v3/files/{chart.id}/preview", headers=_as("alice"))
        assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"


def test_a_report_reaches_the_super_admin_page(container) -> None:
    mine = _put(container, "alice", "Picture", media_type="image/png", data=PNG, kind="image")
    with _client(container) as client:
        assert client.post(f"/api/v3/files/{mine.id}/report", json={"reason": "looks wrong"},
                           headers=_as("bob")).status_code == 404
        assert client.post(f"/api/v3/files/{mine.id}/report", json={"reason": "looks wrong"},
                           headers=_as("alice")).status_code == 202
        assert client.get("/api/v3/admin/generated-media", headers=_as("alice")).status_code == 403
        page = client.get("/api/v3/admin/generated-media", headers=_as("boss")).json()
    assert page["reports"][0]["file_id"] == mine.id and page["reports"][0]["reason"] == "looks wrong"
    assert page["month"]["images"] == 1 and page["month"]["image_cost_usd"] > 0
    assert page["switches"]["images"]["on"] is False and page["switches"]["images"]["reason"]
    assert page["switches"]["ai_video"] == "not_built"
    assert page["plans"]["free"]["videos"] == 0 and page["plans"]["free"]["retention_days"] == 30


def test_capabilities_say_what_a_chat_can_make(container) -> None:
    with _client(container) as client:
        made = client.get("/api/v3/capabilities", headers=_as("alice")).json()["generated_media"]
    assert made["files"] is True and made["images"] is False and made["max_file_bytes"] > 0
