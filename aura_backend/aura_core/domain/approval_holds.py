"""An approval hold on an Engineer session (ADR-072 decision 3, WP-06): stdlib only.

A held call waits for a person. For a cloud Engineer session the wait can be a day, so the
workspace behind it is **saved and its sandbox released** while it waits (no sandbox hours accrue),
and **restored** when the person approves. This module is only the record of that wait.

States of a hold:

* ``pending_save`` -- the turn paused; the workspace is not yet saved (the turn is still ending).
* ``saved`` -- the workspace is checkpointed and the sandbox released.
* ``save_failed`` -- every save attempt failed. **Nothing was destroyed**: the sandbox is still
  running, so the workspace is intact (hours do accrue until the idle sweep saves it).
* ``restored`` -- Approve brought the workspace back; the claim follows.
* ``resumed`` -- the approval was claimed. Terminal.
* ``lost`` -- the saved copy is gone. Terminal: nothing runs and nothing is re-created.
* ``expired`` -- the window passed. Terminal; the person is told and may ask again.
* ``cancelled`` -- the person stopped the session while it waited. Terminal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

__all__ = [
    "HOLD_STATES", "TERMINAL_HOLD_STATES", "REASON_EXPIRED", "REASON_LOST", "REASON_CANCELLED",
    "REASON_RESTORE_FAILED", "ApprovalHold", "WorkspaceLostError",
]

HOLD_STATES = (
    "pending_save", "saved", "save_failed", "restored", "resumed", "lost", "expired", "cancelled",
)
TERMINAL_HOLD_STATES = ("resumed", "lost", "expired", "cancelled")

#: ``details["reason"]`` of the refusal an Approve gets, for the client to say in words.
REASON_EXPIRED = "approval_expired"
REASON_LOST = "workspace_lost"
REASON_CANCELLED = "approval_cancelled"
REASON_RESTORE_FAILED = "workspace_restore_failed"


class WorkspaceLostError(Exception):
    """A workspace's saved copy is gone (or was never made), so it cannot be restored. Nothing was
    started and nothing was created in its place. Never retryable."""


@dataclass(frozen=True, slots=True)
class ApprovalHold:
    token: str
    owner_id: str
    session_id: str | None
    created_at: datetime
    expires_at: datetime
    state: str = "pending_save"
    #: One approval id of the held turn: enough to refuse the whole turn (one record, one claim).
    approval_id: str | None = None
    #: Workspace repos the turn used, and for each the checkpoint the save produced (``None`` until
    #: saved, and for a workspace that never had a sandbox).
    repos: tuple[str, ...] = ()
    saved: Mapping[str, str | None] = field(default_factory=dict)
    updated_at: datetime | None = None
    detail: str = ""

    def expired_at(self, now: datetime) -> bool:
        return now >= self.expires_at

    def as_dict(self) -> dict[str, Any]:
        return {
            "v": 1, "token": self.token, "owner_id": self.owner_id, "session_id": self.session_id,
            "created_at": self.created_at.isoformat(), "expires_at": self.expires_at.isoformat(),
            "state": self.state, "approval_id": self.approval_id, "repos": list(self.repos),
            "saved": dict(self.saved),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ApprovalHold":
        updated = value.get("updated_at")
        return cls(
            token=str(value["token"]), owner_id=str(value["owner_id"]),
            session_id=value.get("session_id"),
            created_at=datetime.fromisoformat(value["created_at"]),
            expires_at=datetime.fromisoformat(value["expires_at"]),
            state=str(value.get("state") or "pending_save"), approval_id=value.get("approval_id"),
            repos=tuple(str(r) for r in value.get("repos") or ()),
            saved={str(k): v for k, v in (value.get("saved") or {}).items()},
            updated_at=datetime.fromisoformat(updated) if updated else None,
            detail=str(value.get("detail") or ""),
        )
