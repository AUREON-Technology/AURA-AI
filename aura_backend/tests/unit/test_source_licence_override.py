"""A Super Admin can force-add a knowledge source past the licence checks (ADR-078).

The licence policy (D-001, ``test_source_licence.py``) keeps a global source out of the corpus
unless its licence is stated and on the allow-list. The owner asked (2026-12-13) that the Super
Admin can add any source by force, skipping those checks. These tests pin that:

* only a Super Admin can force, checked on the server;
* a forced add needs a reason and is recorded on the source and in the audit log;
* a forced source is fetched by the nightly refresh, and its documents say they were forced;
* a takedown is still lifted only on purpose.
"""

from __future__ import annotations

import pytest

from aura_core.domain import DocumentId, UserId
from aura_core.domain.knowledge import (
    DEFAULT_ALLOWED_LICENSES,
    KnowledgeSource,
    LicenseStatus,
    SourceType,
)
from aura_core.learning.knowledge_refresh import KnowledgeRefreshPipeline
from aura_core.learning.sources import FetchedDocument, InMemorySourceRegistry, StaticSourceFetcher


def _source(**changes) -> KnowledgeSource:
    base = dict(id="docs", type=SourceType.INTERNAL, uri="internal://docs")
    base.update(changes)
    return KnowledgeSource(**base)


class TestOverriddenStatus:
    @pytest.mark.parametrize("spdx", [None, "CC-BY-NC-4.0", "GPL-3.0-only"])
    def test_an_overridden_source_feeds_the_global_corpus_whatever_its_licence(self, spdx) -> None:
        source = _source(license_spdx=spdx, license_status=LicenseStatus.OVERRIDDEN)
        assert source.permits_global_corpus(DEFAULT_ALLOWED_LICENSES)

    def test_restricted_still_blocks(self) -> None:
        source = _source(license_spdx="MIT", license_status=LicenseStatus.RESTRICTED,
                         license_override={"reason": "earlier force"})
        assert not source.permits_global_corpus(DEFAULT_ALLOWED_LICENSES)

    async def test_the_override_record_can_be_stored_and_kept(self) -> None:
        registry = InMemorySourceRegistry([_source()])
        record = {"by": "root@example.com", "reason": "owner's own mirror", "skipped_checks": ["x"]}
        await registry.update_provenance(
            "docs", license_status=LicenseStatus.OVERRIDDEN, license_override=record
        )
        await registry.update_provenance("docs", publisher="Example Org")
        stored = await registry.get("docs")
        assert stored.license_status is LicenseStatus.OVERRIDDEN
        assert dict(stored.license_override) == record


_BODY = "The handbook says annual leave is twenty one days per year for permanent staff."


class TestRefreshFetchesAForcedSource:
    async def test_a_forced_source_is_fetched_and_its_documents_say_so(
        self, knowledge, index_manager, documents
    ) -> None:
        source = _source(id="forced", license_spdx="CC-BY-NC-4.0",
                         license_status=LicenseStatus.OVERRIDDEN)
        fetched: list[str] = []

        class Fetcher(StaticSourceFetcher):
            async def fetch(self, s):
                fetched.append(s.id)
                return await super().fetch(s)

        pipeline = KnowledgeRefreshPipeline(
            registry=InMemorySourceRegistry([source]),
            fetcher=Fetcher({"forced": [FetchedDocument(
                title="Leave", content=_BODY, document_id=DocumentId("forced:leave"))]}),
            knowledge=knowledge, index_manager=index_manager, max_documents=100,
        )
        await index_manager.ensure_ready()
        report = await pipeline.run()
        assert fetched == ["forced"]
        assert report.documents_ingested == 1
        document = await documents.get(DocumentId("forced:leave"))
        assert document.metadata["license_overridden"] is True
        assert document.metadata["license_spdx"] == "CC-BY-NC-4.0"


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


def _forced_events(container):
    import asyncio

    return asyncio.run(container.audit.query(action="admin.source.force", limit=50))


_WEB = {"id": "docs", "type": "web", "uri": "https://example.com/docs"}


