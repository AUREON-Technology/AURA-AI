"""Cloud sessions (ADR-072): a server-side record bound for life to one GitHub repository.

Stdlib only (ADR-001). This module is only the *record*: who owns it, which repository it is bound
to, where it stands, and the encrypted payload (title, text, output, events). Running turns on it,
stopping it and the retention purge are other work packages and live elsewhere.

Rules the model encodes:

* **One open session per (owner, repository).** ``repo_key`` is the lower-cased ``owner/name`` -- GitHub
  treats the two spellings as one repository -- and both stores enforce uniqueness on it among rows
  that are not archived. A second create returns the existing session.
* **Status vocabulary** extends the IDE's: ``running``, ``waiting_approval``, ``done``, ``failed``,
  ``stopped``, ``expired``.
* **Payload is private.** ``title``, ``text``, ``output`` and ``events`` are sealed at rest by the
  Postgres adapter; everything else (ids, owner, repo, status, timestamps) is not secret and stays
  queryable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Mapping

from .errors import ValidationError

__all__ = [
    "CLOUD_SESSION_STATUSES", "RETENTION_DAYS", "MAX_TITLE_CHARS", "MAX_EVENTS", "MAX_TEXT_CHARS",
    "MAX_OUTPUT_CHARS", "require_status", "normalize_repo", "repo_key", "CloudSession", "CloudSessionPayload",
    "CloudSessionRef", "retention_cutoff", "turn_log_session_key",
]

CLOUD_SESSION_STATUSES = ("running", "waiting_approval", "done", "failed", "stopped", "expired")
#: ADR-072 §4: a record is deleted this many days after last activity (``tools/cloud_retention.py``,
#: WP-07); the number lives here so both read one value.
RETENTION_DAYS = 30
MAX_TITLE_CHARS = 300
MAX_EVENTS = 2000
MAX_TEXT_CHARS = 64 * 1024
MAX_OUTPUT_CHARS = 256 * 1024

_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def normalize_repo(raw: Any) -> str:
    """``owner/name`` exactly as the caller spelled it, or :class:`ValidationError`.

    Only the shape GitHub allows gets through, so the value is safe to use later in a path or an
    argv without further quoting."""
    text = str(raw or "").strip()
    owner, sep, name = text.partition("/")
    if not sep or not _OWNER.match(owner) or not _NAME.match(name) or name in (".", "..") or name.endswith(".git"):
        raise ValidationError("repo must look like owner/name", details={"field": "repo"})
    return f"{owner}/{name}"


def require_status(value: str) -> str:
    if value not in CLOUD_SESSION_STATUSES:
        raise ValidationError(
            f"status must be one of {', '.join(CLOUD_SESSION_STATUSES)}", details={"field": "status"}
        )
    return value


def repo_key(repo: str) -> str:
    """What uniqueness is judged on: GitHub's names are case-insensitive."""
    return repo.lower()


@dataclass(frozen=True, slots=True)
class CloudSessionPayload:
    """The part of a session that is sealed at rest."""

    title: str = ""
    text: str = ""
    output: str = ""
    events: tuple[Mapping[str, Any], ...] = ()
    #: Clone state (WP-10, ``domain/cloud_clone.py::CloneStatus.as_dict``); empty until a clone starts.
    #: Lives in the sealed payload, so no migration is needed and older rows read as "no clone yet".
    clone: Mapping[str, Any] = field(default_factory=dict)
    #: The changed files as the last message left them (``domain/saved_changes.py``); empty until one ended.
    #: In the sealed payload for the same reasons as ``clone``.
    changes: Mapping[str, Any] = field(default_factory=dict)

    def as_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "text": self.text, "output": self.output,
                               "events": [dict(e) for e in self.events]}
        if self.clone:
            out["clone"] = dict(self.clone)
        if self.changes:
            out["changes"] = dict(self.changes)
        return out

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> "CloudSessionPayload":
        value = value or {}
        return cls(
            title=str(value.get("title") or ""), text=str(value.get("text") or ""),
            output=str(value.get("output") or ""),
            events=tuple(dict(e) for e in (value.get("events") or ()) if isinstance(e, Mapping)),
            clone=dict(value["clone"]) if isinstance(value.get("clone"), Mapping) else {},
            changes=dict(value["changes"]) if isinstance(value.get("changes"), Mapping) else {},
        )

    def validated(self) -> "CloudSessionPayload":
        if len(self.title) > MAX_TITLE_CHARS:
            raise ValidationError(f"title is longer than {MAX_TITLE_CHARS} characters", details={"field": "title"})
        if len(self.text) > MAX_TEXT_CHARS or len(self.output) > MAX_OUTPUT_CHARS or len(self.events) > MAX_EVENTS:
            raise ValidationError("session payload is too large", details={"field": "payload"})
        return self


@dataclass(frozen=True, slots=True)
class CloudSession:
    session_id: str
    owner_id: str
    repo: str  # normalize_repo() spelling
    status: str
    created_at: datetime
    updated_at: datetime
    #: Last time anything happened in the session; the retention clock starts here (WP-07).
    last_activity_at: datetime
    #: Set when the person archives it: the repository slot is free again, the record stays until purge.
    archived_at: datetime | None = None
    payload: CloudSessionPayload = field(default_factory=CloudSessionPayload)

    @property
    def title(self) -> str:
        return self.payload.title

    @property
    def stopped_early(self) -> str | None:
        """Why the newest reply left work undone (``domain.turn_runs.stopped_early_reason``), while the
        session stands as ``done``, or as ``failed`` for want of allowance; else ``None``."""
        at_rest = self.status in ("done", "failed")
        last = self.payload.events[-1] if at_rest and self.payload.events else {}
        return str(last.get("stopped_early") or "") or None if last.get("kind") == "reply" else None

    @property
    def is_open(self) -> bool:
        return self.archived_at is None

    def as_dict(self, *, with_payload: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "session_id": self.session_id, "repo": self.repo, "title": self.payload.title,
            "status": self.status,
            # Beside `status`, which stays `done`: an app that does not know this reads what it always did.
            "stopped_early": self.stopped_early,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_activity_at": self.last_activity_at.isoformat(),
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            # None until a clone has been started; shape is CloneStatus.as_dict().
            "clone": dict(self.payload.clone) if self.payload.clone else None,
        }
        if with_payload:
            out.update({"text": self.payload.text, "output": self.payload.output,
                        "events": [dict(e) for e in self.payload.events]})
        return out


def retention_cutoff(now: datetime, days: int = RETENTION_DAYS) -> datetime:
    """A session whose last activity is at or before this moment is due for deletion: "30 days after
    last activity" means it goes at the 30-day mark, not a moment after it."""
    return now - timedelta(days=days)


def turn_log_session_key(owner_id: str, session_id: str) -> str:
    """The key a server-run turn's log is filed under for a session (``api/turn_runs.py`` builds the
    same string): scoped by owner, so one person's id never reaches another's runs."""
    return f"{owner_id}:{session_id}"


@dataclass(frozen=True, slots=True)
class CloudSessionRef:
    """A session's metadata with no payload: what retention and erasure need to find and delete a
    row. Reading it never decrypts, so a row whose ciphertext can no longer be opened (a lost key)
    can still be deleted."""

    session_id: str
    owner_id: str
    repo: str
    last_activity_at: datetime
    archived_at: datetime | None = None
