"""Keep a cloud session's ``status`` in step with its server-run turns (audit S3).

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
* A session a turn has just moved to ``done`` or ``failed`` is announced through ``on_ended``, so a
  person who closed the app learns of it. A stop was their own doing, and a held call has its own alert.
* A turn whose session key is not a cloud session of that owner (an ordinary chat) is a no-op.
* **Never raises**: bookkeeping must not fail or delay a turn.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from ..observability.logging import get_logger

__all__ = ["CloudSessionTurnStatus", "session_status_for_outcome"]

logger = get_logger("cloud_session_turns")

_OUTCOME_TO_STATUS = {
    "done": "done", "failed": "failed", "interrupted": "failed", "stopped": "stopped",
    "waiting_approval": "waiting_approval",
}
_ANNOUNCED = ("done", "failed")
_RESTARTABLE = ("done", "failed", "stopped", "waiting_approval")


def session_status_for_outcome(outcome: str) -> str | None:
    """The cloud-session status a turn outcome maps to, or ``None`` for an unknown outcome."""
    return _OUTCOME_TO_STATUS.get(outcome)


class CloudSessionTurnStatus:
    def __init__(
        self, store: Any, clock: Callable[[], Any], *,
        on_ended: Callable[[str, str, str], Awaitable[None]] | None = None,
    ) -> None:
        self._store = store
        self._clock = clock
        #: ``(owner_id, session_id, status)``, called once a turn has ended the session.
        self._on_ended = on_ended

    @staticmethod
    def _split(owner_id: str, session_key: str | None) -> str | None:
        """The cloud session id inside a turn-log key (``turn_log_session_key``), else ``None``."""
        prefix = f"{owner_id}:"
        if not session_key or not session_key.startswith(prefix):
            return None
        return session_key[len(prefix):] or None

    async def turn_started(self, owner_id: str, session_key: str | None) -> None:
        await self._move(owner_id, session_key, lambda current: "running" if current in _RESTARTABLE else None)

    async def turn_finished(self, owner_id: str, session_key: str | None, outcome: str) -> None:
        target = session_status_for_outcome(outcome)
        if target is None:
            return
        moved = await self._move(owner_id, session_key, lambda current: target if current == "running" else None)
        if moved is None or target not in _ANNOUNCED or self._on_ended is None:
            return
        try:
            await self._on_ended(owner_id, moved, target)
        except Exception:
            logger.debug("could not announce a cloud session's end", exc_info=True)

    async def _move(
        self, owner_id: str, session_key: str | None, decide: Callable[[str], str | None],
    ) -> str | None:
        """The session's id when its status was changed, else ``None``."""
        session_id = self._split(owner_id, session_key)
        if session_id is None:
            return None
        try:
            found = await self._store.get(owner_id, session_id)
            if found is None:
                return None
            status = decide(found.status)
            if status is None:
                return None
            await self._store.update(owner_id, session_id, at=self._clock(), status=status)
            return session_id
        except Exception:
            logger.debug("could not move a cloud session's status", exc_info=True)
            return None
