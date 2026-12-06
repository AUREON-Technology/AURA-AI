"""Running a task: the owner's stored request, through the same kernel path as ``/chat`` (ADR-043).

:func:`turn_to_spec` / :func:`spec_to_turn` carry a validated :class:`TurnRequest` across the wait
between acceptance and execution. They carry exactly what the gateway built at submission --
identity, capability grant, persona, flags, evidence -- so a task runs *as the person who
submitted it, with what they held then*; nothing is widened. The one thing looked up again is a
custom agent (:func:`with_custom_agent`): the spec keeps only its id, and it is found under its
owner when the task runs -- so an edit made after submission applies, and a deleted agent fails
the task instead of letting it run as the wider base persona it narrows (audit AG-005). What they
deliberately do not carry, because it is per-request and must not be stored:

* connector sign-ins (``X-Aura-Connector-Token``): a background task has no live caller to hold
  them, so it cannot act with a person's delegated connectors;
* images and ``response_schema``: not accepted on the task route at all.

:class:`KernelTaskRunner` runs the turn with ``kernel.run`` -- the only execution path -- and maps
its result to a :class:`TaskOutcome`, reading failures exactly as ``POST /chat`` does (the same
error kinds, the same retryability).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from ..domain.caller_context import CallerContext
from ..domain.custom_agents import is_custom_agent_id
from ..domain.identifiers import CorrelationId, SessionId, UserId
from ..domain.llm import RoutingPolicy
from ..domain.reasoning import ReasoningStrategy
from ..kernel.kernel import TurnRequest
from ..observability.logging import get_logger
from .models import AgentTask, TaskOutcome, TaskStatus

__all__ = [
    "CustomAgentGone", "KernelTaskRunner", "SPEC_VERSION", "custom_agent_id_of", "spec_to_turn",
    "turn_to_spec", "with_custom_agent",
]

logger = get_logger("tasks.runner")

SPEC_VERSION = 1
#: The answer kept on the task record, and the short form clients show in a list.
MAX_RESULT_CHARS = 16_000
SUMMARY_CHARS = 280


def turn_to_spec(turn: TurnRequest) -> dict[str, Any]:
    return {
        "v": SPEC_VERSION,
        "message": turn.message,
        "user_id": turn.user_id.value,
        "knowledge_owner": turn.knowledge_owner.value if turn.knowledge_owner else None,
        "session_id": turn.session_id.value if turn.session_id else None,
        "agent": turn.agent,
        "use_knowledge": turn.use_knowledge,
        "use_memory": turn.use_memory,
        "use_tools": turn.use_tools,
        "plan": turn.plan,
        "plan_mode": turn.plan_mode,
        "complexity": turn.complexity,
        "delivery": dict(turn.delivery) if turn.delivery else None,
        "workspace_files": [dict(f) for f in turn.workspace_files],
        "success_criteria": list(turn.success_criteria),
        "strategy": turn.strategy.value if turn.strategy else None,
        "routing_policy": turn.routing_policy.value if turn.routing_policy else None,
        "require_local": turn.require_local,
        "capabilities": list(turn.capabilities),
        "approval_ids": list(turn.approval_ids),
        "max_output_tokens": turn.max_output_tokens,
        "temperature": turn.temperature,
        "desktop_task_isolation": turn.desktop_task_isolation,
        "workspace_root": turn.workspace_root,
        "origin": turn.origin,
        "delegated_tool_grant": (
            sorted(turn.delegated_tool_grant) if turn.delegated_tool_grant is not None else None
        ),
        "caller_context": [
            {"id": c.id, "text": c.text.raw(), "source": c.source} for c in turn.caller_context
        ],
        "preferred_language": turn.preferred_language,
        # The id only: the agent is looked up again, under its owner, when the task runs, so an
        # edit or a deletion made after submission applies (audit AG-005).
        "custom_agent": turn.custom_agent.id if turn.custom_agent is not None else None,
        # The user's clock for the record tools: a task can run hours after the request that
        # carried the header, so it travels with the spec (older specs simply lack it).
        "timezone": turn.timezone,
    }


def spec_to_turn(spec: Mapping[str, Any], *, task: AgentTask) -> TurnRequest:
    grant = spec.get("delegated_tool_grant")
    return TurnRequest(
        message=str(spec["message"]),
        user_id=UserId(str(spec["user_id"])),
        knowledge_owner=UserId(spec["knowledge_owner"]) if spec.get("knowledge_owner") else None,
        session_id=SessionId(spec["session_id"]) if spec.get("session_id") else None,
        agent=str(spec.get("agent") or "orchestrator"),
        correlation_id=CorrelationId(task.correlation_id) if task.correlation_id else None,
        use_knowledge=bool(spec.get("use_knowledge", True)),
        use_memory=bool(spec.get("use_memory", True)),
        use_tools=bool(spec.get("use_tools", True)),
        plan=spec.get("plan"),
        plan_mode=spec.get("plan_mode"),
        complexity=spec.get("complexity"),
        delivery=spec.get("delivery"),
        workspace_files=tuple(dict(f) for f in spec.get("workspace_files") or ()),
        success_criteria=tuple(spec.get("success_criteria") or ()),
        strategy=ReasoningStrategy(spec["strategy"]) if spec.get("strategy") else None,
        routing_policy=RoutingPolicy(spec["routing_policy"]) if spec.get("routing_policy") else None,
        require_local=bool(spec.get("require_local", False)),
        capabilities=tuple(spec.get("capabilities") or ()),
        approval_ids=tuple(spec.get("approval_ids") or ()),
        max_output_tokens=int(spec.get("max_output_tokens") or 1024),
        temperature=float(spec.get("temperature") if spec.get("temperature") is not None else 0.3),
        desktop_task_isolation=bool(spec.get("desktop_task_isolation", False)),
        workspace_root=spec.get("workspace_root"),
        origin=spec.get("origin"),
        delegated_tool_grant=frozenset(grant) if grant is not None else None,
        caller_context=tuple(
            CallerContext.of(id=c["id"], text=c["text"], source=c.get("source", ""))
            for c in spec.get("caller_context") or ()
        ),
        preferred_language=spec.get("preferred_language"),
        timezone=spec.get("timezone"),
        task_id=task.id,
    )


class CustomAgentGone(Exception):
    """The custom agent a task was submitted with no longer exists (or never was this owner's)."""


def custom_agent_id_of(spec: Mapping[str, Any], task: AgentTask) -> str | None:
    """The custom agent the task runs as, or ``None`` for a built-in persona.

    The spec names it; a task stored before the spec did still has it as ``persona`` (the record
    keeps whatever the person asked for), which is enough to run it as that agent.
    """
    named = spec.get("custom_agent")
    if named:
        return str(named)
    return task.persona if is_custom_agent_id(task.persona) else None


async def with_custom_agent(
    turn: TurnRequest, spec: Mapping[str, Any], task: AgentTask, custom_agents: Any
) -> TurnRequest:
    """``turn`` with its custom agent attached, looked up under the task's owner.

    A custom agent only ever narrows its base persona, so a turn that should have run as one
    must not quietly run as the base: if the agent cannot be found the task fails
    (:class:`CustomAgentGone`) rather than widening.
    """
    agent_id = custom_agent_id_of(spec, task)
    if agent_id is None:
        return turn
    found = await custom_agents.get(turn.user_id, agent_id) if custom_agents is not None else None
    if found is None:
        raise CustomAgentGone(agent_id)
    return replace(turn, custom_agent=found)


class KernelTaskRunner:
    def __init__(self, kernel: Any, custom_agents: Any = None) -> None:
        self._kernel = kernel
        self._custom_agents = custom_agents

    async def __call__(self, task: AgentTask, spec: Mapping[str, Any]) -> TaskOutcome:
        try:
            turn = spec_to_turn(spec, task=task)
            turn = await with_custom_agent(turn, spec, task, self._custom_agents)
        except CustomAgentGone:
            return TaskOutcome(
                status=TaskStatus.FAILED, release_reservation=True,
                error={"kind": "agent_not_found", "retryable": False, "details": {},
                       "message": "the custom agent this task was submitted with no longer "
                                  "exists, so it was not run as a different agent"},
            )
        except Exception as exc:
            logger.warning("a task's stored request is unusable", exc_info=True)
            return TaskOutcome(
                status=TaskStatus.FAILED, release_reservation=True,
                error={"kind": "task_request_invalid", "retryable": False, "details": {},
                       "message": f"the stored request could not be rebuilt ({type(exc).__name__})"},
            )
        result = await self._kernel.run(turn)
        telemetry = result.telemetry
        turn_id = telemetry.turn_id.value
        outcome_kind = telemetry.outcome.value

        if outcome_kind != "success":
            kind = telemetry.error_kind or "turn_failed"
            # Read exactly as POST /chat reads it: a saturated pool or a rate limit is worth
            # trying again; a refusal that needs the person to act first (consent, today's
            # allowance, a stale approval) is not.
            status = {"blocked": 400, "budget_exceeded": 429, "rate_limited": 429}.get(outcome_kind, 503)
            retryable = status in (429, 503) and kind not in (
                "consent_required", "user_quota_exhausted", "confirmation_invalid", "output_invalid",
            )
            details = dict(result.error_details or {})
            if result.retry_after_s:
                details["retry_after"] = result.retry_after_s
            return TaskOutcome(
                status=TaskStatus.FAILED, turn_id=turn_id, release_reservation=True,
                error={"kind": kind, "message": "The turn did not complete.",
                       "retryable": retryable, "details": details},
            )

        text = result.text or ""
        pending = [dict(p) for p in result.pending_tool_calls]
        body = {
            "message": text[:MAX_RESULT_CHARS],
            "summary": " ".join(text.split())[:SUMMARY_CHARS],
            "truncated": len(text) > MAX_RESULT_CHARS,
            "citations": list(result.citations),
            "tools_used": list(result.tool_calls),
            "needs_confirmation": list(result.needs_confirmation),
            "pending_tool_calls": pending,
            "plan": [dict(p) for p in result.plan_summary],
            "usage": {
                "prompt_tokens": telemetry.prompt_tokens,
                "completion_tokens": telemetry.completion_tokens,
                "cost_usd": round(telemetry.cost_usd, 6),
            },
            "provider": telemetry.provider,
            "model": telemetry.model,
            "degraded": result.degraded,
            "resolved_agent": result.resolved_agent,
            # Only a custom agent has a base persona different from what it resolved to.
            **({"resolved_base_agent": result.resolved_base_agent}
               if result.resolved_base_agent and result.resolved_base_agent != result.resolved_agent
               else {}),
            "agent_run_id": result.agent_run_id,
            # ADR-047: only for a task submitted with success_criteria.
            # (the stop reason and the acceptance verdict only: the full loop report is bulky)
            **({"agent_loop": {"stop_reason": result.agent_loop.get("stop_reason"),
                               "acceptance": result.agent_loop.get("acceptance")}}
               if turn.success_criteria and result.agent_loop is not None else {}),
        }
        if pending:
            status = TaskStatus.AWAITING_APPROVAL
        elif (result.resolved_base_agent or result.resolved_agent) == "analyst":
            # The analyst's answer is a project plan the person must approve before any Engineer
            # work starts (D-6). Keyed on the persona that actually ran, not the one requested:
            # a turn that fell back to another persona produced no plan to approve. A custom
            # agent built on the analyst resolves to ``custom:<id>``, so it is the *base* persona
            # that is asked, or it would skip the approval (KAN-196).
            status = TaskStatus.PLAN_READY
        else:
            status = TaskStatus.SUCCEEDED
        return TaskOutcome(
            status=status,
            result=body, run_id=result.agent_run_id, turn_id=turn_id,
        )
