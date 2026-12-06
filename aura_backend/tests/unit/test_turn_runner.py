"""TurnRunner: a turn the server holds (ADR-072 WP-02).

The stream is the thing under test, so the tests own it: an async generator that registers with
``ActiveTurns`` the way ``AIKernel.stream`` does (and ends with ``turn_stopped`` when stopped), which
is the only part of the kernel the runner depends on.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.adapters.cache_turn_run_log import CacheTurnRunLog
from aura_core.config.settings import ServerRunTurnSettings
from aura_core.execution.cancellation import RunCancellation
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.kernel.turn_runner import TurnInProgress, TurnRunner
from aura_core.llm.cache import InMemoryCache

TERMINAL = ("done", "failed", "stopped", "interrupted", "waiting_approval")


class Harness:
    def __init__(self, clock, **settings):
        self.cache = InMemoryCache(max_entries=10_000)
        self.log = CacheTurnRunLog(self.cache, clock=clock.now)
        self.active = ActiveTurns()
        self.cancel = RunCancellation(self.cache, poll_interval_s=0.05)
        self.settings = ServerRunTurnSettings(enabled=True, heartbeat_s=1, stale_after_s=3, **settings)
        self.release = asyncio.Event()
        self.counted = 0
        self.given_back = 0
        self.runner = TurnRunner(self.stream, self.log, self.active, self.cancel, self.settings, clock=clock.now)
        self.script = self.default_script

    async def default_script(self, turn):
        yield {"type": "token", "text": "a"}
        yield {"type": "token", "text": "b"}
        await self.release.wait()
        yield {"type": "done", "answer": "ab"}

    async def stream(self, turn):
        user = turn["user"]
        with self.active.track(user, "t", kind="stream") as entry:
            try:
                async for frame in self.script(turn):
                    yield frame
            except asyncio.CancelledError:
                if not entry.stopped:
                    raise
                asyncio.current_task().uncancel()
                yield {"type": "error", "error": "turn_stopped", "message": "stopped"}

    async def on_counted(self):
        self.counted += 1

    async def on_failed(self):
        self.given_back += 1

    async def start(self, user="alice", session="s1"):
        return await self.runner.start(
            {"user": user}, owner_id=user, session_key=session,
            on_counted=self.on_counted, on_failed_uncounted=self.on_failed)

    async def wait_terminal(self, run_id, timeout=5.0):
        async def poll():
            while True:
                meta = await self.log.meta(run_id)
                if meta.status in TERMINAL:
                    return meta
                await asyncio.sleep(0.01)
        return await asyncio.wait_for(poll(), timeout)

    async def wait_frames(self, run_id, n, timeout=5.0):
        async def poll():
            while (await self.log.meta(run_id)).last_seq < n:
                await asyncio.sleep(0.01)
        await asyncio.wait_for(poll(), timeout)


@pytest.fixture
def h(clock):
    return Harness(clock)


@pytest.mark.asyncio
async def test_run_completes_with_no_follower_attached(h):
    meta = await h.start()
    h.release.set()
    end = await h.wait_terminal(meta.run_id)
    _, frames, gap = await h.log.read(meta.run_id)
    assert end.status == "done" and gap is False
    assert [f.type for f in frames] == ["token", "token", "done"]
    assert [f.seq for f in frames] == [1, 2, 3]


@pytest.mark.asyncio
async def test_second_start_for_same_session_is_refused(h):
    first = await h.start()
    with pytest.raises(TurnInProgress) as err:
        await h.start()
    assert err.value.run_id == first.run_id
    assert (await h.log.meta(first.run_id)).status == "running"
    other = await h.start(session="s2")  # a different session is independent
    h.release.set()
    await h.wait_terminal(first.run_id)
    await h.wait_terminal(other.run_id)
    again = await h.start()
    assert again.run_id != first.run_id
    await h.wait_terminal(again.run_id)


@pytest.mark.asyncio
async def test_stop_ends_the_run_with_status_stopped_and_is_idempotent(h):
    meta = await h.start()
    await h.wait_frames(meta.run_id, 2)
    assert await h.runner.stop("alice", meta.run_id) is True
    end = await h.wait_terminal(meta.run_id)
    assert end.status == "stopped"
    _, frames, _ = await h.log.read(meta.run_id)
    assert frames[-1].type == "error" and frames[-1].data["error"] == "turn_stopped"
    assert await h.runner.stop("alice", meta.run_id) is False
    assert (await h.log.meta(meta.run_id)).status == "stopped"
    # the session is free again
    h.release.set()
    nxt = await h.start()
    await h.wait_terminal(nxt.run_id)


@pytest.mark.asyncio
async def test_stop_is_owner_scoped(h):
    meta = await h.start()
    await h.wait_frames(meta.run_id, 2)
    assert await h.runner.stop("mallory", meta.run_id) is False
    await asyncio.sleep(0.4)
    assert (await h.log.meta(meta.run_id)).status == "running"
    h.release.set()
    assert (await h.wait_terminal(meta.run_id)).status == "done"


@pytest.mark.asyncio
async def test_done_with_needs_confirmation_is_waiting_approval_and_frees_the_session(h):
    async def script(turn):
        yield {"type": "done", "answer": "hold", "needs_confirmation": True}
    h.script = script
    meta = await h.start()
    assert (await h.wait_terminal(meta.run_id)).status == "waiting_approval"
    nxt = await h.start()  # the session is free: resuming is a new request
    await h.wait_terminal(nxt.run_id)


@pytest.mark.asyncio
async def test_stream_exception_marks_failed_with_class_name_only(h):
    async def script(turn):
        yield {"type": "token", "text": "x"}
        raise RuntimeError("secret-password-in-message")
    h.script = script
    meta = await h.start()
    assert (await h.wait_terminal(meta.run_id)).status == "failed"
    _, frames, _ = await h.log.read(meta.run_id)
    assert frames[-1].data["error"] == "internal_error"
    assert frames[-1].data["message"] == "RuntimeError"
    assert "secret-password" not in repr([f.data for f in frames])


@pytest.mark.asyncio
async def test_max_run_s_ends_a_runaway_stream(clock):
    h = Harness(clock, max_run_s=1)

    async def script(turn):
        yield {"type": "token", "text": "x"}
        await asyncio.sleep(60)
        yield {"type": "done"}
    h.script = script
    meta = await h.start()
    end = await h.wait_terminal(meta.run_id)
    assert end.status == "failed"
    _, frames, _ = await h.log.read(meta.run_id)
    assert frames[-1].data["error"] == "run_timeout"


@pytest.mark.asyncio
async def test_stale_run_is_reported_interrupted(h, clock):
    """A worker that died leaves a running record and a claim; reconcile ends it and frees the session."""
    await h.log.claim_session("s1", "ghost", ttl_s=600)
    await h.log.open("ghost", "alice", "s1")
    await h.log.append("ghost", "token", {"text": "x"})
    assert (await h.runner.reconcile("alice", "ghost")).status == "running"  # fresh heartbeat
    clock.advance(h.settings.stale_after_s + 1)
    meta = await h.runner.reconcile("alice", "ghost")
    assert meta.status == "interrupted"
    _, frames, _ = await h.log.read("ghost")
    assert frames[-1].data["error"] == "run_interrupted"
    assert await h.runner.reconcile("mallory", "ghost") is None
    assert await h.log.claim_session("s1", "next", ttl_s=60) is True


@pytest.mark.asyncio
async def test_start_reconciles_a_dead_holder_instead_of_refusing(h, clock):
    await h.log.claim_session("s1", "ghost", ttl_s=600)
    await h.log.open("ghost", "alice", "s1")
    clock.advance(h.settings.stale_after_s + 1)
    meta = await h.start()
    h.release.set()
    assert (await h.wait_terminal(meta.run_id)).status == "done"
    assert (await h.log.meta("ghost")).status == "interrupted"


@pytest.mark.asyncio
async def test_message_counted_once_on_first_token_and_given_back_when_failing_before_it(h):
    meta = await h.start()
    h.release.set()
    await h.wait_terminal(meta.run_id)
    assert (h.counted, h.given_back) == (1, 0)

    async def fails_first(turn):
        raise RuntimeError("boom")
        yield  # pragma: no cover
    h.script = fails_first
    meta = await h.start()
    assert (await h.wait_terminal(meta.run_id)).status == "failed"
    await asyncio.sleep(0.05)
    assert (h.counted, h.given_back) == (1, 1)
