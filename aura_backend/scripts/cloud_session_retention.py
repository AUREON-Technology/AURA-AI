"""Run the cloud session retention pass once (ADR-072 WP-07): sessions 30 days past their last
activity are deleted with their chat and turn logs.

Scheduler-agnostic: any cron that can reach the gateway's environment (a Railway cron service, a
GitHub Actions schedule on a runner with the variables, ``cron`` on a VPS). Daily is enough; it is
idempotent and overlapping runs converge. Production has no Celery worker or beat (ADR-072 §4),
so the owner decides where this runs -- or calls ``POST /api/v3/admin/cloud-retention/run``.

    python scripts/cloud_session_retention.py             # as the settings say
    python scripts/cloud_session_retention.py --dry-run   # report only, whatever the settings say

**Dry run by default.** It deletes only with ``AURA_CLOUD_RETENTION_ENABLED=true`` *and*
``AURA_CLOUD_RETENTION_DRY_RUN=false``. Prints the pass's counts as JSON; exits 1 when a session
could not be deleted (the next run retries) so the scheduler shows a failure.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def _run(force_dry_run: bool) -> int:
    from aura_core.config import load_settings
    from aura_core.container import Container

    container = Container(load_settings())
    try:
        summary = await container.cloud_retention.run_once(force_dry_run=force_dry_run)
    finally:
        close = getattr(container, "shutdown", None)
        if close is not None:
            await close()
    print(json.dumps(summary))
    return 1 if summary.get("failed") or summary.get("workspace_failed") else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run("--dry-run" in sys.argv[1:])))
