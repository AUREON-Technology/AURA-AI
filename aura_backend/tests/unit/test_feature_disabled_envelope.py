"""One answer for "this install has not switched that on" (backlog item 9).

A write, or a read of one named thing, on a capability the install lacks answers ``503`` with the
standard envelope: ``error == "feature_disabled"``, ``retryable == false`` and the capability in
``details.feature``. A list read still answers ``200`` with ``enabled: false``.
"""

from __future__ import annotations

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.errors import DependencyUnavailableError, FeatureDisabledError
from aura_core.domain.identifiers import UserId

pytest.importorskip("fastapi")


def _client(container, *, role: str = "SuperAdmin"):
    from fastapi.testclient import TestClient

    async def authenticator(request):
        return Principal(
            user_id=UserId("op-1"), email="op@example.com", role=role,
            capabilities=("admin.act", "admin.super"),
        )

    return TestClient(build_app(container, authenticator=authenticator))


def _assert_envelope(response, feature: str) -> None:
    assert response.status_code == 503
    body = response.json()
    assert body["error"] == "feature_disabled"
    assert body["retryable"] is False
    assert body["details"]["feature"] == feature


def test_the_error_is_a_503_that_is_not_retryable_and_not_a_dependency_outage() -> None:
    error = FeatureDisabledError("off", feature="memory")
    assert (error.http_status, error.retryable, error.kind) == (503, False, "feature_disabled")
    assert error.to_dict()["details"] == {"feature": "memory"}
    assert not isinstance(error, DependencyUnavailableError)


def test_memory_writes_and_deletes_say_which_feature_is_off(container) -> None:
    container.memory = None
    with _client(container) as client:
        _assert_envelope(client.post("/api/v3/memory", json={"content": "x"}), "memory")
        _assert_envelope(client.delete("/api/v3/memory/mem-1"), "memory")
        listed = client.get("/api/v3/memory")
    assert listed.status_code == 200 and listed.json() == {"memories": [], "enabled": False}


def test_a_pinned_cag_document_says_cag_is_off(container) -> None:
    container.cag = None
    with _client(container) as client:
        _assert_envelope(client.post("/api/v3/admin/knowledge/documents/d1/cag-pin"), "cag")
