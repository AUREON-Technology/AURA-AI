"""Postgres ``RemoteControlStore`` (``aura_remote_*``, migration 0044). Issues no DDL (CB-20).

Every statement filters on ``owner_id``. Deleting a link cascades to everything under it in SQL, so
revocation cannot leave a session behind.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from ..domain.errors import DependencyUnavailableError
from ..domain.remote import (
    MAX_COMMANDS_PER_SESSION, MAX_EVENTS_PER_SESSION, DeviceLink, FileChange, PairingKey,
    RemoteProject, RemoteSession, SessionCommand, SessionEvent, too_many_links,
)
from .postgres_store import PostgresPool

__all__ = ["PostgresRemoteControlStore"]


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _load(value: Any, default: Any) -> Any:
    if value is None:
        return default
    return json.loads(value) if isinstance(value, str) else value


def _link(r: Mapping[str, Any]) -> DeviceLink:
    return DeviceLink(
        link_id=r["link_id"], owner_id=r["owner_id"], device_name=r["device_name"], platform=r["platform"],
        created_at=_utc(r["created_at"]), phone_name=r["phone_name"], daemon_device_id=r["daemon_device_id"],
        desktop_seen_at=_utc(r["desktop_seen_at"]), phone_seen_at=_utc(r["phone_seen_at"]),
        idle_timeout_minutes=r["idle_timeout_minutes"],
    )


def _session(r: Mapping[str, Any]) -> RemoteSession:
    return RemoteSession(
        owner_id=r["owner_id"], link_id=r["link_id"], session_id=r["session_id"], project_id=r["project_id"],
        title=r["title"], status=r["status"], created_at=_utc(r["created_at"]), updated_at=_utc(r["updated_at"]),
    )


def _file(r: Mapping[str, Any]) -> FileChange:
    return FileChange(
        path=r["path"], added=r["added"], removed=r["removed"], diff=r["diff"],
        changed_at=_utc(r["changed_at"]), content=r["content"], truncated=r["truncated"],
    )


class PostgresRemoteControlStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def _conn_pool(self) -> Any:
        try:
            return await self._pool._get_pool()
        except Exception as exc:  # noqa: BLE001
            raise DependencyUnavailableError(f"remote control store unavailable: {exc}", dependency="postgres") from exc

    # -- keys ----------------------------------------------------------------------------
    async def create_key(self, key: PairingKey) -> None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "UPDATE aura_remote_keys SET status = 'cancelled' WHERE owner_id = $1 AND status = 'pending'",
                key.owner_id,
            )
            # Old rows only matter for the hourly count; keep a day of them.
            await conn.execute(
                "DELETE FROM aura_remote_keys WHERE owner_id = $1 AND created_at < $2",
                key.owner_id, key.created_at - timedelta(days=1),
            )
            await conn.execute(
                "INSERT INTO aura_remote_keys (pairing_id, owner_id, key, status, link_id, phone_name, created_at, expires_at) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
                key.pairing_id, key.owner_id, key.key, key.status, key.link_id, key.phone_name,
                key.created_at, key.expires_at,
            )

    async def delete_for_owner(self, owner_id: str) -> int:
        pool = await self._conn_pool()
        removed = 0
        async with pool.acquire() as conn, conn.transaction():
            # Links first: projects, sessions, events, files and commands cascade from them.
            for table in ("aura_remote_links", "aura_remote_keys", "aura_remote_attempts"):
                tag = str(await conn.execute(f"DELETE FROM {table} WHERE owner_id = $1", owner_id))  # noqa: S608 - fixed names
                removed += int(tag.rsplit(" ", 1)[-1])
        return removed

    async def get_key(self, owner_id: str, pairing_id: str) -> PairingKey | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT * FROM aura_remote_keys WHERE pairing_id = $1 AND owner_id = $2", pairing_id, owner_id)
        if r is None:
            return None
        return PairingKey(
            pairing_id=r["pairing_id"], owner_id=r["owner_id"], key=r["key"], created_at=_utc(r["created_at"]),
            expires_at=_utc(r["expires_at"]), phone_name=r["phone_name"], status=r["status"], link_id=r["link_id"],
        )

    async def keys_created_since(self, owner_id: str, since: datetime) -> int:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            return int(await conn.fetchval(
                "SELECT count(*) FROM aura_remote_keys WHERE owner_id = $1 AND created_at >= $2", owner_id, since))

    async def note_failed_accept(self, owner_id: str, at: datetime) -> None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM aura_remote_attempts WHERE owner_id = $1 AND at < $2", owner_id, at - timedelta(hours=1))
            await conn.execute("INSERT INTO aura_remote_attempts (owner_id, at) VALUES ($1, $2)", owner_id, at)

    async def failed_accepts_since(self, owner_id: str, since: datetime) -> int:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            return int(await conn.fetchval(
                "SELECT count(*) FROM aura_remote_attempts WHERE owner_id = $1 AND at >= $2", owner_id, since))

    async def link_with_key(
        self, owner_id: str, key: str, link: DeviceLink, now: datetime, *, max_links: int | None = None,
    ) -> DeviceLink | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            # The row lock makes "spend once" hold across workers.
            found = await conn.fetchrow(
                "SELECT pairing_id, phone_name FROM aura_remote_keys WHERE owner_id = $1 AND key = $2 "
                "AND status = 'pending' AND expires_at > $3 ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                owner_id, key, now,
            )
            if found is None:
                return None
            linked = replace(link, phone_name=link.phone_name or found["phone_name"], phone_seen_at=now)
            # The same phone and computer again: keep their link, so its sessions stay reachable and the
            # phone does not list one computer twice.
            known = await conn.fetchrow(
                "SELECT * FROM aura_remote_links WHERE owner_id = $1 AND device_name = $2 "
                "AND platform IS NOT DISTINCT FROM $3 AND phone_name IS NOT DISTINCT FROM $4 "
                "ORDER BY created_at, link_id LIMIT 1 FOR UPDATE",
                owner_id, linked.device_name, linked.platform, linked.phone_name,
            )
            if known is not None:
                linked = _link(known).paired_again(linked)
                await conn.execute(
                    "UPDATE aura_remote_links SET daemon_device_id=$3, desktop_seen_at=$4, phone_seen_at=$5, "
                    "idle_timeout_minutes=$6 WHERE link_id=$1 AND owner_id=$2",
                    linked.link_id, linked.owner_id, linked.daemon_device_id, linked.desktop_seen_at,
                    linked.phone_seen_at, linked.idle_timeout_minutes,
                )
            else:
                if max_links is not None and int(await conn.fetchval(
                        "SELECT count(*) FROM aura_remote_links WHERE owner_id = $1", owner_id)) >= max_links:
                    raise too_many_links(max_links)  # rolls back: the key stays unspent
                await conn.execute(
                    "INSERT INTO aura_remote_links (link_id, owner_id, device_name, platform, phone_name, daemon_device_id, "
                    "created_at, desktop_seen_at, phone_seen_at, idle_timeout_minutes) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)",
                    linked.link_id, linked.owner_id, linked.device_name, linked.platform, linked.phone_name,
                    linked.daemon_device_id, linked.created_at, linked.desktop_seen_at, linked.phone_seen_at,
                    linked.idle_timeout_minutes,
                )
            await conn.execute(
                "UPDATE aura_remote_keys SET status = 'linked', link_id = $2 WHERE pairing_id = $1",
                found["pairing_id"], linked.link_id,
            )
            return linked

    # -- links ---------------------------------------------------------------------------
    async def list_links(self, owner_id: str) -> Sequence[DeviceLink]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM aura_remote_links WHERE owner_id = $1 ORDER BY created_at DESC", owner_id)
        return [_link(r) for r in rows]

    async def get_link(self, owner_id: str, link_id: str) -> DeviceLink | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT * FROM aura_remote_links WHERE link_id = $1 AND owner_id = $2", link_id, owner_id)
        return _link(r) if r else None

    async def save_link(self, link: DeviceLink) -> None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE aura_remote_links SET device_name=$3, platform=$4, phone_name=$5, daemon_device_id=$6, "
                "desktop_seen_at=$7, phone_seen_at=$8, idle_timeout_minutes=$9 WHERE link_id=$1 AND owner_id=$2",
                link.link_id, link.owner_id, link.device_name, link.platform, link.phone_name, link.daemon_device_id,
                link.desktop_seen_at, link.phone_seen_at, link.idle_timeout_minutes,
            )

    async def delete_link(self, owner_id: str, link_id: str) -> bool:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            result = await conn.execute("DELETE FROM aura_remote_links WHERE link_id = $1 AND owner_id = $2", link_id, owner_id)
        return int(result.rsplit(" ", 1)[-1]) > 0

    # -- projects and sessions -----------------------------------------------------------
    async def upsert_project(self, p: RemoteProject) -> None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_remote_projects (owner_id, link_id, project_id, name, file_count, branch, updated_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT (owner_id, link_id, project_id) DO UPDATE SET "
                "name=EXCLUDED.name, file_count=EXCLUDED.file_count, branch=EXCLUDED.branch, updated_at=EXCLUDED.updated_at",
                p.owner_id, p.link_id, p.project_id, p.name, p.file_count, p.branch, p.updated_at,
            )

    @staticmethod
    def _project(r: Mapping[str, Any]) -> RemoteProject:
        return RemoteProject(owner_id=r["owner_id"], link_id=r["link_id"], project_id=r["project_id"], name=r["name"],
                             updated_at=_utc(r["updated_at"]), file_count=r["file_count"], branch=r["branch"])

    async def list_projects(self, owner_id: str, *, link_id: str | None = None) -> Sequence[RemoteProject]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM aura_remote_projects WHERE owner_id = $1 AND ($2::text IS NULL OR link_id = $2) "
                "ORDER BY updated_at DESC", owner_id, link_id)
        return [self._project(r) for r in rows]

    async def get_project(self, owner_id: str, link_id: str, project_id: str) -> RemoteProject | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow(
                "SELECT * FROM aura_remote_projects WHERE owner_id=$1 AND link_id=$2 AND project_id=$3", owner_id, link_id, project_id)
        return self._project(r) if r else None

    async def upsert_session(self, s: RemoteSession) -> RemoteSession:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow(
                "INSERT INTO aura_remote_sessions (owner_id, session_id, link_id, project_id, title, status, created_at, updated_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT (owner_id, session_id) DO UPDATE SET "
                "project_id=EXCLUDED.project_id, title=EXCLUDED.title, status=EXCLUDED.status, updated_at=EXCLUDED.updated_at "
                "WHERE aura_remote_sessions.link_id = EXCLUDED.link_id RETURNING *",
                s.owner_id, s.session_id, s.link_id, s.project_id, s.title, s.status, s.created_at, s.updated_at,
            )
        # No row back: the id exists under a different link of the same owner -- treat as unchanged.
        return _session(r) if r else (await self.get_session(s.owner_id, s.session_id)) or s

    async def get_session(self, owner_id: str, session_id: str) -> RemoteSession | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT * FROM aura_remote_sessions WHERE owner_id=$1 AND session_id=$2", owner_id, session_id)
        return _session(r) if r else None

    async def list_sessions(
        self, owner_id: str, *, link_id: str | None = None, project_id: str | None = None,
        status: str | None = None, limit: int = 100,
    ) -> Sequence[RemoteSession]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM aura_remote_sessions WHERE owner_id=$1 AND ($2::text IS NULL OR link_id=$2) "
                "AND ($3::text IS NULL OR project_id=$3) AND ($4::text IS NULL OR status=$4) "
                "ORDER BY updated_at DESC LIMIT $5", owner_id, link_id, project_id, status, limit)
        return [_session(r) for r in rows]

    async def session_stats(self, owner_id: str, session_id: str) -> Mapping[str, int]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            seq = await conn.fetchval("SELECT last_seq FROM aura_remote_sessions WHERE owner_id=$1 AND session_id=$2", owner_id, session_id)
            f = await conn.fetchrow(
                "SELECT count(*) AS n, COALESCE(sum(added),0) AS a, COALESCE(sum(removed),0) AS r FROM aura_remote_files "
                "WHERE owner_id=$1 AND session_id=$2", owner_id, session_id)
        return {"last_seq": int(seq or 0), "files_changed": int(f["n"]), "added": int(f["a"]), "removed": int(f["r"])}

    # -- events, files, commands ---------------------------------------------------------
    async def append_events(self, owner_id: str, session_id: str, events: Sequence[Mapping[str, Any]], at: datetime) -> int:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            last = await conn.fetchval(
                "UPDATE aura_remote_sessions SET last_seq = last_seq + $3 WHERE owner_id=$1 AND session_id=$2 RETURNING last_seq",
                owner_id, session_id, len(events))
            if last is None:
                return 0
            first = last - len(events) + 1
            await conn.executemany(
                "INSERT INTO aura_remote_events (owner_id, session_id, seq, at, kind, role, text, blocks, file) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9::jsonb)",
                [(owner_id, session_id, first + i, at, e["kind"], e.get("role"), e.get("text") or "",
                  json.dumps(list(e.get("blocks") or ())), json.dumps(e["file"]) if e.get("file") is not None else None)
                 for i, e in enumerate(events)],
            )
            await conn.execute(
                "DELETE FROM aura_remote_events WHERE owner_id=$1 AND session_id=$2 AND seq <= $3",
                owner_id, session_id, last - MAX_EVENTS_PER_SESSION)
            return int(last)

    async def list_events(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionEvent]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM aura_remote_events WHERE owner_id=$1 AND session_id=$2 AND seq > $3 ORDER BY seq LIMIT $4",
                owner_id, session_id, after, limit)
        return [SessionEvent(seq=r["seq"], at=_utc(r["at"]), kind=r["kind"], role=r["role"], text=r["text"],
                             blocks=tuple(_load(r["blocks"], [])), file=_load(r["file"], None)) for r in rows]

    async def save_file(self, owner_id: str, session_id: str, c: FileChange) -> None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_remote_files (owner_id, session_id, path, added, removed, diff, content, truncated, changed_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT (owner_id, session_id, path) DO UPDATE SET "
                "added=EXCLUDED.added, removed=EXCLUDED.removed, diff=EXCLUDED.diff, content=EXCLUDED.content, "
                "truncated=EXCLUDED.truncated, changed_at=EXCLUDED.changed_at",
                owner_id, session_id, c.path, c.added, c.removed, c.diff, c.content, c.truncated, c.changed_at)

    async def list_files(self, owner_id: str, session_id: str) -> Sequence[FileChange]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT path, added, removed, '' AS diff, NULL::text AS content, truncated, changed_at FROM aura_remote_files "
                "WHERE owner_id=$1 AND session_id=$2 ORDER BY path", owner_id, session_id)
        return [_file(r) for r in rows]

    async def get_file(self, owner_id: str, session_id: str, path: str) -> FileChange | None:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT * FROM aura_remote_files WHERE owner_id=$1 AND session_id=$2 AND path=$3", owner_id, session_id, path)
        return _file(r) if r else None

    async def add_command(self, owner_id: str, session_id: str, command_id: str, kind: str, text: str, at: datetime) -> SessionCommand:
        pool = await self._conn_pool()
        async with pool.acquire() as conn, conn.transaction():
            seq = await conn.fetchval(
                "UPDATE aura_remote_sessions SET last_cmd_seq = last_cmd_seq + 1 WHERE owner_id=$1 AND session_id=$2 RETURNING last_cmd_seq",
                owner_id, session_id)
            await conn.execute(
                "INSERT INTO aura_remote_commands (owner_id, session_id, seq, command_id, kind, text, at) VALUES ($1,$2,$3,$4,$5,$6,$7)",
                owner_id, session_id, seq, command_id, kind, text, at)
            await conn.execute(
                "DELETE FROM aura_remote_commands WHERE owner_id=$1 AND session_id=$2 AND seq <= $3",
                owner_id, session_id, seq - MAX_COMMANDS_PER_SESSION)
        return SessionCommand(seq=int(seq), command_id=command_id, kind=kind, text=text, at=at)

    async def list_commands(self, owner_id: str, session_id: str, *, after: int, limit: int) -> Sequence[SessionCommand]:
        pool = await self._conn_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM aura_remote_commands WHERE owner_id=$1 AND session_id=$2 AND seq > $3 ORDER BY seq LIMIT $4",
                owner_id, session_id, after, limit)
        return [SessionCommand(seq=r["seq"], command_id=r["command_id"], kind=r["kind"], text=r["text"], at=_utc(r["at"])) for r in rows]
