"""NFR-TL-03 / TL-006: staff can see which opt-in tool groups a deployment registered, and why not.

The payload is names and the setting names a condition cites; it must never carry a value (a root path,
a URL, a token). Real containers, one with the files root off and one on.
"""

from __future__ import annotations

import json

import pytest

from aura_core.config.settings import load_settings
from aura_core.container import Container

ROOT_CONDITION = "AURA_TOOLS_FILES_ROOT is set"


def group(status: list[dict], condition: str) -> dict:
    return next(g for g in status if g["condition"] == condition)


def test_a_group_that_is_off_lists_its_tools_as_unregistered_with_the_reason(container) -> None:
    files = group(container.tool_group_status(), ROOT_CONDITION)
    assert files["enabled"] is False
    assert {"list_files", "read_file"} <= set(files["unregistered"]) and not files["registered"]


def test_a_group_that_is_on_lists_them_as_registered(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", str(tmp_path))
    try:
        on = Container(load_settings(refresh=True, validate=False))
        files = group(on.tool_group_status(), ROOT_CONDITION)
        assert {"list_files", "read_file"} <= set(files["registered"])
        assert "list_files" not in files["unregistered"]
    finally:
        monkeypatch.undo()
        load_settings(refresh=True, validate=False)


def test_every_conditional_tool_is_in_exactly_one_group_side(container) -> None:
    from aura_core.agents.registry import CONDITIONAL_TOOLS

    seen: list[str] = []
    for g in container.tool_group_status():
        seen += g["registered"] + g["unregistered"]
        assert g["enabled"] == (not g["unregistered"])
    assert sorted(seen) == sorted(CONDITIONAL_TOOLS)


def test_the_payload_carries_no_setting_value(monkeypatch, tmp_path) -> None:
    secret_root = str(tmp_path / "very-private-root-4242")
    monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", secret_root)
    monkeypatch.setenv("AURA_WEB_SEARCH_URL", "https://search.internal.example/secret-path")
    try:
        status = Container(load_settings(refresh=True, validate=False)).tool_group_status()
    finally:
        monkeypatch.undo()
        load_settings(refresh=True, validate=False)
    text = json.dumps(status)
    assert "very-private-root-4242" not in text and "secret-path" not in text


def test_the_admin_status_route_serves_it_to_staff_only(container) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.identifiers import UserId

    async def authenticator(request):
        role = request.headers.get("authorization", "Bearer User")[7:]
        caps = ("admin.act",) if role == "Admin" else ()
        return Principal(user_id=UserId("u"), email="", role=role, capabilities=caps, email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as client:
        denied = client.get("/api/v3/admin/status", headers={"authorization": "Bearer User"})
        assert denied.status_code == 403 and "tool_groups" not in denied.text
        allowed = client.get("/api/v3/admin/status", headers={"authorization": "Bearer Admin"})
        assert allowed.status_code == 200 and allowed.json()["tool_groups"]
