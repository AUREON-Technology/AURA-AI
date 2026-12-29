"""Tell a person that a cloud session's turn has ended (docs/plans/phone-alerts_plan.md, fix 8).

A cloud turn runs on after the app is closed, so nobody may be there to see it finish.
:class:`AnnouncedTurnStatus` stands around the ``CloudSessionTurnStatus`` that ``TurnRunner`` calls and
adds one thing: when a turn's end has moved a session to ``done`` or ``failed``, ``on_ended`` is told.
A stop was the person's own doing, and a held call has its own alert, so neither is announced. Every
other hook goes to the inner object untouched.

**Never raises**: an alert must not fail or delay a turn's clean-up.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..observability.logging import get_logger

__all__ = ["AnnouncedTurnStatus"]

logger = get_logger("cloud_session_alerts")

_ANNOUNCED = ("done", "failed")


class AnnouncedTurnStatus:
    def __init__(
        self, inner: Any, store: Any, on_ended: Callable[[str, str, str], Awaitable[None]],
    ) -> None:
        self._inner = inner
        self._store = store
        #: ``(owner_id, session_id, status)``, called once per turn that ends a session.
        self._on_ended = on_ended

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def turn_finished(self, owner_id: str, session_key: str | None, outcome: str, **fields: Any) -> None:
        prefix = f"{owner_id}:"  # ``domain.cloud_sessions.turn_log_session_key``
        session_id = session_key[len(prefix):] if session_key and session_key.startswith(prefix) else ""
        before = await self._status(owner_id, session_id)
        await self._inner.turn_finished(owner_id, session_key, outcome, **fields)
        if before != "running":
            return  # an ordinary chat, or a session something else had already ended
        after = await self._status(owner_id, session_id)
        if after not in _ANNOUNCED:
            return
        try:
            await self._on_ended(owner_id, session_id, after)
        except Exception:
            logger.debug("could not announce a cloud session's end", exc_info=True)

    async def _status(self, owner_id: str, session_id: str) -> str | None:
        if not session_id:
            return None
        try:
            found = await self._store.get(owner_id, session_id)
        except Exception:
            logger.debug("could not read a cloud session's status", exc_info=True)
            return None
        return found.status if found is not None else None
