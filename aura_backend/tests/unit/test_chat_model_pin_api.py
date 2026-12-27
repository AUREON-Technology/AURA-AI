"""``POST /api/v3/chat`` with ``model`` / ``confirm_model_override`` (chat model picker).

End to end through the gateway, the kernel and the router on echo providers. The "restricted" model
declares a PUBLIC ceiling, so an ordinary turn (INTERNAL) is above it without needing stored
documents to escalate the classification.
"""

from __future__ import annotations

import pytest

from aura_core.domain import ProviderCapabilities
from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import DataClassification
from aura_core.llm import ProviderRouter
from aura_core.llm.providers.echo import EchoProvider

pytest.importorskip("fastapi")


def _local() -> EchoProvider:
    return EchoProvider(name="local", capabilities=ProviderCapabilities(
        model_id="qwen2.5:3b", context_window=8192, max_output_tokens=512, quality_tier=1, is_local=True,
    ))


def _restricted(*, trains: bool = False) -> EchoProvider:
    return EchoProvider(name="hosted1", capabilities=ProviderCapabilities(
        model_id="open-weights-70b", context_window=8192, max_output_tokens=512, quality_tier=3,
        third_party=True, max_data_classification=DataClassification.PUBLIC, may_train_on_prompts=trains,
    ))


def _app(container, *, allow_override: bool, trains: bool = False):
    from aura_core.api import Principal, build_app
    from aura_core.domain.errors import AuthenticationError

    router = ProviderRouter(
        [_local(), _restricted(trains=trains)], circuit_failure_threshold=1,
        allow_classification_override=allow_override,
    )
    container.router = router
    # The kernel and its engines hold their own reference to the router they were built with.
    container.kernel._deps.router = router
    for name in ("planner", "reasoner", "summarizer", "reflector"):
        engine = getattr(container.kernel._deps, name, None)
        if engine is not None and hasattr(engine, "_router"):
            engine._router = router

    async def authenticate(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            raise AuthenticationError("missing")
        return Principal(user_id=UserId(header[7:]), email="", role="User")

    return build_app(container, authenticator=authenticate)


def _as(user: str) -> dict:
    return {"Authorization": f"Bearer {user}"}


def _chat(client, user: str, **body):
    return client.post("/api/v3/chat", headers=_as(user), json={"message": "hello", **body})


class TestPinnedChat:
    def test_a_pinned_chat_is_answered_by_the_chosen_model(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=False))
        response = _chat(client, "alice", model="local")
        assert response.status_code == 200, response.text
        assert response.json()["provider"] == "local"

    def test_an_unknown_model_is_not_on_offer_and_nothing_else_is_listed(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=False))
        response = _chat(client, "alice", model="gpt-9")
        # Not a malformed request: a model taken off after the app kept it says the same (2026-12-24).
        assert response.status_code == 409
        assert response.json()["error"] == "model_unavailable"
        assert response.json()["details"] == {"provider": "gpt-9", "reason": "not_offered"}

    def test_a_malformed_model_id_is_refused(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=False))
        assert _chat(client, "alice", model="a b/../c").status_code == 422

    def test_above_the_ceiling_it_asks_instead_of_answering_elsewhere(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=False))
        response = _chat(client, "alice", model="hosted1")
        assert response.status_code == 409
        body = response.json()
        assert body["error"] == "model_override_required"
        assert body["retryable"] is False
        assert body["details"] == {
            "provider": "hosted1", "ceiling": "public", "data_classification": "internal",
            "override_allowed": False,
        }

    def test_the_operator_switch_off_makes_a_confirmation_a_no_op(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=False))
        response = _chat(client, "alice", model="hosted1", confirm_model_override=True)
        assert response.status_code == 409
        assert response.json()["details"]["override_allowed"] is False

    def test_switch_on_it_asks_then_runs_once_confirmed(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=True))
        asked = _chat(client, "alice", model="hosted1")
        assert asked.status_code == 409
        assert asked.json()["details"]["override_allowed"] is True
        confirmed = _chat(client, "alice", model="hosted1", confirm_model_override=True)
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["provider"] == "hosted1"

    def test_a_confirmation_is_audited(self, container) -> None:
        import asyncio

        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=True))
        assert _chat(client, "alice", model="hosted1", confirm_model_override=True).status_code == 200
        events = asyncio.new_event_loop().run_until_complete(container.audit.query()) \
            if hasattr(container.audit, "query") else getattr(container.audit, "events", [])
        actions = [getattr(e, "action", None) for e in events]
        assert "chat.model_override" in actions

    def test_a_model_that_trains_on_prompts_cannot_be_confirmed(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=True, trains=True))
        response = _chat(client, "alice", model="hosted1", confirm_model_override=True)
        assert response.status_code == 409
        assert response.json()["details"]["override_allowed"] is False

    def test_an_unpinned_chat_never_reaches_the_restricted_model(self, container) -> None:
        from fastapi.testclient import TestClient

        client = TestClient(_app(container, allow_override=True))
        response = _chat(client, "alice")
        assert response.status_code == 200
        assert response.json()["provider"] == "local"

    def test_the_catalog_says_whether_a_confirmation_is_possible(self, container) -> None:
        from fastapi.testclient import TestClient

        on = TestClient(_app(container, allow_override=True)).get("/api/v3/models", headers=_as("alice"))
        assert on.json()["user_model_override"] is True
        off = TestClient(_app(container, allow_override=False)).get("/api/v3/models", headers=_as("alice"))
        assert off.json()["user_model_override"] is False
