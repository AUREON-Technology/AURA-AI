"""A cloud session keeps its conversation (docs/plans/code-sessions-one-screen_plan.md).

Before this, reopening a cloud session showed nothing: no message, answer or step was ever written. Three
levels: the pure fold, the real ``TurnRunner`` over the in-memory store, and the ASGI route.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from aura_core.adapters.cache_turn_run_log import CacheTurnRunLog
from aura_core.adapters.cloud_sessions import InMemoryCloudSessionStore
from aura_core.config.settings import ServerRunTurnSettings
from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload, turn_log_session_key
from aura_core.domain.cloud_transcript import message_entry, put_entry, reply_entry, trim_entries
from aura_core.execution.cancellation import RunCancellation
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.kernel.turn_runner import TurnRunner
from aura_core.llm.cache import InMemoryCache
from aura_core.tools.cloud_session_turns import CloudSessionTurnStatus

T0 = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)

#: A token in the shape the redactor knows, joined here so that no whole one is written in the repository.
_TOKEN = "ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ0aB3dE5gH7"[:36]


def _reply(frames, **over):
    return reply_entry("r1", frames, **{"status": "done", "started_at": T0, "ended_at": T0, **over})


class TestFold:
    def test_tokens_join_and_a_revision_replaces_them(self) -> None:
        entry = _reply([("token", {"text": "Hel"}), ("token", {"text": "lo"}), ("revision", {"text": "Hello."})])
        assert entry["text"] == "Hello." and entry["kind"] == "reply" and entry["status"] == "done"

    def test_an_answer_withheld_after_it_streamed_does_not_come_back(self) -> None:
        entry = _reply([("token", {"text": "secret"}), ("error", {"post_hoc": True, "message": "withheld"})])
        assert entry["text"] == "" and entry["withheld"] is True and "error" not in entry

    def test_an_error_is_kept_beside_the_text(self) -> None:
        entry = _reply([("token", {"text": "Half"}), ("error", {"error": "turn_stopped", "message": "Stopped."})])
        assert (entry["text"], entry["error"], entry["error_kind"]) == ("Half", "Stopped.", "turn_stopped")

    def test_one_row_per_step_and_the_end_keeps_what_the_start_named(self) -> None:
        entry = _reply([
            ("step", {"type": "step", "step_id": "s1", "status": "running", "tool": "run_command", "command": "npm test"}),
            ("step", {"type": "step", "step_id": "s1", "status": "succeeded", "tool": "run_command", "command": None,
                      "blocks": [{"type": "test", "passed": 12, "failed": 0}]}),
        ])
        assert len(entry["steps"]) == 1
        step = entry["steps"][0]
        assert step["status"] == "succeeded" and step["command"] == "npm test" and step["blocks"][0]["passed"] == 12
        assert "type" not in step

    def test_steering_the_context_and_a_missing_beginning_are_kept(self) -> None:
        entry = _reply([
            ("redirected", {"instructions": ["use a cursor"], "ids": ["i1"]}),
            ("done", {"context": {"used": 10, "budget": 100}, "turn_id": "t1"}),
        ], partial=True)
        assert entry["steered"] == ["use a cursor"] and entry["context"]["budget"] == 100
        assert entry["turn_id"] == "t1" and entry["partial"] is True


class TestBounds:
    def test_the_same_run_closed_twice_leaves_one_reply(self) -> None:
        once = put_entry((), _reply([("token", {"text": "a"})], status="interrupted"))
        twice = put_entry(once, _reply([("token", {"text": "ab"})]))
        assert [e["text"] for e in twice] == ["ab"] and twice[0]["status"] == "done"

    def test_old_step_output_goes_before_old_messages(self) -> None:
        big = {"step_id": "s", "tool": "run_command", "status": "succeeded", "blocks": [{"stdout": "x" * 5000}]}
        entries = [message_entry("r0", "first", T0), {"id": "r0:reply", "kind": "reply", "text": "ok", "steps": [big]},
                   message_entry("r1", "second", T0)]
        kept = trim_entries(entries, max_chars=2000)
        assert [e["id"] for e in kept] == ["r0:message", "r0:reply", "r1:message"]
        assert "blocks" not in kept[1]["steps"][0] and kept[1]["steps"][0]["tool"] == "run_command"
        assert not any(e.get("trimmed") for e in kept)

    def test_then_the_oldest_go_and_the_first_kept_says_so(self) -> None:
        entries = [message_entry(f"r{i}", "y" * 300, T0) for i in range(10)]
        kept = trim_entries(entries, max_chars=1500)
        assert kept[-1]["id"] == "r9:message" and 1 <= len(kept) < 10 and kept[0]["trimmed"] is True
        again = put_entry(kept, message_entry("r10", "z", T0))
        assert again[0].get("trimmed") is True  # still true after the next message

    def test_one_very_long_turn_alone_fits(self) -> None:
        steps = [("step", {"step_id": f"s{i}", "tool": "run_command", "status": "succeeded",
                           "blocks": [{"stdout": "x" * 4000}]}) for i in range(150)]
        kept = put_entry((), _reply(steps))
        assert len(json.dumps(kept[0])) <= 400_000 and len(kept[0]["steps"]) == 150
        assert "blocks" in kept[0]["steps"][-1] and "blocks" not in kept[0]["steps"][0]

    def test_nul_characters_are_dropped(self) -> None:
        kept = put_entry((), _reply([("step", {"step_id": "s", "blocks": [{"stdout": "a\x00b"}]})]))
        assert "\\u0000" not in json.dumps(kept[0]) and kept[0]["steps"][0]["blocks"][0]["stdout"] == "ab"


async def test_two_editors_of_one_payload_keep_both_parts() -> None:
    """The copy's progress and a message sent in the same moment (the page starts both at once)."""
    from dataclasses import replace

    store = InMemoryCloudSessionStore()
    await store.create_or_get(CloudSession("s1", "alice", "o/n", "running", T0, T0, T0))
    await asyncio.gather(
        store.edit_payload("alice", "s1", lambda p: replace(p, clone={"state": "cloning"}), at=T0),
        store.edit_payload("alice", "s1", lambda p: replace(p, events=put_entry(p.events, message_entry("r", "hi", T0))), at=T0),
    )
    payload = (await store.get("alice", "s1")).payload
    assert payload.clone == {"state": "cloning"} and payload.events[0]["text"] == "hi"
    assert await store.edit_payload("mallory", "s1", lambda p: CloudSessionPayload(), at=T0) is None


