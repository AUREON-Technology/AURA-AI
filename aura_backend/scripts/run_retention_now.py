#!/usr/bin/env python3
"""Run the retention purges once, now, and say what they did (KAN-83).

    railway ssh -- python /app/scripts/run_retention_now.py

The same code Celery Beat runs nightly (``tasks._run_retention_purge``: audit events, turn
telemetry and agent run history past ``AURA_AUDIT_RETENTION_DAYS`` /
``AURA_TELEMETRY_RETENTION_DAYS`` / ``AURA_AGENT_RUN_RETENTION_DAYS``, ``0`` keeps a table) plus the idempotency-key purge. Use it to prove retention works on Railway *before* a Beat
service exists, and again after, to see that the nightly run left nothing for it to do (all
counts 0). Prints one JSON line: the effective retention, and the rows removed. Counts only.
Exit 0 on success, 1 if a purge raised.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def run() -> dict:
    import tasks  # noqa: PLC0415 - imports the worker wiring; only needed when run

    container = await tasks._ensure_worker_container()
    observability = container.settings.observability
    out: dict = {
        "audit_retention_days": observability.audit_retention_days,
        "telemetry_retention_days": observability.telemetry_retention_days,
        "agent_run_retention_days": observability.agent_run_retention_days,
    }
    out["retention"] = await tasks._run_retention_purge()
    out["idempotency"] = await tasks._run_idempotency_purge()
    return out


def main() -> int:
    try:
        report = asyncio.run(run())
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": type(exc).__name__, "detail": str(exc)[:300]}))
        return 1
    print(json.dumps({"ok": True, **report}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
