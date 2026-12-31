"""Keep a cloud session's changed files when its message ends (``domain/saved_changes.py``).

``WorkspaceManager`` calls :meth:`SavedChangesKeeper.keep` just before it puts a workspace to sleep, while
the files can still be read. It must not fail or hold up that: a list that cannot be made is not saved, the
one before it stays, and the wait is bounded.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any, Callable

from ..domain.cloud_sessions import repo_key
from ..domain.errors import NotFoundError
from ..domain.saved_changes import MAX_FILE_DIFF_CHARS, SavedChanges
from ..observability.logging import get_logger
from ..safety.guards import redact_secrets
from .workspace_changes import ChangeSet, list_changes, locate_checkout, read_diffs

__all__ = ["SavedChangesKeeper"]

logger = get_logger("saved_changes")

#: The most a turn's end waits for the list. The workspace is saved whether or not it came.
_KEEP_TIMEOUT_S = 25.0


class SavedChangesKeeper:
    def __init__(self, sessions: Any, clock: Callable[[], Any], *, keep_for: timedelta) -> None:
        self._sessions = sessions
        self._clock = clock
        self._keep_for = keep_for

    async def keep(self, user_id: Any, repo: str, runner: Any, handle: Any) -> None:
        """Never raises."""
        try:
            await asyncio.wait_for(self._keep(user_id.value, repo, runner, handle), _KEEP_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            logger.warning("a cloud session's changed files could not be saved", exc_info=True)

    async def _keep(self, owner_id: str, repo: str, runner: Any, handle: Any) -> None:
        awake = getattr(runner, "workspace_awake", None)
        if awake is not None and not await awake(handle):
            return  # nothing ran in it, so nothing changed since the list before
        session_id = await self._session_of(owner_id, repo)
        if session_id is None:
            return  # a workspace no session is open on: nobody has a page to read it from
        try:
            checkout = await locate_checkout(runner, handle, repo)
        except NotFoundError:
            return
        changes = await list_changes(runner, handle, checkout)
        diffs = await read_diffs(runner, handle, changes, max_chars=MAX_FILE_DIFF_CHARS)
        saved = SavedChanges.of(
            [self._row(changes, f, diffs) for f in changes.files], at=self._clock(), keep=self._keep_for,
            truncated=changes.truncated, omitted=changes.omitted, pushed=changes.pushed, checkout=checkout,
        ).as_mapping()
        await self._sessions.edit_payload(
            owner_id, session_id, lambda p: replace(p, changes=saved), at=self._clock())

    async def _session_of(self, owner_id: str, repo: str) -> str | None:
        for ref in await self._sessions.list_refs(owner_id=owner_id, limit=500):
            if ref.archived_at is None and repo_key(ref.repo) == repo_key(repo):
                return ref.session_id
        return None

    @staticmethod
    def _row(changes: ChangeSet, entry: Any, diffs: dict[str, tuple[str | None, str | None]]) -> dict[str, Any]:
        row = entry.as_dict()
        if entry.secret:
            return {**row, "diff": None, "withheld": "secret"}
        diff, withheld = diffs.get(entry.path, (None, "too_large"))
        # A key typed into an ordinary file is not kept either.
        return {**row, "diff": redact_secrets(diff)[0].replace("\x00", "") if diff else None, "withheld": withheld}
