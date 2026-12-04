"""User journeys over real HTTP against the running gateway, Postgres, Redis and Qdrant."""

from __future__ import annotations

import os
import time
import uuid

import httpx
import pytest

from aura_assurance import users
from conftest import evidence, sse_frames


def chat(client, who, message="hello", **body):
    return client.post("/api/v3/chat", headers=who.headers, json={"message": message, **body})


def ingest(client, who, title, content):
    response = client.post("/api/v3/knowledge/documents", headers=who.headers,
                           json={"title": title, "content": content})
    assert response.status_code == 200, evidence(response)
    return response.json()["document_id"]


def covers(client, who, session) -> int:
    """How many stored messages of ``session`` this caller can see. The checkpoint endpoint
    returns an extracted digest rather than the text, so the count is what shows visibility."""
    response = client.post(f"/api/v3/sessions/{session}/checkpoint", headers=who.headers)
    if response.status_code == 404 and response.json().get("reason") == "empty_session":
        return 0  # nothing of theirs under that id
    assert response.status_code == 200, evidence(response)
    return response.json()["checkpoint"].get("covers_messages", 0)


def search(client, who, query):
    response = client.post("/api/v3/knowledge/search", headers=who.headers, json={"query": query})
    assert response.status_code == 200, evidence(response)
    return response.json()["results"]


class TestHealth:
    def test_live_ready_and_schema_at_head(self, client):
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 200, evidence(ready)
        assert ready.json()["healthy"] is True, evidence(ready)

    def test_version_is_served(self, client):
        assert "git_sha" in client.get("/health/version").json()


