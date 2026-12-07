"""The cloud sandbox janitor: one idempotent pass that keeps the platform and the vendor in step.

``CloudSandboxJanitor.run_once()`` is the **only** entry point, and it is safe to run from any
scheduler, as often as you like, from several places at once: every step reads current state and
acts on what it finds. It does four things, in the order that loses the least:

1. **Saves** running workspaces whose turn plainly ended without saving them (a crash, a client
   that went away, a save that failed on the turn's own end), and removes workspaces unused for the
   TTL (72 hours): ``WorkspaceManager.reap``.
2. **Reconciles the hours meter** with the sandbox records: opens a span for a sandbox nobody
   recorded, closes one whose sandbox is gone (:meth:`MeteredCloudSandboxStore.reconcile`).
3. **Removes stale tasks**: a single-task sandbox that outlived any plausible turn.
4. **Sweeps orphans**: sandboxes and checkpoints at the vendor that no record names, from a crash
   between a vendor call and the write that records it. Only objects older than a grace period are
   touched (a sandbox is created *before* it is recorded) and only names this runner makes.

**Where it must run.** Production has no Celery worker or beat today (ADR-072 decision 4), and this
change adds no infrastructure. The owner chooses the scheduler; ``scripts/cloud_sandbox_janitor.py``
is the command to schedule (a Railway cron service, or any cron that can reach the gateway's
environment). It should run **every 5 minutes**: the stale-save step bounds how long a failed save
lingers, and the sweep bounds how long an orphan costs money. :meth:`status` reports when it last
completed, for the alert that must fire when it stops (``docs/deployment/railway-sandboxes.md``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..observability.logging import get_logger

__all__ = ["CloudSandboxJanitor"]

logger = get_logger("tools.cloud_janitor")


class CloudSandboxJanitor:
    def __init__(
        self, *, manager: Any, runner: Any, store: Any, clock: Any,
        orphan_grace_s: float = 1800.0, task_max_age_s: float = 6 * 3600.0, run_sink: Any = None,
    ) -> None:
        self._manager = manager
        self._runner = runner
        self._store = store
        self._clock = clock
        self._grace = timedelta(seconds=orphan_grace_s)
        self._task_max_age = timedelta(seconds=task_max_age_s)
        self._run_sink = run_sink
        self.last_started_at: datetime | None = None
        self.last_finished_at: datetime | None = None
        self.last_summary: dict[str, int] = {}

    def status(self) -> dict[str, Any]:
        """For a health check: when the last pass finished and whether it had errors."""
        return {
            "last_started_at": self.last_started_at.isoformat() if self.last_started_at else None,
            "last_finished_at": self.last_finished_at.isoformat() if self.last_finished_at else None,
            "last_summary": dict(self.last_summary),
        }

    async def run_once(self) -> dict[str, int]:
        now = self._clock.now()
        self.last_started_at = now
        summary: dict[str, int] = {"errors": 0}

        async def step(name: str, work: Any) -> None:
            try:
                for key, value in (await work()).items():
                    summary[key] = summary.get(key, 0) + int(value)
            except Exception:
                summary["errors"] += 1
                logger.warning("a cloud sandbox janitor step failed", extra={"step": name},
                               exc_info=True)

        await step("reap", lambda: self._manager.reap(run_sink=self._run_sink))
        reconcile = getattr(self._store, "reconcile", None)
        if reconcile is not None:
            await step("meter", reconcile)
        await step("stale_tasks", self.remove_stale_tasks)
        await step("orphans", self.sweep_orphans)

        self.last_finished_at = self._clock.now()
        self.last_summary = summary
        if any(summary.values()):
            logger.info("cloud sandbox janitor pass complete", extra=summary)
        return summary

    async def remove_stale_tasks(self) -> dict[str, int]:
        cutoff = self._clock.now() - self._task_max_age
        removed = 0
        for row in await self._store.list_rows():
            if row.kind != "task" or row.sandbox_id is None or row.booted_at is None:
                continue
            if row.booted_at <= cutoff:
                await self._runner.destroy(_handle(row.key))
                removed += 1
        return {"stale_tasks_removed": removed}

    async def sweep_orphans(self) -> dict[str, int]:
        """Destroy vendor sandboxes and checkpoints that no record names."""
        inventory = getattr(self._runner, "vendor_inventory", None)
        if inventory is None:
            return {}
        cutoff = self._clock.now() - self._grace
        rows = await self._store.list_rows()
        known_sandboxes = {r.sandbox_id for r in rows if r.sandbox_id}
        known_checkpoints = {n for r in rows for n in (r.checkpoint_name, r.saving_name) if n}
        sandboxes, checkpoints = await inventory()
        orphans = {"orphan_sandboxes": 0, "orphan_checkpoints": 0}
        failures = 0
        for ident, created in sandboxes:
            # No creation time means no way to tell "just made, not yet recorded" from "lost".
            if ident in known_sandboxes or created is None or created > cutoff:
                continue
            try:
                await self._runner.destroy_vendor_sandbox(ident)
                orphans["orphan_sandboxes"] += 1
            except Exception:
                failures += 1
                logger.warning("could not destroy an orphaned sandbox", exc_info=True)
        for name, created in checkpoints:
            if name in known_checkpoints or created is None or created > cutoff:
                continue
            try:
                await self._runner.delete_vendor_checkpoint(name)
                orphans["orphan_checkpoints"] += 1
            except Exception:
                failures += 1
                logger.warning("could not delete an orphaned checkpoint", exc_info=True)
        if failures:
            orphans["errors"] = failures
        return orphans


def _handle(key: str) -> Any:
    from ..ports.coding import SandboxHandle

    return SandboxHandle(task_id=key)
