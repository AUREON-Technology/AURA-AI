"""A cloud session's ``status`` follows its server-run turns (audit S3).

Before this, a session was created ``running`` and nothing ever moved it, so a finished Engineer
session read "Running" for ever. Two levels, both on the real runner, log and in-memory store:

* ``TurnRunner`` with a scripted stream -- each terminal outcome, the restart, and that the
  statuses ``approval_holds`` writes are not overwritten;
* the real ASGI app -- create a session, run a detached turn on it, read the session back.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from aura_core.adapters.cache_turn_run_log import CacheTurnRunLog
from aura_core.adapters.cloud_sessions import InMemoryCloudSessionStore
from aura_core.config.settings import ServerRunTurnSettings
from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload, turn_log_session_key
from aura_core.execution.cancellation import RunCancellation
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.kernel.turn_runner import TurnRunner
from aura_core.llm.cache import InMemoryCache
from aura_core.tools.cloud_session_turns import CloudSessionTurnStatus, session_status_for_outcome

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
TERMINAL = ("done", "failed", "stopped", "interrupted", "waiting_approval")


class Rig:
    def __init__(self, clock) -> None:
        self.clock = clock
        self.store = InMemoryCloudSessionStore()
        cache = InMemoryCache(max_entries=10_000)
        self.log = CacheTurnRunLog(cache, clock=clock.now)
        self.active = ActiveTurns()
        settings = ServerRunTurnSettings(enabled=True, heartbeat_s=1, stale_after_s=3)
        self.runner = TurnRunner(
            self.stream, self.log, self.active, RunCancellation(cache, poll_interval_s=0.05), settings,
            clock=clock.now, session_status=CloudSessionTurnStatus(self.store, clock.now))
        self.script = self.ok
        self.gate = asyncio.Event()

    async def ok(self, turn):
        yield {"type": "token", "text": "a"}
        yield {"type": "done", "answer": "a"}

    async def broken(self, turn):
        yield {"type": "token", "text": "a"}
        raise RuntimeError("boom")

    async def error_frame(self, turn):
        yield {"type": "error", "error": "provider_failed", "message": "no provider"}

    async def needs_approval(self, turn):
        yield {"type": "done", "answer": "", "needs_confirmation": True}

    async def held(self, turn):
        yield {"type": "token", "text": "a"}
        await self.gate.wait()
        yield {"type": "done", "answer": "a"}

    async def stream(self, turn):
        with self.active.track(turn["user"], "t", kind="stream") as entry:
            try:
                async for frame in self.script(turn):
                    yield frame
            except asyncio.CancelledError:
                if not entry.stopped:
                    raise
                asyncio.current_task().uncancel()
                yield {"type": "error", "error": "turn_stopped", "message": "stopped"}

    async def session(self, owner="alice", status="running") -> CloudSession:
        sid = f"{owner}-s{len(await self.store.list(owner)) + 1}-{status}"
        made, _ = await self.store.create_or_get(CloudSession(
            session_id=sid, owner_id=owner, repo=f"acme/{sid}", status=status, created_at=T0, updated_at=T0,
            last_activity_at=T0, payload=CloudSessionPayload(title="t")))
        return made

    async def status(self, session: CloudSession) -> str:
        return (await self.store.get(session.owner_id, session.session_id)).status

    async def turn(self, session: CloudSession, script=None) -> str:
        """Run one turn to its end; returns the run's own terminal status."""
        if script is not None:
            self.script = script
        async def noop() -> None:
            return None
        meta = await self.runner.start(
            {"user": session.owner_id}, owner_id=session.owner_id,
            session_key=turn_log_session_key(session.owner_id, session.session_id),
            on_counted=noop, on_failed_uncounted=noop)
        return await self.end_of(meta.run_id)

    async def end_of(self, run_id: str) -> str:
        async def poll() -> str:
            while True:
                meta = await self.log.meta(run_id)
                if meta.status in TERMINAL:
                    # the status hook runs after the log's finish(); let the runner task complete
                    await asyncio.gather(*list(self.runner._tasks), return_exceptions=True)
                    return meta.status
                await asyncio.sleep(0.01)
        return await asyncio.wait_for(poll(), 5.0)


