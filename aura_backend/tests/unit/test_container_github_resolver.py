"""``Container._build_github_client_resolver`` -- the seam that lets the engineer agent's GitHub
tools (``tools/coding.py::build_github_tools``) serve either the single deployment-wide admin PAT
or each user's own OAuth-connected identity, without the tools themselves knowing which.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aura_core.adapters.github_oauth as github_oauth
from aura_core.config import load_settings
from aura_core.container import Container
from aura_core.domain.github_identity import GitHubIdentity
from aura_core.domain.identifiers import UserId

_ENV_KEYS = (
    "AURA_GITHUB_ENABLED",
    "AURA_GITHUB_TOKEN",
    "AURA_GITHUB_OAUTH_ENABLED",
    "AURA_GITHUB_OAUTH_CLIENT_ID",
    "AURA_GITHUB_OAUTH_CLIENT_SECRET",
    "AURA_GITHUB_OAUTH_CALLBACK_URL",
)

_OAUTH_ENV = dict(
    AURA_GITHUB_OAUTH_ENABLED="true",
    AURA_GITHUB_OAUTH_CLIENT_ID="client-id",
    AURA_GITHUB_OAUTH_CLIENT_SECRET="client-secret",
    AURA_GITHUB_OAUTH_CALLBACK_URL="https://example.com/api/v3/integrations/github/callback",
)


def _build_container(monkeypatch, **env) -> Container:
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Container(load_settings(refresh=True, validate=False))


def _identity(**overrides) -> GitHubIdentity:
    now = datetime.now(timezone.utc)
    defaults = dict(
        github_user_id=1,
        github_login="alice-gh",
        access_token="ghu_valid",
        refresh_token=None,
        token_expires_at=None,
        refresh_token_expires_at=None,
        installation_id=None,
        scopes="",
        connected_at=now,
        updated_at=now,
    )
    defaults.update(overrides)
    return GitHubIdentity(**defaults)


async def test_resolver_is_none_when_nothing_is_configured(monkeypatch) -> None:
    container = _build_container(monkeypatch)
    assert container.github_client_resolver is None


async def test_admin_pat_path_serves_every_user_the_same_client(monkeypatch) -> None:
    container = _build_container(
        monkeypatch, AURA_GITHUB_ENABLED="true", AURA_GITHUB_TOKEN="ghp_admin"
    )
    resolver = container.github_client_resolver
    assert resolver is not None

    client_a = await resolver(UserId("alice"))
    client_b = await resolver(UserId("bob"))
    assert client_a is client_b
    assert client_a is container.github_client


async def test_oauth_path_returns_none_for_an_unconnected_user(monkeypatch) -> None:
    container = _build_container(monkeypatch, **_OAUTH_ENV)
    resolver = container.github_client_resolver
    assert resolver is not None
    assert await resolver(UserId("nobody")) is None


async def test_oauth_path_returns_a_client_for_a_connected_user(monkeypatch) -> None:
    container = _build_container(monkeypatch, **_OAUTH_ENV)
    now = datetime.now(timezone.utc)
    await container.github_identities.upsert(
        UserId("alice"), _identity(token_expires_at=now + timedelta(hours=1))
    )

    assert await container.github_client_resolver(UserId("alice")) is not None


async def test_oauth_path_refreshes_an_expired_token(monkeypatch) -> None:
    async def fake_refresh(*, client_id, client_secret, refresh_token):
        assert client_id == "client-id"
        assert refresh_token == "ghr_valid"
        return github_oauth.GitHubOAuthToken(
            access_token="ghu_refreshed", refresh_token="ghr_valid",
            expires_in=3600, refresh_token_expires_in=None, scope="repo",
        )

    # Patched before the Container is built: `_build_github_client_resolver` does
    # `from .adapters.github_oauth import refresh_access_token as oauth_refresh` once, at
    # construction time, and the closure keeps that bound name -- patching the module attribute
    # afterwards would not reach it.
    monkeypatch.setattr(github_oauth, "refresh_access_token", fake_refresh)

    container = _build_container(monkeypatch, **_OAUTH_ENV)
    now = datetime.now(timezone.utc)
    await container.github_identities.upsert(
        UserId("alice"),
        _identity(
            access_token="ghu_expired",
            refresh_token="ghr_valid",
            token_expires_at=now - timedelta(hours=1),
            refresh_token_expires_at=now + timedelta(days=180),
        ),
    )

    client = await container.github_client_resolver(UserId("alice"))
    assert client is not None

    stored = await container.github_identities.get(UserId("alice"))
    assert stored.access_token == "ghu_refreshed"
    assert stored.token_expires_at is not None and stored.token_expires_at > now


async def test_oauth_path_returns_none_when_expired_with_no_refresh_token(monkeypatch) -> None:
    container = _build_container(monkeypatch, **_OAUTH_ENV)
    now = datetime.now(timezone.utc)
    await container.github_identities.upsert(
        UserId("alice"),
        _identity(access_token="ghu_expired", token_expires_at=now - timedelta(hours=1)),
    )

    assert await container.github_client_resolver(UserId("alice")) is None


async def test_the_shared_credential_path_warns_and_the_oauth_path_does_not(monkeypatch) -> None:
    import logging

    seen: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    # Attached to the container's own logger: it does not propagate to the root, so caplog misses it.
    logger = logging.getLogger("aura.container")
    handler = _Capture(level=logging.WARNING)
    logger.addHandler(handler)
    try:
        _build_container(monkeypatch, AURA_GITHUB_ENABLED="true", AURA_GITHUB_TOKEN="ghp_admin")
        assert any("one shared credential" in m for m in seen)
        seen.clear()
        _build_container(monkeypatch, **_OAUTH_ENV)
        assert not any("one shared credential" in m for m in seen)
    finally:
        logger.removeHandler(handler)


# -- cache validity (G-01) -------------------------------------------------------------------------

def _token(access, refresh="ghr_next"):
    return github_oauth.GitHubOAuthToken(
        access_token=access, refresh_token=refresh, expires_in=3600,
        refresh_token_expires_in=None, scope="",
    )


async def _connected(monkeypatch, **identity):
    container = _build_container(monkeypatch, **_OAUTH_ENV)
    await container.github_identities.upsert(UserId("alice"), _identity(**identity))
    return container


async def test_an_unchanged_identity_reuses_the_cached_client(monkeypatch) -> None:
    container = await _connected(monkeypatch)
    first = await container.github_client_resolver(UserId("alice"))
    second = await container.github_client_resolver(UserId("alice"))
    assert first is second
    assert first._client is None or not first._client.is_closed


async def test_reconnecting_as_another_github_account_serves_the_new_token(monkeypatch) -> None:
    container = await _connected(monkeypatch, github_user_id=1, access_token="ghu_account_a")
    resolver = container.github_client_resolver
    old = await resolver(UserId("alice"))
    assert old._token == "ghu_account_a"

    await container.github_identities.upsert(
        UserId("alice"), _identity(github_user_id=2, github_login="bob-gh", access_token="ghu_account_b")
    )
    new = await resolver(UserId("alice"))
    assert new is not old and new._token == "ghu_account_b"


async def test_a_token_refreshed_by_another_worker_is_picked_up(monkeypatch) -> None:
    container = await _connected(monkeypatch, access_token="ghu_old")
    resolver = container.github_client_resolver
    assert (await resolver(UserId("alice")))._token == "ghu_old"

    await container.github_identities.upsert(UserId("alice"), _identity(access_token="ghu_other_worker"))
    assert (await resolver(UserId("alice")))._token == "ghu_other_worker"


async def test_a_disconnected_user_gets_none_and_the_stale_client_is_dropped(monkeypatch) -> None:
    container = await _connected(monkeypatch)
    resolver = container.github_client_resolver
    stale = await resolver(UserId("alice"))
    closed = []

    async def close():
        closed.append(True)

    stale.close = close
    await container.github_identities.delete(UserId("alice"))

    assert await resolver(UserId("alice")) is None
    assert closed == [True]
    assert "alice" not in container._github_clients_by_user


# -- stored-state rules (G-03) ---------------------------------------------------------------------

async def test_an_expired_refresh_token_makes_the_connection_unusable_without_calling_github(monkeypatch) -> None:
    async def never(**_):
        raise AssertionError("must not call GitHub with a refresh token known to be expired")

    monkeypatch.setattr(github_oauth, "refresh_access_token", never)
    now = datetime.now(timezone.utc)
    container = await _connected(
        monkeypatch, refresh_token="ghr_dead",
        token_expires_at=now - timedelta(hours=1), refresh_token_expires_at=now - timedelta(days=1),
    )
    assert await container.github_client_resolver(UserId("alice")) is None


# -- single-use refresh tokens (G-04) --------------------------------------------------------------

async def test_two_concurrent_resolves_share_one_refresh(monkeypatch) -> None:
    import asyncio

    calls: list[str] = []

    async def single_use_refresh(*, client_id, client_secret, refresh_token):
        calls.append(refresh_token)
        await asyncio.sleep(0.01)  # let the second resolve start while this one is in flight
        if len(calls) > 1:
            raise github_oauth.GitHubOAuthError("bad_refresh_token")
        return _token("ghu_fresh")

    monkeypatch.setattr(github_oauth, "refresh_access_token", single_use_refresh)
    now = datetime.now(timezone.utc)
    container = await _connected(
        monkeypatch, access_token="ghu_expired", refresh_token="ghr_once",
        token_expires_at=now - timedelta(hours=1), refresh_token_expires_at=now + timedelta(days=30),
    )
    resolver = container.github_client_resolver
    a, b = await asyncio.gather(resolver(UserId("alice")), resolver(UserId("alice")))

    assert a is not None and b is not None
    assert a._token == b._token == "ghu_fresh"
    assert len(calls) == 1


async def test_a_refresh_lost_to_another_worker_adopts_that_workers_result(monkeypatch) -> None:
    container_box = {}

    async def lost_race(*, client_id, client_secret, refresh_token):
        # Another worker spent the refresh token and stored its result before we heard back.
        await container_box["c"].github_identities.upsert(
            UserId("alice"),
            _identity(access_token="ghu_winner", token_expires_at=datetime.now(timezone.utc) + timedelta(hours=8)),
        )
        raise github_oauth.GitHubOAuthError("bad_refresh_token")

    monkeypatch.setattr(github_oauth, "refresh_access_token", lost_race)
    now = datetime.now(timezone.utc)
    container = await _connected(
        monkeypatch, access_token="ghu_expired", refresh_token="ghr_once",
        token_expires_at=now - timedelta(hours=1),
    )
    container_box["c"] = container

    client = await container.github_client_resolver(UserId("alice"))
    assert client is not None and client._token == "ghu_winner"


async def test_a_refresh_that_fails_for_real_still_returns_none(monkeypatch) -> None:
    async def rejected(**_):
        raise github_oauth.GitHubOAuthError("bad_refresh_token")

    monkeypatch.setattr(github_oauth, "refresh_access_token", rejected)
    now = datetime.now(timezone.utc)
    container = await _connected(
        monkeypatch, access_token="ghu_expired", refresh_token="ghr_x",
        token_expires_at=now - timedelta(hours=1),
    )
    assert await container.github_client_resolver(UserId("alice")) is None
