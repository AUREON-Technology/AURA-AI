"""Super Admin routes for Track AP connectors (AP2, ADR-021), the Project Twin (AP4)
and blueprints (AP6).

Every route requires the Super Admin role: connecting AURA to another system is the authority
boundary the whole track rests on. The routes are always mounted -- so the route-auth suite keeps
enumerating them -- and answer 503 when ``AURA_ADAPTATION_ENABLED`` is off.

Two things these routes never do:

* **Echo a credential.** The register body is read as raw JSON and ``secret`` is moved into a
  :class:`~aura_core.domain.connectors.Credential` *before* anything validates the rest. FastAPI's
  default 422 response echoes request input (a "missing field" error echoes the whole body), so
  a credential must never reach a pydantic model. Responses carry ``has_credential``, never the
  credential or its vault reference.
* **Activate without an approval.** Registration only requests one; activation consumes it
  (``ConnectorRegistry.activate``). Decisions go through the existing approvals routes.
"""

# No `from __future__ import annotations`: FastAPI resolves `Request` (passed in, not imported)
# from the closure at definition time, the same reason `admin.py` omits it.

import json
from contextvars import ContextVar
from typing import Any, Callable

from ..domain.connectors import (
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorKind,
    ConnectorRecord,
    ConnectorState,
    Credential,
    IdentityMode,
)
from ..domain.discovery import DiscoveryBudget
from ..domain.errors import FeatureDisabledError, ValidationError
from ..domain.serialization import to_data

__all__ = ["register_adaptation_ops"]

_REGISTER_FIELDS = {
    "id", "kind", "identity_mode", "display_name", "endpoint", "options",
    "max_concurrency", "timeout_s", "row_cap", "secret",
}
_MAX_SECRET_CHARS = 4096


