"""Routes for the recurring schedules of one agent (KAN-284, FR-AG-05, ADR-087 section 2).

``GET|POST /agents/{agent_id}/schedules``, ``GET|PATCH|DELETE .../{schedule_id}``,
``POST .../{schedule_id}/pause|resume``. Owner-only: the owner is always the caller, another person's agent
or schedule answers 404, and a service key has neither. A schedule takes the personas a task takes
(BR-AG-02): ``engineer``, ``analyst`` or one of the caller's own agents.

A schedule holds no grant. What an occurrence may do is derived when it fires (ADR-087 section 7), so the
checks here only stop a person saving something that could never run.

No ``from __future__ import annotations``: see ``tool_preapprovals.py``.
"""

from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from ..domain.agent_schedules import (
    MAX_SCHEDULES_PER_OWNER,
    AgentSchedule,
    ScheduleRule,
    ScheduleState,
    new_schedule_id,
    next_due,
)
from ..domain.custom_agents import is_custom_agent_id
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from .agent_audit import audit_agent_action
from .agent_tasks import PersonaNotAcceptedError

__all__ = ["register_agent_schedule_routes"]

_PERSONAS = ("engineer", "analyst")
_HISTORY = 50
_RULE_FIELDS = ("interval_minutes", "times", "weekdays")


