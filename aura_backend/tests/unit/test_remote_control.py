"""Phone <-> IDE linking (docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from aura_core.api.remote_control import KEY_ALPHABET, RemotePairings, normalize_key
from aura_core.domain.errors import NotFoundError, RateLimitedError

T0 = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _accept(p: RemotePairings, user: str, key: str, at: datetime = T0):
    return p.accept(user, key, at, device_name="ANAS-PC", platform="windows")


class TestKeys:
    def test_key_shape_and_lifetime(self) -> None:
        made = RemotePairings().create_key("u", T0)
        a, b = made["key"].split("-")
        assert len(a) == len(b) == 3 and set(a + b) <= set(KEY_ALPHABET)
        assert made["expires_in"] == 600

    def test_normalize_accepts_case_and_separators(self) -> None:
        assert normalize_key("a7k 92x") == normalize_key("A7K-92X") == "A7K92X"

    def test_accept_links_and_phone_sees_it(self) -> None:
        p = RemotePairings()
        k = p.create_key("u", T0)
        assert p.poll("u", k["pairing_id"], T0)["status"] == "pending"
        link = _accept(p, "u", k["key"].lower().replace("-", ""))
        assert link is not None
        polled = p.poll("u", k["pairing_id"], T0)
        assert polled["status"] == "linked" and polled["desktop"]["device_name"] == "ANAS-PC"
        assert [l["link_id"] for l in p.links("u")] == [link["link_id"]]

    def test_a_key_is_single_use(self) -> None:
        p = RemotePairings()
        k = p.create_key("u", T0)
        assert _accept(p, "u", k["key"]) is not None
        assert _accept(p, "u", k["key"]) is None

    def test_expired_key_is_refused_and_polls_expired(self) -> None:
        p = RemotePairings()
        k = p.create_key("u", T0)
        late = T0 + timedelta(minutes=10, seconds=1)
        assert _accept(p, "u", k["key"], late) is None
        assert p.poll("u", k["pairing_id"], late)["status"] == "expired"

    def test_another_account_cannot_spend_a_key(self) -> None:
        p = RemotePairings()
        k = p.create_key("alice", T0)
        assert _accept(p, "bob", k["key"]) is None
        assert _accept(p, "alice", k["key"]) is not None  # and the miss did not burn it

    def test_a_new_key_cancels_the_old_one(self) -> None:
        p = RemotePairings()
        old = p.create_key("u", T0)
        p.create_key("u", T0)
        assert _accept(p, "u", old["key"]) is None

    def test_wrong_keys_are_throttled(self) -> None:
        p = RemotePairings()
        for _ in range(5):
            assert _accept(p, "u", "ZZZZZZ") is None
        with pytest.raises(RateLimitedError):
            _accept(p, "u", "ZZZZZZ")
        _accept(p, "u", "ZZZZZZ", T0 + timedelta(minutes=11))  # window passed: no longer throttled

    def test_keys_per_hour_capped(self) -> None:
        p = RemotePairings()
        for _ in range(10):
            p.create_key("u", T0)
        with pytest.raises(RateLimitedError):
            p.create_key("u", T0)

    def test_polling_someone_elses_pairing_is_not_found(self) -> None:
        p = RemotePairings()
        k = p.create_key("alice", T0)
        with pytest.raises(NotFoundError):
            p.poll("bob", k["pairing_id"], T0)

    def test_unlink_is_owner_scoped_and_idempotent(self) -> None:
        p = RemotePairings()
        k = p.create_key("alice", T0)
        link = _accept(p, "alice", k["key"])
        assert p.unlink("bob", link["link_id"]) is False
        assert p.unlink("alice", link["link_id"]) is True
        assert p.unlink("alice", link["link_id"]) is False
        assert p.links("alice") == []


class TestHttp:
    @pytest.fixture()
    def client(self):
        pytest.importorskip("fastapi")
        from fastapi.testclient import TestClient
        import aura_service
        return TestClient(aura_service.app)

    def test_routes_refuse_an_unauthenticated_caller(self, client) -> None:
        for method, path in [("POST", "/api/v3/remote/pair/keys"), ("GET", "/api/v3/remote/desktops"),
                             ("GET", "/api/v3/remote/phones"), ("POST", "/api/v3/remote/pair/accept"),
                             ("DELETE", "/api/v3/remote/desktops/x")]:
            assert client.request(method, path).status_code in (401, 403), path