@pytest.fixture
def rig(clock):
    return Rig(clock)


def test_outcome_mapping_is_total_over_the_runner_vocabulary() -> None:
    from aura_core.domain.cloud_sessions import CLOUD_SESSION_STATUSES
    from aura_core.domain.turn_runs import TERMINAL_STATUSES

    for outcome in TERMINAL_STATUSES:
        assert session_status_for_outcome(outcome) in CLOUD_SESSION_STATUSES
    assert session_status_for_outcome("nonsense") is None


@pytest.mark.asyncio
async def test_a_completed_turn_leaves_the_session_done(rig) -> None:
    session = await rig.session()
    assert await rig.status(session) == "running"
    assert await rig.turn(session) == "done"
    assert await rig.status(session) == "done"


@pytest.mark.asyncio
async def test_a_failed_turn_leaves_the_session_failed(rig) -> None:
    exploded, errored = await rig.session(), await rig.session()
    assert await rig.turn(exploded, rig.broken) == "failed"
    assert await rig.status(exploded) == "failed"
    assert await rig.turn(errored, rig.error_frame) == "failed"
    assert await rig.status(errored) == "failed"


@pytest.mark.asyncio
async def test_a_stopped_turn_leaves_the_session_stopped(rig) -> None:
    session = await rig.session()
    rig.script = rig.held
    async def noop() -> None:
        return None
    meta = await rig.runner.start(
        {"user": "alice"}, owner_id="alice", session_key=turn_log_session_key("alice", session.session_id),
        on_counted=noop, on_failed_uncounted=noop)
    while (await rig.log.meta(meta.run_id)).last_seq < 1:
        await asyncio.sleep(0.01)
    assert await rig.status(session) == "running"  # still running while the turn runs
    assert await rig.runner.stop("alice", meta.run_id) is True
    assert await rig.end_of(meta.run_id) == "stopped"
    assert await rig.status(session) == "stopped"


@pytest.mark.asyncio
async def test_a_dead_worker_ends_the_session_as_failed(rig, clock) -> None:
    session = await rig.session()
    rig.script = rig.held  # never released: the "worker" goes away mid-turn
    async def noop() -> None:
        return None
    meta = await rig.runner.start(
        {"user": "alice"}, owner_id="alice", session_key=turn_log_session_key("alice", session.session_id),
        on_counted=noop, on_failed_uncounted=noop)
    clock.advance(60)  # no heartbeat since: reconcile ends it as interrupted
    ended = await rig.runner.reconcile("alice", meta.run_id)
    assert ended.status == "interrupted"
    assert await rig.status(session) == "failed"
    rig.gate.set()


@pytest.mark.asyncio
async def test_another_turn_puts_a_finished_session_back_to_running(rig) -> None:
    session = await rig.session()
    await rig.turn(session)
    assert await rig.status(session) == "done"
    rig.script = rig.held
    async def noop() -> None:
        return None
    meta = await rig.runner.start(
        {"user": "alice"}, owner_id="alice", session_key=turn_log_session_key("alice", session.session_id),
        on_counted=noop, on_failed_uncounted=noop)
    assert await rig.status(session) == "running"
    rig.gate.set()
    assert await rig.end_of(meta.run_id) == "done"
    assert await rig.status(session) == "done"
    assert await rig.turn(session, rig.broken) == "failed"
    assert await rig.status(session) == "failed"
    assert await rig.turn(session, rig.ok) == "done"  # and from failed too
    assert await rig.status(session) == "done"


