"""Read-only orphan count for the cloud sandbox project (ADR-072 WP-11, NFR-004, gap G-16).

An *orphan* is a vendor sandbox or checkpoint, made by this platform's runner, that no record names
and that is older than a grace period (a sandbox is created *before* it is recorded, so a young
unrecorded one is normal). The predicate is the janitor's (``cloud_janitor.sweep_orphans``), so the
alert and the sweep agree on what an orphan is.

**This module deletes nothing.** Removal is the janitor's (WP-07). This only counts, so an operator
is told when the janitor is not keeping up, or is not running at all.

The vendor listing is an HTTP call, so the result is cached for ``cache_s`` and one scan runs at a
time; a scrape or a readiness probe never waits on the vendor longer than the caller's own bound.
:meth:`snapshot` returns what the last scan found and **never** calls the vendor: readiness uses it.
A failed scan is reported as failed (``ok=False``), never as zero orphans.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..observability.logging import get_logger

__all__ = ["CloudOrphanMonitor", "OrphanReport"]

logger = get_logger("tools.cloud_orphans")


@dataclass(frozen=True, slots=True)
class OrphanReport:
    ok: bool
    scanned_at: datetime
    sandboxes: int = 0
    checkpoints: int = 0
    oldest_age_s: float = 0.0
    error: str | None = None  # an exception class name, never its message (it may name vendor internals)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "scanned_at": self.scanned_at.isoformat(), "sandboxes": self.sandboxes,
            "checkpoints": self.checkpoints, "oldest_age_s": round(self.oldest_age_s, 1),
            **({"error": self.error} if self.error else {}),
        }


class CloudOrphanMonitor:
    def __init__(
        self, *, runner: Any, store: Any, clock: Any, grace_s: float = 1800.0, cache_s: float = 300.0,
        telemetry: Any = None,
    ) -> None:
        self._runner = runner
        self._store = store
        self._clock = clock
        self._grace = timedelta(seconds=grace_s)
        self._cache_s = cache_s
        self._telemetry = telemetry
        self._last: OrphanReport | None = None
        self._lock = asyncio.Lock()

    def snapshot(self) -> OrphanReport | None:
        """The last scan's result, or ``None`` before the first. Never touches the vendor."""
        return self._last

    async def scan(self, *, force: bool = False) -> OrphanReport:
        """Count orphans now, or return the cached result if it is younger than ``cache_s``."""
        async with self._lock:
            now = self._clock.now()
            last = self._last
            if not force and last is not None and (now - last.scanned_at).total_seconds() < self._cache_s:
                return last
            report = await self._scan(now)
            self._last = report
            if self._telemetry is not None and report.ok:
                self._telemetry.orphans_found(sandboxes=report.sandboxes, checkpoints=report.checkpoints)
            return report

    async def _scan(self, now: datetime) -> OrphanReport:
        inventory = getattr(self._runner, "vendor_inventory", None)
        if inventory is None:
            return OrphanReport(False, now, error="NoInventory")
        try:
            rows = await self._store.list_rows()
            sandboxes, checkpoints = await inventory()
        except Exception as exc:
            logger.warning("cloud orphan scan failed", extra={"error": type(exc).__name__})
            return OrphanReport(False, now, error=type(exc).__name__)
        cutoff = now - self._grace
        known_sandboxes = {r.sandbox_id for r in rows if r.sandbox_id}
        known_checkpoints = {n for r in rows for n in (r.checkpoint_name, r.saving_name) if n}

        def orphans(found: list, known: set) -> list[datetime]:
            # No creation time means "just made, not yet recorded" cannot be told from "lost":
            # not counted, exactly as the janitor does not remove it.
            return [created for ident, created in found
                    if ident not in known and created is not None and created <= cutoff]

        lost_sandboxes = orphans(sandboxes, known_sandboxes)
        lost_checkpoints = orphans(checkpoints, known_checkpoints)
        oldest = min([*lost_sandboxes, *lost_checkpoints], default=None)
        return OrphanReport(
            True, now, sandboxes=len(lost_sandboxes), checkpoints=len(lost_checkpoints),
            oldest_age_s=0.0 if oldest is None else (now - oldest).total_seconds(),
        )
