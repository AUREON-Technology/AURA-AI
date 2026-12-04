"""``api.v2.auth.require_engineer``: the pairing route's own Engineer rule, shared with GitHub
connect (audit E5, 2026-11-30) so an account without the Engineer cannot store a GitHub token it
could never use."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api.v2.auth import require_engineer


@pytest.fixture(autouse=True)
def _fresh_settings():
    """The rule reads settings through ``load_settings``, which caches: re-read per test."""
    from aura_core.config import load_settings

    yield
    load_settings(refresh=True)


def _grant(monkeypatch, roles: str | None) -> None:
    from aura_core.config import load_settings

    if roles is None:
        monkeypatch.delenv("AURA_ENGINEER_AGENT_ROLES", raising=False)
    else:
        monkeypatch.setenv("AURA_ENGINEER_AGENT_ROLES", roles)
    load_settings(refresh=True)


def _request():
    # No container: customers' plans are not consulted, as on a deployment without the switch.
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))


def test_a_role_granted_the_engineer_passes(monkeypatch) -> None:
    _grant(monkeypatch, "Developer,Admin")
    asyncio.run(require_engineer(_request(), {"uid": "dev-1", "email": "d@example.com", "role": "Developer"}))


def test_a_role_without_it_is_refused(monkeypatch) -> None:
    _grant(monkeypatch, "Developer")
    with pytest.raises(HTTPException) as refused:
        asyncio.run(require_engineer(_request(), {"uid": "u-1", "email": "u@example.com", "role": "User"}))
    assert refused.value.status_code == 403
    assert "needs the Engineer" in str(refused.value.detail)


def test_no_role_holds_it_by_default(monkeypatch) -> None:
    _grant(monkeypatch, None)
    with pytest.raises(HTTPException):
        asyncio.run(require_engineer(_request(), {"uid": "dev-2", "email": "d@example.com", "role": "Developer"}))
