"""Choosing a model, over HTTP: what people are shown, what they may name, and the console's page."""

from __future__ import annotations

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import DocumentId, UserId
from aura_core.llm.providers.echo import EchoProvider
from aura_service import _build_authenticator

ROLES = {"sa": "SuperAdmin", "admin": "Admin"}
MODELS, ADMIN, CHAT = "/api/v3/models", "/api/v3/admin/model-choices", "/api/v3/chat"
_CLAUDE = {"KIND": "claude", "API_KEY_ENV": "AURA_TEST_KEY", "WORKLOADS": "engineer", "DAILY_USD": "3",
           "MAX_DATA_CLASSIFICATION": "sensitive", "MODEL": "claude-opus-5-5", "COST_INPUT": "0.004",
           "COST_OUTPUT": "0.02", "CONTEXT_WINDOW": "200000", "MAX_OUTPUT_TOKENS": "16000", "LABEL": "Claude Opus 5.5"}
_HAIKU = {"LIKE": "claude1", "MODEL": "claude-haiku-5-5", "COST_INPUT": "0.0001", "COST_OUTPUT": "0.0005",
          "CONTEXT_WINDOW": "100000", "MAX_OUTPUT_TOKENS": "16000", "LABEL": "Claude Haiku 5.5",
          "MAKER": "Anthropic", "GOOD_FOR": "short_questions", "SPEED_TIER": "3"}
_SONNET = {**_HAIKU, "MODEL": "claude-sonnet-5-6", "COST_INPUT": "0.002", "COST_OUTPUT": "0.01",
           "LABEL": "Claude Sonnet 5.6", "QUALITY_TIER": "3"}


@pytest.fixture
def container(monkeypatch) -> Container:
    """The owner's shape: a main model for everything, Claude for coding only, two models to pick.
    Every provider is swapped for an echo with the same declarations, so nothing is sent."""
    monkeypatch.setenv("AURA_ALLOW_CLAUDE_INFERENCE", "true")
    monkeypatch.setenv("AURA_TEST_KEY", "k")
    monkeypatch.setenv("AURA_LLM_PROVIDERS", "main,claude1")
    monkeypatch.setenv("AURA_PICKER_MODELS", "haiku,sonnet,broken")
    monkeypatch.setenv("AURA_PROVIDER_BROKEN_LIKE", "nobody")
    monkeypatch.setenv("AURA_PROVIDER_MAIN_KIND", "echo")
    monkeypatch.setenv("AURA_PROVIDER_MAIN_MODEL", "main-1")
    for name, values in (("CLAUDE1", _CLAUDE), ("HAIKU", _HAIKU), ("SONNET", _SONNET)):
        for key, value in values.items():
            monkeypatch.setenv(f"AURA_PROVIDER_{name}_{key}", value)
    container = Container(load_settings(refresh=True, validate=False))
    router = container.router
    for name, provider in list(router._providers.items()):
        router._providers[name] = EchoProvider(name=name, capabilities=provider.capabilities)
    return container


@pytest.fixture
def client(container, monkeypatch):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: ROLES.get(claims.get("uid"), "User"))
    authenticator = _build_authenticator(
        container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str) -> dict:
    return {"authorization": f"Bearer {person}"}


def _ids(client, person="amal") -> list[str]:
    return [m["id"] for m in client.get(MODELS, headers=_as(person)).json()["models"]]


def _chat(client, **body):
    return client.post(CHAT, headers=_as("amal"), json={"message": "hello", **body})


def test_people_see_only_what_is_on_offer_and_never_a_price(client) -> None:
    response = client.get(MODELS, headers=_as("amal"))
    models = {m["id"]: m for m in response.json()["models"]}
    assert set(models) == {"main", "haiku", "sonnet"}
    assert "opus" not in response.text.lower() and "usd" not in response.text and "cost" not in response.text
    haiku = models["haiku"]
    assert (haiku["name"], haiku["maker"], haiku["pace"]) == ("Claude Haiku 5.5", "Anthropic", "fast")
    assert haiku["good_for"] == ["short_questions"] and haiku["limit"] is None
    assert haiku["reads_documents"] is False and haiku["coding"] is True
    assert models["sonnet"]["pace"] == "strong" and models["main"]["name"] == "main-1"
    assert client.get(f"{MODELS}/claude1", headers=_as("amal")).status_code == 404
    assert client.get(f"{MODELS}/haiku", headers=_as("amal")).json()["name"] == "Claude Haiku 5.5"


