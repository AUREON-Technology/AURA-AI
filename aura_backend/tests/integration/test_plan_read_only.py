"""WP-5 (owner decisions D-BILL-5..8): a workspace over its plan's seats or storage is read-only.

Real app on the in-memory stack with the echo provider, as test_plan_enforcement.py. A Free team
allows 3 members; this one has 4, as it would after a paid Team plan lapsed (nothing is deleted).
Reading stays allowed; turns, uploads and Engineer pairing are refused with 402 ``over_seats`` /
``over_storage``; the Owner's ways out (remove a member, delete documents, pay) never pass the check.
"""

from __future__ import annotations

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_core.domain.plans import STORAGE_PERIOD, PlanLimitError
from aura_core.domain.tenancy import Membership, WorkspaceRole
from aura_core.plans.service import STORAGE
from aura_service import _build_authenticator


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: "User")


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str, workspace: str | None = None) -> dict:
    headers = {"authorization": f"Bearer {person}"}
    if workspace:
        headers["x-aura-workspace"] = workspace
    return headers


def _chat(client, headers):
    return client.post("/api/v3/chat", headers=headers, json={"message": "hello there", "use_tools": False})


async def _crowded_free_team(container) -> str:
    """A Free team with four members: one over Free's three seats."""
    team = (await container.tenancy.create_team("own", "Crowded")).id
    for person in ("m1", "m2", "m3"):
        await container.tenancy.store.add_member(Membership(
            workspace_id=team, user_id=person, role=WorkspaceRole.MEMBER, joined_at=container.clock.now()))
    return team


class _Revised:
    extra: dict = {}

    def as_dict(self) -> dict:
        return {"revised": False}


async def test_a_team_over_its_seats_is_read_only(client, container) -> None:
    team = await _crowded_free_team(container)
    refused = _chat(client, _as("m1", team))
    assert refused.status_code == 402
    details = refused.json()["details"]
    assert (details["limit"], details["used"], details["allowed"]) == ("over_seats", 4, 3)
    assert _chat(client, _as("own", team)).status_code == 402          # the Owner too
    usage = await container.plans.usage(team)
    assert usage["over_limits"] == {"seats": {"used": 4, "allowed": 3}}


async def test_removing_a_member_ends_it_at_once(client, container) -> None:
    team = await _crowded_free_team(container)
    assert _chat(client, _as("m1", team)).status_code == 402
    assert await container.tenancy.store.remove_member(team, "m3")     # the Owner's way out
    assert _chat(client, _as("m1", team)).status_code == 200
    assert (await container.plans.usage(team))["over_limits"] == {}


async def test_uploads_are_refused_while_over_seats(container) -> None:
    team = await _crowded_free_team(container)
    with pytest.raises(PlanLimitError) as refused:
        await container.plans.admit_storage(team, 10)
    assert refused.value.details["limit"] == "over_seats"


async def test_storage_over_the_plan_is_read_only_until_documents_are_deleted(client, container) -> None:
    ws = (await container.tenancy.ensure_personal("sue")).id
    free_bytes = (await container.plans.usage(ws))["storage_allowed"]
    await container.plans.meter.add(ws, STORAGE, STORAGE_PERIOD, free_bytes + 1)   # kept from a lapsed Pro
    refused = _chat(client, _as("sue"))
    assert refused.status_code == 402 and refused.json()["details"]["limit"] == "over_storage"
    await container.plans.free_storage(ws, 1)                          # a document deleted
    assert _chat(client, _as("sue")).status_code == 200


async def test_a_read_only_workspace_pairs_no_engineer(container) -> None:
    ws = (await container.tenancy.ensure_personal("pat")).id
    await container.plans.set_plan("sa", ws, "pro", 1)
    assert await container.plans.engineer_entitled("pat")
    pro_bytes = (await container.plans.usage(ws))["storage_allowed"]
    await container.plans.meter.add(ws, STORAGE, STORAGE_PERIOD, pro_bytes + 1)
    assert not await container.plans.engineer_entitled("pat")


async def test_a_background_child_is_refused_too(container) -> None:
    team = await _crowded_free_team(container)
    _on_tokens, admit_child = container.plans.charge_hooks(team, "own", "2026-01")
    with pytest.raises(PlanLimitError):
        await admit_child()


async def test_plan_feedback_counts_tokens_and_no_message(client, container, monkeypatch) -> None:
    """D-BILL-7: replanning's tokens count against the person; it takes no message unit."""
    ws = (await container.tenancy.ensure_personal("ivy")).id

    async def revise(turn):
        await turn.on_tokens(123)
        return _Revised()

    monkeypatch.setattr(container.kernel, "revise_held_plan", revise)
    before = await container.plans.usage(ws)
    response = client.post("/api/v3/chat/plan-feedback", headers=_as("ivy"),
                           json={"feedback": "change it", "approval_ids": ["a"]})
    assert response.status_code == 200, response.text
    assert (await container.plans.usage(ws))["messages_used"] == before["messages_used"]
    assert (await container.plans.member_tokens(ws, ["ivy"]))["ivy"] == 123


async def test_plan_feedback_is_refused_in_a_read_only_workspace(client, container, monkeypatch) -> None:
    team = await _crowded_free_team(container)

    async def revise(turn):  # never reached
        raise AssertionError("replanned in a read-only workspace")

    monkeypatch.setattr(container.kernel, "revise_held_plan", revise)
    response = client.post("/api/v3/chat/plan-feedback", headers=_as("own", team),
                           json={"feedback": "change it", "approval_ids": ["a"]})
    assert response.status_code == 402 and response.json()["details"]["limit"] == "over_seats"
