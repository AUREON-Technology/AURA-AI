"""Where an approval hold is recorded (ADR-072 decision 3, WP-06): logic over the ``Cache`` port.

Beside :mod:`~aura_core.execution.confirmations`, not an adapter. The confirmation record is what
decides whether a call may run; this record is what the *wait* looks like around it: which
workspaces were saved, whether the window has passed, whether the saved copy is gone. It outlives
the confirmation by ``grace_s`` so Approve can say "expired" rather than "unknown".

Every transition is guarded: a terminal state is never overwritten, so a late save result cannot
undo ``resumed``, and a retried Approve on a ``lost`` hold stays ``lost``.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from ..domain.approval_holds import TERMINAL_HOLD_STATES, ApprovalHold

__all__ = ["ApprovalHoldRegistry"]

_KEY = "approval-hold:v1:{token}"
_SESSION_KEY = "approval-hold:session:v1:{owner}:{session}"


class ApprovalHoldRegistry:
    def __init__(self, cache: Any, *, clock: Callable[[], datetime], grace_s: int = 7 * 86_400) -> None:
        self._cache = cache
        self._clock = clock
        self._grace_s = max(0, int(grace_s))

    def _ttl(self, hold: ApprovalHold) -> int:
        remaining = (hold.expires_at - self._clock()).total_seconds()
        return max(60, int(remaining) + self._grace_s)

    async def put(self, hold: ApprovalHold) -> None:
        ttl = self._ttl(hold)
        await self._cache.set(
            _KEY.format(token=hold.token), json.dumps(hold.as_dict()).encode("utf-8"), ttl_s=ttl)
        if hold.session_id:
            await self._cache.set(
                _SESSION_KEY.format(owner=hold.owner_id, session=hold.session_id),
                hold.token.encode("utf-8"), ttl_s=ttl)

    async def get(self, token: str) -> ApprovalHold | None:
        raw = await self._cache.get(_KEY.format(token=token))
        if raw is None:
            return None
        try:
            return ApprovalHold.from_dict(json.loads(raw))
        except (ValueError, KeyError, TypeError):
            return None

    async def for_session(self, owner_id: str, session_id: str) -> ApprovalHold | None:
        token = await self._cache.get(_SESSION_KEY.format(owner=owner_id, session=session_id))
        if token is None:
            return None
        found = await self.get(token.decode("utf-8") if isinstance(token, bytes) else str(token))
        return found if found is not None and found.owner_id == owner_id else None

    async def transition(
        self, token: str, state: str, *, allowed_from: tuple[str, ...] | None = None,
        saved: Mapping[str, str | None] | None = None, detail: str | None = None,
    ) -> ApprovalHold | None:
        """Move a hold to ``state`` unless it is already terminal (or not in ``allowed_from``).
        Returns the hold as it stands afterwards, ``None`` if it does not exist."""
        hold = await self.get(token)
        if hold is None:
            return None
        if hold.state in TERMINAL_HOLD_STATES and hold.state != state:
            return hold
        if allowed_from is not None and hold.state not in allowed_from:
            return hold
        changed = replace(
            hold, state=state, updated_at=self._clock(),
            saved=dict(saved) if saved is not None else hold.saved,
            detail=detail if detail is not None else hold.detail,
        )
        await self.put(changed)
        return changed

    @staticmethod
    def expiry(now: datetime, ttl_s: int) -> datetime:
        return now + timedelta(seconds=ttl_s)