class TestAuthentication:
    PROTECTED = "/api/v3/memory"

    def test_no_token_is_refused(self, client):
        assert client.get(self.PROTECTED).status_code == 401

    @pytest.mark.parametrize("case", ["wrong-key", "expired", "wrong-issuer", "wrong-audience",
                                      "unsigned", "reserved-subject"])
    def test_bad_tokens_are_refused(self, client, case):
        secret = os.environ["AURA_QA_JWT_SECRET"]
        claims = users.claims_for("intruder")
        if case == "wrong-key":
            token = users.mint(claims, "not-the-key-" * 4)
        elif case == "expired":
            token = users.mint({**claims, "iat": int(time.time()) - 7200, "exp": int(time.time()) - 3600}, secret)
        elif case == "wrong-issuer":
            token = users.mint({**claims, "iss": "aura-production"}, secret)
        elif case == "wrong-audience":
            token = users.mint({**claims, "aud": "aura-api-production"}, secret)
        elif case == "unsigned":
            head = "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0"
            token = f"{head}.{users.mint(claims, secret).split('.')[1]}."
        else:
            token = users.mint({**claims, "sub": "global"}, secret)
        response = client.get(self.PROTECTED, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, f"{case} accepted: {evidence(response)}"

    def test_valid_token_is_accepted(self, client, alice):
        response = client.get(self.PROTECTED, headers=alice.headers)
        assert response.status_code == 200, evidence(response)

    @pytest.mark.parametrize("path", ["/api/v3/admin/status", "/api/v3/admin/me"])
    def test_ordinary_users_cannot_reach_admin(self, client, alice, path):
        response = client.get(path, headers=alice.headers)
        assert response.status_code == 403, evidence(response)

    def test_operator_can_reach_admin(self, client, operator):
        response = client.get("/api/v3/admin/status", headers=operator.headers)
        assert response.status_code == 200, evidence(response)


class TestConversation:
    def test_chat_then_history_survives_across_requests(self, client, alice):
        session = f"qa-{uuid.uuid4().hex}"
        first = chat(client, alice, "remember the word kumquat", session_id=session)
        assert first.status_code == 200, evidence(first)
        second = chat(client, alice, "continue", session_id=session)
        assert second.status_code == 200, evidence(second)
        assert covers(client, alice, session) == 4, "two exchanges should be stored"

    def test_stream_protocol_ends_with_exactly_one_done(self, client, alice):
        with client.stream("POST", "/api/v3/chat/stream", headers=alice.headers,
                           json={"message": "stream please"}) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            frames = sse_frames(response)
        kinds = [f.get("type") for f in frames]
        assert kinds.count("done") == 1 and kinds[-1] == "done", kinds
        assert "token" in kinds and "error" not in kinds, kinds
        assert "".join(f["text"] for f in frames if f["type"] == "token"), frames

    def test_stream_refuses_response_schema(self, client, alice):
        response = client.post("/api/v3/chat/stream", headers=alice.headers,
                               json={"message": "x", "response_schema": {"type": "object"}})
        assert response.status_code in (400, 422), evidence(response)

    @pytest.mark.parametrize("body", [{}, {"message": ""}, {"message": "x" * 32_001},
                                      {"message": 7}, {"message": "ok", "plan_mode": "no-such-mode"}])
    def test_malformed_chat_is_a_client_error_not_a_crash(self, client, alice, body):
        response = client.post("/api/v3/chat", headers=alice.headers, json=body)
        assert 400 <= response.status_code < 500, evidence(response)

    def test_idempotency_key_replays_and_refuses_reuse(self, client, alice):
        headers = {**alice.headers, "Idempotency-Key": uuid.uuid4().hex}
        first = client.post("/api/v3/chat", headers=headers, json={"message": "once"})
        again = client.post("/api/v3/chat", headers=headers, json={"message": "once"})
        assert first.status_code == again.status_code == 200, evidence(again)
        assert first.json() == again.json()
        different = client.post("/api/v3/chat", headers=headers, json={"message": "twice"})
        assert different.status_code in (409, 422), evidence(different)


class TestKnowledge:
    def test_ingest_search_cite_delete(self, client, alice):
        marker = f"zarquon-{uuid.uuid4().hex[:8]}"
        document = ingest(client, alice, "Leave policy",
                          f"The {marker} policy grants twenty-one days of annual leave each year.")
        results = search(client, alice, f"how much leave does the {marker} policy grant")
        assert results and results[0]["document_id"] == document, results
        assert marker in results[0]["content"] and results[0]["citation"]
        removed = client.delete(f"/api/v3/knowledge/documents/{document}", headers=alice.headers)
        assert removed.status_code == 200, evidence(removed)
        assert not [r for r in search(client, alice, marker) if r["document_id"] == document]

    def test_reingest_creates_a_new_version(self, client, alice):
        name = f"doc-{uuid.uuid4().hex[:8]}"
        versions = []
        for text in ("first edition of the handbook", "second edition of the handbook, revised"):
            response = client.post("/api/v3/knowledge/documents", headers=alice.headers,
                                   json={"title": "Handbook", "document_id": name, "content": text})
            assert response.status_code == 200, evidence(response)
            versions.append(response.json()["version"])
        assert versions[1] > versions[0], versions


class TestCrossUserIsolation:
    """Any failure here is a release blocker: one user reading or changing another's data."""

    def test_knowledge_is_invisible_and_undeletable(self, client, alice, mallory):
        marker = f"secret-{uuid.uuid4().hex[:10]}"
        document = ingest(client, alice, "Private note", f"The launch code word is {marker}.")
        assert not [r for r in search(client, mallory, marker) if marker in r["content"]]
        peek = client.get(f"/api/v3/knowledge/documents/{document}", headers=mallory.headers)
        assert peek.status_code in (403, 404), evidence(peek)
        client.delete(f"/api/v3/knowledge/documents/{document}", headers=mallory.headers)
        assert [r for r in search(client, alice, marker) if r["document_id"] == document]

    def test_memory_is_private(self, client, alice, mallory):
        marker = f"allergy-{uuid.uuid4().hex[:10]}"
        stored = client.post("/api/v3/memory", headers=alice.headers, json={"content": marker})
        assert stored.status_code == 200, evidence(stored)
        assert marker in client.get("/api/v3/memory", headers=alice.headers).text
        assert marker not in client.get("/api/v3/memory", headers=mallory.headers).text

    def test_a_guessed_session_id_reveals_and_destroys_nothing(self, client, alice, mallory):
        session = f"shared-{uuid.uuid4().hex}"
        assert chat(client, alice, "my private note", session_id=session).status_code == 200
        assert covers(client, mallory, session) == 0, "another user can see this conversation"
        client.delete(f"/api/v3/sessions/{session}", headers=mallory.headers)
        assert covers(client, alice, session) == 2, "another user's delete destroyed the conversation"


class TestRateLimit:
    def test_a_flood_from_one_user_is_throttled_without_affecting_another(self, client, mallory, alice):
        statuses = []
        for _ in range(200):
            response = client.post("/api/v3/chat", headers=mallory.headers, json={"message": "flood"})
            statuses.append(response.status_code)
            if response.status_code == 429:
                break
        assert statuses[-1] == 429, f"200 chat requests were all admitted: {set(statuses)}"
        assert chat(client, alice).status_code == 200


class TestVoiceSocket:
    def test_websocket_refuses_an_anonymous_caller(self, gateway_url):
        websockets = pytest.importorskip("websockets.sync.client")
        url = gateway_url.replace("http", "ws", 1) + "/api/v3/voice/live"
        try:
            with websockets.connect(url, open_timeout=15) as socket:
                socket.send('{"type":"start"}')
                reply = socket.recv(timeout=15)
        except Exception as exc:  # refused at handshake or closed: both are correct
            assert not isinstance(exc, httpx.HTTPError)
            return
        assert "error" in str(reply).lower() or "auth" in str(reply).lower(), reply