def register_adaptation_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    require_super_admin: Callable,
    Depends: Any,
    HTTPException: Any,
    JSONResponse: Any,
    Query: Any,
    Request: Any,
    idempotent: Any = (),
) -> None:
    from pydantic import BaseModel, Field

    # --------------------------------------------------------------- reply shapes (adaptation upgrade)
    # Documented response models for the routes the adaptation upgrade added, so the v3 contract
    # declares them (tests/unit/test_api_contract_snapshot.py). The routes still answer JSONResponse.


    class AdaptationJobView(BaseModel):
        id: str
        project_id: str
        kind: str
        state: str
        requested_by: str
        created_at: str | None
        updated_at: str | None
        finished_at: str | None
        params: dict[str, Any]
        progress: dict[str, Any]
        result: dict[str, Any] | None
        error: str | None
        cancel_requested: bool


    class AdaptationJobReply(BaseModel):
        job: AdaptationJobView


    class AdaptationJobsReply(BaseModel):
        jobs: list[AdaptationJobView]


    class DriftCounts(BaseModel):
        interval_s: float
        open: int
        paused_tools: int


    class AdaptationOverviewReply(BaseModel):
        active: dict[str, Any] | None
        latest_twin: dict[str, Any] | None
        drift: DriftCounts
        jobs: list[AdaptationJobView]


    class DriftSummaryView(BaseModel):
        id: str
        state: str
        found_at: str | None
        from_twin: int
        to_twin: int
        active_version: int
        changes: dict[str, int]
        paused_tools: int
        review_tools: int
        documents: int
        compiled_version: int | None


    class DriftFindingView(DriftSummaryView):
        project_id: str
        change_list: list[dict[str, Any]]
        affected_tools: list[dict[str, Any]]
        document_list: list[dict[str, Any]]
        decided_by: str | None
        decided_at: str | None


    class DriftListReply(BaseModel):
        findings: list[DriftSummaryView]


    class DriftFindingReply(BaseModel):
        finding: DriftFindingView


    class DriftCompileReply(BaseModel):
        finding: DriftFindingView
        summary: dict[str, Any]


    class ApprovalReply(BaseModel):
        approval: dict[str, Any]

    class ConnectorView(BaseModel):
        id: str
        kind: str
        identity_mode: str
        display_name: str
        endpoint: str
        options: dict[str, Any]
        has_credential: bool
        max_concurrency: int
        timeout_s: float
        row_cap: int
        digest: str
        state: str
        approval_id: str | None
        registered_by: str
        registered_at: str
        activated_by: str | None
        activated_at: str | None

    class ConnectorReply(BaseModel):
        connector: ConnectorView

    class ConnectorListReply(BaseModel):
        connectors: list[ConnectorView]
        supported_kinds: list[str]

    class ConnectorRegisteredReply(BaseModel):
        connector: ConnectorView
        approval: dict[str, Any]

    class ConnectorHealthView(BaseModel):
        status: str
        reason: str | None
        write_capable: bool | None
        findings: list[str]
        latency_ms: float | None

    class ConnectorHealthReply(BaseModel):
        health: ConnectorHealthView

    class DeletedReply(BaseModel):
        deleted: bool

    class DiscoverReply(BaseModel):
        summary: dict[str, Any]
        report: dict[str, Any]

    class SnapshotReply(BaseModel):
        created: bool
        version: dict[str, Any]
        diff: dict[str, Any]

    class TwinVersionsReply(BaseModel):
        versions: list[dict[str, Any]]

    class TwinVersionReply(BaseModel):
        version: dict[str, Any]
        digest: str
        elements: list[dict[str, Any]]

    class TwinPlanReply(BaseModel):
        summary: dict[str, Any]
        digest: str
        plan: dict[str, Any]

    class TwinDiffReply(BaseModel):
        model_config = {"extra": "allow"}  # the diff's own fields ride beside ``summary``
        summary: dict[str, int]

    class BlueprintSummaryReply(BaseModel):
        summary: dict[str, Any]

    class BlueprintListReply(BaseModel):
        blueprints: list[dict[str, Any]]

    class BlueprintDetailReply(BaseModel):
        summary: dict[str, Any]
        record: dict[str, Any]
        data_access: list[dict[str, Any]]

    class EvaluateReply(BaseModel):
        summary: dict[str, Any]
        evaluation: dict[str, Any]

    class EvaluationReportReply(BaseModel):
        summary: dict[str, Any]
        report: dict[str, Any]

    class ActivePointerReply(BaseModel):
        active: dict[str, Any] | None

    class ActiveBlueprintReply(BaseModel):
        model_config = {"extra": "allow"}  # readiness adds ``version``, ``digest``, ``reason``, ``knowledge``
        active: dict[str, Any] | None
        healthy: bool
        state: str


    class ActivateRequest(BaseModel):
        approval_id: str = Field(min_length=1, max_length=128)

    class DiscoverRequest(BaseModel):
        max_objects: int = Field(default=5000, ge=1, le=100_000)
        sample_rows: int = Field(default=1000, ge=0, le=100_000)
        max_profiled_columns: int = Field(default=64, ge=0, le=512)
        max_seconds: float = Field(default=120.0, ge=1.0, le=3600.0)
        sample_values: bool = False

    class BlueprintApproveRequest(BaseModel):
        approval_id: str = Field(min_length=1, max_length=128)

    class RollbackRequest(BaseModel):
        version: int | None = Field(default=None, ge=1)
        #: The version the caller saw live. A retried or repeated rollback whose expectation no
        #: longer holds is refused instead of moving the pointer again.
        expected_active_version: int | None = Field(default=None, ge=1)

    class SnapshotRequest(DiscoverRequest):
        connector_ids: list[str] | None = Field(default=None, max_length=32)

    # -- which company a request acts on ---------------------------------------------------
    # Every route below is served twice (``_Routes``): under ``/admin/...`` for the default company
    # and under ``/admin/blueprint/{company}/...`` for a named one. A dependency resolves the
    # company's runtime before the handler runs and parks it here; the helpers read it back, so a
    # handler never names a company and cannot reach another one's services.
    current: ContextVar[Any] = ContextVar("adaptation_runtime", default=None)

    def runtime() -> Any:
        bound = current.get()
        if bound is None:
            raise FeatureDisabledError(
                "the adaptation layer is disabled on this install (AURA_ADAPTATION_ENABLED)",
                feature="adaptation",
            )
        return bound

    def _enabled() -> Any:
        manager = getattr(container, "runtimes", None)
        if manager is None:
            raise FeatureDisabledError(
                "the adaptation layer is disabled on this install (AURA_ADAPTATION_ENABLED)",
                feature="adaptation",
            )
        return manager

    async def bind_default(caller=Depends(principal)) -> None:
        """Unscoped ``/admin/...``: the default company."""
        require_super_admin(caller)
        manager = _enabled()
        current.set(await manager.get(await manager.default_id(), allow_disabled=True))

    async def bind_company(company: str, caller=Depends(principal)) -> None:
        """``/admin/blueprint/{company}/...``. A Super Admin may open a switched-off company too, to
        inspect or switch it back on; anyone else is refused before the company is looked up."""
        require_super_admin(caller)
        current.set(await _enabled().get(company, allow_disabled=True))

    class _Routes:
        """Registers each handler on both URL shapes, with its own company-binding dependency."""

        def __init__(self, target: Any) -> None:
            self._target = target

        def _register(self, method: str, path: str, **kwargs: Any) -> Callable:
            extra = list(kwargs.pop("dependencies", None) or [])

            def decorator(fn: Callable) -> Callable:
                getattr(self._target, method)(path, dependencies=[Depends(bind_default), *extra], **kwargs)(fn)
                scoped = path.replace("/admin/", "/admin/blueprint/{company}/", 1)
                getattr(self._target, method)(
                    scoped, dependencies=[Depends(bind_company), *extra],
                    operation_id=f"{fn.__name__}_by_company", **kwargs)(fn)
                return fn

            return decorator

        def get(self, path: str, **kwargs: Any) -> Callable:
            return self._register("get", path, **kwargs)

        def post(self, path: str, **kwargs: Any) -> Callable:
            return self._register("post", path, **kwargs)

        def delete(self, path: str, **kwargs: Any) -> Callable:
            return self._register("delete", path, **kwargs)

    routes = _Routes(router)

    def twins() -> Any:
        return runtime().twins

    def registry() -> Any:
        return runtime().connectors

    def actor(caller: Any) -> str:
        return caller.email or caller.user_id.value

    @routes.get("/admin/connectors", response_model=ConnectorListReply)
    async def list_connectors(
        caller=Depends(principal), state: str | None = Query(default=None)
    ) -> JSONResponse:
        require_super_admin(caller)
        try:
            state_enum = ConnectorState(state) if state else None
        except ValueError as exc:
            raise ValidationError("unknown connector state", details={"state": state}) from exc
        records = await registry().list(state=state_enum)
        return JSONResponse(
            content={
                "connectors": [_record_payload(r) for r in records],
                "supported_kinds": sorted(str(k) for k in registry().supported_kinds),
            }
        )

    # Deliberately *not* idempotency-keyed: the idempotency store keeps a SHA-256 of the request
    # body, and this body carries the credential -- an unsalted hash of it is an offline
    # brute-force target for a weak password. A retried registration gets 409 (the id exists).
    @routes.post("/admin/connectors", status_code=201, response_model=ConnectorRegisteredReply)
    async def register_connector(request: Request, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        connectors = registry()
        body = await _json_object(request)
        secret = _take_secret(body)
        descriptor = _descriptor(body)
        record, approval = await connectors.register(descriptor, secret=secret, requested_by=actor(caller))
        return JSONResponse(
            status_code=201,
            content={"connector": _record_payload(record), "approval": approval.as_dict()},
        )

    @routes.get("/admin/connectors/{connector_id}", response_model=ConnectorReply)
    async def get_connector(connector_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"connector": _record_payload(await registry().get(connector_id))})

    @routes.post("/admin/connectors/{connector_id}/health", response_model=ConnectorHealthReply)
    async def check_connector(connector_id: str, caller=Depends(principal)) -> JSONResponse:
        """Test the connection. Works in any state, so a pending connector can be checked
        before anyone approves it."""
        require_super_admin(caller)
        return JSONResponse(content={"health": _health_payload(await registry().health(connector_id))})

    @routes.post("/admin/connectors/{connector_id}/request-approval", status_code=201, response_model=ApprovalReply)
    async def request_connector_approval(connector_id: str, caller=Depends(principal)) -> JSONResponse:
        """A new registration approval for a connector that is not active, for example after it
        was turned off: the approval that first activated it cannot bring it back."""
        require_super_admin(caller)
        approval = await registry().request_approval(connector_id, by=actor(caller))
        return JSONResponse(status_code=201, content={"approval": approval.as_dict()})

    @routes.post("/admin/connectors/{connector_id}/activate", dependencies=list(idempotent), response_model=ConnectorReply)
    async def activate_connector(
        connector_id: str, payload: ActivateRequest, caller=Depends(principal)
    ) -> JSONResponse:
        require_super_admin(caller)
        record = await registry().activate(connector_id, approval_id=payload.approval_id, by=actor(caller))
        return JSONResponse(content={"connector": _record_payload(record)})

    @routes.post("/admin/connectors/{connector_id}/discover", response_model=DiscoverReply)
    async def discover_connector(
        connector_id: str, caller=Depends(principal), payload: DiscoverRequest | None = None
    ) -> JSONResponse:
        """Describe an *active* connector's system (AP3). Returns the full report; everything
        human-readable in it is the target system's own text and must be rendered as text."""
        require_super_admin(caller)
        service = runtime().discovery
        budget = DiscoveryBudget(**(payload or DiscoverRequest()).model_dump())
        report = await service.discover(connector_id, budget=budget, by=actor(caller))
        return JSONResponse(content={
            "summary": {
                "source_id": report.source_id, "digest": report.digest, "counts": report.counts(),
                "truncated": report.truncated, "issues": [to_data(i) for i in report.issues],
            },
            "report": to_data(report),
        })

    @routes.post("/admin/twin/snapshot", response_model=SnapshotReply)
    async def snapshot_twin(caller=Depends(principal), payload: SnapshotRequest | None = None) -> JSONResponse:
        """Discover the active connectors, build the Project Twin and append a version (AP4).

        Returns the version record and the diff from the previous version; an unchanged system
        returns the latest version with ``created: false`` rather than a duplicate.
        """
        require_super_admin(caller)
        service = twins()
        body = payload or SnapshotRequest()
        budget = DiscoveryBudget(**body.model_dump(exclude={"connector_ids"}))
        result = await service.snapshot(by=actor(caller), budget=budget, connector_ids=body.connector_ids)
        return JSONResponse(content={
            "created": result.created, "version": to_data(result.version),
            "diff": {"summary": result.diff.summary(), **to_data(result.diff)},
        })

    @routes.get("/admin/twin/versions", response_model=TwinVersionsReply)
    async def list_twin_versions(
        caller=Depends(principal), limit: int = Query(default=50, ge=1, le=200)
    ) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"versions": [to_data(v) for v in await twins().versions(limit=limit)]})

    @routes.get("/admin/twin/versions/{version}", response_model=TwinVersionReply)
    async def get_twin_version(
        version: int, caller=Depends(principal), kind: str | None = Query(default=None, max_length=32)
    ) -> JSONResponse:
        """One stored version with its elements. Labels and descriptions are the connected
        system's own text (or a model's proposal about it) and must be rendered as text."""
        require_super_admin(caller)
        found = await twins().get(version)
        if found is None:
            raise HTTPException(status_code=404, detail="twin version not found")
        meta, twin = found
        elements = twin.elements
        if kind is not None:
            elements = tuple(e for e in elements if e.kind.value == kind)
        return JSONResponse(content={
            "version": to_data(meta), "digest": twin.digest, "elements": to_data(elements),
        })

    @routes.get("/admin/twin/versions/{version}/plan", response_model=TwinPlanReply)
    async def plan_twin_version(version: int, caller=Depends(principal)) -> JSONResponse:
        """The capability plan for one twin version (AP5): what AURA could do on this system,
        with the evidence for each selection, the reasons for each rejection and the composed
        agent proposals. Recomputed on request; nothing in it executes."""
        require_super_admin(caller)
        plan = await runtime().planner.plan(version)
        return JSONResponse(content={"summary": plan.summary(), "digest": plan.digest, "plan": to_data(plan)})

    def compiler() -> Any:
        return runtime().compiler

    @routes.post("/admin/twin/versions/{version}/compile", status_code=201, response_model=BlueprintSummaryReply)
    async def compile_twin_version(version: int, request: Request, caller=Depends(principal)) -> JSONResponse:
        """Plan and compile one twin version into a new ``proposed`` blueprint (AP6). Nothing
        becomes active: evaluation, approval and deployment are separate, later steps.

        Optional body ``{"role_bindings": {"<AURA role>": ["<twin ROLE id>", ...]}}`` (AP10):
        which AURA roles act as which discovered source roles. Bound into the blueprint, so the
        approval covers it; without it every generated agent is open to all ``project_data``.

        ``"allow_personal": ["<twin ENTITY id>", ...]``: entities whose personal columns
        (contact, money, location) the tools may show. Secret columns are never shown; every
        hidden column is listed in the version's ``dropped`` items."""
        require_super_admin(caller)
        bindings, allow_personal = await _compile_body(request)
        record = await compiler().compile(version, by=actor(caller), role_bindings=bindings,
                                          allow_personal=allow_personal)
        return JSONResponse(status_code=201, content={"summary": record.summary()})

    # Registered before "/admin/blueprints/{version}", which would otherwise match "active".
    @routes.get("/admin/blueprints/active", response_model=ActiveBlueprintReply)
    async def active_blueprint(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        service = deployment()
        return JSONResponse(content={"active": _pointer(await service.active()), **(await service.readiness())})

    @routes.get("/admin/blueprints", response_model=BlueprintListReply)
    async def list_blueprints(
        caller=Depends(principal), limit: int = Query(default=50, ge=1, le=200)
    ) -> JSONResponse:
        require_super_admin(caller)
        service = compiler()
        records = await service.versions(twins().project_id, limit=limit)
        return JSONResponse(content={"blueprints": [r.summary() for r in records]})

    @routes.get("/admin/blueprints/{version}", response_model=BlueprintDetailReply)
    async def get_blueprint(version: int, caller=Depends(principal)) -> JSONResponse:
        """One blueprint version in full: its templates, tools, agents, views, generated eval
        suites and every dropped item with its reason."""
        require_super_admin(caller)
        service = compiler()
        record = await service.get(twins().project_id, version)
        if record is None:
            raise HTTPException(status_code=404, detail="blueprint version not found")
        found = await twins().get(record.blueprint.project.twin_version)
        access = data_access(record, found[1] if found else None)
        return JSONResponse(content={"summary": record.summary(), "record": to_data(record), "data_access": access})

    def deployment() -> Any:
        return runtime().deployment

    def _pointer(pointer: Any) -> Any:
        return to_data(pointer) if pointer is not None else None

    @routes.post("/admin/blueprints/{version}/evaluate", response_model=EvaluateReply)
    async def evaluate_blueprint(version: int, caller=Depends(principal)) -> JSONResponse:
        """Run the evaluation gate (AP8). A pass -- or any result in advisory mode -- moves the
        version to ``evaluated``; an enforced failure leaves it ``proposed``. Both answer 200 with
        the gate's verdict: a blocked blueprint is an outcome, not a failed request."""
        require_super_admin(caller)
        record = await deployment().evaluate(version, by=actor(caller))
        return JSONResponse(content={"summary": record.summary(), "evaluation": record.evaluation.summary()})

    @routes.get("/admin/blueprints/{version}/evaluation", response_model=EvaluationReportReply)
    async def blueprint_evaluation(version: int, caller=Depends(principal)) -> JSONResponse:
        """The latest gate report for this version, every case with its outcome and reason."""
        require_super_admin(caller)
        record = await compiler().get(twins().project_id, version)
        if record is None:
            raise HTTPException(status_code=404, detail="blueprint version not found")
        if record.evaluation is None:
            raise HTTPException(status_code=404, detail="this version has not been evaluated")
        return JSONResponse(content={"summary": record.evaluation.summary(), "report": to_data(record.evaluation)})

    @routes.post("/admin/blueprints/{version}/request-approval", status_code=201, response_model=ApprovalReply)
    async def request_blueprint_approval(version: int, caller=Depends(principal)) -> JSONResponse:
        """Open a ``blueprint_deployment`` approval bound to this version's digest. Deciding it
        goes through the existing approvals routes, by a named person."""
        require_super_admin(caller)
        approval = await deployment().request_approval(version, by=actor(caller))
        return JSONResponse(status_code=201, content={"approval": approval.as_dict()})

    @routes.post("/admin/blueprints/{version}/approve", response_model=BlueprintSummaryReply)
    async def approve_blueprint(version: int, payload: BlueprintApproveRequest,
                                caller=Depends(principal)) -> JSONResponse:
        """``evaluated`` -> ``approved`` under a granted approval for exactly this digest."""
        require_super_admin(caller)
        record = await deployment().approve(version, approval_id=payload.approval_id, by=actor(caller))
        return JSONResponse(content={"summary": record.summary()})

    @routes.post("/admin/blueprints/{version}/deploy", response_model=ActivePointerReply)
    async def deploy_blueprint(version: int, caller=Depends(principal)) -> JSONResponse:
        """Make an approved version live: its tools, then the pointer, then the agents."""
        require_super_admin(caller)
        pointer = await deployment().deploy(version, by=actor(caller))
        return JSONResponse(content={"active": _pointer(pointer)})

    @routes.post("/admin/blueprints/rollback", response_model=ActivePointerReply)
    async def rollback_blueprint(caller=Depends(principal), payload: RollbackRequest | None = None) -> JSONResponse:
        """Return to the previous (or a named) superseded version under its own approval."""
        require_super_admin(caller)
        body = payload or RollbackRequest()
        pointer = await deployment().rollback(by=actor(caller), version=body.version,
                                              expected_active_version=body.expected_active_version)
        return JSONResponse(content={"active": _pointer(pointer)})

    @routes.get("/admin/twin/diff", response_model=TwinDiffReply)
    async def diff_twin_versions(
        caller=Depends(principal),
        from_version: int = Query(ge=1, alias="from"),
        to_version: int = Query(ge=1, alias="to"),
    ) -> JSONResponse:
        require_super_admin(caller)
        diff = await twins().diff(from_version, to_version)
        return JSONResponse(content={"summary": diff.summary(), **to_data(diff)})

    @routes.post("/admin/connectors/{connector_id}/disable", response_model=ConnectorReply)
    async def disable_connector(connector_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        record = await registry().disable(connector_id, by=actor(caller))
        return JSONResponse(content={"connector": _record_payload(record)})

    @routes.delete("/admin/connectors/{connector_id}", response_model=DeletedReply)
    async def remove_connector(connector_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"deleted": await registry().remove(connector_id, by=actor(caller))})

    # -- background jobs and the drift watch (adaptation upgrade, tiers 2 and 4) ---------------

    class JobRequest(DiscoverRequest):
        kind: str = Field(pattern="^(snapshot|evaluate|drift_check)$")
        connector_ids: list[str] | None = Field(default=None, max_length=32)
        version: int | None = Field(default=None, ge=1)

    def jobs() -> Any:
        return runtime().jobs

    def drift() -> Any:
        return runtime().drift

    @routes.post("/admin/adaptation/jobs", status_code=202, response_model=AdaptationJobReply)
    async def start_adaptation_job(payload: JobRequest, caller=Depends(principal)) -> JSONResponse:
        """Start a snapshot, a gate run (``version``) or a drift check in the background. Answers
        202 with the job at once; poll ``GET /admin/adaptation/jobs/{id}`` for progress. A second
        job of the same kind while one runs is refused (409)."""
        from ..domain.adaptation_ops import JobKind

        require_super_admin(caller)
        kind = JobKind(payload.kind)
        if kind is JobKind.EVALUATE:
            if payload.version is None:
                raise ValidationError("an evaluate job names the blueprint version")
            params: dict[str, Any] = {"version": payload.version}
        elif kind is JobKind.SNAPSHOT:
            params = payload.model_dump(exclude={"kind", "version"})
            if params.get("connector_ids") is None:
                params.pop("connector_ids", None)
        else:
            params = {}
        job = await jobs().start(kind, by=actor(caller), params=params)
        return JSONResponse(status_code=202, content={"job": job.as_dict()})

    @routes.get("/admin/adaptation/jobs", response_model=AdaptationJobsReply)
    async def list_adaptation_jobs(
        caller=Depends(principal), kind: str | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> JSONResponse:
        from ..domain.adaptation_ops import JobKind

        require_super_admin(caller)
        try:
            kind_enum = JobKind(kind) if kind else None
        except ValueError as exc:
            raise ValidationError("unknown job kind", details={"kind": kind}) from exc
        return JSONResponse(content={"jobs": [j.as_dict() for j in await jobs().list(kind=kind_enum, limit=limit)]})

    @routes.get("/admin/adaptation/jobs/{job_id}", response_model=AdaptationJobReply)
    async def get_adaptation_job(job_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        job = await jobs().get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        return JSONResponse(content={"job": job.as_dict()})

    @routes.post("/admin/adaptation/jobs/{job_id}/cancel", response_model=AdaptationJobReply)
    async def cancel_adaptation_job(job_id: str, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"job": (await jobs().cancel(job_id, by=actor(caller))).as_dict()})

    @routes.get("/admin/adaptation/overview", response_model=AdaptationOverviewReply)
    async def adaptation_overview(caller=Depends(principal)) -> JSONResponse:
        """What the Project Factory's first screen shows: the live blueprint, the latest twin, the
        drift schedule, open drift findings and the jobs running now."""
        from ..domain.adaptation_ops import DriftState

        require_super_admin(caller)
        twin_versions = await twins().versions(limit=1)
        pointer = await deployment().active()
        open_findings = await drift().findings(state=DriftState.OPEN, limit=50)
        recent = await jobs().list(limit=10)
        settings = getattr(container, "settings", None)
        interval = settings.adaptation.drift_interval_s if settings is not None else 0.0
        return JSONResponse(content={
            "active": _pointer(pointer),
            "latest_twin": to_data(twin_versions[0]) if twin_versions else None,
            "drift": {"interval_s": interval, "open": len(open_findings),
                      "paused_tools": sum(len(f.paused_tools) for f in open_findings)},
            "jobs": [j.as_dict() for j in recent],
        })

    @routes.get("/admin/adaptation/drift", response_model=DriftListReply)
    async def list_drift_findings(
        caller=Depends(principal), state: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> JSONResponse:
        from ..domain.adaptation_ops import DriftState

        require_super_admin(caller)
        try:
            state_enum = DriftState(state) if state else None
        except ValueError as exc:
            raise ValidationError("unknown drift state", details={"state": state}) from exc
        found = await drift().findings(state=state_enum, limit=limit)
        return JSONResponse(content={"findings": [f.summary() for f in found]})

    @routes.get("/admin/adaptation/drift/{finding_id}", response_model=DriftFindingReply)
    async def get_drift_finding(finding_id: str, caller=Depends(principal)) -> JSONResponse:
        """One finding in full: every change, the tools it touches and changed documents. Names in
        it are the connected system's own identifiers: render them as text."""
        require_super_admin(caller)
        return JSONResponse(content={"finding": (await drift().get(finding_id)).as_dict()})

    @routes.post("/admin/adaptation/drift/{finding_id}/dismiss", response_model=DriftFindingReply)
    async def dismiss_drift_finding(finding_id: str, caller=Depends(principal)) -> JSONResponse:
        """Keep the live version as is until the next check; paused tools resume."""
        require_super_admin(caller)
        return JSONResponse(content={"finding": (await drift().dismiss(finding_id, by=actor(caller))).as_dict()})

    @routes.post("/admin/adaptation/drift/{finding_id}/compile", status_code=201, response_model=DriftCompileReply)
    async def compile_from_drift(finding_id: str, request: Request, caller=Depends(principal)) -> JSONResponse:
        """Compile a new ``proposed`` blueprint from the finding's twin (body as for compile). It
        still needs evaluation, approval and deployment; nothing goes live from here. An empty
        body keeps the live version's role bindings and allowed personal columns."""
        require_super_admin(caller)
        if (await request.body()).strip():
            bindings, allow_personal = await _compile_body(request)
            finding, record = await drift().compile(finding_id, by=actor(caller), role_bindings=bindings,
                                                    allow_personal=allow_personal)
        else:
            finding, record = await drift().compile(finding_id, by=actor(caller))
        return JSONResponse(status_code=201, content={"finding": finding.as_dict(), "summary": record.summary()})


def data_access(record: Any, twin: Any) -> list[dict[str, Any]]:
    """Per table a blueprint reads: the columns its tools show and the ones it hides, and why.

    What the review screen's "Data this blueprint can read" table shows. Names are the connected
    system's own identifiers (render them as text)."""
    from ..domain.ausm import ElementKind

    tables: dict[tuple[str, str, str], dict[str, Any]] = {}
    entity_of: dict[tuple[str, str, str], str] = {}
    by_id: dict[str, Any] = {}
    if twin is not None:
        by_id = {e.id: e for e in twin.elements}
        for element in twin.of_kind(ElementKind.ENTITY):
            schema = element.properties.get("schema")
            name = element.properties.get("identifier")
            if isinstance(name, str):
                entity_of[(element.source_id, str(schema), name)] = element.id

    def row(connector: str, schema: str, table: str) -> dict[str, Any]:
        key = (connector, schema, table)
        if key not in tables:
            tables[key] = {"connector": connector, "schema": schema, "table": table,
                           "entity": entity_of.get(key), "shown": set(), "secret": set(), "personal": set()}
        return tables[key]

    for template in record.blueprint.templates:
        sql = template.sql
        if sql is None:
            continue
        entry = row(template.connector, sql.schema, sql.table)
        entry["shown"].update(c.name for c in sql.columns)
        entry["shown"].update(a.column for a in sql.aggregates if a.column)
        entry["shown"].update(c.column for c in sql.choices)
    for dropped in record.dropped:
        if dropped.kind != "column":
            continue
        attribute = by_id.get(dropped.key)
        entity = by_id.get(attribute.parent) if attribute is not None and attribute.parent else None
        if attribute is None or entity is None:
            continue
        entry = row(entity.source_id, str(entity.properties.get("schema")), str(entity.properties.get("identifier")))
        column = str(attribute.properties.get("identifier") or attribute.locator)
        entry["secret" if dropped.reason == "secret_column" else "personal"].add(column)
    # Personal columns this version shows because its compile allowed them for that table: the
    # review lists them as allowed, so a later recompile can keep (or withdraw) the allowance.
    from ..adaptation.exposure import Exposure, ExposurePolicy
    policy = ExposurePolicy(())
    allowed: dict[str, set[str]] = {}
    if twin is not None:
        for element in twin.of_kind(ElementKind.ATTRIBUTE):
            if element.parent and policy.exposure(element) is Exposure.PERSONAL:
                name = str(element.properties.get("identifier") or element.locator)
                allowed.setdefault(element.parent, set()).add(name)
    out = []
    for key in sorted(tables):
        entry = tables[key]
        personal_shown = sorted(entry["shown"] & allowed.get(entry["entity"] or "", set()))
        out.append({**entry, "shown": sorted(entry["shown"]), "secret": sorted(entry["secret"]),
                    "personal": sorted(entry["personal"]), "personal_shown": personal_shown})
    return out


async def _json_object(request: Any) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception as exc:
        raise ValidationError("request body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ValidationError("request body must be a JSON object")
    unknown = sorted(set(body) - _REGISTER_FIELDS)
    if unknown:
        raise ValidationError("unknown fields", details={"fields": unknown})
    return body


async def _compile_body(request: Any) -> tuple[dict[str, list[str]] | None, list[str]]:
    """``(role_bindings, allow_personal)`` from the optional compile body."""
    raw = await request.body()
    if not raw.strip():
        return None, []
    try:
        body = json.loads(raw)
    except ValueError as exc:
        raise ValidationError("request body must be a JSON object") from exc
    if not isinstance(body, dict) or set(body) - {"role_bindings", "allow_personal"}:
        raise ValidationError("the compile body takes only role_bindings and allow_personal")
    bindings = body.get("role_bindings") or {}
    if not isinstance(bindings, dict) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(r, str) for r in v)
            for k, v in bindings.items()):
        raise ValidationError("role_bindings maps an AURA role to a list of discovered role ids")
    allow = body.get("allow_personal") or []
    if not isinstance(allow, list) or len(allow) > 500 or not all(isinstance(e, str) and len(e) <= 512 for e in allow):
        raise ValidationError("allow_personal is a list of entity ids")
    return (bindings or None), sorted(set(allow))


def _take_secret(body: dict[str, Any]) -> Credential | None:
    """Remove the credential from the body before anything else can see (or echo) it."""
    raw = body.pop("secret", None)
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or len(raw) > _MAX_SECRET_CHARS:
        raise ValidationError(f"secret must be a string of at most {_MAX_SECRET_CHARS} characters")
    return Credential(raw)


def _descriptor(body: dict[str, Any]) -> ConnectorDescriptor:
    def text(name: str) -> str:
        value = body.get(name)
        if not isinstance(value, str):
            raise ValidationError(f"{name} must be a string", details={"field": name})
        return value

    def number(name: str, default: Any, kind: type) -> Any:
        value = body.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError(f"{name} must be a number", details={"field": name})
        return kind(value)

    try:
        kind = ConnectorKind(text("kind"))
        mode = IdentityMode(body.get("identity_mode", IdentityMode.SERVICE_ACCOUNT.value))
    except ValueError as exc:
        raise ValidationError(
            "unknown connector kind or identity mode",
            details={
                "kinds": [k.value for k in ConnectorKind],
                "identity_modes": [m.value for m in IdentityMode],
            },
        ) from exc
    options = body.get("options", {})
    if not isinstance(options, dict):
        raise ValidationError("options must be an object", details={"field": "options"})
    return ConnectorDescriptor(
        id=text("id"),
        kind=kind,
        identity_mode=mode,
        display_name=text("display_name"),
        endpoint=text("endpoint"),
        options=options,
        max_concurrency=number("max_concurrency", 4, int),
        timeout_s=number("timeout_s", 15.0, float),
        row_cap=number("row_cap", 1000, int),
    )


def _record_payload(record: ConnectorRecord) -> dict[str, Any]:
    d = record.descriptor
    return {
        "id": d.id,
        "kind": str(d.kind),
        "identity_mode": str(d.identity_mode),
        "display_name": d.display_name,
        "endpoint": d.endpoint,
        "options": dict(d.options),
        "has_credential": d.secret_ref is not None,
        "max_concurrency": d.max_concurrency,
        "timeout_s": d.timeout_s,
        "row_cap": d.row_cap,
        "digest": d.digest,
        "state": str(record.state),
        "approval_id": record.approval_id,
        "registered_by": record.registered_by,
        "registered_at": record.registered_at.isoformat(),
        "activated_by": record.activated_by,
        "activated_at": record.activated_at.isoformat() if record.activated_at else None,
    }


def _health_payload(health: ConnectorHealth) -> dict[str, Any]:
    return {
        "status": str(health.status),
        "reason": health.reason,
        "write_capable": health.write_capable,
        "findings": list(health.findings),
        "latency_ms": health.latency_ms,
    }