def test_a_picked_model_answers_and_automatic_does_not_use_it(client) -> None:
    assert _chat(client, model="haiku").json()["provider"] == "haiku"
    assert _chat(client).json()["provider"] == "main"


@pytest.mark.parametrize("model", ["claude1", "gone"])
@pytest.mark.parametrize("path", [CHAT, f"{CHAT}/stream"])
def test_naming_a_model_that_is_not_on_offer_is_refused(client, container, model, path) -> None:
    response = client.post(path, headers=_as("amal"), json={"message": "hello", "model": model})
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"] == "model_unavailable" and body["details"] == {"provider": model, "reason": "not_offered"}
    assert container.router.get("claude1").call_count == 0


async def test_a_picked_model_is_not_shown_documents_and_the_answer_says_so(container, handbook) -> None:
    from aura_core.kernel import TurnRequest

    user = UserId("amal")
    await container.startup()
    await container.knowledge.ingest(
        content=handbook, title="Handbook", document_id=DocumentId("handbook"), owner_id=user)
    turn = TurnRequest(message="How many days of annual leave do I get?", user_id=user,
                       use_tools=False, use_knowledge=True, pinned_model="haiku")
    done = [f async for f in container.kernel.stream(turn)][-1]
    assert done["type"] == "done" and done["provider"] == "haiku"
    assert "private_context_skipped" in done["degraded_reasons"]
    haiku = container.router.get("haiku")
    shown = "\n".join(m.content for call in haiku.calls for m in call.conversation)
    first_line = next(line for line in handbook.splitlines() if len(line.strip()) > 30)
    assert first_line.strip() not in shown
    # The prompt is sized for the model that answers, not for the smallest one configured.
    assert container.kernel._turn_providers(turn) == ("haiku",)


def test_the_console_shows_every_model_and_why(client) -> None:
    for person, status in (("amal", 403), ("admin", 403), ("sa", 200)):
        assert client.get(ADMIN, headers=_as(person)).status_code == status
    body = client.get(ADMIN, headers=_as("sa")).json()
    rows = {m["id"]: m for m in body["models"]}
    assert (body["max_input_usd_per_m"], body["max_output_usd_per_m"]) == (2.0, 10.0)
    assert rows["claude1"]["reason"] == "above_price_line" and rows["claude1"]["input_usd_per_m"] == 4.0
    assert rows["sonnet"]["offered"] and rows["sonnet"]["account"] == "claude1" and rows["sonnet"]["pick_only"]
    assert rows["main"]["input_usd_per_m"] is None and rows["main"]["offered"]
    assert [p["id"] for p in body["problems"]] == ["broken"]
    assert body["spend"] == [{"account": "claude1", "daily_cap_usd": 3.0, "spent_today_usd": 0,
                              "picks_cap_usd": 1.5, "picks_spent_today_usd": 0}]


def test_the_console_changes_the_line_and_hides_a_model(client, container) -> None:
    for person in ("amal", "admin"):
        assert client.put(ADMIN, headers=_as(person), json={"hidden": []}).status_code == 403
    body = client.put(ADMIN, headers=_as("sa"), json={"max_output_usd_per_m": 5}).json()
    assert body["max_output_source"] == "console" and body["max_input_source"] == "environment"
    assert body["updated_by"] == "sa@example.com" and _ids(client) == ["main", "haiku"]
    assert _chat(client, model="sonnet").status_code == 409
    client.put(ADMIN, headers=_as("sa"), json={"hidden": ["haiku"], "max_output_usd_per_m": None})
    assert _ids(client) == ["main", "sonnet"]
    for bad in ({}, {"hidden": None}, {"hidden": ["who"]}, {"max_input_usd_per_m": -1}, {"price": 1}):
        assert client.put(ADMIN, headers=_as("sa"), json=bad).status_code == 422, bad


def test_a_model_at_its_limit_says_when_it_is_back(client, container) -> None:
    container.router.quota.cooldown("haiku", 600)
    models = {m["id"]: m for m in client.get(MODELS, headers=_as("amal")).json()["models"]}
    assert models["haiku"]["limit"]["retry_at"] and models["sonnet"]["limit"] is None
    response = _chat(client, model="haiku")
    assert response.status_code == 503 and response.json()["details"]["reason"] == "limit_reached"
    assert response.json()["details"]["retry_at"]
