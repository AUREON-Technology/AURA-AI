"""Routes for the IDE's Jobs panel: the background commands of one Engineer workspace (ADR-085, pick 9).

* ``GET  /engineering/jobs``                    ``?session_id&workspace_root&host_device_id``: the jobs.
* ``GET  /engineering/jobs/{job_id}/output``    ``?offset``: a slice of one job's output (keeps it alive).
* ``POST /engineering/jobs/{job_id}/stop``      the person's own Stop.

Each route runs the matching tool through the real tool registry with a context built the way a turn builds
it, so the same workspace is reached and every check applies (grant, capability, the daemon's own command
policy). Stop is the person's own press, so it runs as a confirmed call; reading and listing never change
anything but the job's "last read" time.
"""

from typing import Any, Callable

from ..domain.errors import NotFoundError, ToolExecutionError, ValidationError
from ..domain.identifiers import SessionId, ToolCallId
from ..domain.messages import ToolCall

__all__ = ["register_engineering_job_routes"]


def register_engineering_job_routes(
    router: Any, container: Any, *, principal: Callable, idempotent: list, Depends: Any, JSONResponse: Any,
    enforce_rate_limit: Callable, Request: Any, granted: Callable, TurnRequest: Any,
) -> None:
    async def run(caller: Any, request: Any, tool: str, arguments: dict, *, confirmed: bool = False) -> Any:
        if caller.is_service:
            raise NotFoundError("not found")
        q = request.query_params
        session = q.get("session_id") or None
        try:
            session_id = SessionId(session) if session else None
        except ValueError as exc:
            raise ValidationError("session_id is not a valid identifier", details={"field": "session_id"}) from exc
        turn = TurnRequest(
            message="", user_id=caller.user_id, knowledge_owner=caller.knowledge_owner, session_id=session_id,
            agent="engineer", capabilities=granted(caller), workspace_root=q.get("workspace_root") or None,
            host_device_id=q.get("host_device_id") or None, origin=caller.origin,
        )
        kernel = container.kernel
        context = kernel._tool_context(turn, False, await kernel._user_autonomy(turn))
        result, report = await container.tools.execute(
            ToolCall(id=ToolCallId.new(), name=tool, arguments=arguments), context,
            capabilities=turn.capabilities, confirmed=confirmed)
        if not report.allowed:
            raise NotFoundError("background commands are not available here", details={"reason": report.policy_reason})
        if not result.ok:
            raise ToolExecutionError(result.content[:500], tool=tool)
        import json

        return json.loads(result.content)

    @router.get("/engineering/jobs")
    async def list_jobs(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content=await run(caller, request, "list_background_commands", {}))

    @router.get("/engineering/jobs/{job_id}/output")
    async def job_output(request: Request, job_id: str, offset: int = 0, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content=await run(caller, request, "read_background_output",
                                              {"job_id": job_id, "offset": max(0, int(offset))}))

    @router.post("/engineering/jobs/{job_id}/stop", dependencies=idempotent)
    async def stop_job(request: Request, job_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        return JSONResponse(content=await run(caller, request, "stop_background_command", {"job_id": job_id},
                                              confirmed=True))
