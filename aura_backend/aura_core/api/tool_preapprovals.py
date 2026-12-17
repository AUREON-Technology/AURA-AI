"""Routes to set, list and revoke a person's standing tool approvals for one agent (WP-TL-03, ADR-077).

``GET|PUT|DELETE /agents/{agent_ref}/tool-preapprovals[/{tool}]``. Owner-only: the owner is always the caller,
never a parameter, and another person's agent or approval answers 404, never 403. A service key has no agents
and no approvals. (A team agent's approvals are a team admin's, R13a: not built, WP-TL-09; a team agent is not
addressable here.)

What is checked before an approval is stored, in this order, each failure saying which:

1. the agent exists and is the caller's (a built-in persona they may use, or one of their own agents);
2. the tool exists and the caller may use it;
3. the agent's grant names the tool, because approving a tool the agent can never call is a mistake;
4. the tool may be pre-approved at all (``preapproval_refusal``, ADR-077 section 5).

What an approval does (ADR-077, Accepted 2026-12-17): on an **unattended** run, a pre-approved tool is not held
for the run being tainted. It does nothing on an interactive turn, where ``tests/unit/test_tool_preapprovals_scope.py``
pins that a stored approval changes no decision. Every grant and revoke is audited, and so is every call it admits.

No ``from __future__ import annotations``, like ``approvals.py``: FastAPI resolves the ``Request`` annotation from
the enclosing function's scope, and a string annotation would read as a required query parameter.
"""

from typing import Any, Callable

from ..domain.custom_agents import is_custom_agent_id
from ..domain.errors import NotFoundError, ValidationError
from ..domain.tool_preapprovals import (
    MAX_PREAPPROVALS_PER_AGENT,
    ToolPreapproval,
    new_preapproval_id,
    preapproval_refusal,
)
from ..ports.runtime import AuditEvent

__all__ = ["register_tool_preapproval_routes"]

_NOTE = ("On a scheduled or triggered run, this agent may use this tool without asking even when the run has "
         "read outside content. In a chat you are still asked first. You can revoke it at any time.")


def register_tool_preapproval_routes(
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
    def store() -> Any:
        found = getattr(container, "tool_preapprovals", None)
        if found is None:
            raise NotFoundError("tool pre-approvals are not available on this deployment")
        return found

    def person(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("agent not found")
        return caller.user_id.value

    async def agent_grant(caller: Any, agent_ref: str) -> Any:
        """The agent's own grant (``AgentSpec``) when the agent is the caller's, else 404."""
        caps = frozenset(granted(caller))
        if is_custom_agent_id(agent_ref):
            custom = await container.custom_agents.get(caller.user_id, agent_ref)
            if custom is None:
                raise NotFoundError("agent not found", details={"agent": agent_ref})
            # The agent as it actually resolves: its base persona's grant narrowed by its own tool list and
            # risk ceiling, so a tool it can never call cannot be approved for it.
            from ..agents.custom import apply_custom_agent

            spec = apply_custom_agent(container.agents.get(custom.base_agent_id), custom)
        elif agent_ref in container.agents:
            spec = container.agents.get(agent_ref)
        else:
            raise NotFoundError("agent not found", details={"agent": agent_ref})
        if spec.required_capabilities and not spec.required_capabilities.issubset(caps):
            raise NotFoundError("agent not found", details={"agent": agent_ref})  # not theirs to use
        return spec

    def tool_spec(caller: Any, name: str) -> Any:
        if name not in container.tools.names():
            raise NotFoundError("tool not found", details={"tool": name})
        try:
            spec = container.tools.get(name).spec
        except Exception:  # noqa: BLE001 -- hidden by the allow or deny list: same answer as unknown
            raise NotFoundError("tool not found", details={"tool": name}) from None
        if spec.required_capability and spec.required_capability not in frozenset(granted(caller)):
            raise NotFoundError("tool not found", details={"tool": name})
        return spec

    def now() -> Any:
        return container.clock.now()

    def shown(p: ToolPreapproval) -> dict[str, Any]:
        return {"id": p.id, "agent": p.agent_ref, "tool": p.tool, "approved_by": p.approved_by,
                "approved_at": p.approved_at.isoformat(),
                "revoked_at": p.revoked_at.isoformat() if p.revoked_at else None}

    async def audit(caller: Any, request: Request, action: str, agent_ref: str, tool: str, detail: dict) -> None:
        try:
            await container.audit.record(AuditEvent(
                action=action, actor=caller.user_id.value, resource=f"{agent_ref}:{tool}", outcome="ok",
                correlation_id=getattr(getattr(request, "state", None), "correlation_id", None), detail=detail))
        except Exception:  # noqa: BLE001 -- the audit sink failing must not undo the person's change
            pass

    @router.get("/agents/{agent_ref}/tool-preapprovals")
    async def list_preapprovals(request: Request, agent_ref: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        await agent_grant(caller, agent_ref)
        rows = await store().list_for_agent(owner, agent_ref)
        return JSONResponse(content={"agent": agent_ref, "preapprovals": [shown(r) for r in rows],
                                     "limit": MAX_PREAPPROVALS_PER_AGENT, "note": _NOTE})

    @router.put("/agents/{agent_ref}/tool-preapprovals/{tool}", dependencies=idempotent)
    async def grant_preapproval(request: Request, agent_ref: str, tool: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = person(caller)
        spec_agent = await agent_grant(caller, agent_ref)
        spec = tool_spec(caller, tool)
        if not spec_agent.permits_tool(tool) or spec.sensitivity > spec_agent.risk_ceiling:
            raise ValidationError("this agent is not allowed to use that tool, so it cannot be pre-approved",
                                  details={"tool": tool, "reason": "not_in_agent_grant"})
        why = preapproval_refusal(spec)
        if why is not None:
            raise ValidationError(f"this tool cannot be pre-approved: {why}",
                                  details={"tool": tool, "reason": "not_preapprovable"})
        record, created = await store().grant(
            ToolPreapproval(id=new_preapproval_id(), owner_id=owner, agent_ref=agent_ref, tool=tool,
                            approved_by=owner, approved_at=now()),
            limit=MAX_PREAPPROVALS_PER_AGENT)
        if created:
            await audit(caller, request, "tool_preapproval.grant", agent_ref, tool, {"preapproval_id": record.id})
        return JSONResponse(content={**shown(record), "created": created, "note": _NOTE})

    @router.delete("/agents/{agent_ref}/tool-preapprovals/{tool}", dependencies=idempotent)
    async def revoke_preapproval(request: Request, agent_ref: str, tool: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = person(caller)
        await agent_grant(caller, agent_ref)
        before = await store().active(owner, agent_ref, tool)
        revoked = await store().revoke(owner, agent_ref, tool, at=now())
        if revoked:
            await audit(caller, request, "tool_preapproval.revoke", agent_ref, tool,
                        {"preapproval_id": before.id if before else None})
        return JSONResponse(content={"agent": agent_ref, "tool": tool, "revoked": revoked})
