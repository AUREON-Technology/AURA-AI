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

# No `from __future__ import annotations`: the request models are defined inside the register
# function, and FastAPI must resolve their annotations at decoration time (as in v3.py).
from datetime import datetime
from typing import Any, Callable

from ..domain.agent_schedules import ScheduleRule
from ..domain.care import CareJob

__all__ = ["register_care_ops"]


def register_care_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable, audit_admin: Callable,
    idempotent: list, Depends: Any, JSONResponse: Any, Query: Any, Request: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class RuleRequest(BaseModel):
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

    class ScheduleRequest(RuleRequest):
        job: str = Field(default=CareJob.ANALYSIS, max_length=32)
        #: The ``updated_at`` the editor was opened with.
        expected_updated_at: datetime | None = None

    class PausedRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        job: str = Field(default=CareJob.ANALYSIS, max_length=32)
        paused: bool

    class RunRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        job: str = Field(default=CareJob.ANALYSIS, max_length=32)

    class SetAsideRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        reason: str | None = Field(default=None, max_length=300)

    class AlertsRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        on: bool

    care = container.care

    @router.get("/admin/care")
    async def care_overview(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content=await care.overview(caller.user_id.value))

    @router.put("/admin/care/schedule", dependencies=idempotent)
    async def set_care_schedule(payload: ScheduleRequest, request: Request, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        saved = await care.set_schedule(payload.job, payload.rule(), payload.timezone, by=caller.user_id.value,
                                        expected=payload.expected_updated_at)
        await audit_admin(request, caller, "care.schedule", payload.job, "ok",
                          {k: saved[k] for k in ("interval_minutes", "times", "weekdays", "timezone")})
        return JSONResponse(content=saved)

    @router.post("/admin/care/schedule/preview")
    async def preview_care_schedule(payload: RuleRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"next_runs": care.preview(payload.rule(), payload.timezone)})

    @router.put("/admin/care/paused", dependencies=idempotent)
    async def pause_care(payload: PausedRequest, request: Request, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        saved = await care.set_paused(payload.job, payload.paused, by=caller.user_id.value)
        await audit_admin(request, caller, "care.pause" if payload.paused else "care.resume", payload.job, "ok")
        return JSONResponse(content=saved)

    @router.post("/admin/care/runs", dependencies=idempotent)
    async def start_care_run(payload: RunRequest, request: Request, caller=Depends(principal)) -> JSONResponse:
        """202 with the new run, or 200 with the one already waiting or running."""
        require_super_admin(caller)
        run, created = await care.start(payload.job, by=caller.user_id.value)
        if created:
            await audit_admin(request, caller, "care.run", run["id"], "ok", {"job": payload.job})
        return JSONResponse(status_code=202 if created else 200, content={"run": run, "created": created})

    @router.get("/admin/care/runs")
    async def care_runs(limit: int = Query(default=30, ge=1, le=200), caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"runs": await care.runs(limit)})

    @router.get("/admin/care/faults")
    async def care_faults(
        state: str | None = Query(default=None, max_length=16), limit: int = Query(default=200, ge=1, le=500),
        caller=Depends(principal),
    ) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"faults": await care.faults(state, limit)})

    @router.post("/admin/care/faults/{fault_id}/set-aside", dependencies=idempotent)
    async def set_care_fault_aside(
        fault_id: str, payload: SetAsideRequest, request: Request, caller=Depends(principal),
    ) -> JSONResponse:
        require_super_admin(caller)
        fault = await care.decide(fault_id, aside=True, by=caller.user_id.value, reason=payload.reason)
        await audit_admin(request, caller, "care.fault_aside", fault["id"], "ok")
        return JSONResponse(content=fault)

    @router.post("/admin/care/faults/{fault_id}/reopen", dependencies=idempotent)
    async def reopen_care_fault(fault_id: str, request: Request, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        fault = await care.decide(fault_id, aside=False, by=caller.user_id.value, reason=None)
        await audit_admin(request, caller, "care.fault_reopen", fault["id"], "ok")
        return JSONResponse(content=fault)

    @router.get("/admin/care/map")
    async def care_map(caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content=await care.map())

    @router.put("/admin/care/alerts", dependencies=idempotent)
    async def set_care_alerts(payload: AlertsRequest, caller=Depends(principal)) -> JSONResponse:
        require_super_admin(caller)
        return JSONResponse(content={"alerts_on": await care.set_alerts(caller.user_id.value, payload.on)})
