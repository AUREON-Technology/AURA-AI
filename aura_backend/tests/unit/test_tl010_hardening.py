"""TL-010 / TL-007 / UX-TL-06: the small hardening items from the tools readiness audit.

* ``get_weather`` returns a third party's text, so it taints the turn like ``fetch_url``.
* Refusing a held call is a state change: it uses the ``write`` rate-limit bucket, not ``read``.
* ``delete_*`` says what the server really does: contents erased, an empty marker kept for sync.
* The manifest scan in the self-hosting architecture test does not skip a checkout that merely lives
  under a ``.claude/worktrees`` directory.
"""

from __future__ import annotations

import pytest

from aura_core.tools.builtin import build_weather_tool
from aura_core.tools.records import build_personal_os_crud_tools


def test_get_weather_is_untrusted_content_so_a_later_write_is_held() -> None:
    (weather,) = build_weather_tool()
    assert "untrusted_content" in weather.spec.tags and "network" in {t.lower() for t in weather.spec.tags}


def test_write_is_a_real_route_class_dearer_than_a_read() -> None:
    from aura_core.security.rate_limit import ROUTE_COSTS

    assert ROUTE_COSTS["write"] > ROUTE_COSTS["read"] and ROUTE_COSTS["write"] < ROUTE_COSTS["ingest"]


async def test_refusing_a_held_call_is_rate_limited_as_a_write(container) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.identifiers import UserId
    from aura_core.security.rate_limit import SlidingWindowRateLimiter

    seen: list[str] = []

    class Spy(SlidingWindowRateLimiter):
        async def check_all(self, *, user_key, ip_key, route_class):
            seen.append(route_class)
            return await super().check_all(user_key=user_key, ip_key=ip_key, route_class=route_class)

    async def authenticator(request):
        return Principal(user_id=UserId("u"), email="", role="User", capabilities=(), email_verified=True)

    limiter = Spy(container.cache_backend, policies=())
    with TestClient(build_app(container, authenticator=authenticator, rate_limiter=limiter)) as client:
        client.post("/api/v3/approvals/apr.unknown.x/reject", headers={"Idempotency-Key": "k-1"})
        client.get("/api/v3/approvals/apr.unknown.x")
    assert seen[:2] == ["write", "read"], seen


def test_delete_descriptions_state_what_the_server_does() -> None:
    from aura_core.adapters.memory_stores import InMemoryPersonalOsStore

    deletes = [t for t in build_personal_os_crud_tools(InMemoryPersonalOsStore()) if t.spec.name.startswith("delete_")]
    assert deletes
    for t in deletes:
        text = t.spec.description
        assert "Permanently" not in text, t.spec.name
        assert "erased" in text and "cannot be restored" in text, t.spec.name


def test_the_manifest_scan_still_scans_a_checkout_that_lives_under_a_skipped_directory(tmp_path, monkeypatch) -> None:
    from tests.architecture import test_no_external_inference as scan

    repo = tmp_path / ".claude" / "worktrees" / "feature"
    (repo / "deploy").mkdir(parents=True)
    (repo / "deploy" / "stack.yml").write_text("x: 1\n", encoding="utf-8")
    (repo / "node_modules").mkdir()
    (repo / "node_modules" / "skipped.yml").write_text("x: 1\n", encoding="utf-8")
    monkeypatch.setattr(scan, "REPO", repo)
    names = {p.name for p in scan._manifests()}
    assert "stack.yml" in names, "a worktree under .claude/ must not hide its own files from the scan"
    assert "skipped.yml" not in names, "a skipped directory below the repository root is still skipped"
