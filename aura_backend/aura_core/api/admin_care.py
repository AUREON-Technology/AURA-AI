"""SuperAdmin: system care (ADR-093), behind the console's System care pages.

    GET  /admin/care                       the runner, the schedule, the current and last run, open faults by seriousness
    PUT  /admin/care/schedule              when Analysis & Fix runs: an interval, or times on weekdays
    POST /admin/care/schedule/preview      the next times of a schedule that is not saved
    PUT  /admin/care/paused                stop or go on with the schedule (the button works either way)
    POST /admin/care/runs                  the button: start a run now
    GET  /admin/care/runs                  the history of runs
    GET  /admin/care/faults                what was found
    POST /admin/care/faults/{id}/set-aside leave a fault alone
    POST /admin/care/faults/{id}/reopen    and take that back
    GET  /admin/care/map                   every module and part
    PUT  /admin/care/alerts                whether the caller's phone is told about a critical fault

A run only looks. Nothing here reaches a model, a tool or the code.
"""

# No `from __future__ import annotations`: the models are defined inside the register function, and
# FastAPI must resolve the handlers' annotations at decoration time (as in v3.py).
from datetime import datetime
from typing import Any, Callable

from ..domain.agent_schedules import ScheduleRule
from ..domain.care import CareJob

__all__ = ["register_care_ops"]


