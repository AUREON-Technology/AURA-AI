"""In-memory ``CloudSessionStore`` -- a real implementation, what the default test run uses."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime
from typing import Callable, Sequence

from ..domain.cloud_sessions import CloudSession, CloudSessionPayload, CloudSessionRef, repo_key, require_status

__all__ = ["InMemoryCloudSessionStore"]


class InMemoryCloudSessionStore:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._rows: dict[tuple[str, str], CloudSession] = {}  # (owner_id, session_id)

    def _open_for(self, owner_id: str, key: str) -> CloudSession | None:
        for (owner, _), row in self._rows.items():
            if owner == owner_id and row.is_open and repo_key(row.repo) == key:
                return row
        return None

    async def create_or_get(self, session: CloudSession) -> tuple[CloudSession, bool]:
        require_status(session.status)
        async with self._lock:
            if session.is_open:
                existing = self._open_for(session.owner_id, repo_key(session.repo))
                if existing is not None:
                    return existing, False
            self._rows[(session.owner_id, session.session_id)] = session
            return session, True

    async def get(self, owner_id: str, session_id: str) -> CloudSession | None:
        return self._rows.get((owner_id, session_id))

    async def list(self, owner_id: str, *, include_archived: bool = False, limit: int = 100) -> Sequence[CloudSession]:
        rows = [r for (o, _), r in self._rows.items() if o == owner_id and (include_archived or r.is_open)]
        rows.sort(key=lambda r: r.last_activity_at, reverse=True)
        return rows[:limit]

    async def update(
        self, owner_id: str, session_id: str, *, at: datetime, status: str | None = None,
        payload: CloudSessionPayload | None = None, if_updated_at: datetime | None = None,
    ) -> CloudSession | None:
        if status is not None:
            require_status(status)
        async with self._lock:
            row = self._rows.get((owner_id, session_id))
            if row is None or (if_updated_at is not None and row.updated_at != if_updated_at):
                return None
            row = replace(row, updated_at=at, last_activity_at=at, status=status or row.status,
                          payload=payload if payload is not None else row.payload)
            self._rows[(owner_id, session_id)] = row
            return row

    async def edit_payload(
        self, owner_id: str, session_id: str, edit: Callable[[CloudSessionPayload], CloudSessionPayload], *,
        at: datetime,
    ) -> CloudSession | None:
        async with self._lock:
            row = self._rows.get((owner_id, session_id))
            if row is None:
                return None
            row = replace(row, payload=edit(row.payload).validated(), updated_at=at, last_activity_at=at)
            self._rows[(owner_id, session_id)] = row
            return row

    async def archive(self, owner_id: str, session_id: str, at: datetime) -> CloudSession | None:
        async with self._lock:
            row = self._rows.get((owner_id, session_id))
            if row is None:
                return None
            if row.is_open:
                row = replace(row, archived_at=at, updated_at=at)
                self._rows[(owner_id, session_id)] = row
            return row

    async def delete(self, owner_id: str, session_id: str) -> bool:
        async with self._lock:
            return self._rows.pop((owner_id, session_id), None) is not None

    async def list_refs(
        self, *, owner_id: str | None = None, session_id: str | None = None,
        inactive_before: datetime | None = None, limit: int = 100,
    ) -> Sequence[CloudSessionRef]:
        rows = [
            r for r in list(self._rows.values())
            if (owner_id is None or r.owner_id == owner_id) and (session_id is None or r.session_id == session_id)
            and (inactive_before is None or r.last_activity_at <= inactive_before)
        ]
        rows.sort(key=lambda r: (r.last_activity_at, r.session_id))
        return [CloudSessionRef(r.session_id, r.owner_id, r.repo, r.last_activity_at, r.archived_at)
                for r in rows[:limit]]
