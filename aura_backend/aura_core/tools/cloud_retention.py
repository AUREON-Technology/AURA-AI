"""Retention, deletion and erasure of cloud sessions (ADR-072 decision 4, WP-07).

One service, three callers, one deletion path:

* ``run_once()`` -- the **30-day purge**: sessions whose last activity is at or before the cutoff.
  Idempotent and safe from any scheduler, from several places at once (each pass reads current
  state; deleting a session that is already gone is a no-op). **Dry run by default**
  (:class:`~aura_core.config.settings.CloudRetentionSettings`): it deletes only when ``enabled`` is
  true *and* ``dry_run`` is false.
* ``delete_session()`` -- the person deletes a session: the record goes with its chat and turn logs.
* ``erase_owner()`` -- account erasure: every session of the person, archived ones included.

**Order and what a failure means** (``_delete``):

1. the turn logs and the chat (the session's text lives there too) are removed first. If either
   fails, **the record is kept**: it is the only pointer a retry has, and the pass reports the
   failure (``failed``), never "deleted".
2. then the record. From here the person's session is gone locally, whatever happens next.
3. then the workspace for that repository -- only when the person has no other session left for it
   (an archived session and its successor share one checkout) -- at the vendor, through the same
   manager the 72-hour reaper uses. A vendor refusal does **not** undo step 2 and is **reported**
   (``workspace_failed``); the manager keeps its own record of the workspace on failure, so the
   janitor's reaper and orphan sweep retry it (``tools/cloud_janitor.py``). Account erasure instead
   fails loudly on a vendor refusal and keeps the account (``api/admin_platform.py``), because
   that is the one caller with nothing left to retry from.

Layering: ``tools`` reach stores through ports and injected callables only; nothing here imports an
adapter. Where it runs in production is the owner's choice (``scripts/cloud_session_retention.py``,
or ``POST /api/v3/admin/cloud-retention/run``); this module assumes no scheduler.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Awaitable, Callable

from ..domain.cloud_sessions import CloudSessionRef, repo_key, retention_cutoff, turn_log_session_key
from ..domain.identifiers import UserId
from ..observability.logging import get_logger

__all__ = ["CloudSessionRetention"]

logger = get_logger("tools.cloud_retention")

#: Per-session outcome of the workspace step, reported to the person and the operator.
WORKSPACE_NONE = "none"        # no workspace for the repository
WORKSPACE_KEPT = "kept"        # another session of theirs still uses the repository
WORKSPACE_REMOVED = "removed"
WORKSPACE_FAILED = "failed"    # the vendor refused; retried by the janitor (reaper, sweep)
WORKSPACE_SKIPPED = "skipped"  # this deployment has no cloud workspaces


class CloudSessionRetention:
    def __init__(
        self, *, store: Any, clock: Any, settings: Any,
        turn_logs: Callable[[], Any] | None = None,
        clear_chat: Callable[[str, str], Awaitable[None]] | None = None,
        workspaces: Callable[[], Any] | None = None,
    ) -> None:
        self._store = store
        self._clock = clock
        self._settings = settings
        self._turn_logs = turn_logs or (lambda: None)
        self._clear_chat = clear_chat
        self._workspaces = workspaces or (lambda: None)
        self.last_started_at: datetime | None = None
        self.last_finished_at: datetime | None = None
        self.last_summary: dict[str, Any] = {}

    # -- reporting -----------------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        """For the alert that must fire when the job stops: when the last pass finished, and how."""
        return {
            "enabled": self._settings.enabled, "dry_run": self._settings.dry_run,
            "deletes": self._settings.deletes, "retention_days": self._settings.retention_days,
            "last_started_at": self.last_started_at.isoformat() if self.last_started_at else None,
            "last_finished_at": self.last_finished_at.isoformat() if self.last_finished_at else None,
            "last_summary": dict(self.last_summary),
        }

    # -- the one deletion path -----------------------------------------------------------------

    async def _local(self, ref: CloudSessionRef) -> None:
        """Turn logs, then chat. Raises on the first failure, leaving the record in place."""
        logs = self._turn_logs()
        if logs is not None:
            await logs.purge_session(ref.owner_id, ref.session_id)
        if self._clear_chat is not None:
            await self._clear_chat(ref.owner_id, ref.session_id)

    async def _workspace(self, ref: CloudSessionRef) -> str:
        manager = self._workspaces()
        if manager is None:
            return WORKSPACE_SKIPPED
        siblings = await self._store.list_refs(owner_id=ref.owner_id, limit=1000)
        if any(r.session_id != ref.session_id and repo_key(r.repo) == repo_key(ref.repo) for r in siblings):
            return WORKSPACE_KEPT
        try:
            workspace = await manager.get(UserId(ref.owner_id), ref.repo)
            if workspace is None:
                return WORKSPACE_NONE
            await manager.destroy(workspace)
            return WORKSPACE_REMOVED
        except Exception:
            logger.warning("a cloud session's workspace could not be removed at the vendor",
                           extra={"session_id": ref.session_id}, exc_info=True)
            return WORKSPACE_FAILED

    async def _delete(self, ref: CloudSessionRef, *, with_workspace: bool = True) -> dict[str, Any]:
        """Remove one session. ``deleted`` is true only when the record is gone."""
        out: dict[str, Any] = {"session_id": ref.session_id, "deleted": False, "workspace": WORKSPACE_SKIPPED}
        try:
            await self._local(ref)
        except Exception:
            logger.warning("a cloud session's logs or chat could not be deleted; the record is kept for a retry",
                           extra={"session_id": ref.session_id}, exc_info=True)
            out["error"] = "local_cleanup_failed"
            return out
        await self._store.delete(ref.owner_id, ref.session_id)
        out["deleted"] = True
        if with_workspace:
            out["workspace"] = await self._workspace(ref)
        return out

    # -- callers -------------------------------------------------------------------------------

    async def delete_session(self, owner_id: str, session_id: str) -> dict[str, Any] | None:
        """The person deletes one of their sessions. ``None`` when it is not theirs (the route
        answers 404, as for a session that never existed)."""
        refs = await self._store.list_refs(owner_id=owner_id, session_id=session_id, limit=1)
        if not refs:
            return None
        return await self._delete(refs[0])

    async def erase_owner(self, owner_id: str) -> int:
        """Account erasure: every session of this person. Does not touch the vendor -- the
        sandbox erasure step (``WorkspaceManager.erase_owner``) already removed every workspace,
        and a failure there fails erasure on its own. **Raises** when a session could not be fully
        removed, so the caller keeps the account and the same call can be retried."""
        removed = 0
        while True:
            refs = await self._store.list_refs(owner_id=owner_id, limit=200)
            if not refs:
                return removed
            progress = 0
            for ref in refs:
                result = await self._delete(ref, with_workspace=False)
                if result["deleted"]:
                    progress += 1
            removed += progress
            if progress == 0:
                raise RuntimeError("cloud sessions could not be deleted")

    async def run_once(self, *, force_dry_run: bool = False) -> dict[str, Any]:
        """One retention pass. ``force_dry_run`` can only make it *safer* (the HTTP trigger and the
        script's ``--dry-run`` use it); nothing can force a delete the settings do not allow."""
        now = self._clock.now()
        self.last_started_at = now
        cutoff = retention_cutoff(now, self._settings.retention_days)
        deletes = self._settings.deletes and not force_dry_run
        limit = self._settings.batch_limit
        refs = list(await self._store.list_refs(inactive_before=cutoff, limit=limit + 1))
        more = len(refs) > limit
        refs = refs[:limit]
        summary: dict[str, Any] = {
            "mode": "enforce" if deletes else "dry_run", "cutoff": cutoff.isoformat(),
            "candidates": len(refs), "more": more, "deleted": 0, "failed": 0, "skipped_running": 0,
            "workspace_failed": 0,
        }
        logs = self._turn_logs()
        for ref in refs:
            if logs is not None:
                # A turn still holding the session is activity, whatever the record's clock says.
                held = await logs.session_holder(turn_log_session_key(ref.owner_id, ref.session_id))
                if held is not None:
                    summary["skipped_running"] += 1
                    continue
            if not deletes:
                continue
            result = await self._delete(ref)
            if result["deleted"]:
                summary["deleted"] += 1
                if result["workspace"] == WORKSPACE_FAILED:
                    summary["workspace_failed"] += 1
            else:
                summary["failed"] += 1
        self.last_finished_at = self._clock.now()
        self.last_summary = summary
        logger.info("cloud session retention pass complete", extra={
            k: v for k, v in summary.items() if k != "cutoff"})
        return summary