@pytest.mark.asyncio
@pytest.mark.parametrize("held_status", ["waiting_approval", "expired", "stopped"])
async def test_a_status_the_approval_flow_wrote_is_not_overwritten(rig, held_status) -> None:
    session = await rig.session()
    rig.script = rig.held

    async def noop() -> None:
        return None

    meta = await rig.runner.start(
        {"user": "alice"}, owner_id="alice", session_key=turn_log_session_key("alice", session.session_id),
        on_counted=noop, on_failed_uncounted=noop)
    # what approval_holds records while the turn is still running (WP-06)
    await rig.store.update("alice", session.session_id, at=T0, status=held_status)
    rig.gate.set()
    assert await rig.end_of(meta.run_id) == "done"
    assert await rig.status(session) == held_status


@pytest.mark.asyncio
async def test_a_turn_that_ends_holding_calls_leaves_the_session_waiting_for_approval(rig) -> None:
    session = await rig.session()
    assert await rig.turn(session, rig.needs_approval) == "waiting_approval"
    assert await rig.status(session) == "waiting_approval"  # also when holds are off and nothing else wrote it
    assert await rig.turn(session, rig.ok) == "done"  # approving is a new turn: it starts and ends as any other
    assert await rig.status(session) == "done"


@pytest.mark.asyncio
async def test_an_expired_session_is_not_revived_by_a_new_turn(rig) -> None:
    session = await rig.session(status="expired")
    assert await rig.turn(session) == "done"
    assert await rig.status(session) == "expired"


@pytest.mark.asyncio
async def test_a_turn_on_something_that_is_not_the_owners_cloud_session_touches_nothing(rig) -> None:
    mine = await rig.session("alice")
    theirs = await rig.session("bob")
    async def noop() -> None:
        return None
    # an ordinary chat session id, and bob's session id used under alice's key
    for key in ("alice:plain-chat", turn_log_session_key("alice", theirs.session_id), None):
        meta = await rig.runner.start({"user": "alice"}, owner_id="alice", session_key=key,
                                      on_counted=noop, on_failed_uncounted=noop)
        await rig.end_of(meta.run_id)
    assert await rig.status(mine) == "running"
    assert await rig.status(theirs) == "running"


@pytest.mark.asyncio
async def test_a_store_that_fails_never_fails_the_turn(clock) -> None:
    class Broken:
        async def get(self, *a, **k):
            raise RuntimeError("db down")

        async def update(self, *a, **k):
            raise RuntimeError("db down")

    rig = Rig(clock)
    rig.runner._session_status = CloudSessionTurnStatus(Broken(), clock.now)
    session = await rig.session()
    assert await rig.turn(session) == "done"


# -- through the real app ----------------------------------------------------------------------

def test_the_container_wires_the_hook_only_when_cloud_sessions_are_on(monkeypatch) -> None:
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    monkeypatch.delenv("AURA_CLOUD_SESSIONS_ENABLED", raising=False)
    assert Container(load_settings(refresh=True, validate=False)).turn_runner._session_status is None
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    wired = Container(load_settings(refresh=True, validate=False)).turn_runner._session_status
    # ``AnnouncedTurnStatus`` stands around it and tells the person when a turn ends the session.
    assert isinstance(wired._inner, CloudSessionTurnStatus)