class Rig:
    def __init__(self, clock) -> None:
        self.clock = clock
        self.store = InMemoryCloudSessionStore()
        cache = InMemoryCache(max_entries=10_000)
        self.log = CacheTurnRunLog(cache, clock=clock.now)
        self.script = None
        self.runner = TurnRunner(
            lambda turn: self.script(turn), self.log, ActiveTurns(), RunCancellation(cache, poll_interval_s=0.05),
            ServerRunTurnSettings(enabled=True, heartbeat_s=1, stale_after_s=3), clock=clock.now,
            session_status=CloudSessionTurnStatus(self.store, clock.now, runs=self.log))

    async def session(self) -> str:
        now = self.clock.now()
        await self.store.create_or_get(CloudSession("s1", "alice", "o/n", "running", now, now, now))
        return turn_log_session_key("alice", "s1")

    async def turn(self, key, message, **over):
        async def nothing() -> None: ...

        meta = await self.runner.start(
            SimpleNamespace(**{"message": message, "approval_ids": (), **over}),
            owner_id="alice", session_key=key, on_counted=nothing, on_failed_uncounted=nothing)
        return meta.run_id

    async def finish(self) -> None:
        for task in list(self.runner._tasks):
            await asyncio.wait({task})

    async def events(self):
        return (await self.store.get("alice", "s1")).payload.events


@pytest.fixture
def rig(clock) -> Rig:
    return Rig(clock)


async def test_a_turn_stores_the_message_at_once_and_the_reply_when_it_ends(rig) -> None:
    gate = asyncio.Event()

    async def script(turn):
        yield {"type": "step", "step_id": "s1", "status": "running", "tool": "edit_file", "path": "a.js"}
        await gate.wait()
        yield {"type": "step", "step_id": "s1", "status": "succeeded", "tool": "edit_file", "path": "a.js", "added": 9}
        yield {"type": "token", "text": "Done."}
        yield {"type": "done"}

    rig.script = script
    key = await rig.session()
    run_id = await rig.turn(key, "Add pagination")
    assert [(e["kind"], e["text"]) for e in await rig.events()] == [("message", "Add pagination")]
    gate.set()
    await rig.finish()
    message, reply = await rig.events()
    assert reply["run_id"] == message["run_id"] == run_id
    assert reply["text"] == "Done." and reply["steps"][0]["added"] == 9 and reply["status"] == "done"