def register_care_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable, audit_admin: Callable,
    idempotent: list, Depends: Any, Query: Any, Request: Any, Response: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class CareRuleRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Either this, or ``times`` and ``weekdays``. One hour is the least.
        interval_minutes: int | None = Field(default=None, ge=60, le=366 * 24 * 60)
        #: ``HH:MM`` where ``timezone`` is.
        times: list[str] = Field(default_factory=list, max_length=24)
        #: 0 is Monday.
        weekdays: list[int] = Field(default_factory=list, max_length=7)
        timezone: str = Field(min_length=1, max_length=64)

        def rule(self) -> ScheduleRule:
            # Both kinds at once is refused by the rule itself.
            return ScheduleRule(interval_minutes=self.interval_minutes, times=tuple(self.times),
                                weekdays=tuple(self.weekdays))

    class CareScheduleRequest(CareRuleRequest):
        job: str = Field(default=CareJob.ANALYSIS, max_length=32)
        #: The ``updated_at`` the editor was opened with.
        expected_updated_at: datetime | None = None

    class CarePausedRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        job: str = Field(default=CareJob.ANALYSIS, max_length=32)
        paused: bool

    class CareRunRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        job: str = Field(default=CareJob.ANALYSIS, max_length=32)

    class CareSetAsideRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        reason: str | None = Field(default=None, max_length=300)

    class CareAlertsRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        on: bool

    class CareScheduleReply(BaseModel):
        job: str
        interval_minutes: int | None
        times: list[str]
        weekdays: list[int]
        timezone: str
        paused: bool
        next_runs: list[str]
        updated_at: str
        updated_by: str | None

    class CareScheduleTimesReply(BaseModel):
        next_runs: list[str]

    class CareRunReply(BaseModel):
        id: str
        job: str
        trigger: str
        state: str
        requested_at: str
        requested_by: str | None
        started_at: str | None
        finished_at: str | None
        #: Counts and source names only.
        summary: dict[str, Any]
        reason: str | None

    class CareRunStartedReply(BaseModel):
        run: CareRunReply
        #: False when this run was already waiting or running.
        created: bool

    class CareRunsReply(BaseModel):
        runs: list[CareRunReply]

    class CareNameReply(BaseModel):
        en: str
        ar: str

    class CareFaultReply(BaseModel):
        id: str
        kind: str
        service: str
        title: str
        severity: str
        state: str
        count: int
        first_seen_at: str
        last_seen_at: str
        samples: list[str]
        part: str | None
        days: dict[str, int]
        came_back: bool
        reason: str | None
        decided_by: str | None
        decided_at: str | None
        #: In plain words, for a fault AURA knows. ``title`` is what the line itself said.
        name: CareNameReply | None
        meaning: CareNameReply | None
        #: For a check on GitHub: when it last ran.
        ran_at: str | None

    class CareNoteReply(BaseModel):
        key: str
        service: str
        count: int
        name: CareNameReply
        #: Why it is harmless.
        reason: CareNameReply

    class CareFaultsReply(BaseModel):
        faults: list[CareFaultReply]
        #: Lines the last look took for harmless. They are in no list of faults.
        notes: list[CareNoteReply]
        notes_at: str | None

    class CareRunnerReply(BaseModel):
        state: str
        last_seen_at: str | None
        sources: list[str]

    class CareOverviewReply(BaseModel):
        runner: CareRunnerReply
        schedule: CareScheduleReply
        current: CareRunReply | None
        last: CareRunReply | None
        #: Open faults by seriousness.
        open: dict[str, int]
        alerts_on: bool

    class CareAlertsReply(BaseModel):
        alerts_on: bool

    class CarePartReply(BaseModel):
        key: str
        name: CareNameReply
        files: int | None
        changed_at: str | None
        checked_at: str | None
        open_faults: int

    class CareModuleReply(BaseModel):
        key: str
        name: CareNameReply
        parts: list[CarePartReply]

    class CareMapReply(BaseModel):
        commit: str | None
        read_at: str | None
        unplaced: list[str]
        unplaced_count: int
        modules: list[CareModuleReply]

    care = container.care

    @router.get("/admin/care", response_model=CareOverviewReply)
    async def care_overview(caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        return await care.overview(caller.user_id.value)

    @router.put("/admin/care/schedule", dependencies=idempotent, response_model=CareScheduleReply)
    async def set_care_schedule(payload: CareScheduleRequest, request: Request, caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        saved = await care.set_schedule(payload.job, payload.rule(), payload.timezone, by=caller.user_id.value,
                                        expected=payload.expected_updated_at)
        await audit_admin(request, caller, "care.schedule", payload.job, "ok",
                          {k: saved[k] for k in ("interval_minutes", "times", "weekdays", "timezone")})
        return saved

    @router.post("/admin/care/schedule/preview", response_model=CareScheduleTimesReply)
    async def preview_care_schedule(payload: CareRuleRequest, caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        return {"next_runs": care.preview(payload.rule(), payload.timezone)}

    @router.put("/admin/care/paused", dependencies=idempotent, response_model=CareScheduleReply)
    async def pause_care(payload: CarePausedRequest, request: Request, caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        saved = await care.set_paused(payload.job, payload.paused, by=caller.user_id.value)
        await audit_admin(request, caller, "care.pause" if payload.paused else "care.resume", payload.job, "ok")
        return saved

    @router.post("/admin/care/runs", dependencies=idempotent, response_model=CareRunStartedReply)
    async def start_care_run(
        payload: CareRunRequest, request: Request, response: Response, caller=Depends(principal),
    ) -> dict:
        """202 with the new run, or 200 with the one already waiting or running."""
        require_super_admin(caller)
        run, created = await care.start(payload.job, by=caller.user_id.value)
        if created:
            await audit_admin(request, caller, "care.run", run["id"], "ok", {"job": payload.job})
        response.status_code = 202 if created else 200
        return {"run": run, "created": created}

    @router.get("/admin/care/runs", response_model=CareRunsReply)
    async def care_runs(limit: int = Query(default=30, ge=1, le=200), caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        return {"runs": await care.runs(limit)}

    @router.get("/admin/care/faults", response_model=CareFaultsReply)
    async def care_faults(
        state: str | None = Query(default=None, max_length=16), limit: int = Query(default=200, ge=1, le=500),
        caller=Depends(principal),
    ) -> dict:
        require_super_admin(caller)
        return {"faults": await care.faults(state, limit), **await care.notes()}

    @router.post("/admin/care/faults/{fault_id}/set-aside", dependencies=idempotent, response_model=CareFaultReply)
    async def set_care_fault_aside(
        fault_id: str, payload: CareSetAsideRequest, request: Request, caller=Depends(principal),
    ) -> dict:
        require_super_admin(caller)
        fault = await care.decide(fault_id, aside=True, by=caller.user_id.value, reason=payload.reason)
        await audit_admin(request, caller, "care.fault_aside", fault["id"], "ok")
        return fault

    @router.post("/admin/care/faults/{fault_id}/reopen", dependencies=idempotent, response_model=CareFaultReply)
    async def reopen_care_fault(fault_id: str, request: Request, caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        fault = await care.decide(fault_id, aside=False, by=caller.user_id.value, reason=None)
        await audit_admin(request, caller, "care.fault_reopen", fault["id"], "ok")
        return fault

    @router.get("/admin/care/map", response_model=CareMapReply)
    async def care_map(caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        return await care.map()

    @router.put("/admin/care/alerts", dependencies=idempotent, response_model=CareAlertsReply)
    async def set_care_alerts(payload: CareAlertsRequest, caller=Depends(principal)) -> dict:
        require_super_admin(caller)
        return {"alerts_on": await care.set_alerts(caller.user_id.value, payload.on)}
