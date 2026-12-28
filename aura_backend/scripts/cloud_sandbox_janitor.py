"""Run the cloud clean-up once (ADR-072 WP-05 and WP-07): save abandoned workspaces, expire unused
ones, reconcile the hours meter, remove stale tasks, sweep orphaned sandboxes and checkpoints, then
delete the cloud sessions unused for 30 days.

Meant for a Railway cron service **every 5 minutes** with the same variables as the gateway
(production has no Celery worker or beat):

    python scripts/cloud_sandbox_janitor.py

One job does both so that turning on the clean-up is enough to keep the notice people agree to: an
unused workspace goes after 72 hours, an unused session's record after 30 days. The 30-day pass runs
only with ``AURA_CLOUD_RETENTION_ENABLED=true`` and deletes only with ``AURA_CLOUD_RETENTION_DRY_RUN=false``
as well; with nothing due it is one query. It does not need the sandbox to be on: records made
before cloud sessions were switched off still have to go. ``scripts/cloud_session_retention.py`` runs
that pass alone.

Idempotent; overlapping runs converge. Prints the counts as JSON (the 30-day pass under
``retention``); exits 1 if any step failed (the next run retries). Alert when this stops reporting:
``docs/deployment/railway-sandboxes.md``.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def clean_up(container: Any) -> tuple[dict[str, Any], int]:
    """One pass over ``container``: what to print, and the exit code. A janitor that failed does not
    keep the 30-day pass from running, nor the other way round."""
    report: dict[str, Any] = {}
    failed = False
    janitor = getattr(container, "cloud_janitor", None)
    if janitor is None:
        report["skipped"] = "cloud sandboxes are not enabled"
    else:
        # Each janitor step catches its own failure and counts it, so this does not raise.
        report.update(await janitor.run_once())
        failed = bool(report.get("errors"))
    if container.settings.cloud_retention.enabled:
        try:
            summary = await container.cloud_retention.run_once()
        except Exception as exc:  # noqa: BLE001 -- reported and retried by the next run
            summary = {"error": type(exc).__name__}
        report["retention"] = summary
        failed = failed or bool(
            summary.get("error") or summary.get("failed") or summary.get("workspace_failed"))
    return report, 1 if failed else 0


async def _run() -> int:
    from aura_core.config import load_settings
    from aura_core.container import Container

    container = Container(load_settings())
    try:
        report, code = await clean_up(container)
    finally:
        close = getattr(container, "shutdown", None)
        if close is not None:
            await close()
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
