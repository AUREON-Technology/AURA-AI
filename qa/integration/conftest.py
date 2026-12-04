"""Fixtures for tests that run against the disposable stack, from inside its network."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402

GATEWAY = check_target(os.environ.get("AURA_QA_GATEWAY_URL", "http://gateway:8000"))


@pytest.fixture(scope="session")
def gateway_url() -> str:
    return GATEWAY


@pytest.fixture
def client():
    with httpx.Client(base_url=GATEWAY, timeout=60) as session:
        yield session


@pytest.fixture
def alice() -> users.SyntheticUser:
    return users.user("alice")


@pytest.fixture
def mallory() -> users.SyntheticUser:
    """A second, unrelated user: whoever must not see the first one's data."""
    return users.user("mallory")


@pytest.fixture
def operator() -> users.SyntheticUser:
    return users.user("operator", role="SuperAdmin")


def sse_frames(response: httpx.Response) -> list[dict]:
    frames = []
    for line in response.iter_lines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload and payload != "[DONE]":
                frames.append(json.loads(payload))
    return frames


def evidence(response: httpx.Response) -> str:
    """Request and response for an assertion message; the orchestrator redacts it."""
    return (f"\n{response.request.method} {response.request.url.path} -> {response.status_code}"
            f"\n{response.text[:1500]}")
