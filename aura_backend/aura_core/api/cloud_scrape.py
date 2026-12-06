"""Cloud sandbox gauges, read from the records when Prometheus scrapes (ADR-072 WP-11, NFR-004).

Same shape as the outbox gauges in ``v3.refresh_scrape_gauges``: the facts live in the database and
at the vendor, not in this process, so they are read at scrape time, each read bounded, and a
failure leaves the previous value (or none) rather than failing the scrape.

Nothing here runs unless the cloud sandbox runner exists, and every gauge is labelled, so a
deployment with the cloud flags off exports no new series.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

__all__ = ["refresh_cloud_gauges"]

logger = logging.getLogger(__name__)

#: One read's bound. The orphan scan calls the vendor, so it gets more; it is also cached.
READ_TIMEOUT_S = 2.0
ORPHAN_SCAN_TIMEOUT_S = 8.0
_HOUR = 3600.0


async def refresh_cloud_gauges(container: Any) -> None:
    if getattr(container, "cloud_sandbox_runner", None) is None:
        return
    await asyncio.gather(_census(container), _orphans(container), return_exceptions=True)


async def _census(container: Any) -> None:
    metrics, usage, allowance = container.metrics, container.sandbox_usage, container.cloud_allowance
    try:
        from ..domain.cloud_sandbox import month_bounds

        now = container.clock.now()
        start, end, _period = month_bounds(now)
        running = await asyncio.wait_for(usage.running_count(), READ_TIMEOUT_S)
        used_s = await asyncio.wait_for(usage.seconds_used(start=start, end=end, now=now), READ_TIMEOUT_S)
        rows = await asyncio.wait_for(container.cloud_sandbox_records.list_rows(), READ_TIMEOUT_S)
        saved = sum(1 for r in rows if r.sandbox_id is None and r.checkpoint_name)
        metrics.cloud_sandboxes.labels(state="running").set(running)
        metrics.cloud_sandboxes.labels(state="saved").set(saved)
        limits = allowance.limits
        metrics.cloud_sandbox_limit.labels(kind="max_running").set(limits.platform_max_running)
        metrics.cloud_sandbox_hours.labels(kind="used").set(round(used_s / _HOUR, 4))
        metrics.cloud_sandbox_hours.labels(kind="cap").set(limits.platform_hours)
    except Exception:
        logger.debug("cloud census gauge refresh failed", exc_info=True)


async def _orphans(container: Any) -> None:
    monitor, metrics = getattr(container, "cloud_orphans", None), container.metrics
    if monitor is None:
        return
    try:
        report = await asyncio.wait_for(monitor.scan(), ORPHAN_SCAN_TIMEOUT_S)
    except Exception:
        # A scan that timed out is not "zero orphans": say the reading is not trustworthy.
        metrics.cloud_orphan_scan_ok.labels(source="broker").set(0)
        logger.debug("cloud orphan scan did not finish within the scrape", exc_info=True)
        return
    metrics.cloud_orphan_scan_ok.labels(source="broker").set(1 if report.ok else 0)
    if report.ok:
        metrics.cloud_orphans.labels(kind="sandbox").set(report.sandboxes)
        metrics.cloud_orphans.labels(kind="checkpoint").set(report.checkpoints)
        age = (container.clock.now() - report.scanned_at).total_seconds()
        metrics.cloud_orphan_scan_age.labels(source="broker").set(max(0.0, age))
