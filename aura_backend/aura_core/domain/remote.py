"""Remote control: a phone linked to a signed-in desktop IDE, and what the IDE publishes for it.

Stdlib only (ADR-001). Four things live here:

* **Pairing keys** -- the phone makes a short key, the desktop redeems it (the opposite direction
  from ``/auth/desktop/pair``, which pairs a *daemon* to an account and is untouched). A key is twelve
  characters from an alphabet without look-alikes, shown ``XXXX-XXXX-XXXX`` (decision D2,
  2026-12-06; the earlier six-character ``A7K-92X`` is superseded), valid ten minutes, single use,
  and only ever redeemable by the account that made it. 31 symbols ** 12 is about 7.9e17 keys
  (~59.5 bits); with five wrong tries per account per ten minutes (``api/remote_control.py``) the
  chance of hitting a live key is about 6e-18 per key, against ~6e-9 for six characters.
* **Device links** -- one phone <-> one desktop, with when each side was last seen and how long the
  phone may stay silent before the link goes idle.
* **Projects and sessions** -- what the IDE reports (it alone can see its own disk): a project's name
  and file count, a code session's status, its events and the files it changed.
* **Commands** -- what the phone sends back (a message, a stop). Approving is *not* a command: it
  goes through ``/approvals`` and ``POST /chat``, bound to the exact call (``api/approvals.py``).

Nothing here grants the phone any power over the computer by itself.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Mapping

from .errors import ConflictError, ValidationError

__all__ = [
    "KEY_ALPHABET", "KEY_LENGTH", "KEY_TTL_S", "HEARTBEAT_ONLINE_S", "MAX_EVENTS_PER_SESSION",
    "MAX_COMMANDS_PER_SESSION", "MAX_DIFF_CHARS", "MAX_CONTENT_CHARS", "MAX_TEXT_CHARS",
    "SESSION_STATUSES", "EVENT_KINDS", "COMMAND_KINDS", "LINK_ACTIVE", "LINK_IDLE",
    "generate_key", "normalize_key", "format_key", "valid_client_id", "clip",
    "PairingKey", "DeviceLink", "RemoteProject", "RemoteSession", "SessionEvent", "SessionCommand",
    "FileChange", "too_many_links",
]

#: No 0/O, 1/I/L: read off a phone screen and typed into a computer.
KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
KEY_LENGTH = 12
#: Displayed in groups of this many characters, joined by hyphens.
KEY_GROUP = 4
KEY_TTL_S = 600
#: A desktop that heartbeated this recently counts as online (the IDE sends one every 30 s).
HEARTBEAT_ONLINE_S = 90
MAX_EVENTS_PER_SESSION = 2000
MAX_COMMANDS_PER_SESSION = 200
MAX_TEXT_CHARS = 8000
MAX_DIFF_CHARS = 64 * 1024
MAX_CONTENT_CHARS = 256 * 1024

SESSION_STATUSES = ("running", "waiting_approval", "done", "failed")
EVENT_KINDS = ("message", "step", "output", "file_change", "status")
#: The statuses a ``step`` event may carry -- the chat stream's own step statuses (``execution/engine.py``).
STEP_STATUSES = ("running", "succeeded", "failed", "skipped", "blocked")
#: A ``step`` event's state rides in its ``blocks`` as one block of this type, so no column is needed.
STEP_STATE_BLOCK = "step_state"
COMMAND_KINDS = ("message", "stop")
LINK_ACTIVE = "active"
LINK_IDLE = "idle_disconnected"

_CLIENT_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def generate_key() -> str:
    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(KEY_LENGTH))


def normalize_key(raw: str) -> str | None:
    """The twelve characters, upper-cased, from any case or hyphen/space placement
    (``abcd-efgh-jkmn``, ``ABCD EFGH JKMN``, ``abcdefghjkmn``); ``None`` when it cannot be a key."""
    key = re.sub(r"[\s-]", "", str(raw or "")).upper()
    if len(key) != KEY_LENGTH or any(ch not in KEY_ALPHABET for ch in key):
        return None
    return key


def format_key(key: str) -> str:
    return "-".join(key[i:i + KEY_GROUP] for i in range(0, len(key), KEY_GROUP))


def valid_client_id(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not _CLIENT_ID.match(value):
        raise ValidationError(
            f"{field_name} must be 1-64 characters from A-Z a-z 0-9 . _ -", details={"field": field_name}
        )
    return value


def clip(text: Any, limit: int) -> tuple[str, bool]:
    """``text`` cut to ``limit`` characters, and whether it was cut."""
    value = "" if text is None else str(text)
    return (value[:limit], True) if len(value) > limit else (value, False)


@dataclass(frozen=True, slots=True)
class PairingKey:
    pairing_id: str
    owner_id: str
    key: str  # normalised, twelve characters
    created_at: datetime
    expires_at: datetime
    phone_name: str | None = None
    #: ``pending`` -> ``linked`` (a desktop redeemed it) or ``cancelled`` (a newer key replaced it).
    status: str = "pending"
    link_id: str | None = None

    def state(self, now: datetime) -> str:
        """What the phone's poll reports: ``pending``, ``linked`` or ``expired``."""
        if self.status == "linked":
            return "linked"
        if self.status == "cancelled" or now >= self.expires_at:
            return "expired"
        return "pending"


