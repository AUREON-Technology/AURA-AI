"""In-memory ``RemoteControlStore`` -- a real implementation, what the default test run uses."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime
from typing import Any, Mapping, Sequence

from ..domain.remote import (
    MAX_COMMANDS_PER_SESSION, MAX_EVENTS_PER_SESSION, DeviceLink, FileChange, PairingKey,
    RemoteProject, RemoteSession, SessionCommand, SessionEvent, too_many_links,
)

__all__ = ["InMemoryRemoteControlStore"]


class InMemoryRemoteControlStore:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._keys: dict[str, PairingKey] = {}  # pairing_id -> key
        self._failures: list[tuple[str, datetime]] = []
        self._links: dict[str, DeviceLink] = {}
        self._projects: dict[tuple[str, str, str], RemoteProject] = {}
        self._sessions: dict[tuple[str, str], RemoteSession] = {}
        self._events: dict[tuple[str, str], list[SessionEvent]] = {}
        self._seq: dict[tuple[str, str], int] = {}
        self._files: dict[tuple[str, str], dict[str, FileChange]] = {}
        self._commands: dict[tuple[str, str], list[SessionCommand]] = {}
        self._cmd_seq: dict[tuple[str, str], int] = {}

    # -- keys ----------------------------------------------------------------------------
    async def create_key(self, key: PairingKey) -> None:
        async with self._lock:
            for pid, old in list(self._keys.items()):
                if old.owner_id == key.owner_id and old.status == "pending":
                    self._keys[pid] = replace(old, status="cancelled")
            self._keys[key.pairing_id] = key

    async def delete_for_owner(self, owner_id: str) -> int:
        async with self._lock:
            removed = 0
            for link_id in [l.link_id for l in self._links.values() if l.owner_id == owner_id]:
                del self._links[link_id]
                removed += 1
            self._projects = {k: v for k, v in self._projects.items() if k[0] != owner_id}
            for k in [k for k in self._sessions if k[0] == owner_id]:
                del self._sessions[k]
            for table in (self._events, self._seq, self._files, self._commands, self._cmd_seq):
                for k in [k for k in table if k[0] == owner_id]:
                    del table[k]
            keys = [pid for pid, key in self._keys.items() if key.owner_id == owner_id]
            for pid in keys:
                del self._keys[pid]
            removed += len(keys)
            fails = [f for f in self._failures if f[0] == owner_id]
            self._failures = [f for f in self._failures if f[0] != owner_id]
            return removed + len(fails)

    async def get_key(self, owner_id: str, pairing_id: str) -> PairingKey | None:
        found = self._keys.get(pairing_id)
        return found if found is not None and found.owner_id == owner_id else None

    async def keys_created_since(self, owner_id: str, since: datetime) -> int:
        return sum(1 for k in self._keys.values() if k.owner_id == owner_id and k.created_at >= since)

    async def note_failed_accept(self, owner_id: str, at: datetime) -> None:
        self._failures.append((owner_id, at))
        del self._failures[:-5000]

    async def failed_accepts_since(self, owner_id: str, since: datetime) -> int:
        return sum(1 for o, at in self._failures if o == owner_id and at >= since)

    async def link_with_key(
        self, owner_id: str, key: str, link: DeviceLink, now: datetime, *, max_links: int | None = None,
    ) -> DeviceLink | None:
        async with self._lock:
            for pid, found in self._keys.items():
                if (found.owner_id == owner_id and found.key == key and found.status == "pending"
                        and now < found.expires_at):
                    linked = replace(link, phone_name=link.phone_name or found.phone_name, phone_seen_at=now)
                    mine = [l for l in self._links.values() if l.owner_id == owner_id]
                    known = [l for l in mine if l.same_pair(linked)]
                    if known:
                        linked = min(known, key=lambda l: (l.created_at, l.link_id)).paired_again(linked)
                    elif max_links is not None and len(mine) >= max_links:
                        raise too_many_links(max_links)
                    self._keys[pid] = replace(found, status="linked", link_id=linked.link_id)
                    self._links[linked.link_id] = linked
                    return linked
        return None

    # -- links ---------------------------------------------------------------------------
    async def list_links(self, owner_id: str) -> Sequence[DeviceLink]:
        return sorted((l for l in self._links.values() if l.owner_id == owner_id),
                      key=lambda l: l.created_at, reverse=True)

    async def get_link(self, owner_id: str, link_id: str) -> DeviceLink | None:
        found = self._links.get(link_id)
        return found if found is not None and found.owner_id == owner_id else None

    async def save_link(self, link: DeviceLink) -> None:
        async with self._lock:
            if link.link_id in self._links and self._links[link.link_id].owner_id == link.owner_id:
                self._links[link.link_id] = link

    async def delete_link(self, owner_id: str, link_id: str) -> bool:
        async with self._lock:
            link = self._links.get(link_id)
            if link is None or link.owner_id != owner_id:
                return False
            del self._links[link_id]
            self._projects = {k: v for k, v in self._projects.items() if not (k[0] == owner_id and k[1] == link_id)}
            gone = [k for k, s in self._sessions.items() if k[0] == owner_id and s.link_id == link_id]
            for k in gone:
                del self._sessions[k]
                for table in (self._events, self._seq, self._files, self._commands, self._cmd_seq):
                    table.pop(k, None)
            return True

    # -- projects and sessions -----------------------------------------------------------
    async def upsert_project(self, project: RemoteProject) -> None:
        self._projects[(project.owner_id, project.link_id, project.project_id)] = project

    async def list_projects(self, owner_id: str, *, link_id: str | None = None) -> Sequence[RemoteProject]:
        return sorted(
            (p for p in self._projects.values()
             if p.owner_id == owner_id and (link_id is None or p.link_id == link_id)),
            key=lambda p: p.updated_at, reverse=True)

    async def get_project(self, owner_id: str, link_id: str, project_id: str) -> RemoteProject | None:
        return self._projects.get((owner_id, link_id, project_id))

    async def upsert_session(self, session: RemoteSession) -> RemoteSession:
        async with self._lock:
            key = (session.owner_id, session.session_id)
            old = self._sessions.get(key)
            stored = replace(session, created_at=old.created_at) if old is not None else session
            self._sessions[key] = stored
            return stored

    async def get_session(self, owner_id: str, session_id: str) -> RemoteSession | None:
        return self._sessions.get((owner_id, session_id))

    async def list_sessions(
        self, owner_id: str, *, link_id: str | None = None, project_id: str | None = None,
        status: str | None = None, limit: int = 100,
    ) -> Sequence[RemoteSession]:
        rows = [s for s in self._sessions.values() if s.owner_id == owner_id
                and (link_id is None or s.link_id == link_id)
                and (project_id is None or s.project_id == project_id)
                and (status is None or s.status == status)]
        rows.sort(key=lambda s: s.updated_at, reverse=True)
        return rows[:limit]

    async def session_stats(self, owner_id: str, session_id: str) -> Mapping[str, int]:
        files = (self._files.get((owner_id, session_id)) or {}).values()
        return {"last_seq": self._seq.get((owner_id, session_id), 0), "files_changed": len(files),
                "added": sum(f.added for f in files), "removed": sum(f.removed for f in files)}

    # -- events, files, commands ---------------------------------------------------------
    async def append_events(self, owner_id: str, session_id: str, events: Sequence[Mapping[str, Any]], at: datetime) -> int:
        async with self._lock:
            key = (owner_id, session_id)
            rows = self._events.setdefault(key, [])
            seq = self._seq.get(key, 0)
            for e in events:
                seq += 1
                rows.append(SessionEvent(
                    seq=seq, at=at, kind=e["kind"], role=e.get("role"), text=e.get("text") or "",
                    blocks=tuple(e.get("blocks") or ()), file=e.get("file"),
                ))
            del rows[:-MAX_EVENTS_PER_SESSION]
            self._seq[key] = seq
            return seq

    async def list_events(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionEvent]:
        return [e for e in self._events.get((owner_id, session_id), ()) if e.seq > after][:limit]

    async def save_file(self, owner_id: str, session_id: str, change: FileChange) -> None:
        self._files.setdefault((owner_id, session_id), {})[change.path] = change

    async def list_files(self, owner_id: str, session_id: str) -> Sequence[FileChange]:
        return sorted((self._files.get((owner_id, session_id)) or {}).values(), key=lambda f: f.path)

    async def get_file(self, owner_id: str, session_id: str, path: str) -> FileChange | None:
        return (self._files.get((owner_id, session_id)) or {}).get(path)

    async def add_command(self, owner_id: str, session_id: str, command_id: str, kind: str, text: str, at: datetime) -> SessionCommand:
        async with self._lock:
            key = (owner_id, session_id)
            seq = self._cmd_seq.get(key, 0) + 1
            self._cmd_seq[key] = seq
            command = SessionCommand(seq=seq, command_id=command_id, kind=kind, text=text, at=at)
            rows = self._commands.setdefault(key, [])
            rows.append(command)
            del rows[:-MAX_COMMANDS_PER_SESSION]
            return command

    async def list_commands(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionCommand]:
        return [c for c in self._commands.get((owner_id, session_id), ()) if c.seq > after][:limit]