class TestForcedRegistration:
    @pytest.mark.parametrize(
        "spdx, skipped",
        [("CC-BY-NC-4.0", "licence_not_on_allow_list"), (None, "licence_not_stated")],
    )
    def test_a_super_admin_can_force_add_past_the_licence_checks(self, container, spdx, skipped) -> None:
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources", json={
                **_WEB, "license_spdx": spdx, "force": True, "force_reason": "Owner's licensed copy",
            })
        assert response.status_code == 200, response.text
        source = response.json()["source"]
        assert source["license_status"] == "overridden"
        assert source["ingestible"] is True
        override = source["license_override"]
        assert override["by"] == "op@example.com"
        assert override["by_user_id"] == "op-1"
        assert override["reason"] == "Owner's licensed copy"
        assert override["skipped_checks"] == [skipped]
        assert override["at"]
        events = _forced_events(container)
        assert len(events) == 1
        assert events[0].resource == "docs"
        assert events[0].actor == "op@example.com"
        assert events[0].detail["skipped_checks"] == [skipped]
        assert events[0].detail["reason"] == "Owner's licensed copy"

    def test_the_same_licence_without_force_is_still_refused(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources", json={**_WEB, "license_spdx": "CC-BY-NC-4.0"})
        assert response.status_code == 422, response.text

    @pytest.mark.parametrize("reason", [None, "", "  ", "ok"])
    def test_a_forced_add_needs_a_reason(self, container, reason) -> None:
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources", json={
                **_WEB, "license_spdx": "CC-BY-NC-4.0", "force": True, "force_reason": reason,
            })
            listed = client.get("/api/v3/admin/sources").json()["sources"]
        assert response.status_code == 422, response.text
        assert listed == []

    def test_an_admin_who_is_not_a_super_admin_cannot_force(self, container) -> None:
        with _client(container, role="Admin") as client:
            response = client.post("/api/v3/admin/sources", json={
                **_WEB, "license_spdx": "CC-BY-NC-4.0", "force": True, "force_reason": "trying",
            })
        assert response.status_code == 403, response.text
        assert _forced_events(container) == []

    def test_forcing_a_licence_that_passes_anyway_is_a_plain_approval(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources", json={
                **_WEB, "license_spdx": "MIT", "force": True, "force_reason": "habit",
            })
        assert response.status_code == 200, response.text
        source = response.json()["source"]
        assert source["license_status"] == "approved"
        assert source["license_override"] is None
        assert _forced_events(container) == []

    def test_a_reason_without_force_is_refused(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            response = client.post("/api/v3/admin/sources", json={**_WEB, "force_reason": "why"})
        assert response.status_code == 422, response.text


class TestForcedProvenanceUpdate:
    def _register(self, client, **extra):
        response = client.post("/api/v3/admin/sources", json={**_WEB, **extra})
        assert response.status_code == 200, response.text

    def test_an_existing_source_can_be_forced_past_the_allow_list(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client)
            response = client.put("/api/v3/admin/sources/docs/provenance", json={
                "license_spdx": "CC-BY-SA-4.0", "force": True, "force_reason": "Signed agreement",
            })
        assert response.status_code == 200, response.text
        source = response.json()["source"]
        assert source["license_status"] == "overridden"
        assert source["license_spdx"] == "CC-BY-SA-4.0"
        assert source["license_override"]["skipped_checks"] == ["licence_not_on_allow_list"]
        events = _forced_events(container)
        assert len(events) == 1
        assert events[0].detail["previous_status"] == "unknown"

    def test_force_alone_lets_in_the_stored_licence(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client)
            response = client.put("/api/v3/admin/sources/docs/provenance", json={
                "force": True, "force_reason": "No licence published; owner's call",
            })
        assert response.status_code == 200, response.text
        source = response.json()["source"]
        assert source["license_status"] == "overridden"
        assert source["license_override"]["skipped_checks"] == ["licence_not_stated"]

    def test_editing_other_fields_keeps_the_override(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client, license_spdx="CC-BY-NC-4.0", force=True, force_reason="owner's call")
            response = client.put("/api/v3/admin/sources/docs/provenance", json={"publisher": "Example"})
            response_lift = client.put("/api/v3/admin/sources/docs/provenance", json={"restricted": False})
        assert response.status_code == 200, response.text
        assert response.json()["source"]["license_status"] == "overridden"
        assert response_lift.status_code == 200, response_lift.text
        assert response_lift.json()["source"]["license_status"] == "overridden"

    def test_a_takedown_is_not_lifted_by_force_alone(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client, license_spdx="MIT")
            client.post("/api/v3/admin/sources/docs/takedown", json={"reason": "withdrawn"})
            refused = client.put("/api/v3/admin/sources/docs/provenance", json={
                "force": True, "force_reason": "bring it back",
            })
            lifted = client.put("/api/v3/admin/sources/docs/provenance", json={
                "license_spdx": "CC-BY-NC-4.0", "restricted": False,
                "force": True, "force_reason": "bring it back",
            })
        assert refused.status_code == 422, refused.text
        assert lifted.status_code == 200, lifted.text
        assert lifted.json()["source"]["license_status"] == "overridden"

    def test_force_with_restricted_true_is_refused(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client)
            response = client.put("/api/v3/admin/sources/docs/provenance", json={
                "restricted": True, "force": True, "force_reason": "both",
            })
        assert response.status_code == 422, response.text

    def test_a_restricted_source_hides_its_old_override(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client, license_spdx="CC-BY-NC-4.0", force=True, force_reason="owner's call")
            client.post("/api/v3/admin/sources/docs/takedown", json={"reason": "withdrawn"})
            source = client.get("/api/v3/admin/sources").json()["sources"][0]
        assert source["license_status"] == "restricted"
        assert source["ingestible"] is False
        assert source["license_override"] is None

    def test_an_admin_who_is_not_a_super_admin_cannot_force_an_update(self, container) -> None:
        with _client(container, role="SuperAdmin") as client:
            self._register(client)
        with _client(container, role="Admin") as client:
            response = client.put("/api/v3/admin/sources/docs/provenance", json={
                "force": True, "force_reason": "trying",
            })
        assert response.status_code == 403, response.text