@dataclass(frozen=True, slots=True)
class DeviceLink:
    link_id: str
    owner_id: str
    device_name: str
    platform: str | None
    created_at: datetime
    phone_name: str | None = None
    #: The computer's own daemon (``aura_hostd``) device id, when the IDE knows it: lets "online" be
    #: that computer's, not the account's.
    daemon_device_id: str | None = None
    desktop_seen_at: datetime | None = None
    phone_seen_at: datetime | None = None
    #: Minutes of phone silence after which the link goes idle; ``None`` = never.
    idle_timeout_minutes: int | None = None

    def same_pair(self, other: DeviceLink) -> bool:
        """The same phone on the same computer, as far as their names say (``None`` matches ``None``).

        ``daemon_device_id`` is left out on purpose: the daemon gets a new one each time it signs in."""
        return (self.owner_id, self.device_name, self.platform, self.phone_name) == (
            other.owner_id, other.device_name, other.platform, other.phone_name)

    def paired_again(self, new: DeviceLink) -> DeviceLink:
        """This link after the same pair redeemed another key: its id, its age and everything under it
        stay; what ``new`` knows better wins, and an idle timeout the person set earlier is kept."""
        return replace(
            self, daemon_device_id=new.daemon_device_id or self.daemon_device_id,
            desktop_seen_at=new.desktop_seen_at or self.desktop_seen_at,
            phone_seen_at=new.phone_seen_at or self.phone_seen_at,
            idle_timeout_minutes=(
                self.idle_timeout_minutes if new.idle_timeout_minutes is None else new.idle_timeout_minutes),
        )

    def status(self, now: datetime) -> str:
        if self.idle_timeout_minutes is None:
            return LINK_ACTIVE
        last = self.phone_seen_at or self.created_at
        return LINK_IDLE if now - last > timedelta(minutes=self.idle_timeout_minutes) else LINK_ACTIVE

    def desktop_alive(self, now: datetime) -> bool:
        return self.desktop_seen_at is not None and (now - self.desktop_seen_at).total_seconds() <= HEARTBEAT_ONLINE_S

    def last_active_at(self) -> datetime | None:
        seen = [t for t in (self.desktop_seen_at, self.phone_seen_at) if t is not None]
        return max(seen) if seen else None


def too_many_links(limit: int) -> ConflictError:
    return ConflictError(
        f"this account already has {limit} linked devices; remove one first", details={"reason": "too_many_links"})


@dataclass(frozen=True, slots=True)
class RemoteProject:
    owner_id: str
    link_id: str
    project_id: str
    name: str
    updated_at: datetime
    file_count: int | None = None
    branch: str | None = None


@dataclass(frozen=True, slots=True)
class RemoteSession:
    owner_id: str
    link_id: str
    session_id: str
    project_id: str
    title: str
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class FileChange:
    """The latest state the IDE reported for one file of a session."""

    path: str
    added: int
    removed: int
    diff: str
    changed_at: datetime
    content: str | None = None
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class SessionEvent:
    seq: int
    at: datetime
    kind: str
    role: str | None = None
    text: str = ""
    blocks: tuple[Mapping[str, Any], ...] = ()
    #: ``{path, added, removed}`` for ``file_change`` -- the body is on the file route, so a phone
    #: polling events never downloads file contents.
    file: Mapping[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"seq": self.seq, "at": self.at.isoformat(), "kind": self.kind,
                               "role": self.role, "text": self.text, "blocks": [dict(b) for b in self.blocks]}
        out["file"] = dict(self.file) if self.file is not None else None
        if self.kind == "step":
            # A step's id and status are stored as a ``step_state`` block; they are lifted to the
            # top level so a phone reads ``step_id``/``status`` directly. A step sent without them
            # (an older IDE) has neither, and a phone shows it as a plain line, as before.
            state = next((b for b in self.blocks if b.get("type") == STEP_STATE_BLOCK), None)
            out["step_id"] = state.get("step_id") if state else None
            out["status"] = state.get("status") if state else None
        return out


@dataclass(frozen=True, slots=True)
class SessionCommand:
    seq: int
    command_id: str
    kind: str
    at: datetime
    text: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "command_id": self.command_id, "kind": self.kind,
                "text": self.text, "at": self.at.isoformat()}

