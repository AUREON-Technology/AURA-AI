"""GitHub connect routes (``api/v2/github_integration.py``) without Postgres or the network.

The DB dependency and the repo functions are replaced by an in-memory fake; GitHub is replaced at
the module seams (``exchange_code``/``fetch_authenticated_user``) and, for the revoke request
shape, by an ``httpx.MockTransport``. Complements ``test_github_link_integration.py`` (real
Postgres, skips without Docker).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.v2.github_integration as gh
import services.github_oauth_state as oauth_state
from aura_core.adapters.github_oauth import GitHubOAuthError, GitHubOAuthToken, revoke_token
from infrastructure.db import github_identity_repo
from infrastructure.db.base import get_db
from services.jwt_auth import verify_access_token

_ENV = {
    "AURA_GITHUB_OAUTH_ENABLED": "true",
    "AURA_GITHUB_OAUTH_CLIENT_ID": "client-id",
    "AURA_GITHUB_OAUTH_CLIENT_SECRET": "client-secret",
    "AURA_GITHUB_OAUTH_CALLBACK_URL": "https://aura.example/api/v3/integrations/github/callback",
}
_BASE = "/api/v3/integrations/github"


class _Db:
    async def commit(self) -> None: ...


class _World:
    """Users and identities, in memory."""

    def __init__(self) -> None:
        self.users = {"sub-1": SimpleNamespace(id="u1", email="owner@example.com")}
        self.identities: dict[str, SimpleNamespace] = {}
        self.github_user = {"id": 4242, "login": "octo"}
        self.exchange_error: Exception | None = None
        self.exchanges = 0
        self.revoked: list[str] = []


@pytest.fixture
def world(monkeypatch):
    w = _World()
    for k, v in _ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(oauth_state, "get_redis_client", lambda: None)
    monkeypatch.setattr(oauth_state, "_local_store", {})
    monkeypatch.setattr(oauth_state, "_local_spent", {})
    monkeypatch.delenv("AURA_WORKERS", raising=False)

    async def get_user(db, subject):
        if subject not in w.users:
            raise gh.HTTPException(status_code=404, detail="no user")
        return w.users[subject]

    async def exchange_code(**_):
        w.exchanges += 1
        if w.exchange_error:
            raise w.exchange_error
        return GitHubOAuthToken("gho_new", None, None, None, "")

    async def fetch_user(_token):
        return w.github_user

    async def revoke(settings, token):
        w.revoked.append(token)
        return True

    async def by_gid(db, gid):
        return next((i for i in w.identities.values() if i.github_user_id == gid), None)

    async def by_user(db, user):
        return w.identities.get(user.id)

    async def upsert(db, user, **kw):
        w.identities[user.id] = SimpleNamespace(user_id=user.id, **kw)

    async def delete(db, user):
        return w.identities.pop(user.id, None) is not None

    monkeypatch.setattr(gh, "_get_user", get_user)
    monkeypatch.setattr(gh, "exchange_code", exchange_code)
    monkeypatch.setattr(gh, "fetch_authenticated_user", fetch_user)
    monkeypatch.setattr(gh, "_revoke", revoke)
    monkeypatch.setattr(github_identity_repo, "get_by_github_user_id", by_gid)
    monkeypatch.setattr(github_identity_repo, "get_by_user", by_user)
    monkeypatch.setattr(github_identity_repo, "upsert", upsert)
    monkeypatch.setattr(github_identity_repo, "delete", delete)
    monkeypatch.setattr(github_identity_repo, "access_token_of", lambda i: i.access_token)
    return w


@pytest.fixture
def client(world):
    app = FastAPI()
    app.include_router(gh.router)
    app.dependency_overrides[get_db] = lambda: _Db()
    app.dependency_overrides[verify_access_token] = lambda: {"uid": "sub-1"}
    return TestClient(app)


def _is_html(response) -> None:
    assert response.headers["content-type"].startswith("text/html"), response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["content-security-policy"] == gh.PAGE_CSP
    assert not response.text.lstrip().startswith("{")


def _pending_state() -> str:
    oauth_state.store_state("st-1", "sub-1")
    return "st-1"


# -- G-02: every browser-facing failure is a page ---------------------------------------------------

def test_cancelling_on_github_shows_a_page_and_spends_the_state(client) -> None:
    state = _pending_state()
    r = client.get(f"{_BASE}/callback?error=access_denied&error_description=The+user+denied&state={state}")
    assert r.status_code == 400
    _is_html(r)
    assert "cancelled" in r.text
    assert "denied" not in r.text  # GitHub's own text is never echoed
    assert oauth_state.peek_state(state) is None, "a denied authorization must not leave a replayable state"


def test_other_github_errors_are_pages_and_never_echoed(client) -> None:
    r = client.get(f"{_BASE}/callback?error=%3Cscript%3Ex%3C/script%3E&state=zzz")
    assert r.status_code == 400
    _is_html(r)
    assert "<script>x" not in r.text


def test_missing_parameters_are_a_page_not_a_validation_array(client) -> None:
    for url in (f"{_BASE}/callback", f"{_BASE}/callback?code=c", f"{_BASE}/callback?state=s"):
        r = client.get(url)
        assert r.status_code == 400, url
        _is_html(r)
    r = client.post(f"{_BASE}/callback/confirm", data={"state": "s"})
    assert r.status_code == 400
    _is_html(r)


def test_an_expired_state_is_a_page(client, world) -> None:
    r = client.get(f"{_BASE}/callback?code=c&state=never-issued")
    assert r.status_code == 400
    _is_html(r)
    assert "expired" in r.text
    r = client.post(f"{_BASE}/callback/confirm", data={"state": "never-issued", "code": "c"})
    assert r.status_code == 400
    _is_html(r)
    # The QA stack's dummy OAuth settings (qa/stack/docker-compose.qa.yml) rely on this: a state
    # that /connect never stored never reaches GitHub.
    assert world.exchanges == 0


def test_an_unknown_user_is_a_page(client, world) -> None:
    oauth_state.store_state("ghost", "sub-missing")
    r = client.get(f"{_BASE}/callback?code=c&state=ghost")
    assert r.status_code == 404
    _is_html(r)
    oauth_state.store_state("ghost2", "sub-missing")
    r = client.post(f"{_BASE}/callback/confirm", data={"state": "ghost2", "code": "c"})
    assert r.status_code == 404
    _is_html(r)
    assert world.exchanges == 0


def test_a_failed_exchange_is_a_page_with_no_github_text(client, world) -> None:
    world.exchange_error = GitHubOAuthError("secret-detail bad_verification_code")
    r = client.post(f"{_BASE}/callback/confirm", data={"state": _pending_state(), "code": "c"})
    assert r.status_code == 502
    _is_html(r)
    assert "secret-detail" not in r.text


def test_not_configured_is_a_page_on_both_routes(client, monkeypatch) -> None:
    monkeypatch.setenv("AURA_GITHUB_OAUTH_ENABLED", "false")
    r = client.get(f"{_BASE}/callback?code=c&state=s")
    assert r.status_code == 503
    _is_html(r)
    r = client.post(f"{_BASE}/callback/confirm", data={"state": "s", "code": "c"})
    assert r.status_code == 503
    _is_html(r)


def test_the_code_is_still_escaped_and_the_callback_still_links_nothing(client, world) -> None:
    state = _pending_state()
    r = client.get(f"{_BASE}/callback?code=%22%3E%3Cb%3E&state={state}")
    assert r.status_code == 200
    assert '"><b>' not in r.text and "owner@example.com" in r.text
    assert world.identities == {} and world.exchanges == 0


# -- the pages' own Content-Security-Policy ---------------------------------------------------------

_CSP = ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'none'")


def test_the_confirmation_page_sends_a_policy_that_still_lets_its_form_work(client, world) -> None:
    r = client.get(f"{_BASE}/callback?code=c&state={_pending_state()}")
    assert r.status_code == 200
    _is_html(r)
    assert gh.PAGE_CSP == _CSP
    # The policy allows what the page uses and nothing more: one inline style attribute, a form
    # posted to this same origin (a relative action), and no script anywhere.
    form = re.search(r'<form method="post" action="([^"]+)"', r.text)
    assert form and form.group(1).startswith("/") and not form.group(1).startswith("//")
    assert form.group(1) == f"{_BASE}/callback/confirm"
    assert "<script" not in r.text.lower() and not re.search(r"\son\w+\s*=", r.text)
    assert 'style="' in r.text and "<link" not in r.text and "<img" not in r.text


def test_the_security_headers_middleware_keeps_the_pages_policy(world, monkeypatch) -> None:
    """``build_app`` can add an app-wide CSP (``csp=``); a route that set its own keeps it."""
    from aura_core.api.security_headers import SecurityHeadersMiddleware

    app = FastAPI()
    app.include_router(gh.router)
    app.dependency_overrides[get_db] = lambda: _Db()
    wrapped = SecurityHeadersMiddleware(app, csp="default-src 'none'; frame-ancestors 'none'")
    r = TestClient(wrapped).get(f"{_BASE}/callback?code=c&state={_pending_state()}")
    assert r.status_code == 200
    assert r.headers.get_list("content-security-policy") == [_CSP]
    assert r.headers["x-frame-options"] == "DENY"  # the rest of the floor still arrives


# -- G-07: double submit ------------------------------------------------------------------------

def test_a_double_submit_gets_a_friendly_page_and_never_a_second_exchange(client, world) -> None:
    state = _pending_state()
    first = client.post(f"{_BASE}/callback/confirm", data={"state": state, "code": "c"})
    second = client.post(f"{_BASE}/callback/confirm", data={"state": state, "code": "c"})
    assert first.status_code == 200 and "Connected to GitHub as octo" in first.text
    assert second.status_code == 200 and "already submitted" in second.text
    assert world.exchanges == 1 and len(world.identities) == 1


def test_a_spent_state_that_failed_is_not_reported_as_submitted(client, world) -> None:
    world.exchange_error = GitHubOAuthError("x")
    state = _pending_state()
    assert client.post(f"{_BASE}/callback/confirm", data={"state": state, "code": "c"}).status_code == 502
    again = client.post(f"{_BASE}/callback/confirm", data={"state": state, "code": "c"})
    assert again.status_code == 400 and world.exchanges == 1


def test_an_unrelated_unknown_state_is_still_refused(client, world) -> None:
    r = client.post(f"{_BASE}/callback/confirm", data={"state": "forged", "code": "c"})
    assert r.status_code == 400 and world.exchanges == 0


# -- G-06: revoke -------------------------------------------------------------------------------

def test_a_github_account_linked_elsewhere_is_refused_and_its_token_revoked(client, world) -> None:
    world.identities["u-other"] = SimpleNamespace(user_id="u-other", github_user_id=4242)
    r = client.post(f"{_BASE}/callback/confirm", data={"state": _pending_state(), "code": "c"})
    assert r.status_code == 409
    _is_html(r)
    assert world.revoked == ["gho_new"]
    assert "u1" not in world.identities


def test_disconnect_revokes_then_deletes(client, world) -> None:
    world.identities["u1"] = SimpleNamespace(user_id="u1", access_token="gho_stored")
    body = client.post(f"{_BASE}/disconnect").json()
    assert body == {"disconnected": True, "revoked": True}
    assert world.revoked == ["gho_stored"] and world.identities == {}


def test_a_failed_revoke_still_deletes_locally(client, world, monkeypatch) -> None:
    async def failing(settings, token):
        return False

    monkeypatch.setattr(gh, "_revoke", failing)
    world.identities["u1"] = SimpleNamespace(user_id="u1", access_token="gho_stored")
    assert client.post(f"{_BASE}/disconnect").json() == {"disconnected": True, "revoked": False}
    assert world.identities == {}


async def test_revoke_sends_the_documented_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    ok = await revoke_token(
        client_id="cid", client_secret="sec", access_token="ghu_tok",
        transport=httpx.MockTransport(handler),
    )
    (req,) = seen
    assert ok is True
    assert req.method == "DELETE" and str(req.url) == "https://api.github.com/applications/cid/token"
    import base64, json
    assert req.headers["authorization"] == "Basic " + base64.b64encode(b"cid:sec").decode()
    assert json.loads(req.content) == {"access_token": "ghu_tok"}


async def test_revoke_never_raises_and_reports_false(caplog) -> None:
    def boom(request):
        raise httpx.ConnectError("down ghu_tok")

    assert await revoke_token(
        client_id="c", client_secret="s", access_token="ghu_tok", transport=httpx.MockTransport(boom)
    ) is False
    assert await revoke_token(
        client_id="c", client_secret="s", access_token="ghu_tok",
        transport=httpx.MockTransport(lambda r: httpx.Response(422)),
    ) is False
    assert "ghu_tok" not in caplog.text


# -- G-03: status ------------------------------------------------------------------------------

def _row(**kw):
    now = datetime.now(timezone.utc)
    base = dict(
        user_id="u1", github_login="octo", github_user_id=4242, scopes="", created_at=now,
        token_expires_at=None, refresh_token_enc=None, refresh_token_expires_at=None,
        access_token="x",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_status_keeps_its_keys_and_adds_usable(client, world) -> None:
    world.identities["u1"] = _row()
    body = client.get(f"{_BASE}/status").json()
    assert {"connected", "github_login", "github_user_id", "scopes", "connected_at", "token_expires_at"} <= set(body)
    assert body["usable"] is True and body["reason"] == "ok" and body["refresh_token_expires_at"] is None


def test_status_reports_why_the_tools_cannot_use_it(client, world) -> None:
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    world.identities["u1"] = _row(token_expires_at=past)
    assert client.get(f"{_BASE}/status").json()["reason"] == "token_expired"
    world.identities["u1"] = _row(token_expires_at=past, refresh_token_enc="enc", refresh_token_expires_at=past)
    body = client.get(f"{_BASE}/status").json()
    assert body["usable"] is False and body["reason"] == "refresh_expired"
    world.identities["u1"] = _row(
        token_expires_at=past, refresh_token_enc="enc",
        refresh_token_expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    assert client.get(f"{_BASE}/status").json()["usable"] is True
    world.identities.clear()
    assert client.get(f"{_BASE}/status").json() == {"connected": False}


# -- G-08: the state store ----------------------------------------------------------------------

class _FlakyRedis:
    def __init__(self, fail: bool) -> None:
        self.fail, self.data = fail, {}

    def _maybe(self):
        if self.fail:
            raise ConnectionError("redis down")

    def setex(self, k, ttl, v):
        self._maybe(); self.data[k] = v

    def get(self, k):
        self._maybe(); return self.data.get(k)

    def delete(self, k):
        self._maybe(); self.data.pop(k, None)

    def getdel(self, k):
        self._maybe(); return self.data.pop(k, None)


def test_state_round_trips_through_redis(monkeypatch) -> None:
    redis = _FlakyRedis(fail=False)
    monkeypatch.setattr(oauth_state, "get_redis_client", lambda: redis)
    oauth_state.store_state("a", "sub-1")
    assert oauth_state.peek_state("a") == "sub-1"
    assert oauth_state.consume_state("a") == "sub-1"
    assert oauth_state.consume_state("a") is None


class _RacyRedis(_FlakyRedis):
    """A second confirm lands between a plain GET and the DELETE that follows it."""

    def __init__(self) -> None:
        super().__init__(fail=False)
        self.competitor = None

    def get(self, k):
        value = self.data.get(k)
        if self.competitor is not None:
            competitor, self.competitor = self.competitor, None
            competitor()
        return value


def test_two_simultaneous_confirms_cannot_both_spend_the_state(monkeypatch) -> None:
    redis = _RacyRedis()
    monkeypatch.setattr(oauth_state, "get_redis_client", lambda: redis)
    oauth_state.store_state("a", "sub-1")
    winners = []
    redis.competitor = lambda: winners.append(oauth_state.consume_state("a"))

    winners.append(oauth_state.consume_state("a"))

    assert [w for w in winners if w is not None] == ["sub-1"], "a state is spent exactly once"


def test_redis_errors_degrade_instead_of_raising(monkeypatch) -> None:
    monkeypatch.setattr(oauth_state, "get_redis_client", lambda: _FlakyRedis(fail=True))
    monkeypatch.setattr(oauth_state, "_local_store", {})
    oauth_state.store_state("a", "sub-1")
    assert oauth_state.peek_state("a") == "sub-1"
    assert oauth_state.consume_state("a") == "sub-1"
    oauth_state.mark_spent("a")
    assert oauth_state.is_spent("a")
    oauth_state.clear_spent("a")


def test_connect_refuses_with_several_workers_and_no_redis(client, monkeypatch) -> None:
    async def allow(request, user_info):
        return None

    import api.v2.auth as auth

    monkeypatch.setattr(auth, "require_engineer", allow)
    monkeypatch.setenv("AURA_WORKERS", "4")
    r = client.get(f"{_BASE}/connect")
    assert r.status_code == 503 and "Redis" in r.json()["detail"]

    monkeypatch.setenv("AURA_WORKERS", "1")
    assert client.get(f"{_BASE}/connect").status_code == 200

    monkeypatch.setenv("AURA_WORKERS", "4")
    monkeypatch.setattr(oauth_state, "get_redis_client", lambda: _FlakyRedis(fail=False))
    r = client.get(f"{_BASE}/connect")
    assert r.status_code == 200
    assert re.search(r"state=", r.json()["authorize_url"])
