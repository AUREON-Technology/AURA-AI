"""Keep a cloud session's ``status`` and conversation in step with its server-run turns (audit S3).

A session is created ``running`` and, before this module, nothing moved it to ``done`` or ``failed``
when a turn ended, so every finished Engineer session read "Running" forever. ``TurnRunner`` is the
one place a turn's terminal outcome is known (``kernel/turn_runner.py``); it calls these two hooks.

Rules:

* **A turn starting** puts a ``done`` / ``failed`` / ``stopped`` / ``waiting_approval`` session back to
  ``running`` (approving a held call is a new turn; with holds on, ``approval_holds`` has already done so). ``expired``
  stays (its workspace is gone; the approval flow already says so) and ``running`` is left alone.
* **A turn ending** moves a session that is still ``running`` to the turn's outcome: ``done``,
  ``failed`` (``interrupted`` is a failure the person did not cause), ``stopped``, or
  ``waiting_approval`` for a turn that ended holding calls for approval. Any other status is left
  as it is -- ``waiting_approval``, ``expired`` and ``stopped`` are written by ``approval_holds``
  and must not be overwritten by the turn's own end.
* **The conversation** (2026-12-29): a turn starting stores the person's message, a turn closing stores the
  reply read back from the run's own log (``domain/cloud_transcript.py``). Approving a held call is not
  something the person said, so that turn stores a reply only.
* A turn whose session key is not a cloud session of that owner (an ordinary chat) is a no-op.
* **Never raises**: bookkeeping must not fail or delay a turn.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Callable

from ..domain.cloud_transcript import message_entry, put_entry, reply_entry
from ..observability.logging import get_logger
from ..safety.guards import redact_secrets

__all__ = ["CloudSessionTurnStatus", "session_status_for_outcome"]

logger = get_logger("cloud_session_turns")

_OUTCOME_TO_STATUS = {
    "done": "done", "failed": "failed", "interrupted": "failed", "stopped": "stopped",
    "waiting_approval": "waiting_approval",
}
_RESTARTABLE = ("done", "failed", "stopped", "waiting_approval")


def session_status_for_outcome(outcome: str) -> str | None:
    """The cloud-session status a turn outcome maps to, or ``None`` for an unknown outcome."""
    return _OUTCOME_TO_STATUS.get(outcome)


class CloudSessionTurnStatus:
    def __init__(self, store: Any, clock: Callable[[], Any], runs: Any = None) -> None:
        self._store = store
        self._clock = clock
        #: The ``TurnRunLog`` a finished run is read back from; without it no conversation is kept.
        self._runs = runs

    @staticmethod
    def _split(owner_id: str, session_key: str | None) -> str | None:
        """The cloud session id inside a turn-log key (``turn_log_session_key``), else ``None``."""
        prefix = f"{owner_id}:"
        if not session_key or not session_key.startswith(prefix):
            return None
        return session_key[len(prefix):] or None

    async def turn_started(
        self, owner_id: str, session_key: str | None, *, run_id: str | None = None, turn: Any = None,
    ) -> None:
        await self._move(owner_id, session_key, lambda current: "running" if current in _RESTARTABLE else None)
        # As the session's history keeps it: a key pasted into a message is not stored for 30 days.
        text = redact_secrets(str(getattr(turn, "message", "") or ""))[0]
        if run_id and self._runs is not None and text.strip() and not getattr(turn, "approval_ids", None):
            await self._keep(owner_id, session_key, message_entry(run_id, text, self._clock()))

    async def turn_closing(
        self, owner_id: str, session_key: str | None, *, run_id: str, outcome: str,
    ) -> None:
        """The run is about to end: store what it answered while its frames are all there."""
        session_id = self._split(owner_id, session_key)
        if session_id is None or self._runs is None:
            return
        try:
            if await self._store.get(owner_id, session_id) is None:
                return  # an ordinary chat run on the server: it has its own store
            frames: list[tuple[str, Mapping[str, Any]]] = []
            after, partial, meta = 0, False, None
            while True:
                meta, page, gap = await self._runs.read(run_id, after=after, limit=1000)
                partial = partial or gap
                if not page:
                    break
                frames.extend((f.type, f.data) for f in page)
                after = page[-1].seq
            entry = reply_entry(
                run_id, frames, status=outcome, started_at=meta.created_at, ended_at=self._clock(),
                partial=partial)
            if entry.get("steered"):
                entry["steered"] = [redact_secrets(text)[0] for text in entry["steered"]]
            await self._keep(owner_id, session_key, entry)
        except Exception:
            logger.warning("a cloud session's reply could not be stored", extra={"run_id": run_id}, exc_info=True)

    async def turn_finished(self, owner_id: str, session_key: str | None, outcome: str) -> None:
        target = session_status_for_outcome(outcome)
        if target is None:
            return
        await self._move(owner_id, session_key, lambda current: target if current == "running" else None)

    async def _keep(self, owner_id: str, session_key: str | None, entry: Mapping[str, Any]) -> None:
        session_id = self._split(owner_id, session_key)
        if session_id is None:
            return
        try:
            await self._store.edit_payload(
                owner_id, session_id, lambda p: replace(p, events=put_entry(p.events, entry)), at=self._clock())
        except Exception:
            logger.warning("a cloud session's conversation could not be stored",
                           extra={"session_id": session_id}, exc_info=True)

    async def _move(self, owner_id: str, session_key: str | None, decide: Callable[[str], str | None]) -> None:
        session_id = self._split(owner_id, session_key)
        if session_id is None:
            return
        try:
            found = await self._store.get(owner_id, session_id)
            if found is None:
                return
            status = decide(found.status)
            if status is not None:
                await self._store.update(owner_id, session_id, at=self._clock(), status=status)
        except Exception:
            logger.debug("could not move a cloud session's status", exc_info=True)
