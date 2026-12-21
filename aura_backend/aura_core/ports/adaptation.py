"""Ports for the Project Twin (AP4) and blueprints (AP6). Stdlib only, async throughout."""

from __future__ import annotations

from typing import Any, Protocol, Sequence, runtime_checkable

from ..domain.adaptation_ops import AdaptationJob, DriftFinding, DriftState, JobKind
from ..domain.ausm import ProjectTwin
from ..domain.blueprint import BlueprintState
from ..domain.compilation import ActivePointer, BlueprintRecord
from ..domain.twin import LabelProposal, LabelRequest, TwinVersion

__all__ = ["TwinStore", "LabelingModel", "BlueprintStore", "AdaptationOpsStore"]


@runtime_checkable
class TwinStore(Protocol):
    """Append-only storage of Project Twin snapshots.

    :meth:`append` refuses a version that already exists (``ConflictError``) -- versions are
    never rewritten; a bad one is superseded by the next.
    """

    async def append(self, version: TwinVersion, twin: ProjectTwin) -> None: ...

    async def latest(self, project_id: str) -> TwinVersion | None: ...

    async def get(self, project_id: str, version: int) -> tuple[TwinVersion, ProjectTwin] | None: ...

    async def versions(self, project_id: str, *, limit: int = 50) -> Sequence[TwinVersion]:
        """Newest first."""
        ...


@runtime_checkable
class LabelingModel(Protocol):
    """Proposes display names and descriptions for twin elements (ADR-026).

    Optional and batch-only. It may answer for fewer elements than asked, or raise; the labeling
    pass treats either as "keep the humanised identifier" for what is missing. ``name`` becomes
    part of the provenance extractor (``llm:<name>``), so it should identify the model.
    """

    name: str

    async def propose(self, requests: Sequence[LabelRequest]) -> Sequence[LabelProposal]: ...


@runtime_checkable
class BlueprintStore(Protocol):
    """Compiled blueprint versions (AP6) and which one is live (AP7).

    :meth:`append` refuses an existing version (``ConflictError``). :meth:`transition` is a
    compare-and-set on ``state``: it refuses (``ConflictError``) unless the stored version is still
    in ``expected``. :meth:`activate` is the one atomic swap -- target to ``active``, the previous
    active version to ``superseded``, the pointer row updated -- or nothing at all.
    """

    async def append(self, record: BlueprintRecord) -> None: ...

    async def latest(self, project_id: str) -> BlueprintRecord | None: ...

    async def get(self, project_id: str, version: int) -> BlueprintRecord | None: ...

    async def versions(self, project_id: str, *, limit: int = 50) -> Sequence[BlueprintRecord]:
        """Newest first."""
        ...

    async def transition(self, record: BlueprintRecord, *, expected: BlueprintState) -> None: ...

    async def activate(self, project_id: str, version: int, *, by: str, at: str) -> ActivePointer: ...

    async def active(self, project_id: str) -> ActivePointer | None: ...


@runtime_checkable
class AdaptationOpsStore(Protocol):
    """Background jobs and drift findings (adaptation upgrade, tiers 2 and 4).

    :meth:`claim` is the one atomic step: it stores ``job`` only if no job of the same kind for
    the project is still active, and -- when ``not_since`` is given -- none was created after it,
    so two gateway workers cannot both start the same scheduled drift check. ``True`` if stored.
    """

    async def claim(self, job: AdaptationJob, *, not_since: Any = None) -> bool: ...

    async def put_job(self, job: AdaptationJob) -> None: ...

    async def get_job(self, project_id: str, job_id: str) -> AdaptationJob | None: ...

    async def jobs(self, project_id: str, *, kind: JobKind | None = None, limit: int = 20) -> Sequence[AdaptationJob]:
        """Newest first."""
        ...

    async def put_finding(self, finding: DriftFinding) -> None: ...

    async def get_finding(self, project_id: str, finding_id: str) -> DriftFinding | None: ...

    async def findings(self, project_id: str, *, state: DriftState | None = None,
                       limit: int = 50) -> Sequence[DriftFinding]:
        """Newest first."""
        ...
