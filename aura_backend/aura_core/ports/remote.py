"""Port for remote control state (``domain/remote.py``).

Every method takes the owner's id and filters on it: a record of another person is simply not found.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from ..domain.remote import (
    DeviceLink, FileChange, PairingKey, RemoteProject, RemoteSession, SessionCommand, SessionEvent,
)

__all__ = ["RemoteControlStore"]


@runtime_checkable
class RemoteControlStore(Protocol):
    # -- pairing keys --------------------------------------------------------------------
    async def create_key(self, key: PairingKey) -> None:
        """Store ``key`` and cancel the owner's other pending keys."""

    async def get_key(self, owner_id: str, pairing_id: str) -> PairingKey | None: ...

    async def delete_for_owner(self, owner_id: str) -> int:
        """Account erasure: every pairing key, failed-accept record and link of the owner, with
        everything that hangs off a link (projects, sessions, events, files, commands). Returns the
        number of links, keys and attempts removed."""

    async def keys_created_since(self, owner_id: str, since: datetime) -> int:
        """How many keys the owner made since ``since`` (the creation rate limit)."""

    async def note_failed_accept(self, owner_id: str, at: datetime) -> None: ...

    async def failed_accepts_since(self, owner_id: str, since: datetime) -> int: ...

    async def link_with_key(
        self, owner_id: str, key: str, link: DeviceLink, now: datetime, *, max_links: int | None = None,
    ) -> DeviceLink | None:
        """Atomically spend the owner's pending, unexpired ``key`` and store ``link``; ``None`` when
        there is no such key. A key can be spent once.

        When the same phone and computer are already linked (``DeviceLink.same_pair``) the oldest such
        link is refreshed and returned in place of a second one. A link that would be new raises
        ``ConflictError`` (``too_many_links``) at ``max_links``, and the key stays unspent."""

    # -- links ---------------------------------------------------------------------------
    async def list_links(self, owner_id: str) -> Sequence[DeviceLink]:
        """Newest first."""

    async def get_link(self, owner_id: str, link_id: str) -> DeviceLink | None: ...

    async def save_link(self, link: DeviceLink) -> None:
        """Replace an existing link (not create)."""

    async def delete_link(self, owner_id: str, link_id: str) -> bool:
        """Remove the link and everything under it (projects, sessions, events, commands, files)."""

    # -- projects and sessions -----------------------------------------------------------
    async def upsert_project(self, project: RemoteProject) -> None: ...

    async def list_projects(self, owner_id: str, *, link_id: str | None = None) -> Sequence[RemoteProject]: ...

    async def get_project(self, owner_id: str, link_id: str, project_id: str) -> RemoteProject | None: ...

    async def upsert_session(self, session: RemoteSession) -> RemoteSession:
        """Create, or update title/status/project of an existing one (keeps ``created_at``)."""

    async def get_session(self, owner_id: str, session_id: str) -> RemoteSession | None: ...

    async def list_sessions(
        self, owner_id: str, *, link_id: str | None = None, project_id: str | None = None,
        status: str | None = None, limit: int = 100,
    ) -> Sequence[RemoteSession]:
        """Newest activity first."""

    async def session_stats(self, owner_id: str, session_id: str) -> Mapping[str, int]:
        """``{"last_seq", "files_changed", "added", "removed"}``."""

    # -- events, files, commands ---------------------------------------------------------
    async def append_events(self, owner_id: str, session_id: str, events: Sequence[Mapping[str, Any]], at: datetime) -> int:
        """Append in order, assign ``seq``; returns the last seq. Keeps the newest ``MAX_EVENTS``."""

    async def list_events(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionEvent]: ...

    async def save_file(self, owner_id: str, session_id: str, change: FileChange) -> None: ...

    async def list_files(self, owner_id: str, session_id: str) -> Sequence[FileChange]: ...

    async def get_file(self, owner_id: str, session_id: str, path: str) -> FileChange | None: ...

    async def add_command(self, owner_id: str, session_id: str, command_id: str, kind: str, text: str, at: datetime) -> SessionCommand: ...

    async def list_commands(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionCommand]: ...
