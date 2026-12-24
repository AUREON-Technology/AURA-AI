"""Agent edits are compare-and-set when the client sends ``If-Match`` (AG-109, DATA-AG-07)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from aura_core.adapters.custom_agents import InMemoryCustomAgentStore
from aura_core.api import Principal, build_app
from aura_core.domain.custom_agents import CustomAgent, CustomAgentConflict, new_custom_agent_id
from aura_core.domain.identifiers import UserId

ALICE = {"Authorization": "Bearer alice"}
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(container):
    async def authenticator(request):
        return Principal(user_id=UserId("alice"), email="alice@example.com", email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as c:
        yield c


def _create(client) -> dict:
    response = client.post("/api/v3/agents", headers=ALICE, json={"name": "Planner", "base_agent": "task_planner"})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("method, suffix", [("patch", ""), ("put", "/config")])
def test_the_second_edit_from_the_same_read_is_refused(client, method, suffix) -> None:
    agent = _create(client)
    url, seen = f"/api/v3/agents/{agent['id']}{suffix}", {**ALICE, "If-Match": agent["updated_at"]}

    first = client.request(method, url, headers=seen, json={"instruction": "one"})
    second = client.request(method, url, headers=seen, json={"instruction": "two"})

    assert (first.status_code, second.status_code) == (200, 409), (first.text, second.text)
    assert client.get(f"/api/v3/agents/{agent['id']}", headers=ALICE).json()["instruction"] == "one"


def test_a_quoted_etag_is_accepted(client) -> None:
    agent = _create(client)

    response = client.patch(f"/api/v3/agents/{agent['id']}",
                            headers={**ALICE, "If-Match": f'"{agent["updated_at"]}"'}, json={"instruction": "x"})

    assert response.status_code == 200, response.text


def test_a_header_that_is_not_the_version_is_a_conflict(client) -> None:
    agent = _create(client)

    response = client.patch(f"/api/v3/agents/{agent['id']}", headers={**ALICE, "If-Match": "yesterday"},
                            json={"instruction": "x"})

    assert response.status_code == 409, response.text


def test_without_the_header_the_last_write_wins_as_before(client) -> None:
    agent = _create(client)
    url = f"/api/v3/agents/{agent['id']}"

    for text in ("one", "two"):
        assert client.patch(url, headers=ALICE, json={"instruction": text}).status_code == 200


async def test_the_store_compares_and_sets() -> None:
    """The check is the store's own, so a write between the route's read and its update loses."""
    store = InMemoryCustomAgentStore()
    agent = await store.create(CustomAgent(
        id=new_custom_agent_id(), owner_id=UserId("alice"), name="A", base_agent_id="task_planner",
        created_at=NOW, updated_at=NOW), limit=5)
    await store.update(replace(agent, instruction="first", updated_at=NOW + timedelta(seconds=1)))

    with pytest.raises(CustomAgentConflict) as refused:
        await store.update(replace(agent, instruction="late", updated_at=NOW + timedelta(seconds=2)),
                           expected_updated_at=NOW)

    assert refused.value.reason == "stale"
    assert (await store.get(UserId("alice"), agent.id)).instruction == "first"
