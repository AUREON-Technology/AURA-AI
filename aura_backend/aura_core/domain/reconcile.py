"""The result of comparing a canonical store with its derived vector index (KAN-231).

Postgres is canonical for memory and knowledge; Qdrant holds derived points. They are written one
after the other with no transaction, so they drift: a failed upsert leaves a row with no point, a
failed delete leaves a point with no row. A reconciler measures that and (optionally) repairs it.
Stdlib only, like the rest of ``domain``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

__all__ = ["DriftReport", "DRIFT_ALERT_THRESHOLD", "publish_drift"]

#: The fraction of a store's points that may disagree with Postgres before ``AuraVectorDrift`` fires
#: (``deploy/monitoring/alerts/aura.yml``; a test pins the two together). A handful of in-flight
#: writes is normal; a twentieth of the index is not.
DRIFT_ALERT_THRESHOLD = 0.05


@dataclass
class DriftReport:
    store: str                      # "memory" | "knowledge"
    index: str = ""
    repair: bool = False
    skipped: str | None = None      # why nothing was compared (e.g. the index is not ready)
    owners: int = 0
    expected: int = 0               # points Postgres says should exist
    indexed: int = 0                # points the index holds
    missing: int = 0                # expected, but absent from the index
    orphans: int = 0                # in the index, but not expected (deleted, superseded, expired)
    repaired: int = 0               # missing points re-embedded and written
    removed: int = 0                # orphan points deleted
    failures: int = 0               # batches that could not be repaired
    duration_ms: float = 0.0
    by_owner: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def drift_ratio(self) -> float:
        """Disagreeing points over everything either side knows of: 0 when in step, 1 when disjoint."""
        total = self.expected + self.orphans
        return (self.missing + self.orphans) / total if total else 0.0

    @property
    def in_step(self) -> bool:
        return self.skipped is None and self.missing == 0 and self.orphans == 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "store": self.store, "index": self.index, "repair": self.repair, "skipped": self.skipped,
            "owners": self.owners, "expected": self.expected, "indexed": self.indexed,
            "missing": self.missing, "orphans": self.orphans, "repaired": self.repaired,
            "removed": self.removed, "failures": self.failures,
            "drift_ratio": round(self.drift_ratio, 4), "duration_ms": round(self.duration_ms, 1),
            "worst_owners": sorted(
                ({"owner": o, **c} for o, c in self.by_owner.items() if c["missing"] or c["orphans"]),
                key=lambda e: e["missing"] + e["orphans"], reverse=True)[:10],
        }


def publish_drift(metrics: Any, report: DriftReport) -> None:
    """The drift as measured (before any repair), so a run that repaired something still leaves the
    evidence on the gauge until the next run; and what the repair did, as counters."""
    if metrics is None:
        return
    metrics.vector_drift_ratio.labels(store=report.store).set(report.drift_ratio)
    metrics.vector_drift_points.labels(store=report.store, kind="missing").set(report.missing)
    metrics.vector_drift_points.labels(store=report.store, kind="orphan").set(report.orphans)
    metrics.vector_reconcile_repaired_total.labels(store=report.store, kind="missing").inc(report.repaired)
    metrics.vector_reconcile_repaired_total.labels(store=report.store, kind="orphan").inc(report.removed)
    if report.skipped is None and report.failures == 0:
        metrics.vector_reconcile_last_success_timestamp.labels(store=report.store).set(time.time())
