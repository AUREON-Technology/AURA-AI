"""Force all: one Super Admin action forces every source the licence checks keep out (ADR-078).

The owner asked (2026-12-14) for a "Force all" button so every registered source is ingested.
These tests pin what ``POST /admin/sources/force-all`` does:

* only a Super Admin can run it, and it needs a reason;
* every global source with no licence, or a licence off the allow-list, is forced exactly as a
  single forced provenance edit would force it (status, override record, audit entry);
* an allow-listed licence that was never approved is approved, not forced;
* taken-down, per-user and already-ingestible sources are left alone, each with why;
* enabled or disabled is not changed, and the whole run is audited once.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.domain import UserId
from aura_core.domain.knowledge import KnowledgeSource, LicenseStatus, SourceType

pytest.importorskip("fastapi")


def _client(container, *, role: str):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app

    async def authenticator(request):
        return Principal(
            user_id=UserId("op-1"), email="op@example.com", role=role,
            capabilities=("admin.act", "admin.super") if role == "SuperAdmin" else ("admin.act",),
        )

    return TestClient(build_app(container, authenticator=authenticator))


def _seed(container) -> None:
    sources = [
        KnowledgeSource(id="no-licence", type=SourceType.WEB, uri="https://a.example/"),
        KnowledgeSource(id="off-list", type=SourceType.WEB, uri="https://b.example/",
                        license_spdx="CC-BY-NC-4.0"),
        KnowledgeSource(id="allowed-unapproved", type=SourceType.WEB, uri="https://c.example/",
                        license_spdx="MIT"),
        KnowledgeSource(id="approved", type=SourceType.WEB, uri="https://d.example/",
                        license_spdx="MIT", license_status=LicenseStatus.APPROVED),
        KnowledgeSource(id="taken-down", type=SourceType.WEB, uri="https://e.example/",
                        license_spdx="MIT", license_status=LicenseStatus.RESTRICTED),
        KnowledgeSource(id="mine", type=SourceType.WEB, uri="https://f.example/",
                        owner_id=UserId("someone")),
        KnowledgeSource(id="disabled", type=SourceType.WEB, uri="https://g.example/",
                        enabled=False),
    ]

    async def add() -> None:
        for source in sources:
            await container.sources.register(source)

    asyncio.run(add())


def _get(container, source_id: str) -> KnowledgeSource:
    return asyncio.run(container.sources.get(source_id))


def _events(container, action: str):
    events = asyncio.run(container.audit.query(action=action, limit=50))
    return [event for event in events if event.action == action]


_REASON = {"force_reason": "Owner's call: ingest everything registered"}


class TestForceAll:
    def test_every_blocked_global_source_is_forced_and_the_rest_left_with_why(self, container) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources/force-all", json=_REASON)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["forced"] == ["disabled", "no-licence", "off-list"]
        assert body["approved"] == ["allowed-unapproved"]
        assert body["left"] == [
            {"id": "approved", "why": "already_in"},
            {"id": "mine", "why": "per_user_source"},
            {"id": "taken-down", "why": "taken_down"},
        ]

    def test_a_forced_source_carries_the_same_record_as_a_single_force(self, container) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            client.post("/api/v3/admin/sources/force-all", json=_REASON)
        no_licence = _get(container, "no-licence")
        assert no_licence.license_status is LicenseStatus.OVERRIDDEN
        assert no_licence.license_override["skipped_checks"] == ["licence_not_stated"]
        assert no_licence.license_override["reason"] == _REASON["force_reason"]
        assert no_licence.license_override["by"] == "op@example.com"
        off_list = _get(container, "off-list")
        assert off_list.license_override["skipped_checks"] == ["licence_not_on_allow_list"]
        assert off_list.license_override["license_spdx"] == "CC-BY-NC-4.0"
        assert _get(container, "allowed-unapproved").license_status is LicenseStatus.APPROVED
        assert _get(container, "allowed-unapproved").license_override is None

    def test_the_rest_is_untouched_and_enabled_is_kept(self, container) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            client.post("/api/v3/admin/sources/force-all", json=_REASON)
        assert _get(container, "taken-down").license_status is LicenseStatus.RESTRICTED
        assert _get(container, "mine").license_status is LicenseStatus.UNKNOWN
        assert _get(container, "disabled").enabled is False
        assert _get(container, "no-licence").enabled is True

    def test_each_force_and_the_run_are_audited(self, container) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            client.post("/api/v3/admin/sources/force-all", json=_REASON)
        forced = _events(container, "admin.source.force")
        assert sorted(event.resource for event in forced) == ["disabled", "no-licence", "off-list"]
        assert all(event.detail["previous_status"] == "unknown" for event in forced)
        runs = _events(container, "admin.source.force_all")
        assert len(runs) == 1
        assert runs[0].detail["reason"] == _REASON["force_reason"]
        assert runs[0].detail["forced"] == ["disabled", "no-licence", "off-list"]

    def test_running_it_twice_forces_nothing_the_second_time(self, container) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            client.post("/api/v3/admin/sources/force-all", json=_REASON)
            again = client.post("/api/v3/admin/sources/force-all", json=_REASON)
        assert again.status_code == 200, again.text
        assert again.json()["forced"] == []
        assert again.json()["approved"] == []

    @pytest.mark.parametrize("payload", [{}, {"force_reason": ""}, {"force_reason": "  "},
                                         {"force_reason": "ok"}])
    def test_a_reason_is_required(self, container, payload) -> None:
        _seed(container)
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources/force-all", json=payload)
        assert response.status_code == 422, response.text
        assert _get(container, "no-licence").license_status is LicenseStatus.UNKNOWN

    def test_an_admin_who_is_not_a_super_admin_cannot_force_all(self, container) -> None:
        _seed(container)
        with _client(container, role="Admin") as client:
            response = client.post("/api/v3/admin/sources/force-all", json=_REASON)
        assert response.status_code == 403, response.text
        assert _get(container, "no-licence").license_status is LicenseStatus.UNKNOWN
        assert _events(container, "admin.source.force") == []


class TestFetchErrorsCarryTheirStatus:
    """A forced source can still fail to fetch (S-004-2, 2026-12-14, said only "HTTPStatusError").
    The refresh report keeps the HTTP status so an operator can tell why."""

    async def test_an_http_error_keeps_its_status_code(self, knowledge, index_manager) -> None:
        import httpx

        from aura_core.learning.knowledge_refresh import KnowledgeRefreshPipeline
        from aura_core.learning.sources import InMemorySourceRegistry

        class Refusing:
            async def fetch(self, source):
                request = httpx.Request("GET", source.uri)
                raise httpx.HTTPStatusError(
                    "refused", request=request, response=httpx.Response(403, request=request)
                )

        source = KnowledgeSource(id="refuses", type=SourceType.WEB, uri="https://h.example/",
                                 license_status=LicenseStatus.OVERRIDDEN)
        pipeline = KnowledgeRefreshPipeline(
            registry=InMemorySourceRegistry([source]), fetcher=Refusing(),
            knowledge=knowledge, index_manager=index_manager, max_documents=100,
        )
        await index_manager.ensure_ready()
        report = await pipeline.run()
        assert report.sources[0].error == "HTTPStatusError 403"

    def test_any_other_error_is_its_class_name_only(self) -> None:
        from aura_core.learning.knowledge_refresh import _fetch_error

        assert _fetch_error(TimeoutError("https://secret.example/path?token=x")) == "TimeoutError"