def test_a_detached_turn_over_http_moves_the_session_and_a_new_one_moves_it_back(monkeypatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.config.settings import load_settings
    from aura_core.container import Container
    from aura_core.domain.errors import AuthenticationError
    from aura_core.domain.identifiers import UserId
    from tests.unit.test_autonomy_profile import CAPS

    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_FOLLOW_MAX_WAIT_S", "10")
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    container = Container(load_settings(refresh=True, validate=False))
    outcome = {"fail": False}

    async def scripted(turn):
        yield {"type": "token", "text": "x"}
        if outcome["fail"]:
            raise RuntimeError("boom")
        yield {"type": "done", "answer": "x"}

    monkeypatch.setattr(container.kernel, "stream", scripted)

    async def authenticator(request):
        if request.headers.get("authorization") != "Bearer alice":
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId("alice"), role="Developer", capabilities=CAPS)

    auth = {"authorization": "Bearer alice"}

    with TestClient(build_app(container, authenticator=authenticator)) as client:
        sid = client.post("/api/v3/cloud/sessions", headers=auth, json={"repo": "acme/app"}).json()["session_id"]

        def run_turn() -> tuple[str, str]:
            resp = client.post("/api/v3/chat/stream", headers=auth, json={
                "message": "hi", "use_tools": False, "session_id": sid, "detach": True})
            assert resp.status_code == 200, resp.text
            run_id = resp.headers["x-run-id"]
            status = "running"
            for _ in range(100):
                status = client.get(f"/api/v3/chat/runs/{run_id}", headers=auth).json()["status"]
                if status != "running":
                    break
                asyncio.run(asyncio.sleep(0.02))
            # the record is written right after the log's own finish(); give the runner task a beat
            for _ in range(100):
                got = client.get(f"/api/v3/cloud/sessions/{sid}", headers=auth).json()["status"]
                if got != "running":
                    break
                asyncio.run(asyncio.sleep(0.02))
            return status, got

        assert run_turn() == ("done", "done")
        # The conversation comes back with the session (2026-12-29), and nothing is running any more.
        kept = client.get(f"/api/v3/cloud/sessions/{sid}", headers=auth).json()
        assert [(e["kind"], e["text"]) for e in kept["events"]] == [("message", "hi"), ("reply", "x")]
        assert kept["run"] is None
        assert "events" not in client.get("/api/v3/cloud/sessions", headers=auth).json()["sessions"][0]
        outcome["fail"] = True
        assert run_turn() == ("failed", "failed")
        listed = client.get("/api/v3/cloud/sessions", headers=auth).json()["sessions"]
        assert [s["status"] for s in listed] == ["failed"]


def test_a_running_turn_is_named_so_another_device_can_follow_and_stop_it(monkeypatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.config.settings import load_settings
    from aura_core.container import Container
    from aura_core.domain.identifiers import UserId
    from tests.unit.test_autonomy_profile import CAPS

    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    monkeypatch.setenv("AURA_CLOUD_SESSIONS_ENABLED", "true")
    container = Container(load_settings(refresh=True, validate=False))

    async def slow(turn):
        yield {"type": "token", "text": "working"}
        await asyncio.sleep(30)
        yield {"type": "done"}

    monkeypatch.setattr(container.kernel, "stream", slow)

    async def authenticator(request):
        who = request.headers.get("authorization", "Bearer alice").removeprefix("Bearer ")
        return Principal(user_id=UserId(who), role="Developer", capabilities=CAPS)

    with TestClient(build_app(container, authenticator=authenticator)) as client:
        sid = client.post("/api/v3/cloud/sessions", json={"repo": "acme/app"}).json()["session_id"]
        assert client.get(f"/api/v3/cloud/sessions/{sid}").json()["run"] is None

        async def start():
            from types import SimpleNamespace

            async def nothing() -> None: ...

            return (await container.turn_runner.start(
                SimpleNamespace(message="go", approval_ids=()), owner_id="alice",
                session_key=turn_log_session_key("alice", sid), on_counted=nothing,
                on_failed_uncounted=nothing)).run_id

        run_id = client.portal.call(start)
        got = client.get(f"/api/v3/cloud/sessions/{sid}").json()
        assert got["run"] == {"run_id": run_id, "status": "running"}
        assert [e["text"] for e in got["events"]] == ["go"]
        assert client.get(f"/api/v3/cloud/sessions/{sid}", headers={"authorization": "Bearer mallory"}).status_code == 404
        assert client.post(f"/api/v3/chat/runs/{run_id}/stop").json()["status"] == "stopped"
        after = client.get(f"/api/v3/cloud/sessions/{sid}").json()
        assert after["run"] is None and after["events"][-1]["status"] == "stopped"
        assert after["events"][-1]["text"] == "working"