async def test_approving_a_held_call_is_not_written_as_the_persons_words(rig) -> None:
    async def script(turn):
        yield {"type": "token", "text": "Pushed."}
        yield {"type": "done"}

    rig.script = script
    await rig.turn(await rig.session(), "approve", approval_ids=("a1",))
    await rig.finish()
    assert [e["kind"] for e in await rig.events()] == ["reply"]


async def test_a_key_pasted_into_a_message_is_not_stored(rig) -> None:
    async def script(turn):
        yield {"type": "done"}

    rig.script = script
    await rig.turn(await rig.session(), f"use {_TOKEN} to push")
    await rig.finish()
    assert _TOKEN not in json.dumps([dict(e) for e in await rig.events()])


async def test_a_worker_that_died_still_leaves_what_it_had_said(rig, clock) -> None:
    async def script(turn):
        yield {"type": "token", "text": "Half of it"}
        await asyncio.Event().wait()

    rig.script = script
    run_id = await rig.turn(await rig.session(), "Go")
    await asyncio.sleep(0.05)
    meta = await rig.log.meta(run_id)
    stale = SimpleNamespace(**{k: getattr(meta, k) for k in (
        "run_id", "owner_id", "session_key", "status", "created_at")},
        updated_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    await rig.runner._reconcile_meta(stale)
    reply = (await rig.events())[-1]
    assert reply["kind"] == "reply" and reply["text"] == "Half of it" and reply["status"] == "interrupted"
    for task in list(rig.runner._tasks):
        task.cancel()


async def test_a_store_that_cannot_write_never_fails_the_turn(rig) -> None:
    async def script(turn):
        yield {"type": "token", "text": "ok"}
        yield {"type": "done"}

    async def broken(*a, **k):
        raise RuntimeError("db down")

    rig.script = script
    key = await rig.session()
    rig.store.edit_payload = broken
    run_id = await rig.turn(key, "Go")
    await rig.finish()
    assert (await rig.log.meta(run_id)).status == "done"


class TestStoppedEarly:
    """A turn that gave up on its plan ends as ``done``; the session must not read as finished."""

    @staticmethod
    def _session(*entries, status: str = "done") -> CloudSession:
        payload = CloudSessionPayload(events=tuple(entries))
        return CloudSession("s1", "u1", "o/r", status, T0, T0, T0, payload=payload)

    def test_the_done_frame_s_word_is_kept_with_the_reply(self) -> None:
        assert _reply([("done", {"stopped_early": "withheld"})])["stopped_early"] == "withheld"
        assert "stopped_early" not in _reply([("done", {"stopped_early": None})])

    def test_when_the_allowance_comes_back_is_kept_too(self) -> None:
        at = "2026-12-30T00:00:00+00:00"
        frame = {"error": "user_quota_exhausted", "message": "spent", "details": {"reset_at": at}}
        spent = _reply([("error", frame)])
        assert (spent["stopped_early"], spent["allowance_resets_at"], spent["error"]) == ("allowance", at, "spent")
        other = _reply([("error", {"error": "all_providers_failed", "message": "down"})])
        assert "stopped_early" not in other and "allowance_resets_at" not in other
        # The run failed, and the session says why in the word an app has a card for.
        shown = self._session(spent, status="failed").as_dict()
        assert (shown["status"], shown["stopped_early"]) == ("failed", "allowance")
        assert self._session(other, status="failed").as_dict()["stopped_early"] is None

    def test_the_session_says_it_beside_a_status_older_apps_know(self) -> None:
        early = _reply([("done", {"stopped_early": "limit"})])
        shown = self._session(message_entry("r1", "go", T0), early).as_dict()
        assert (shown["status"], shown["stopped_early"]) == ("done", "limit")

    def test_only_the_newest_reply_of_a_session_at_rest_counts(self) -> None:
        early = _reply([("done", {"stopped_early": "limit"})])
        fine = {**_reply([("done", {})]), "id": "r2:reply"}
        assert self._session(early, fine).as_dict()["stopped_early"] is None
        assert self._session(early, message_entry("r2", "more", T0)).as_dict()["stopped_early"] is None
        assert self._session(early, status="running").as_dict()["stopped_early"] is None
        assert self._session().as_dict()["stopped_early"] is None
