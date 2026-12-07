"""The AURA Assurance stack's model must be declared local.

Its only provider is ``echo``, which runs inside the gateway. Left undeclared, every
``/api/v3/chat`` request carrying ``require_local: true`` answers 503 ``capability_unavailable``,
which the contract fuzzer reports as a server error and ``assurance-gate`` blocks on (ST901).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
import yaml

from aura_core.api import Principal, build_app
from aura_core.config.settings import LLMSettings, load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import UserId
from aura_core.llm.registry import capabilities_from_config

pytest.importorskip("fastapi")

COMPOSE = Path(__file__).resolve().parents[3] / "qa" / "stack" / "docker-compose.qa.yml"


@pytest.fixture
def qa_llm_env(monkeypatch) -> None:
    """The model settings the stack gives its gateways, and nothing else from that file."""
    declared = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["x-app-env"]
    for key, value in declared.items():
        if key.startswith(("AURA_LLM_", "AURA_PROVIDER_")):
            monkeypatch.setenv(key, str(value))


def test_a_require_local_chat_is_answered(qa_llm_env) -> None:
    from fastapi.testclient import TestClient

    async def authenticator(request):
        return Principal(user_id=UserId("qa-user"), email="u@example.com", role="User")

    container = Container(load_settings(refresh=True, validate=False))
    with TestClient(build_app(container, authenticator=authenticator, rate_limiter=None)) as client:
        # The request the fuzzer failed on, byte for byte.
        response = client.post("/api/v3/chat", json={
            "message": "0", "require_local": True, "approval_ids": [], "host_device_id": "0"})

    assert response.status_code == 200, response.text


def test_the_stack_provider_differs_from_the_default_echo_only_in_being_local(qa_llm_env) -> None:
    """Declaring the provider by environment must not quietly change what the stack tests."""
    (declared,) = load_settings(refresh=True, validate=False).llm.providers

    default = capabilities_from_config(LLMSettings.ECHO_PROVIDER)
    assert capabilities_from_config(declared) == dataclasses.replace(default, is_local=True)
    assert (declared.name, declared.kind, declared.timeout_s) == (
        LLMSettings.ECHO_PROVIDER.name, LLMSettings.ECHO_PROVIDER.kind, LLMSettings.ECHO_PROVIDER.timeout_s)
