"""Background jobs and drift findings for the adaptation layer (adaptation upgrade, tiers 2 and 4).

Stdlib only (``domain/`` rule). A :class:`AdaptationJob` is one long piece of adaptation work --
a twin snapshot, a gate run, a drift check -- that used to run inside the HTTP request and now runs
in the background, with its progress and outcome stored so any gateway worker can answer "how is
it going". A :class:`DriftFinding` is what one drift check found: how the connected system's
structure moved away from the twin the live blueprint was compiled from, which generated tools
that touches, and which of them are paused until someone decides.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Mapping

from .errors import ValidationError

__all__ = [
    "JobKind", "JobState", "AdaptationJob", "DriftState", "DriftFinding", "ACTIVE_JOB_STATES",
    "OPEN_DRIFT_STATES",
]


class JobKind(str, enum.Enum):
    SNAPSHOT = "snapshot"
    EVALUATE = "evaluate"
    DRIFT_CHECK = "drift_check"

    def __str__(self) -> str:
        return self.value


class JobState(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    #: The worker that ran it stopped (restart, crash) before it finished: its heartbeat went
    #: stale. Nothing it did is rolled back; the step it was in simply did not complete.
    INTERRUPTED = "interrupted"

    def __str__(self) -> str:
        return self.value


ACTIVE_JOB_STATES = frozenset({JobState.QUEUED, JobState.RUNNING})


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


@dataclass(frozen=True, slots=True)
class AdaptationJob:
    id: str
    project_id: str
    kind: JobKind
    state: JobState
    requested_by: str
    created_at: datetime
    updated_at: datetime
    params: Mapping[str, Any] = field(default_factory=dict)
    #: ``{"step": "...", "done": n, "total": m}``: what it is doing now, for the progress bar.
    progress: Mapping[str, Any] = field(default_factory=dict)
    result: Mapping[str, Any] | None = None
    #: A short code or sentence safe to show an operator; never a vendor message.
    error: str | None = None
    finished_at: datetime | None = None
    cancel_requested: bool = False

    def __post_init__(self) -> None:
        if not self.id or not self.project_id or not self.requested_by:
            raise ValidationError("a job needs an id, a project and who asked for it")

    @property
    def active(self) -> bool:
        return self.state in ACTIVE_JOB_STATES

    def with_progress(self, at: datetime, **progress: Any) -> "AdaptationJob":
        return replace(self, progress={**self.progress, **progress}, updated_at=at)

    def finished(self, state: JobState, at: datetime, *, result: Mapping[str, Any] | None = None,
                 error: str | None = None) -> "AdaptationJob":
        return replace(self, state=state, updated_at=at, finished_at=at, result=result, error=error)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "project_id": self.project_id, "kind": self.kind.value, "state": self.state.value,
            "requested_by": self.requested_by, "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at), "finished_at": _iso(self.finished_at),
            "params": dict(self.params), "progress": dict(self.progress),
            "result": dict(self.result) if self.result is not None else None, "error": self.error,
            "cancel_requested": self.cancel_requested,
        }


class DriftState(str, enum.Enum):
    #: Waiting for a decision. Its paused tools stay paused.
    OPEN = "open"
    #: A new blueprint version was compiled from it; review and deploy that version.
    COMPILED = "compiled"
    #: The Super Admin chose to keep going as is until the next check: tools resume.
    DISMISSED = "dismissed"
    #: A later check no longer sees the change (it was undone, or a newer finding covers it).
    RESOLVED = "resolved"

    def __str__(self) -> str:
        return self.value


#: A finding in these states still pauses its tools.
OPEN_DRIFT_STATES = frozenset({DriftState.OPEN})


@dataclass(frozen=True, slots=True)
class DriftFinding:
    id: str
    project_id: str
    state: DriftState
    found_at: datetime
    #: The twin the live blueprint was compiled from, and the one this check saw.
    from_twin: int
    to_twin: int
    active_version: int
    #: ``[{"element": id, "kind": "...", "change": "added|removed|changed|renamed", "name": "...",
    #: "fields": [...], "new_element": id}]``: one entry per structural change, in id order.
    changes: tuple[Mapping[str, Any], ...] = ()
    #: ``[{"tool": name, "capability": key, "effect": "paused|review"}]``: the live tools a change
    #: touches. ``paused``: what the tool reads is gone or renamed, so a call would fail or read the
    #: wrong thing. ``review``: what it reads changed shape but is still there.
    affected_tools: tuple[Mapping[str, Any], ...] = ()
    #: ``[{"element": id, "name": "..."}]``: project documents whose content changed since approval.
    documents: tuple[Mapping[str, Any], ...] = ()
    decided_by: str | None = None
    decided_at: datetime | None = None
    compiled_version: int | None = None

    @property
    def paused_tools(self) -> frozenset[str]:
        return frozenset(str(t["tool"]) for t in self.affected_tools if t.get("effect") == "paused")

    def summary(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for change in self.changes:
            counts[str(change.get("change"))] = counts.get(str(change.get("change")), 0) + 1
        return {
            "id": self.id, "state": self.state.value, "found_at": _iso(self.found_at),
            "from_twin": self.from_twin, "to_twin": self.to_twin, "active_version": self.active_version,
            "changes": counts, "paused_tools": len(self.paused_tools),
            "review_tools": sum(1 for t in self.affected_tools if t.get("effect") == "review"),
            "documents": len(self.documents), "compiled_version": self.compiled_version,
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            **self.summary(), "project_id": self.project_id,
            "change_list": [dict(c) for c in self.changes],
            "affected_tools": [dict(t) for t in self.affected_tools],
            "document_list": [dict(d) for d in self.documents],
            "decided_by": self.decided_by, "decided_at": _iso(self.decided_at),
        }
