"""Run the cloud sandbox janitor once (ADR-072 WP-05): save abandoned workspaces, expire unused
ones, reconcile the hours meter, remove stale tasks, sweep orphaned sandboxes and checkpoints.

Meant for a Railway cron service **every 5 minutes** with the same variables as the gateway
(production has no Celery worker or beat):

    python scripts/cloud_sandbox_janitor.py

Idempotent; overlapping runs converge. Prints the pass's counts as JSON; exits 1 if any step failed
(the next run retries). Alert when this stops reporting: ``docs/deployment/railway-sandboxes.md``.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def _run() -> int:
    from aura_core.config import load_settings
    from aura_core.container import Container

    container = Container(load_settings())
    janitor = getattr(container, "cloud_janitor", None)
    if janitor is None:
        print(json.dumps({"skipped": "cloud sandboxes are not enabled"}))
        return 0
    try:
        counts = await janitor.run_once()
    finally:
        close = getattr(container, "shutdown", None)
        if close is not None:
            await close()
    print(json.dumps(counts))
    return 1 if counts.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
