"""KAN-78: in staging/production, auth state is never served from process memory.

The refresh-token store falls back to a per-process dict when Redis is unreachable. That is a
convenience in development; in production it means a token revoked on one worker is still honoured
by the next, and every session is lost on restart. There the operation is refused with
``AuthStateUnavailable`` (answered as a retryable 503) instead.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

import services.jwt_auth as jwt_auth
from aura_core.security.rate_limit import RateLimitPolicy, SlidingWindowRateLimiter


@pytest.fixture
def no_redis(monkeypatch):
    monkeypatch.setattr(jwt_auth, "get_redis_client", lambda: None)
    jwt_auth._local_refresh_store.clear()


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv("AURA_ENVIRONMENT", "production")
    monkeypatch.delenv("AURA_RATE_LIMIT_FAIL_OPEN", raising=False)


@pytest.fixture
def development(monkeypatch):
    monkeypatch.setenv("AURA_ENVIRONMENT", "local")
    monkeypatch.delenv("AURA_RATE_LIMIT_FAIL_OPEN", raising=False)


USER = {"uid": "u1", "email": "a@b.com", "role": "User"}


class TestRefreshStoreWithRedisDown:
    def test_production_refuses_to_issue_a_pair(self, no_redis, production) -> None:
        with pytest.raises(jwt_auth.AuthStateUnavailable):
            jwt_auth.issue_token_pair(dict(USER))
        assert jwt_auth._local_refresh_store == {}  # nothing was parked in process memory

    def test_production_refuses_to_rotate_a_refresh_token(self, no_redis, production) -> None:
        # A token parked while the dev fallback was active must not be honoured now.
        jwt_auth._local_refresh_store["tok"] = {
            "user_info": dict(USER), "family": "f",
            "expires_at": jwt_auth.datetime.now(jwt_auth.timezone.utc) + timedelta(days=1),
        }
        with pytest.raises(jwt_auth.AuthStateUnavailable):
            jwt_auth.consume_refresh_token("tok")
        assert "tok" in jwt_auth._local_refresh_store  # refused, not spent

    def test_production_refuses_to_revoke_from_process_memory(self, no_redis, production) -> None:
        with pytest.raises(jwt_auth.AuthStateUnavailable):
            jwt_auth.revoke_refresh_token("tok")

    def test_staging_is_held_to_the_same_rule(self, no_redis, monkeypatch) -> None:
        monkeypatch.setenv("AURA_ENVIRONMENT", "staging")
        with pytest.raises(jwt_auth.AuthStateUnavailable):
            jwt_auth.issue_token_pair(dict(USER))

    def test_development_keeps_the_in_process_fallback(self, no_redis, development) -> None:
        pair = jwt_auth.issue_token_pair(dict(USER))
        assert jwt_auth.consume_refresh_token(pair["refresh_token"]) is not None
        # single use: the second presentation is refused, as always
        assert jwt_auth.consume_refresh_token(pair["refresh_token"]) is None


class TestRefreshEndpointWithRedisDown:
    def test_refresh_answers_a_retryable_503_not_a_silent_success(
        self, no_redis, production
    ) -> None:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.v2.auth import router
        from services.jwt_auth import AUTH_STATE_UNAVAILABLE_DETAIL, AuthStateUnavailable

        app = FastAPI()
        app.include_router(router)

        @app.exception_handler(AuthStateUnavailable)
        async def handler(request, exc):  # same shape as aura_service's handler
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=503, content={"detail": AUTH_STATE_UNAVAILABLE_DETAIL})

        response = TestClient(app).post("/api/v3/auth/refresh", json={"refresh_token": "x" * 40})
        assert response.status_code == 503
        assert response.json()["detail"]["retryable"] is True


class _DownCache:
    async def get(self, key):
        raise ConnectionError("redis down")

    async def incr(self, key, ttl_s=None):
        raise ConnectionError("redis down")


def _check(limiter):
    return asyncio.run(limiter.check(key="k", scope="user"))


class TestRateLimiterWithRedisDown:
    POLICY = (RateLimitPolicy(scope="user", limit=5),)

    def test_production_fails_closed_by_default(self, production) -> None:
        decision = _check(SlidingWindowRateLimiter(_DownCache(), policies=self.POLICY))
        assert decision.allowed is False
        assert decision.retry_after_s > 0

    def test_development_fails_open_by_default(self, development) -> None:
        assert _check(SlidingWindowRateLimiter(_DownCache(), policies=self.POLICY)).allowed

    def test_an_operator_can_choose_availability_in_production(self, production, monkeypatch) -> None:
        monkeypatch.setenv("AURA_RATE_LIMIT_FAIL_OPEN", "true")
        assert _check(SlidingWindowRateLimiter(_DownCache(), policies=self.POLICY)).allowed

    def test_an_explicit_argument_wins_over_the_environment(self, production) -> None:
        limiter = SlidingWindowRateLimiter(_DownCache(), policies=self.POLICY, fail_open=True)
        assert _check(limiter).allowed
