"""Server-run turns over HTTP (ADR-072 WP-02): detach, follow, status, stop.

The real ASGI app, the real runner, log and cache. The kernel's ``stream`` is replaced by a scripted
generator where the *transport* is under test, and the real kernel (a slow real tool) where stopping
is. One ``TestClient`` is used as a context manager so every request shares one event loop, as in a
real worker: the run's task outlives the request that started it.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.tools import ToolCategory, ToolSensitivity
from aura_core.tools.base import tool
from tests.unit.test_autonomy_profile import CAPS, ScriptedPlanner

USERS = ("alice", "bob")


def _auth(user: str) -> dict:
    return {"authorization": f"Bearer {user}"}


def _app(container) -> TestClient:
    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in USERS:
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), role="Developer", capabilities=CAPS)

    return TestClient(build_app(container, authenticator=authenticator))


@pytest.fixture
def enabled_env(monkeypatch):
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_FOLLOW_MAX_WAIT_S", "10")


@pytest.fixture
def srt(enabled_env):
    return Container(load_settings(refresh=True, validate=False))


@pytest.fixture
def client(srt):
    with _app(srt) as c:
        yield c


class Script:
    """A scripted ``kernel.stream``: tokens, then wait for ``gate``, then ``done``."""

    def __init__(self, tokens=2, delay_s=0.0) -> None:
        self.tokens, self.delay_s = tokens, delay_s
        self.gate = threading.Event()
        self.cancelled = threading.Event()

    async def __call__(self, turn):
        try:
            for i in range(self.tokens):
                if i and self.delay_s:
                    await asyncio.sleep(self.delay_s)
                yield {"type": "token", "text": f"t{i + 1}"}
            while not self.gate.is_set():
                await asyncio.sleep(0.01)
            yield {"type": "done", "answer": "finished"}
        except asyncio.CancelledError:
            self.cancelled.set()
            raise


def _drive(client, headers: dict, body: dict, *, leave_after: bytes | None = b"event: token"):
    """POST ``/chat/stream`` over raw ASGI on the client's loop; read until a chunk holds
    ``leave_after`` (``None``: read to the end), then report the client gone. Returns the response
    headers and chunks -- the test client cannot stop reading part-way."""
    raw = json.dumps(body).encode()
    chunks: list[bytes] = []
    out: dict = {"status": None, "headers": {}}

    async def go() -> None:
        seen = asyncio.Event()
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw, "more_body": False}
            await seen.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                out["status"] = message["status"]
                out["headers"] = {k.decode().lower(): v.decode() for k, v in message["headers"]}
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if leave_after is not None and leave_after in message.get("body", b""):
                    seen.set()

        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
            "scheme": "http", "path": "/api/v3/chat/stream", "raw_path": b"/api/v3/chat/stream",
            "query_string": b"", "root_path": "", "client": ("testclient", 50000),
            "server": ("testserver", 80), "state": {},
            "headers": [(b"host", b"testserver"), (b"content-type", b"application/json"),
                        (b"content-length", str(len(raw)).encode())]
            + [(k.encode(), v.encode()) for k, v in headers.items()],
        }
        await client.app(scope, receive, send)
        for _ in range(20):
            await asyncio.sleep(0.01)

    client.portal.call(go)
    return out, chunks


def _body(session="s1", **extra) -> dict:
    return {"message": "hello", "use_tools": False, "session_id": session, "detach": True, **extra}


def _events(client, run_id, user="alice", **params):
    return client.get(f"/api/v3/chat/runs/{run_id}/events", headers=_auth(user), params=params)


def _until_done(client, run_id, user="alice", after=0, tries=100):
    frames, status = [], None
    for _ in range(tries):
        body = _events(client, run_id, user, after=after, wait_s=1).json()
        frames += body["frames"]
        after, status = body["last_seq"], body["status"]
        if body["done"]:
            return frames, status
    raise AssertionError("run never finished")


def test_detached_run_survives_client_disconnect_and_replays(client, srt, monkeypatch):
    script = Script()
    monkeypatch.setattr(srt.kernel, "stream", script)
    out, chunks = _drive(client, _auth("alice"), _body())
    assert out["status"] == 200
    run_id = out["headers"]["x-run-id"]
    assert any(b"event: token" in c for c in chunks) and not any(b"event: done" in c for c in chunks)
    # The device left; the turn did not.
    assert client.get(f"/api/v3/chat/runs/{run_id}", headers=_auth("alice")).json()["status"] == "running"
    assert not script.cancelled.is_set()
    script.gate.set()
    frames, status = _until_done(client, run_id)
    assert status == "done"
    assert [f["type"] for f in frames] == ["token", "token", "done"]
    assert [f["seq"] for f in frames] == [1, 2, 3]
    assert frames[-1]["data"]["answer"] == "finished"


def test_sse_follower_carries_ids_and_replays_a_finished_run(client, srt, monkeypatch):
    script = Script()
    script.gate.set()
    monkeypatch.setattr(srt.kernel, "stream", script)
    res = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body())
    assert res.status_code == 200 and res.headers["x-run-id"]
    text = res.text
    assert "id: 1\nevent: token" in text and "id: 3\nevent: done" in text
    assert text.index("id: 1") < text.index("id: 2") < text.index("id: 3")


def test_events_after_seq_returns_only_newer(client, srt, monkeypatch):
    script = Script(tokens=3)
    script.gate.set()
    monkeypatch.setattr(srt.kernel, "stream", script)
    run_id = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body()).headers["x-run-id"]
    body = _events(client, run_id, after=2).json()
    assert [f["seq"] for f in body["frames"]] == [3, 4]
    assert body["done"] is True and body["gap"] is False and body["last_seq"] == 4
    empty = _events(client, run_id, after=4).json()
    assert empty["frames"] == [] and empty["done"] is True and empty["last_seq"] == 4


def test_events_long_poll_returns_when_a_frame_arrives(client, srt, monkeypatch):
    script = Script(tokens=2, delay_s=0.8)
    monkeypatch.setattr(srt.kernel, "stream", script)
    out, _ = _drive(client, _auth("alice"), _body())
    run_id = out["headers"]["x-run-id"]
    began = time.monotonic()
    body = _events(client, run_id, after=1, wait_s=8).json()
    waited = time.monotonic() - began
    assert [f["seq"] for f in body["frames"]] == [2]
    assert 0.2 < waited < 5, waited          # it waited for the frame, not for the run
    assert body["status"] == "running" and body["done"] is False
    script.gate.set()
    _until_done(client, run_id, after=2)


def test_second_detached_send_same_session_is_409_with_run_id(client, srt, monkeypatch):
    script = Script()
    monkeypatch.setattr(srt.kernel, "stream", script)
    out, _ = _drive(client, _auth("alice"), _body())
    first = out["headers"]["x-run-id"]
    busy = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body())
    assert busy.status_code == 409
    assert busy.json()["error"] == "turn_in_progress" and busy.json()["run_id"] == first
    assert client.get(f"/api/v3/chat/runs/{first}", headers=_auth("alice")).json()["status"] == "running"
    # A different session, and another person using the same session id, are not blocked.
    other = _drive(client, _auth("alice"), _body(session="s2"))[0]
    bob = _drive(client, _auth("bob"), _body(session="s1"))[0]
    assert other["status"] == 200 and bob["status"] == 200
    script.gate.set()
    _until_done(client, first)
    again = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body())
    assert again.status_code == 200          # the session is free once the run ended


def test_other_user_gets_404_on_status_events_and_stop(client, srt, monkeypatch):
    script = Script()
    monkeypatch.setattr(srt.kernel, "stream", script)
    out, _ = _drive(client, _auth("alice"), _body())
    run_id = out["headers"]["x-run-id"]
    for res in (
        client.get(f"/api/v3/chat/runs/{run_id}", headers=_auth("bob")),
        _events(client, run_id, "bob", after=0),
        client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("bob")),
    ):
        assert res.status_code == 404 and res.json()["error"] == "run_not_found"
    missing = client.get("/api/v3/chat/runs/nope", headers=_auth("alice"))
    assert missing.status_code == 404 and missing.json()["error"] == "run_not_found"
    # Bob's attempt changed nothing.
    assert client.get(f"/api/v3/chat/runs/{run_id}", headers=_auth("alice")).json()["status"] == "running"
    script.gate.set()
    _until_done(client, run_id)


class SlowTool:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.cancelled = threading.Event()

    def build(self):
        state = self

        @tool("slow_tool", "Takes a long time.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=60.0)
        async def slow_tool() -> str:
            state.started.set()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                state.cancelled.set()
                raise
            return "done"

        return slow_tool


def test_stop_endpoint_ends_run_and_is_idempotent(client, srt):
    slow = SlowTool()
    srt.tools.register(slow.build())
    srt.kernel._deps.planner = ScriptedPlanner("slow_tool")
    # The real kernel runs a real slow tool; the request that started the run blocks until it ends.
    started: dict = {}

    def begin():
        started["res"] = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body(use_tools=True))

    thread = threading.Thread(target=begin, daemon=True)
    thread.start()
    assert slow.started.wait(10), "the turn never reached its tool"
    run_id = _run_ids(srt)[0]
    first = client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("alice"))
    assert first.status_code == 200 and first.json() == {"stopped": True, "status": "stopped"}
    assert slow.cancelled.is_set()
    again = client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("alice"))
    assert again.json() == {"stopped": False, "status": "stopped"}
    thread.join(10)
    frames, status = _until_done(client, run_id)
    assert status == "stopped" and frames[-1]["data"]["error"] == "turn_stopped"


def _run_ids(container) -> list[str]:
    cache = container.cache_backend
    return [k.split(":")[3] for k in list(getattr(cache, "_data", {})) if k.endswith(":meta")
            and k.startswith("aura:turnrun:v1:")]


def test_detach_with_flag_off_is_400_and_attached_stream_is_unchanged(container):
    with _app(container) as client:
        refused = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body())
        assert refused.status_code == 400 and refused.json()["error"] == "server_run_disabled"
        assert client.get("/api/v3/chat/runs/x", headers=_auth("alice")).status_code == 404
        ok = client.post("/api/v3/chat/stream", headers=_auth("alice"),
                         json={"message": "hi", "use_tools": False})
        assert ok.status_code == 200 and "event: done" in ok.text
        assert "x-run-id" not in ok.headers and "\nid: " not in "\n" + ok.text


def test_attached_stream_still_cancels_on_disconnect(client, srt, monkeypatch):
    script = Script()
    monkeypatch.setattr(srt.kernel, "stream", script)
    out, _ = _drive(client, _auth("alice"), {"message": "hi", "use_tools": False})  # no detach
    assert out["status"] == 200 and "x-run-id" not in out["headers"]
    assert script.cancelled.wait(5), "an attached turn must still end with its connection"


def test_gap_flag_in_events_when_cap_dropped_frames(monkeypatch, enabled_env):
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_MAX_FRAMES", "10")
    container = Container(load_settings(refresh=True, validate=False))
    script = Script(tokens=25)
    script.gate.set()
    monkeypatch.setattr(container.kernel, "stream", script)
    with _app(container) as client:
        res = client.post("/api/v3/chat/stream", headers=_auth("alice"), json=_body())
        run_id = res.headers["x-run-id"]
        body = _events(client, run_id, after=0, limit=500).json()
        assert body["gap"] is True
        assert body["frames"][0]["seq"] == 17 and body["frames"][-1]["type"] == "done"
        status = client.get(f"/api/v3/chat/runs/{run_id}", headers=_auth("alice")).json()
        assert status["first_seq"] == 17 and status["last_seq"] == 26
        assert "event: gap" in _sse_replay(client, container, run_id)


def _sse_replay(client, container, run_id) -> str:
    """A follower started from 0 on a trimmed log is told about the hole."""
    from aura_core.api.turn_runs import _follow

    async def collect() -> str:
        return "".join([c.decode() async for c in _follow(container, "alice", run_id, after=0)])

    return client.portal.call(collect)


# -- a cloud session's turn works in that session's repository --------------------------------------

@pytest.fixture
def cloud(enabled_env, monkeypatch):
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    container = Container(load_settings(refresh=True, validate=False))
    turns: list = []

    async def stream(turn):
        turns.append(turn)
        yield {"type": "done", "answer": "ok"}

    monkeypatch.setattr(container.kernel, "stream", stream)
    with _app(container) as c:
        yield c, turns


def _turn_of(cloud, session: str, user: str = "alice", **extra):
    client, turns = cloud
    turns.clear()
    out, _ = _drive(client, _auth(user), _body(session, **extra), leave_after=None)
    assert out["status"] == 200
    _until_done(client, out["headers"]["x-run-id"], user)
    return turns[0]


def _new_session(client, repo: str, user: str = "alice") -> str:
    made = client.post("/api/v3/cloud/sessions", headers=_auth(user), json={"repo": repo})
    assert made.status_code == 201, made.text
    return made.json()["session_id"]


def test_a_cloud_sessions_turn_is_told_its_repository(cloud):
    client, _ = cloud
    one, two = _new_session(client, "acme/widgets"), _new_session(client, "acme/gadgets")
    assert _turn_of(cloud, one).chat_repo == "acme/widgets"
    assert _turn_of(cloud, two).chat_repo == "acme/gadgets"
    # The session decides, not what the app sends beside it.
    assert _turn_of(cloud, one, repo="acme/other").chat_repo == "acme/widgets"


def test_a_session_that_is_not_the_callers_names_no_repository(cloud):
    client, _ = cloud
    hers = _new_session(client, "acme/widgets")
    assert _turn_of(cloud, hers, user="bob").chat_repo is None
    assert _turn_of(cloud, "an-ordinary-chat", repo="acme/other").chat_repo == "acme/other"
