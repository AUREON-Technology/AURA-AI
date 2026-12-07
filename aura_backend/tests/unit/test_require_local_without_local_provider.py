"""``require_local: true`` on a deployment with no local provider.

No retry can ever succeed, so the answer is ``503 capability_unavailable``, not retryable, with
``details.reason`` ``no_local_provider``. "No local provider" is a fact of configuration: a local
provider that is merely down stays ``all_providers_failed`` and retryable.
Design: ``docs/superpowers/specs/2026-12-06-require-local-no-local-provider-design.md``.
"""

from __future__ import annotations

import json

import pytest

from aura_core.domain import CompletionRequest, Conversation, Message, ProviderCapabilities
from aura_core.domain.errors import (
    AllProvidersFailedError,
    CapabilityUnavailableError,
    ModelUnavailableError,
    ProviderError,
)
from aura_core.domain.images import ImageInput
from aura_core.domain.llm import DataClassification, Modality
from aura_core.llm import ProviderRouter
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn

from .test_model_management import _app, _as
from .test_unservable_private_context import _use

NO_LOCAL = "no_local_provider"


def _hosted(name: str = "hosted1") -> EchoProvider:
    return EchoProvider(name=name, capabilities=ProviderCapabilities(
        model_id="gpt-oss-120b", context_window=8192, max_output_tokens=512, third_party=True,
        max_data_classification=DataClassification.INTERNAL,
    ))


def _local() -> EchoProvider:
    return EchoProvider(name="local", capabilities=ProviderCapabilities(
        model_id="qwen2.5:3b", context_window=8192, max_output_tokens=512, is_local=True,
    ))


def _request(**overrides) -> CompletionRequest:
    base = dict(conversation=Conversation.of([Message.user("hello")]), require_local=True)
    base.update(overrides)
    return CompletionRequest(**base)


async def _drain(router: ProviderRouter, request: CompletionRequest) -> None:
    async for _ in router.stream(request):
        pass


async def _call(router: ProviderRouter, request: CompletionRequest, mode: str) -> None:
    if mode == "complete":
        await router.complete(request)
    else:
        await _drain(router, request)


MODES = ("complete", "stream")


@pytest.mark.parametrize("mode", MODES)
class TestRouter:
    async def test_no_local_provider_is_not_retryable(self, mode: str) -> None:
        hosted = _hosted()

        with pytest.raises(CapabilityUnavailableError) as raised:
            await _call(ProviderRouter([hosted]), _request(), mode)

        assert raised.value.retryable is False
        assert raised.value.details["reason"] == NO_LOCAL
        assert raised.value.details["attempts"] == [{"provider": "hosted1", "reason": "not_local"}]
        assert hosted.calls == []

    async def test_a_local_provider_that_is_down_stays_retryable(self, mode: str) -> None:
        local, hosted = _local(), _hosted()
        local.queue(ScriptedTurn(raise_error=ProviderError("HTTP 503", provider="local", retryable=True)))

        with pytest.raises(AllProvidersFailedError) as raised:
            await _call(ProviderRouter([local, hosted]), _request(), mode)

        assert raised.value.kind == "all_providers_failed"
        assert raised.value.retryable is True
        assert hosted.calls == []

    async def test_a_local_provider_with_an_open_circuit_stays_retryable(self, mode: str) -> None:
        local = _local()
        router = ProviderRouter([local, _hosted()], circuit_failure_threshold=1)
        local.queue(ScriptedTurn(raise_error=ProviderError("HTTP 503", provider="local", retryable=True)))
        with pytest.raises(AllProvidersFailedError):
            await router.complete(_request())

        with pytest.raises(AllProvidersFailedError) as raised:
            await _call(router, _request(), mode)

        assert raised.value.kind == "all_providers_failed"
        assert raised.value.retryable is True

    async def test_an_image_turn_with_a_down_local_provider_stays_retryable(self, mode: str) -> None:
        sees = (Modality.TEXT, Modality.IMAGE)
        local = EchoProvider(name="local", capabilities=ProviderCapabilities(
            model_id="llava", context_window=8192, max_output_tokens=512, is_local=True, modalities=sees))
        hosted = EchoProvider(name="hosted1", capabilities=ProviderCapabilities(
            model_id="hosted-vision", context_window=8192, max_output_tokens=512, third_party=True,
            max_data_classification=DataClassification.INTERNAL, modalities=sees))
        local.queue(ScriptedTurn(raise_error=ProviderError("HTTP 503", provider="local", retryable=True)))
        image = ImageInput(media_type="image/png", data=b"\x89PNG\r\n\x1a\nfake-png", width=64, height=64)

        with pytest.raises(AllProvidersFailedError) as raised:
            await _call(ProviderRouter([local, hosted]), _request(images=(image,)), mode)

        assert raised.value.kind == "all_providers_failed"
        assert raised.value.retryable is True
        assert hosted.calls == []

    async def test_a_pinned_model_keeps_its_own_answer(self, mode: str) -> None:
        with pytest.raises(ModelUnavailableError) as raised:
            await _call(ProviderRouter([_hosted()]), _request(pinned_provider="hosted1"), mode)

        assert raised.value.details["reason"] == "not_local"


def _serve(container, *providers: EchoProvider) -> None:
    router = ProviderRouter(list(providers))
    container.router = router
    _use(container, router)


def _post(container, path: str, body: dict):
    from fastapi.testclient import TestClient

    with TestClient(_app(container)) as client:
        return client.post(path, json=body, headers=_as("alice"))


def _stream_error(response) -> dict:
    frames = [json.loads(line[len("data:"):]) for line in response.text.splitlines() if line.startswith("data:")]
    return next(f for f in frames if f.get("type") == "error")


#: Caller evidence makes a turn SENSITIVE, which the hosted provider may not receive.
SENSITIVE_BODY = {"message": "hello", "context": [{"id": "a", "source": "flame/evidence", "text": "x"}]}


class TestRoutes:
    def test_chat_says_no_retry_will_help(self, container) -> None:
        _serve(container, _hosted())

        response = _post(container, "/api/v3/chat", {"message": "hello", "require_local": True})

        assert response.status_code == 503
        body = response.json()
        assert body["error"] == "capability_unavailable"
        assert body["retryable"] is False
        assert body["details"] == {"reason": NO_LOCAL}

    def test_stream_says_the_same(self, container) -> None:
        _serve(container, _hosted())

        error = _stream_error(_post(container, "/api/v3/chat/stream", {"message": "hello", "require_local": True}))

        assert error["error"] == "capability_unavailable"
        assert error["retryable"] is False
        assert error["details"]["reason"] == NO_LOCAL

    def test_chat_with_a_down_local_provider_stays_retryable(self, container) -> None:
        local = _local()
        for _ in range(4):
            local.queue(ScriptedTurn(raise_error=ProviderError("HTTP 503", provider="local", retryable=True)))
        _serve(container, local, _hosted())

        response = _post(container, "/api/v3/chat", {"message": "hello", "require_local": True, "plan": False})

        assert response.status_code == 503
        assert response.json()["error"] == "all_providers_failed"
        assert response.json()["retryable"] is True

    def test_chat_refused_for_content_is_not_retryable_either(self, container) -> None:
        _serve(container, _hosted())

        response = _post(container, "/api/v3/chat", SENSITIVE_BODY)

        assert response.status_code == 503
        body = response.json()
        assert body["error"] == "capability_unavailable"
        assert body["retryable"] is False
        # Which providers refused stays out of this body, as before.
        assert body["details"] == {}