def register_agent_schedule_routes(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    granted: Callable,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr  # lazily (ADR-001)

    class ScheduleBody(BaseModel):
        """Shapes and lengths only; the domain says what a rule may be."""

        model_config = ConfigDict(extra="forbid")
        prompt: Optional[StrictStr] = Field(default=None, max_length=8_000)
        interval_minutes: Optional[StrictInt] = None
        times: Optional[list[StrictStr]] = Field(default=None, max_length=24)
        weekdays: Optional[list[StrictInt]] = Field(default=None, max_length=7)
        timezone: Optional[StrictStr] = Field(default=None, max_length=64)
        end_at: Optional[datetime] = None

    async def owner_of(caller: Any, agent_id: str) -> str:
        if caller.is_service:
            raise NotFoundError("agent not found")
        if is_custom_agent_id(agent_id):
            custom = await container.custom_agents.get(caller.user_id, agent_id)
            if custom is None:
                raise NotFoundError("agent not found", details={"agent": agent_id})
            persona = custom.base_agent_id
        elif agent_id in _PERSONAS:
            persona = agent_id
        else:
            raise PersonaNotAcceptedError(
                "a schedule runs as the Engineer, the analyst or one of your own agents",
                details={"field": "persona", "reason": "persona_not_accepted",
                         "persona": agent_id, "accepted": list(_PERSONAS)})
        needed = container.agents.get(persona).required_capabilities
        if needed and not needed.issubset(frozenset(granted(caller))):
            raise NotFoundError("agent not found", details={"agent": agent_id})  # not theirs to use
        return caller.user_id.value

    async def mine(caller: Any, agent_id: str, schedule_id: str) -> AgentSchedule:
        owner = await owner_of(caller, agent_id)
        found = await container.agent_schedules.get(owner, schedule_id)
        if found is None or found.agent_ref != agent_id:
            raise NotFoundError("schedule not found", details={"schedule": schedule_id})
        return found

    async def orphaned(caller: Any, agent_id: str) -> list[AgentSchedule]:
        """The caller's schedules on an agent of theirs that no longer exists. They must stay listable and
        removable, or they would count against the limit for ever. Nothing else is allowed on them."""
        if caller.is_service or not is_custom_agent_id(agent_id):
            return []
        if await container.custom_agents.get(caller.user_id, agent_id) is not None:
            return []
        return await container.agent_schedules.list_for_agent(caller.user_id.value, agent_id)

    async def upcoming(schedule: AgentSchedule, now: datetime) -> datetime:
        """The next due time of an edited or resumed schedule: on its own grid, never within an hour of
        the last occurrence."""
        last = await container.agent_schedules.occurrences(schedule.owner_id, schedule.id, limit=1)
        return due_or_422(schedule, now, previous=last[0].due_at if last else None)

    def due_or_422(schedule: AgentSchedule, now: datetime, *, previous: datetime | None = None) -> datetime:
        due = next_due(schedule.rule, schedule.timezone, after=now, anchor=schedule.created_at,
                       previous=previous, end_at=schedule.end_at)
        if due is None:
            raise ValidationError("this schedule would never run before it ends", details={"field": "end_at"})
        return due

    def aware(end_at: datetime | None) -> datetime | None:
        if end_at is not None and end_at.tzinfo is None:
            raise ValidationError("end_at needs a time zone offset", details={"field": "end_at"})
        return end_at

    async def save(before: AgentSchedule, **changes: Any) -> AgentSchedule:
        # ``updated_at`` must move even within one clock tick: it is what a concurrent writer is checked against.
        stamp = max(container.clock.now(), before.updated_at + timedelta(microseconds=1))
        after = before.with_(updated_at=stamp, **changes)
        await container.agent_schedules.save(after, expected_updated_at=before.updated_at)
        return after

    def shown(s: AgentSchedule) -> dict[str, Any]:
        return {
            "id": s.id, "agent": s.agent_ref, "prompt": s.prompt, "interval_minutes": s.rule.interval_minutes,
            "times": list(s.rule.times), "weekdays": list(s.rule.weekdays), "timezone": s.timezone,
            "state": s.state, "pause_reason": s.pause_reason, "consecutive_failures": s.consecutive_failures,
            "next_due_at": s.next_due_at.isoformat() if s.next_due_at else None,
            "end_at": s.end_at.isoformat() if s.end_at else None,
            "created_at": s.created_at.isoformat(), "updated_at": s.updated_at.isoformat(),
        }

    async def audit(caller: Any, request: Any, action: str, s: AgentSchedule, **detail: Any) -> None:
        await audit_agent_action(container, request, caller, action, resource=s.id,
                                 detail={"agent": s.agent_ref, **detail})

    base = "/agents/{agent_id}/schedules"
    one = base + "/{schedule_id}"

    @router.get(base)
    async def list_schedules(request: Request, agent_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        found = await orphaned(caller, agent_id)
        if not found:
            owner = await owner_of(caller, agent_id)
            found = await container.agent_schedules.list_for_agent(owner, agent_id)
        return JSONResponse(content={"agent": agent_id, "schedules": [shown(s) for s in found],
                                     "limit": MAX_SCHEDULES_PER_OWNER})

    @router.post(base, dependencies=idempotent)
    async def create_schedule(
        request: Request, agent_id: str, body: ScheduleBody, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = await owner_of(caller, agent_id)
        if body.prompt is None or body.timezone is None:
            raise ValidationError("a schedule needs a prompt and a time zone")
        now = container.clock.now()
        end_at = aware(body.end_at)
        schedule = AgentSchedule(
            id=new_schedule_id(), owner_id=owner, agent_ref=agent_id, prompt=body.prompt,
            rule=ScheduleRule(body.interval_minutes, tuple(body.times or ()), tuple(body.weekdays or ())),
            timezone=body.timezone, created_at=now, updated_at=now, end_at=end_at,
        )
        schedule = schedule.with_(next_due_at=due_or_422(schedule, now))
        await container.agent_schedules.create(schedule, limit=MAX_SCHEDULES_PER_OWNER)
        await audit(caller, request, "schedule_created", schedule)
        return JSONResponse(status_code=201, content=shown(schedule))

    @router.get(one)
    async def read_schedule(
        request: Request, agent_id: str, schedule_id: str, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        s = await mine(caller, agent_id, schedule_id)
        history = await container.agent_schedules.occurrences(s.owner_id, s.id, limit=_HISTORY)
        return JSONResponse(content={**shown(s), "occurrences": [
            {"due_at": o.due_at.isoformat(), "status": o.status, "reason": o.reason, "task_id": o.task_id}
            for o in history]})

    @router.patch(one, dependencies=idempotent)
    async def change_schedule(
        request: Request, agent_id: str, schedule_id: str, body: ScheduleBody, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "write")
        before = await mine(caller, agent_id, schedule_id)
        sent = body.model_fields_set
        changes: dict[str, Any] = {}
        if body.prompt is not None and body.prompt != before.prompt:
            changes["prompt"] = body.prompt
        if body.timezone is not None and body.timezone != before.timezone:
            changes["timezone"] = body.timezone
        if "end_at" in sent and aware(body.end_at) != before.end_at:
            changes["end_at"] = body.end_at
        if sent.intersection(_RULE_FIELDS):
            # A rule is replaced whole: sending an interval drops the calendar rule, and the reverse.
            rule = ScheduleRule(body.interval_minutes, tuple(body.times or ()), tuple(body.weekdays or ()))
            if rule != before.rule:
                changes["rule"] = rule
        if not changes:
            return JSONResponse(content=shown(before))
        fields = sorted(changes)
        draft = before.with_(**changes)
        if set(changes) - {"prompt"}:
            if draft.state == ScheduleState.ENDED:
                draft = draft.with_(state=ScheduleState.PAUSED)
                changes["state"] = ScheduleState.PAUSED
            if draft.state == ScheduleState.ACTIVE:
                changes["next_due_at"] = await upcoming(draft, container.clock.now())
        after = await save(before, **changes)
        await audit(caller, request, "schedule_changed", after, fields=fields)
        return JSONResponse(content=shown(after))

    @router.delete(one, dependencies=idempotent)
    async def delete_schedule(
        request: Request, agent_id: str, schedule_id: str, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "write")
        left = {s.id: s for s in await orphaned(caller, agent_id)}
        s = left.get(schedule_id) or await mine(caller, agent_id, schedule_id)
        if await container.agent_schedules.delete(s.owner_id, s.id):
            await audit(caller, request, "schedule_deleted", s)
        return JSONResponse(content={"id": s.id, "deleted": True})

    @router.post(one + "/pause", dependencies=idempotent)
    async def pause_schedule(
        request: Request, agent_id: str, schedule_id: str, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "write")
        before = await mine(caller, agent_id, schedule_id)
        if before.state == ScheduleState.ENDED:
            raise ConflictError("this schedule has ended", details={"reason": "ended"})
        if before.state != ScheduleState.ACTIVE:
            return JSONResponse(content=shown(before))
        after = await save(before, state=ScheduleState.PAUSED, next_due_at=None)
        await audit(caller, request, "schedule_paused", after)
        return JSONResponse(content=shown(after))

    @router.post(one + "/resume", dependencies=idempotent)
    async def resume_schedule(
        request: Request, agent_id: str, schedule_id: str, caller: Any = Depends(principal)
    ) -> Any:
        await enforce_rate_limit(request, caller, "write")
        before = await mine(caller, agent_id, schedule_id)
        if before.state == ScheduleState.ACTIVE:
            return JSONResponse(content=shown(before))
        if before.state == ScheduleState.ENDED:
            raise ConflictError("this schedule has ended", details={"reason": "ended"})
        due = await upcoming(before, container.clock.now())
        after = await save(before, state=ScheduleState.ACTIVE, pause_reason=None, consecutive_failures=0,
                           next_due_at=due)
        await audit(caller, request, "schedule_resumed", after)
        return JSONResponse(content=shown(after))
