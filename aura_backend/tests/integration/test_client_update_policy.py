"""The minimum app build policy (2026-12-21): the public policy route, the 426 check, the admin routes."""

from __future__ import annotations

import asyncio
import dataclasses

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_service import _build_authenticator

ROLES = {"sa": "SuperAdmin", "admin": "Admin"}
POLICY = "/api/v3/client/update-policy"
ADMIN = "/api/v3/admin/client/update-policy"


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: ROLES.get(claims.get("uid"), "User"))


def _client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    return TestClient(build_app(container, authenticator=authenticator))


@pytest.fixture
def client(container):
    with _client(container) as test_client:
        yield test_client


def _as(person: str, **extra: str) -> dict:
    return {"authorization": f"Bearer {person}", **extra}


def _app(platform: str, build: str) -> dict:
    return {"X-AURA-Client-Platform": platform, "X-AURA-Client-Build": build}


def _set(client, **platforms) -> dict:
    response = client.put(ADMIN, headers=_as("sa"), json={"platforms": platforms})
    assert response.status_code == 200, response.text
    return response.json()


# -- the public policy ------------------------------------------------------------------------

def test_policy_is_public_and_empty_by_default(client) -> None:
    response = client.get(POLICY)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"platforms": {p: {"min_build": None} for p in ("android", "windows", "linux", "macos", "ios")}}


def test_policy_shows_what_the_console_set(client) -> None:
    _set(client, android=120, ios=45)
    body = client.get(POLICY).json()["platforms"]
    assert body["android"] == {"min_build": 120} and body["ios"] == {"min_build": 45}
    assert body["windows"] == {"min_build": None}


def test_environment_default_applies_until_the_console_sets_one(container) -> None:
    tenancy = dataclasses.replace(container.settings.tenancy, client_min_build_windows=30)
    container.client_updates.env_defaults = tenancy.client_min_builds
    with _client(container) as client:
        assert client.get(POLICY).json()["platforms"]["windows"] == {"min_build": 30}
        row = next(r for r in client.get(ADMIN, headers=_as("sa")).json()["platforms"] if r["platform"] == "windows")
        assert (row["source"], row["environment_min_build"]) == ("environment", 30)
        _set(client, windows=40)
        assert client.get(POLICY).json()["platforms"]["windows"] == {"min_build": 40}
        _set(client, windows=None)
        assert client.get(POLICY).json()["platforms"]["windows"] == {"min_build": 30}


# -- the 426 check ----------------------------------------------------------------------------

def test_an_old_build_is_answered_426_with_the_minimum(client) -> None:
    _set(client, android=120)
    response = client.get("/api/v3/plans", headers=_as("dan", **_app("android", "119")))
    assert response.status_code == 426, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["error"] == "client_update_required" and body["retryable"] is False
    assert body["platform"] == "android" and body["min_build"] == 120
    assert body["details"] == {"platform": "android", "build": 119, "min_build": 120}


def test_the_check_runs_before_sign_in(client) -> None:
    _set(client, android=120)
    assert client.get("/api/v3/plans", headers=_app("android", "5")).status_code == 426


def test_a_build_at_or_above_the_minimum_is_served(client) -> None:
    _set(client, android=120)
    for build in ("120", "121", " 300 "):
        assert client.get("/api/v3/plans", headers=_as("dan", **_app("android", build))).status_code == 200


def test_requests_without_valid_headers_are_never_blocked(client) -> None:
    _set(client, android=120, ios=10)
    for headers in (
        {},
        {"X-AURA-Client-Platform": "android"},
        {"X-AURA-Client-Build": "1"},
        _app("android", "abc"),
        _app("android", "0"),
        _app("android", "-3"),
        _app("android", "1.2"),
        _app("android", "99999999999"),
        _app("symbian", "1"),
    ):
        response = client.get("/api/v3/plans", headers=_as("dan", **headers))
        assert response.status_code == 200, (headers, response.text)


def test_platform_header_is_case_insensitive(client) -> None:
    _set(client, ios=10)
    assert client.get("/api/v3/plans", headers=_as("dan", **_app("iOS", "9"))).status_code == 426


def test_web_is_never_blocked(client) -> None:
    _set(client, android=120, windows=120, linux=120, macos=120, ios=120)
    assert client.get("/api/v3/plans", headers=_as("dan", **_app("web", "1"))).status_code == 200


def test_other_platforms_are_not_affected(client) -> None:
    _set(client, android=120)
    assert client.get("/api/v3/plans", headers=_as("dan", **_app("windows", "1"))).status_code == 200


def test_policy_health_and_sign_in_routes_are_exempt(client) -> None:
    _set(client, android=120)
    old = _app("android", "1")
    assert client.get(POLICY, headers=old).status_code == 200
    assert client.get("/health/live", headers=old).status_code == 200
    # Whatever the sign-in route itself answers, it is never the version check's 426.
    assert client.post("/api/v3/auth/web/token", headers=old, json={}).status_code != 426


def test_a_policy_read_failure_lets_the_request_through(client, container) -> None:
    _set(client, android=120)

    async def broken() -> dict:
        raise RuntimeError("database down")

    container.client_updates.store.list_all = broken
    container.client_updates._cache = None
    assert client.get("/api/v3/plans", headers=_as("dan", **_app("android", "1"))).status_code == 200


# -- the admin routes -------------------------------------------------------------------------

def test_only_a_superadmin_reads_or_sets_the_policy(client) -> None:
    for who in ("admin", "bea"):
        assert client.get(ADMIN, headers=_as(who)).status_code == 403
        assert client.put(ADMIN, headers=_as(who), json={"platforms": {"android": 5}}).status_code == 403
    assert client.get(ADMIN).status_code == 401
    assert client.get(POLICY).json()["platforms"]["android"] == {"min_build": None}


def test_superadmin_sets_and_clears_and_it_is_audited(client, container) -> None:
    body = _set(client, android=120, linux=7)
    rows = {r["platform"]: r for r in body["platforms"]}
    assert [r["platform"] for r in body["platforms"]] == ["android", "windows", "linux", "macos", "ios"]
    assert rows["android"]["min_build"] == 120 and rows["android"]["source"] == "console"
    assert rows["android"]["updated_by"] == "sa@example.com" and rows["android"]["updated_at"]
    assert rows["windows"]["source"] == "none" and rows["windows"]["min_build"] is None
    assert body["cache_seconds"] == 30

    body = _set(client, android=None)
    rows = {r["platform"]: r for r in body["platforms"]}
    assert rows["android"]["min_build"] is None and rows["linux"]["min_build"] == 7

    recorded = asyncio.run(container.audit.query(action="client.min_build"))
    assert len(recorded) == 2
    changes = [event.detail["changes"] for event in recorded]
    assert {"android": {"from": None, "to": 120}, "linux": {"from": None, "to": 7}} in changes
    assert {"android": {"from": 120, "to": None}} in changes


def test_bad_values_are_refused(client) -> None:
    for platforms in ({"web": 3}, {"symbian": 3}, {"android": -1}, {"android": 2**31}, {}):
        response = client.put(ADMIN, headers=_as("sa"), json={"platforms": platforms})
        assert response.status_code == 422, (platforms, response.text)
    assert client.put(ADMIN, headers=_as("sa"), json={"platforms": {"android": 1}, "x": 1}).status_code == 422
