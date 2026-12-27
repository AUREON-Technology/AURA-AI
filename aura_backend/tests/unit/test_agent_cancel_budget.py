"""Cancelling is a state change with its own budget (AG-110, KAN-296).

Every route class draws on one per-user budget, so a client that had been polling could be told
429 when it tried to stop its own run. Cancel routes now count against a budget of their own:
heavy polling cannot use it up, and it is still bounded.
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.domain.identifiers import UserId
from aura_core.security.rate_limit import SlidingWindowRateLimiter

ALICE = {"Authorization": "Bearer alice"}
MISSING = "00000000-0000-4000-8000-000000000000"
CANCEL_ROUTES = (
    f"/api/v3/agents/tasks/{MISSING}/cancel",
    f"/api/v3/agents/runs/{MISSING}/cancel",
    f"/api/v3/agents/subtasks/{MISSING}/cancel",
)


@pytest.fixture
def client(container):
    container.settings = dataclasses.replace(
        container.settings,
        security=dataclasses.replace(container.settings.security, rate_limit_per_user_per_minute=1),
    )

    async def authenticator(request):
        return Principal(user_id=UserId("alice"), email="alice@example.com", email_verified=True)

    limiter = SlidingWindowRateLimiter.from_settings(container.state_backend, container.settings.security)
    with TestClient(build_app(container, authenticator=authenticator, rate_limiter=limiter)) as c:
        yield c


def _exhaust_reads(client) -> None:
    statuses = [client.get("/api/v3/agents/runs", headers=ALICE).status_code for _ in range(12)]
    assert statuses[-1] == 429, statuses


@pytest.mark.parametrize("path", CANCEL_ROUTES)
def test_cancel_still_answers_after_heavy_polling(client, path) -> None:
    _exhaust_reads(client)

    assert client.post(path, headers=ALICE).status_code == 404  # answered, not refused


@pytest.mark.parametrize("path", CANCEL_ROUTES)
def test_cancel_is_still_bounded(client, path) -> None:
    statuses = [client.post(path, headers=ALICE).status_code for _ in range(12)]

    assert statuses[0] == 404 and statuses[-1] == 429, statuses
