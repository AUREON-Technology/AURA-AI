"""SaaS P1-C: reading a workspace's plan and usage; an operator setting it by hand."""

from __future__ import annotations

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_service import _build_authenticator

ROLES = {"sa": "SuperAdmin", "admin": "Admin"}


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: ROLES.get(claims.get("uid"), "User"))


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str) -> dict:
    return {"authorization": f"Bearer {person}"}


def _team(client, owner="ann") -> str:
    return client.post("/api/v3/workspaces", headers=_as(owner), json={"name": "Acme"}).json()["id"]


def test_member_reads_plan_and_usage(client) -> None:
    ws = _team(client)
    response = client.get(f"/api/v3/workspaces/{ws}/plan", headers=_as("ann"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"] == "free" and body["messages_used"] == 0
    assert body["messages_allowed"] == 150 and body["seat_limit"] == 3 and body["engineer"] is True
    assert body["resets_at"]


def test_stranger_403(client) -> None:
    ws = _team(client)
    assert client.get(f"/api/v3/workspaces/{ws}/plan", headers=_as("mallory")).status_code == 403


def test_superadmin_sets_plan(client) -> None:
    ws = _team(client)
    response = client.put(f"/api/v3/admin/workspaces/{ws}/plan", headers=_as("sa"), json={"plan": "team", "seats": 5})
    assert response.status_code == 200, response.text
    assert response.json()["entitlement"] == {"plan": "team", "seats": 5, "source": "manual"}
    plan = client.get(f"/api/v3/workspaces/{ws}/plan", headers=_as("ann")).json()
    assert plan["plan"] == "team" and plan["seat_limit"] == 5 and plan["engineer"] is True


def test_non_superadmin_403(client) -> None:
    ws = _team(client)
    for person in ("admin", "ann"):
        response = client.put(f"/api/v3/admin/workspaces/{ws}/plan", headers=_as(person), json={"plan": "team", "seats": 5})
        assert response.status_code == 403


def test_set_plan_rejects_wrong_kind_422(client) -> None:
    ws = _team(client)
    response = client.put(f"/api/v3/admin/workspaces/{ws}/plan", headers=_as("sa"), json={"plan": "pro", "seats": 1})
    assert response.status_code == 422


# -- the console's Users page: one person's plans and token limit -----------------------------


def _chat(client, person: str, workspace: str | None = None):
    headers = _as(person)
    if workspace:
        headers["x-aura-workspace"] = workspace
    return client.post("/api/v3/chat", headers=headers, json={"message": "hello", "use_tools": False})


def test_superadmin_sees_a_persons_workspaces_plans_and_tokens(client) -> None:
    team = _team(client, owner="bea")
    assert _chat(client, "bea").status_code == 200

    view = client.get("/api/v3/admin/users/bea/plans", headers=_as("sa"))
    assert view.status_code == 200, view.text
    body = view.json()
    kinds = {w["kind"]: w for w in body["workspaces"]}
    assert set(kinds) == {"personal", "team"} and kinds["team"]["workspace_id"] == team
    personal = kinds["personal"]
    assert personal["plan"] == "free" and personal["plan_source"] == "default"
    assert personal["tokens_used"] > 0 and personal["tokens_allowed_source"] == "plan"
    assert body["token_limit"] is None
    assert {p["id"] for p in body["plans"]} >= {"free", "pro", "team"}


def test_only_a_superadmin_reads_or_sets_a_persons_plans(client) -> None:
    for who in ("admin", "bea"):
        assert client.get("/api/v3/admin/users/bea/plans", headers=_as(who)).status_code == 403
        refused = client.put("/api/v3/admin/users/bea/token-limit", headers=_as(who), json={"tokens_per_month": 5})
        assert refused.status_code == 403


def test_a_persons_token_limit_replaces_the_plan_and_is_enforced(client, container) -> None:
    team = _team(client, owner="cal")
    set_limit = client.put("/api/v3/admin/users/cal/token-limit", headers=_as("sa"), json={"tokens_per_month": 1})
    assert set_limit.status_code == 200, set_limit.text
    body = set_limit.json()
    assert body["token_limit"]["tokens_per_month"] == 1 and body["token_limit"]["updated_by"] == "sa@example.com"
    assert {w["tokens_allowed"] for w in body["workspaces"]} == {1}
    assert {w["tokens_allowed_source"] for w in body["workspaces"]} == {"override"}

    # The first turn goes through, the next is refused on tokens -- in every workspace: both are on
    # Free, where a person has one allowance wherever they spend it (2026-12-28).
    assert _chat(client, "cal").status_code == 200
    for ws in (None, team):
        refused = _chat(client, "cal", ws)
        assert refused.status_code == 402 and refused.json()["details"]["limit"] == "tokens"

    # The member-facing pages show the person's own limit.
    usage = client.get("/api/v3/me/usage", headers=_as("cal")).json()
    assert usage["plan_tokens"]["allowed"] == 1 and usage["plan_tokens"]["source"] == "override"
    plan = client.get(f"/api/v3/workspaces/{team}/plan", headers=_as("cal")).json()
    assert plan["tokens"]["members"][0]["allowed"] == 1

    # Null goes back to the plan; 0 means no limit at all.
    back = client.put("/api/v3/admin/users/cal/token-limit", headers=_as("sa"), json={"tokens_per_month": None}).json()
    assert back["token_limit"] is None and {w["tokens_allowed_source"] for w in back["workspaces"]} == {"plan"}
    client.put("/api/v3/admin/users/cal/token-limit", headers=_as("sa"), json={"tokens_per_month": 0})
    assert _chat(client, "cal").status_code == 200

    import asyncio

    recorded = asyncio.run(container.audit.query(action="plan.token_limit"))
    assert [e.detail["to"] for e in reversed(recorded)] == [1, None, 0]
    assert {e.resource for e in recorded} == {"user:cal"}


def test_a_negative_token_limit_is_refused(client) -> None:
    refused = client.put("/api/v3/admin/users/dee/token-limit", headers=_as("sa"), json={"tokens_per_month": -1})
    assert refused.status_code == 422


def test_superadmin_upgrades_a_persons_personal_workspace(client) -> None:
    personal = next(w for w in client.get("/api/v3/admin/users/eli/plans", headers=_as("sa")).json()["workspaces"]
                    if w["kind"] == "personal")
    upgraded = client.put(f"/api/v3/admin/workspaces/{personal['workspace_id']}/plan", headers=_as("sa"),
                          json={"plan": "pro", "seats": 1})
    assert upgraded.status_code == 200, upgraded.text
    after = client.get("/api/v3/admin/users/eli/plans", headers=_as("sa")).json()["workspaces"]
    row = next(w for w in after if w["kind"] == "personal")
    assert row["plan"] == "pro" and row["plan_source"] == "manual"
    assert row["tokens_allowed"] == 3_000_000


def test_only_a_superadmin_reads_or_sets_plan_tool_caps(client) -> None:
    for who in ("admin", "bea"):
        assert client.get("/api/v3/admin/plans/tool-caps", headers=_as(who)).status_code == 403
        refused = client.put("/api/v3/admin/plans/free/tool-caps/web_search", headers=_as(who), json={"calls": 5})
        assert refused.status_code == 403


def test_a_superadmin_sets_lifts_and_clears_a_plan_tool_cap(client, container) -> None:
    listed = client.get("/api/v3/admin/plans/tool-caps", headers=_as("sa")).json()
    assert listed["tools"] == ["fetch_url", "web_search"]
    row = next(r for r in listed["caps"] if r["plan"] == "free" and r["tool"] == "web_search")
    assert row["calls"] is None and row["source"] == "none"

    body = client.put("/api/v3/admin/plans/free/tool-caps/web_search", headers=_as("sa"), json={"calls": 20}).json()
    row = next(r for r in body["caps"] if r["plan"] == "free" and r["tool"] == "web_search")
    assert (row["calls"], row["source"]) == (20, "console")

    body = client.put("/api/v3/admin/plans/free/tool-caps/web_search", headers=_as("sa"), json={"calls": 0}).json()
    row = next(r for r in body["caps"] if r["plan"] == "free" and r["tool"] == "web_search")
    assert (row["calls"], row["source"]) == (0, "console")

    body = client.put("/api/v3/admin/plans/free/tool-caps/web_search", headers=_as("sa"), json={"calls": None}).json()
    row = next(r for r in body["caps"] if r["plan"] == "free" and r["tool"] == "web_search")
    assert (row["calls"], row["source"]) == (None, "none")

    import asyncio

    recorded = asyncio.run(container.audit.query(action="plan.tool_cap"))
    assert [e.detail["to"] for e in reversed(recorded)] == [20, 0, None]


@pytest.mark.parametrize("path,payload", [
    ("/api/v3/admin/plans/nope/tool-caps/web_search", {"calls": 1}),
    ("/api/v3/admin/plans/free/tool-caps/create_task", {"calls": 1}),
    ("/api/v3/admin/plans/free/tool-caps/web_search", {"calls": -1}),
    ("/api/v3/admin/plans/free/tool-caps/web_search", {"calls": "many"}),
    ("/api/v3/admin/plans/free/tool-caps/web_search", {"calls": 1, "extra": 1}),
])
def test_a_bad_plan_tool_cap_request_is_refused(client, path, payload) -> None:
    assert client.put(path, headers=_as("sa"), json=payload).status_code == 422


_LIMITS = {"messages_per_day": 3, "hour_share_percent": 0, "tokens_per_user_per_day": 0,
           "messages_per_month": 0, "tokens_per_user_per_month": 0}


def test_only_a_superadmin_reads_or_sets_plan_limits(client) -> None:
    for who in ("admin", "bea"):
        assert client.get("/api/v3/admin/plans/limits", headers=_as(who)).status_code == 403
        assert client.put("/api/v3/admin/plans/free/limits", headers=_as(who), json=_LIMITS).status_code == 403
        assert client.delete("/api/v3/admin/plans/free/limits", headers=_as(who)).status_code == 403


def test_a_superadmin_sets_and_resets_a_plans_limits_and_the_app_sees_them(client, container) -> None:
    listed = client.get("/api/v3/admin/plans/limits", headers=_as("sa")).json()
    assert listed["day_tz"] == "UTC"
    free = next(r for r in listed["plans"] if r["plan"] == "free")
    assert free["source"] == "catalogue" and free["limits"]["messages_per_day"] == 10

    body = client.put("/api/v3/admin/plans/free/limits", headers=_as("sa"), json=_LIMITS).json()
    free = next(r for r in body["plans"] if r["plan"] == "free")
    assert (free["source"], free["limits"]) == (
        "console", {**_LIMITS, "coding_tokens_per_user_per_month": None})
    assert free["catalogue"]["messages_per_day"] == 10

    plans = {p["id"]: p for p in client.get("/api/v3/plans", headers=_as("dan")).json()["plans"]}
    assert plans["free"]["messages_per_day"] == 3 and plans["free"]["hour_share_percent"] == 0

    usage = client.get("/api/v3/me/usage", headers=_as("dan")).json()
    assert usage["windows"]["day"]["messages"]["allowed"] == 3
    assert usage["windows"]["hour"]["messages"]["allowed"] == 0
    assert set(usage["windows"]) >= {"hour", "day", "month"}

    body = client.delete("/api/v3/admin/plans/free/limits", headers=_as("sa")).json()
    assert next(r for r in body["plans"] if r["plan"] == "free")["source"] == "catalogue"

    import asyncio

    recorded = asyncio.run(container.audit.query(action="plan.limits"))
    assert [e.detail["to"] for e in reversed(recorded)] == [
        {**_LIMITS, "coding_tokens_per_user_per_month": None}, None]


def test_the_coding_figure_goes_through_the_routes_and_an_older_page_keeps_it(client) -> None:
    key = "coding_tokens_per_user_per_month"

    def put(**extra):
        response = client.put("/api/v3/admin/plans/pro/limits", headers=_as("sa"), json={**_LIMITS, **extra})
        assert response.status_code == 200, response.text
        return next(r for r in response.json()["plans"] if r["plan"] == "pro")["limits"][key]

    assert put(**{key: 500_000}) == 500_000
    assert put() == 500_000  # the page before 2026-12-28 does not send it
    plans = {p["id"]: p for p in client.get("/api/v3/plans", headers=_as("dan")).json()["plans"]}
    assert plans["pro"][key] == 500_000 and plans["free"][key] is None
    assert put(**{key: None}) is None
    assert client.put("/api/v3/admin/plans/pro/limits", headers=_as("sa"),
                      json={**_LIMITS, key: -1}).status_code == 422


@pytest.mark.parametrize("plan,payload", [
    ("nope", _LIMITS),
    ("free", {**_LIMITS, "hour_share_percent": 101}),
    ("free", {**_LIMITS, "messages_per_day": -1}),
    ("free", {k: v for k, v in _LIMITS.items() if k != "messages_per_day"}),
    ("free", {**_LIMITS, "extra": 1}),
])
def test_bad_plan_limits_are_refused(client, plan, payload) -> None:
    response = client.put(f"/api/v3/admin/plans/{plan}/limits", headers=_as("sa"), json=payload)
    assert response.status_code in (400, 422), response.text
