"""The turns a user has in flight on *this* process, so one call can stop them all (ADR-041).

``POST /api/v3/agents/stop-all`` is the remote kill switch. It needs to find a user's running
turns, and nothing did: a turn is a coroutine inside a request handler, known to nobody but the
stack that is awaiting it. The kernel registers each top-level turn here when it starts and
removes it when it ends; :meth:`ActiveTurns.stop_user` cancels what is registered.

Cancellation is the asyncio kind, deliberately: it lands at whatever the turn is awaiting -- a
model call, a tool inside ``ToolRegistry``'s ``wait_for``, a host-routed call -- and unwinds
through the existing ``finally`` blocks, which is how a desktop call sends its ``cancel`` frame
(``HostAgentSession.call``). No new "stop" protocol runs beside the one that already works.

Scope: a turn is cancelled by the process that runs it. With a shared cache (``shared``, the same
Redis every worker uses) a stop / pause / resume / redirect is also appended to a small per-user
event list and every worker's turns of that user pick it up within ``POLL_S`` (ADR-059 update); without
one, only this process's turns are reached, and the routes say so. The response says how many turns
*this* process stopped, not how many exist elsewhere. Delegated sub-turns are not registered
separately -- they run inside their parent's task and stop with it.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import weakref
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from ..domain.instruction import Instruction

__all__ = ["ActiveTurns", "TrackedTurn", "StoppedTurn", "MAX_PAUSE_S", "MAX_REDIRECT_CHARS", "MAX_REDIRECTS"]

#: A pause that nobody resumes ends by itself, so a forgotten phone cannot hold a turn (and the
#: connection and sandbox behind it) forever. The loop then carries on and says so.
MAX_PAUSE_S = 240.0

#: How often a running turn looks for a control event another worker appended. One small Redis read per
#: running turn per interval; nothing is read when no shared cache is configured.
POLL_S = 1.0
#: Events kept per user and how long they live. A control event only matters while the turn it targets is
#: running, so a short TTL bounds how long an instruction's text sits in the cache.
_EVENT_CAP = 50
_EVENT_TTL_S = 600
MAX_REDIRECT_CHARS = 1000
MAX_REDIRECTS = 5


@dataclass(slots=True)
class TrackedTurn:
    """One registered turn. ``stopped`` is set *before* the task is cancelled, so the turn's own
    ``except CancelledError`` can tell "the kill switch" from "the client went away"."""

    user_id: str
    turn_id: str
    kind: str  # "run" | "stream"
    task: "asyncio.Task | None"
    started_at: float = field(default_factory=time.monotonic)
    stopped: bool = False
    #: The chat session this turn answers in, so a message can be meant for one session only.
    session_id: str | None = None
    #: Pause / redirect (ADR-059). Cooperative: honoured at the agent loop's checkpoints between
    #: passes, never in the middle of a tool call, so a pause cannot leave a half-applied write.
    paused: bool = False
    paused_at: float = 0.0
    redirects: list[str] = field(default_factory=list)
    resumed: "asyncio.Event" = field(default_factory=asyncio.Event)
    #: Control-event ids this turn has already applied or that predate it (so a stop pressed before the
    #: turn began never kills it). Only used with a shared cache.
    seen: set = field(default_factory=set)
    #: Ids of the instructions already queued here: a client that retries a request it got no answer to
    #: does not steer twice.
    instruction_ids: set = field(default_factory=set)
    watcher: "asyncio.Task | None" = None
    #: The helpers working for this turn right now, by the step each one is (ADR-090), and the steps the
    #: person stopped. A stop that comes before the helper starts still counts.
    parts: dict[str, "asyncio.Task"] = field(default_factory=dict)
    stopped_parts: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class StoppedTurn:
    turn_id: str
    kind: str
    running_s: float


class ActiveTurns:
    def __init__(self, shared: Any = None) -> None:
        self._by_user: dict[str, list[TrackedTurn]] = {}
        #: A ``Cache`` (``ports/storage.py``) shared by every gateway worker, or ``None`` (one process).
        self.shared = shared
        #: Tasks a stop was asked of (``stop_user`` / ``stop_task`` / a cross-worker stop). A server-run
        #: turn's runner asks :meth:`consume_stop` when it is cancelled, to tell "the kill switch"
        #: from "the process is shutting down" even when the cancel landed outside the kernel.
        self._stopped_tasks: "weakref.WeakSet[asyncio.Task]" = weakref.WeakSet()

    # -- cross-worker events (only with ``shared``) --------------------------------------------

    @staticmethod
    def _key(user_id: str) -> str:
        return f"aura:agentctl:{user_id}:v1"

    async def _publish(
        self, user_id: str, op: str, text: str = "", *, session_id: str | None = None,
        instruction_id: str | None = None,
    ) -> bool:
        """Append a control event for ``user_id``'s turns on other workers; whether it was written. Never
        raises: the local effect has already happened and a cache outage must not undo it."""
        if self.shared is None:
            return False
        event = {"id": uuid.uuid4().hex, "op": op, "text": text}
        if session_id:
            event["session"] = session_id
        if instruction_id:
            event["instruction"] = instruction_id
        # The caller applied the op to this process's turns before publishing, so those turns must not
        # apply the same event again when their watcher reads it back (AG-014: a redirect was queued twice
        # on the worker that received it). Marked before the write so the watcher can never win the race.
        local = list(self._by_user.get(user_id, ()))
        for entry in local:
            entry.seen.add(event["id"])
        try:
            await self.shared.append_capped(
                self._key(user_id), json.dumps(event).encode("utf-8"), max_len=_EVENT_CAP, ttl_s=_EVENT_TTL_S)
            return True
        except Exception:
            for entry in local:
                entry.seen.discard(event["id"])
            return False

    async def _events(self, user_id: str) -> list[dict[str, Any]]:
        try:
            raw = await self.shared.get_list(self._key(user_id))
        except Exception:
            return []
        out: list[dict[str, Any]] = []
        for item in raw:
            try:
                data = json.loads(item)
            except (ValueError, TypeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("id"), str):
                out.append(data)
        return out

    async def _watch(self, entry: "TrackedTurn") -> None:
        """Apply, in order, every control event for this turn's user that arrived after the turn began."""
        while True:
            try:
                await asyncio.sleep(POLL_S)
                for event in await self._events(entry.user_id):
                    if event["id"] in entry.seen:
                        continue
                    entry.seen.add(event["id"])
                    if event.get("session") and event["session"] != entry.session_id:
                        continue
                    self._apply(entry, str(event.get("op")), str(event.get("text") or ""),
                                str(event.get("instruction") or ""))
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - a watcher must never take the turn down
                continue

    def _apply(self, entry: "TrackedTurn", op: str, text: str, instruction_id: str = "") -> None:
        if entry.stopped or entry.task is None or entry.task.done():
            return
        if op == "stop":
            entry.stopped = True
            self._stopped_tasks.add(entry.task)
            entry.task.cancel()
        elif op == "pause" and not entry.paused:
            entry.paused, entry.paused_at = True, time.monotonic()
            entry.resumed.clear()
        elif op == "resume" and entry.paused:
            entry.paused = False
            entry.resumed.set()
        elif op == "redirect" and text:
            self._queue(entry, " ".join(text.split())[:MAX_REDIRECT_CHARS], instruction_id)
        elif op == "stop_part" and text:
            self._stop_part(entry, text)

    @staticmethod
    def _stop_part(entry: "TrackedTurn", step_id: str) -> None:
        entry.stopped_parts.add(step_id)
        task = entry.parts.get(step_id)
        if task is not None and not task.done():
            task.cancel()

    @staticmethod
    def _queue(entry: "TrackedTurn", text: str, instruction_id: str | None) -> bool:
        """Queue ``text`` on one turn (and resume it if it is paused); whether it is waiting there now."""
        if instruction_id and instruction_id in entry.instruction_ids:
            return True
        taken = len(entry.redirects) < MAX_REDIRECTS
        if taken:
            entry.redirects.append(Instruction.of(text, instruction_id))
            if instruction_id:
                entry.instruction_ids.add(instruction_id)
        if entry.paused:
            entry.paused = False
            entry.resumed.set()
        return taken

    async def _start_watching_task(self, entry: "TrackedTurn") -> None:
        # Everything already in the list predates this turn: remember it so it is never applied to it.
        for event in await self._events(entry.user_id):
            entry.seen.add(event["id"])
        await self._watch(entry)

    # -- the signalling API the routes call (local effect first, then the other workers) ---------

    async def signal(
        self, user_id: str, op: str, text: str = "", *, session_id: str | None = None,
        instruction_id: str | None = None,
    ) -> dict[str, Any]:
        """Apply ``op`` ("stop" | "pause" | "resume" | "redirect" | "stop_part") to this process's turns and
        publish it for the other workers. Returns ``{"local": <turns reached here>, "published": bool}``.
        ``session_id`` limits a redirect or a stopped part (``text`` is then its step) to the turn
        answering in that session."""
        if op == "stop":
            local = len(self.stop_user(user_id))
        elif op == "pause":
            local = self.pause_user(user_id)
        elif op == "resume":
            local = self.resume_user(user_id)
        elif op == "stop_part":
            local = self.stop_part(user_id, text, session_id=session_id)
        else:
            local = self.redirect_user(user_id, text, session_id=session_id, instruction_id=instruction_id)
        return {"local": local, "published": await self._publish(
            user_id, op, text, session_id=session_id, instruction_id=instruction_id)}

    @contextmanager
    def track(
        self, user_id: str, turn_id: str, *, kind: str, session_id: str | None = None,
    ) -> Iterator[TrackedTurn]:
        entry = TrackedTurn(user_id=user_id, turn_id=turn_id, kind=kind, task=asyncio.current_task(),
                            session_id=session_id)
        self._by_user.setdefault(user_id, []).append(entry)
        if self.shared is not None and entry.task is not None:
            # The cursor read and the poller run as their own task, so a slow cache never delays the turn.
            entry.watcher = asyncio.ensure_future(self._start_watching_task(entry))
        try:
            yield entry
        finally:
            if entry.watcher is not None:
                entry.watcher.cancel()
            turns = self._by_user.get(user_id)
            if turns is not None:
                try:
                    turns.remove(entry)
                except ValueError:  # pragma: no cover - removed twice
                    pass
                if not turns:
                    self._by_user.pop(user_id, None)

    def count(self, user_id: str) -> int:
        return len(self._by_user.get(user_id, ()))

    def stop_user(self, user_id: str) -> list[StoppedTurn]:
        """Cancel every turn ``user_id`` has in flight here; the list of what was cancelled.

        Idempotent: a turn already marked stopped is not counted or cancelled twice, so a second
        call (a double tap) finds nothing and returns ``[]``."""
        stopped: list[StoppedTurn] = []
        now = time.monotonic()
        for entry in list(self._by_user.get(user_id, ())):
            if entry.stopped or entry.task is None or entry.task.done():
                continue
            entry.stopped = True
            self._stopped_tasks.add(entry.task)
            entry.task.cancel()
            stopped.append(StoppedTurn(entry.turn_id, entry.kind, round(now - entry.started_at, 3)))
        return stopped

    def stop_task(self, user_id: str, task: "asyncio.Task") -> bool:
        """Cancel the turn tracked on exactly ``task`` (a server-run turn's runner task); whether one was.

        Idempotent, as :meth:`stop_user`: a turn already marked stopped, or finished, is not touched
        again. Another user's turn is never matched."""
        for entry in list(self._by_user.get(user_id, ())):
            if entry.task is not task or entry.stopped or task.done():
                continue
            entry.stopped = True
            self._stopped_tasks.add(task)
            task.cancel()
            return True
        return False

    def is_tracked(self, user_id: str, task: "asyncio.Task") -> bool:
        return any(e.task is task for e in self._by_user.get(user_id, ()))

    def mark_stopped(self, task: "asyncio.Task") -> None:
        self._stopped_tasks.add(task)

    def consume_stop(self, task: "asyncio.Task") -> bool:
        """Whether a stop was asked of ``task``; forgets it, so the answer is given once."""
        if task in self._stopped_tasks:
            self._stopped_tasks.discard(task)
            return True
        return False

    # -- one part of a divided task (ADR-090) -------------------------------------------------

    def stop_part(self, user_id: str, step_id: str, *, session_id: str | None = None) -> int:
        """Stop one helper of ``user_id``'s running turn and leave the others working; how many turns
        were told. Told twice, it is still one stop."""
        n = 0
        for entry in self._live(user_id):
            if session_id is None or entry.session_id == session_id:
                self._stop_part(entry, step_id)
                n += 1
        return n

    @contextmanager
    def part(self, user_id: str, turn_id: str, step_id: str, task: "asyncio.Task") -> Iterator[None]:
        """Make ``task`` the one a stop of ``step_id`` cancels, while the block runs."""
        entry = self.entry_for(user_id, turn_id)
        if entry is None:
            yield
            return
        entry.parts[step_id] = task
        if step_id in entry.stopped_parts:
            task.cancel()
        try:
            yield
        finally:
            entry.parts.pop(step_id, None)

    def part_stopped(self, user_id: str, turn_id: str, step_id: str) -> bool:
        """Whether the person stopped this part."""
        entry = self.entry_for(user_id, turn_id)
        return entry is not None and step_id in entry.stopped_parts

    # -- pause / resume / redirect (ADR-059) ------------------------------------------------

    def _live(self, user_id: str) -> list[TrackedTurn]:
        return [e for e in self._by_user.get(user_id, ()) if not e.stopped and e.task is not None and not e.task.done()]

    def pause_user(self, user_id: str) -> int:
        """Ask every running turn of ``user_id`` to hold at its next checkpoint; how many were asked.
        Idempotent: an already-paused turn is not counted again."""
        n = 0
        for entry in self._live(user_id):
            if not entry.paused:
                entry.paused, entry.paused_at = True, time.monotonic()
                entry.resumed.clear()
                n += 1
        return n

    def resume_user(self, user_id: str) -> int:
        n = 0
        for entry in self._live(user_id):
            if entry.paused:
                entry.paused = False
                entry.resumed.set()
                n += 1
        return n

    def redirect_user(
        self, user_id: str, instruction: str, *, session_id: str | None = None,
        instruction_id: str | None = None,
    ) -> int:
        """Queue ``instruction`` for every running turn of ``user_id`` (also resumes a paused one: a
        redirect is an answer to "what now?"). At the next checkpoint the loop replans with it as the
        person's own instruction. With ``session_id`` only the turn answering in that session takes it.
        Bounded: at most :data:`MAX_REDIRECTS` waiting per turn."""
        text = " ".join(str(instruction).split())[:MAX_REDIRECT_CHARS]
        if not text:
            return 0
        n = 0
        for entry in self._live(user_id):
            if session_id is not None and entry.session_id != session_id:
                continue
            if self._queue(entry, text, instruction_id):
                n += 1
        return n

    def entry_for(self, user_id: str, turn_id: str) -> "TrackedTurn | None":
        for entry in self._by_user.get(user_id, ()):
            if entry.turn_id == turn_id:
                return entry
        return None

    def waiting(self, user_id: str, turn_id: str) -> bool:
        """Whether an instruction is waiting for this turn. Does not hold and does not drain."""
        entry = self.entry_for(user_id, turn_id)
        return entry is not None and bool(entry.redirects)

    @staticmethod
    async def _wait_resumed(entry: "TrackedTurn", wake: "asyncio.Event | None") -> bool:
        """Wait for a resume, a redirect, ``wake`` (a cancel of the run) or :data:`MAX_PAUSE_S`; false when
        the time ran out."""
        waits = [asyncio.ensure_future(entry.resumed.wait())]
        if wake is not None:
            waits.append(asyncio.ensure_future(wake.wait()))
        try:
            done, _ = await asyncio.wait(waits, timeout=MAX_PAUSE_S, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for w in waits:
                w.cancel()
        return bool(done)

    async def hold(self, user_id: str, turn_id: str, wake: "asyncio.Event | None" = None) -> bool:
        """Wait while the turn is paused; true when an instruction is waiting for it (the caller then
        stops what it is doing and lets the loop pick the instruction up). Does not drain."""
        entry = self.entry_for(user_id, turn_id)
        if entry is None:
            return False
        if entry.paused and not await self._wait_resumed(entry, wake) and entry.paused:
            entry.paused = False
            entry.resumed.set()
        return bool(entry.redirects)

    async def checkpoint(
        self, user_id: str, turn_id: str, wake: "asyncio.Event | None" = None,
    ) -> tuple[list[str], str | None]:
        """Called by the agent loop between passes. Holds while the turn is paused (at most
        :data:`MAX_PAUSE_S`), then returns ``(redirects, note)``: the instructions queued for this turn
        (drained) and, if a pause timed out, a sentence saying so. A turn nobody controls returns
        ``([], None)`` at once."""
        entry = self.entry_for(user_id, turn_id)
        if entry is None:
            return [], None
        note: str | None = None
        if entry.paused:
            if not await self._wait_resumed(entry, wake):
                entry.paused = False
                entry.resumed.set()
                note = f"The pause lasted {int(MAX_PAUSE_S // 60)} minutes with no answer, so the run carried on."
        taken, entry.redirects = entry.redirects, []
        return taken, note
