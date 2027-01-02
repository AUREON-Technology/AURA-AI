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

import dataclasses
from dataclasses import replace
from functools import partial
from typing import Any, Mapping

from ..domain.caller_context import CallerContext
from ..domain.custom_agents import is_custom_agent_id
from ..domain.errors import ValidationError
from ..domain.identifiers import CorrelationId, SessionId, UserId
from ..domain.llm import DataClassification, RoutingPolicy
from ..domain.reasoning import ReasoningStrategy
from ..kernel.kernel import TurnRequest
from ..observability.logging import get_logger
from .models import AgentTask, TaskOutcome, TaskStatus

__all__ = [
    "NOT_CARRIED_FIELDS", "PERSISTED_FIELDS", "REBUILT_FIELDS", "REFUSED_IF_SET_FIELDS",
    "TurnNotQueueableError", "refused_fields",
    "CustomAgentGone", "KernelTaskRunner", "SPEC_VERSION", "custom_agent_id_of", "spec_to_turn",
    "turn_to_spec", "with_custom_agent", "team_workspaces_of",
]

logger = get_logger("tasks.runner")

SPEC_VERSION = 1
#: The answer kept on the task record, and the short form clients show in a list.
MAX_RESULT_CHARS = 16_000
SUMMARY_CHARS = 280


# -- what crosses the wait between acceptance and execution (KAN-197) --------------------------
#
# Approve, retry and a queued run all rebuild the turn from the stored spec, so a ``TurnRequest``
# field that ``turn_to_spec`` does not write is silently *reset to its default* when the task runs.
# For a trust or grant field that is a widening: a tainted turn resumes clean, a narrowed delegation
# resumes with its full tool set. So every ``TurnRequest`` field is in exactly one of these four
# sets, and ``tests/unit/test_task_spec_roundtrip.py`` fails when a new field is in none (or in two):
# a field added to ``TurnRequest`` forces a decision here.

#: Written by :func:`turn_to_spec` and read back by :func:`spec_to_turn`.
PERSISTED_FIELDS: frozenset[str] = frozenset({
    "message", "user_id", "session_id", "knowledge_owner", "agent", "custom_agent", "use_knowledge",
    "use_memory", "use_tools", "plan", "plan_mode", "complexity", "delivery", "workspace_files",
    "success_criteria", "strategy", "routing_policy", "require_local", "capabilities", "approval_ids",
    "max_output_tokens", "temperature", "delegated_tool_grant", "desktop_task_isolation",
    "workspace_root", "origin", "caller_context", "preferred_language", "timezone", "plan_charge",
    "inherited_classification", "chat_repo", "place",
})

#: Not stored because the run sets them from the task's own record.
REBUILT_FIELDS: dict[str, str] = {
    "correlation_id": "taken from the task record (task.correlation_id)",
    "task_id": "the task's own id, set by spec_to_turn",
    "hold_ttl_s": "set by spec_to_turn from the task's approval deadline, which only fire_occurrence writes",
    "unattended": "set by spec_to_turn from task.origin, which only fire_occurrence writes; a stored "
                  "request can never say that nobody is present (ADR-087 section 1)",
    "on_tokens": "a callable bound to the submitting request, so not stored: the spec keeps "
                 "plan_charge and KernelTaskRunner rebuilds it, so a queued task's tokens count "
                 "against the plan's monthly allowance (KAN-197)",
    "on_coding_tokens": "rebuilt from plan_charge like on_tokens: what an Engineer task uses counts "
                        "against the plan's coding tokens where it has them",
    "coding_tokens_left": "rebuilt from plan_charge like on_coding_tokens: a task divided between agents "
                          "asks what is left before it starts one more (ADR-090)",
    "admit_child": "rebuilt from plan_charge like on_tokens: a background child started by a queued "
                   "task is charged a message, as one started by a live turn is (KAN-193)",
    "skill": "set by the kernel alone, from the skill match it makes when the task's turn runs "
             "(ADR-076); a stored task matches again rather than keep an old choice",
    "planner_background": "set by the kernel alone, from the session's history once it is loaded and "
                          "redacted; a stored task reads the history again when its turn runs",
    "folder_look": "set by the kernel alone, from the first look at the folder when the task's turn runs; "
                   "a stored task looks again, because the files change",
    "repository_look": "set by the kernel alone, from the first look at the repository when the task's turn "
                       "runs; a stored task looks again, because the files change",
    "research_query": "set by the kernel alone, from the evidence assessment it makes when the task's "
                      "turn runs; a stored task assesses again (the facts it needs may have changed "
                      "since it was queued) rather than keep an old decision, and a caller can never "
                      "supply one",
}

#: Dropped on purpose, whatever their value: per-request objects that must not be stored.
NOT_CARRIED_FIELDS: dict[str, str] = {
    "connector_tokens": "a person's delegated connector sign-ins are never stored; a background "
                        "task has no live caller to hold them (build_task_turn clears them)",
    "previous_agent": "a hint about the chat's last answer for an auto turn (ADR-079); a queued "
                      "task has no chat to follow up, so it is routed on its own message",
    "permission_mode": "a chat's approve-once mode (ADR-085); a queued task runs unattended, where ADR-077 "
                       "pre-approvals decide and modes do not apply",
    "permission_paid": "recomputed from the plan per request (ADR-085); only modes and remember use it",
    "remember": "rules saved with one approval at claim time (ADR-085); a task's approvals go through "
                "the task queue, which saves no rules",
    "code_session": "says that the turn answers in a cloud coding session (ADR-090); a queued task has "
                    "no such screen, and is done by one agent",
    "route_custom_agents": "loaded per request under the caller's ownership (ADR-079); a stored "
                           "copy would go stale, so a queued auto turn routes to built-in agents",
}

#: What the task route cannot carry. Writing such a turn into a spec would let it resume *without*
#: the field, so :func:`turn_to_spec` refuses it (fail closed) instead. Each is also unreachable from
#: the task route today (``TaskCreateRequest`` forbids unknown fields, ``build_task_turn`` clears the
#: connector sign-ins), so the refusal is a guard for the next producer of a queued turn, not a
#: change for the current ones.
REFUSED_IF_SET_FIELDS: dict[str, str] = {
    "approval_edits": "what the person changed on the card (ADR-092) would be lost, and the call would run as it "
                      "was before they changed it, with the push they left out",
    "inherited_taint": "a tainted turn would resume clean, with side-effecting tools unconfirmed (ADR-006)",
    "handoff_context": "a delegated child's handoff would be lost, and with it its fenced DATA context",
    "delegated_tool_prefixes": "a delegated child's tool-prefix narrowing would be lost",
    "delegated_risk_ceiling": "a delegated child's risk ceiling would be lost",
    "delegation_depth": "a delegated child would resume at depth 0 and could delegate again",
    "host_device_id": "the turn would resume without its desktop device and run somewhere else",
    "images": "images are not accepted on the task route; they would be dropped",
    "chat_files": "a chat's files are loaded for the chat it runs in (ADR-082); the task route has none",
    "chat_files_report": "the report of a chat's files goes with the chat's files (ADR-082)",
    "chat_files_prompt_tokens": "the room for a chat's files goes with the chat's files (ADR-082)",
    "chat_files_skipped": "set by the kernel when it leaves a chat's files out; never by a producer",
    "keep_image_descriptions": "image descriptions are kept for a chat's turns only (ADR-082)",
    "image_names": "names of the images a chat turn carries; images are refused on the task route",
    "image_description_limit": "goes with the kept image descriptions, a chat's turns only (ADR-082)",
    "image_description_storage": "goes with the kept image descriptions, a chat's turns only (ADR-082)",
    "company_scope": "the tables and columns a company's own app opened for the person would be lost, and the "
                     "question would run without that limit (ADR-096)",
    "response_schema": "a structured-output request is not accepted on the task route",
    "pinned_model": "the person's pinned model would be dropped and another one would answer",
    "pinned_skill": "the skill the person picked for a chat would be dropped and another matched",
    "confirm_model_override": "the person's confirmation to send content above a model's ceiling "
                              "would be dropped",
    "retry_of": "a chat retry link is not a task link",
    "route": "the task route always runs as 'chat'",
    "workload": "the admission class would be reset to the derived one",
}


class TurnNotQueueableError(ValidationError):
    """The turn carries a field a stored task cannot keep; refusing is safer than dropping it (422)."""

    def __init__(self, fields: list[str]) -> None:
        self.fields = fields
        super().__init__(
            "this request cannot run as a background task: it carries "
            + ", ".join(f"{name} ({REFUSED_IF_SET_FIELDS[name]})" for name in fields),
            details={"fields": fields},
        )


def _is_default(turn: TurnRequest, field: "dataclasses.Field[Any]") -> bool:
    value = getattr(turn, field.name)
    if field.default is not dataclasses.MISSING:
        return value == field.default
    if field.default_factory is not dataclasses.MISSING:
        return value == field.default_factory()
    return False


def refused_fields(turn: TurnRequest) -> list[str]:
    """The fields of ``turn`` a stored task could not keep, in declaration order."""
    return [f.name for f in dataclasses.fields(TurnRequest)
            if f.name in REFUSED_IF_SET_FIELDS and not _is_default(turn, f)]


def turn_to_spec(turn: TurnRequest) -> dict[str, Any]:
    """The stored form of ``turn``. Raises :class:`TurnNotQueueableError` when it carries a trust,
    delegation or routing field a task could not keep (KAN-197)."""
    refused = refused_fields(turn)
    if refused:
        raise TurnNotQueueableError(refused)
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
        # A turn that carries its parent's data classification keeps it across the wait (AG-012).
        "inherited_classification": (
            turn.inherited_classification.value if turn.inherited_classification else None),
        "capabilities": list(turn.capabilities),
        "approval_ids": list(turn.approval_ids),
        "max_output_tokens": turn.max_output_tokens,
        "temperature": turn.temperature,
        "desktop_task_isolation": turn.desktop_task_isolation,
        "workspace_root": turn.workspace_root,
        # The repository the chat chose; older specs lack it and run as before.
        "chat_repo": turn.chat_repo,
        # Where the person chose for it to work, so a wait does not move it to another machine.
        "place": turn.place,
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
        # Whose plan the run is charged to; the callables themselves are rebuilt (KernelTaskRunner).
        "plan_charge": dict(turn.plan_charge) if turn.plan_charge else None,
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
        inherited_classification=(
            DataClassification(spec["inherited_classification"])
            if spec.get("inherited_classification") else None),
        capabilities=tuple(spec.get("capabilities") or ()),
        approval_ids=tuple(spec.get("approval_ids") or ()),
        max_output_tokens=int(spec.get("max_output_tokens") or 1024),
        temperature=float(spec.get("temperature") if spec.get("temperature") is not None else 0.3),
        desktop_task_isolation=bool(spec.get("desktop_task_isolation", False)),
        workspace_root=spec.get("workspace_root"),
        chat_repo=spec.get("chat_repo"),
        place=spec.get("place"),
        origin=spec.get("origin"),
        delegated_tool_grant=frozenset(grant) if grant is not None else None,
        caller_context=tuple(
            CallerContext.of(id=c["id"], text=c["text"], source=c.get("source", ""))
            for c in spec.get("caller_context") or ()
        ),
        preferred_language=spec.get("preferred_language"),
        timezone=spec.get("timezone"),
        plan_charge=dict(spec["plan_charge"]) if spec.get("plan_charge") else None,
        task_id=task.id,
        unattended=task.origin is not None,
        hold_ttl_s=(int((task.approval_deadline - task.occurrence_at).total_seconds())
                    if task.approval_deadline and task.occurrence_at else None),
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


_SCOPE_PREFIX = "workspace:"


def team_workspaces_of(spec: Mapping[str, Any]) -> frozenset[str]:
    """The workspace ids a stored request reads or is billed to, besides the person's own data:
    its shareable-data scope (``knowledge_owner`` = ``workspace:<id>`` inside a team) and the
    workspace its plan charge meters. A membership in each must still hold when it runs (D-4)."""
    found: set[str] = set()
    owner = spec.get("knowledge_owner")
    if isinstance(owner, str) and owner.startswith(_SCOPE_PREFIX):
        found.add(owner[len(_SCOPE_PREFIX):])
    charge = spec.get("plan_charge")
    if isinstance(charge, Mapping) and isinstance(charge.get("workspace_id"), str) and charge["workspace_id"]:
        found.add(str(charge["workspace_id"]))
    return frozenset(found)


class KernelTaskRunner:
    def __init__(self, kernel: Any, custom_agents: Any = None, plans: Any = None,
                 membership: Any = None) -> None:
        self._kernel = kernel
        self._custom_agents = custom_agents
        # A callable returning the PlanService (or None), resolved per run: it is built before the
        # queue, but a test or a deployment without plans leaves it unset.
        self._plans = plans
        #: ``async (user_id, workspace_id) -> bool``: whether the person is still a member (owner
        #: decision D-4, finding AG-102). A task's team scope is fixed when it is submitted; a
        #: queued, scheduled or resumed one must not read a team its owner has since left.
        #: Unset (tests, no tenancy): not checked.
        self._membership = membership

    async def _left_workspace(self, task: AgentTask, spec: Mapping[str, Any]) -> str | None:
        """The first workspace this task's request belongs to that its owner is no longer a
        member of, else ``None``. A check that cannot be made counts as not a member (fail closed)."""
        if self._membership is None:
            return None
        for workspace_id in sorted(team_workspaces_of(spec)):
            try:
                if not await self._membership(task.owner, workspace_id):
                    return workspace_id
            except Exception:
                logger.warning("a task's workspace membership could not be checked", exc_info=True)
                return workspace_id
        return None

    def _charge(self, turn: TurnRequest) -> TurnRequest:
        """``turn`` with its plan callables rebuilt from the stored ``plan_charge`` (KAN-197)."""
        charge = turn.plan_charge
        plans = self._plans() if callable(self._plans) else self._plans
        if not charge or plans is None:
            return turn
        on_tokens, admit_child = plans.charge_hooks(
            str(charge["workspace_id"]), turn.user_id.value, str(charge["period"]))
        return replace(turn, on_tokens=on_tokens, admit_child=admit_child, on_coding_tokens=plans.coding_hook(
            str(charge["workspace_id"]), turn.user_id.value, str(charge["period"])),
            coding_tokens_left=partial(
                plans.coding_tokens_left, str(charge["workspace_id"]), turn.user_id.value))

    async def __call__(self, task: AgentTask, spec: Mapping[str, Any]) -> TaskOutcome:
        left = await self._left_workspace(task, spec)
        if left is not None:
            # D-4 / AG-102: checked before anything is rebuilt or retrieved, so a removed member's
            # queued or scheduled task never reads the team's data.
            return TaskOutcome(
                status=TaskStatus.CANCELLED, release_reservation=True,
                error={"kind": "membership_ended", "retryable": False, "details": {"workspace_id": left},
                       "message": "you are no longer a member of the workspace this task was "
                                  "submitted in, so it was not run"},
            )
        try:
            turn = spec_to_turn(spec, task=task)
            turn = await with_custom_agent(turn, spec, task, self._custom_agents)
            turn = self._charge(turn)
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
            if kind == "turn_stopped":
                # The kill switch (stop-all) ended the turn: the person asked for exactly this, so it is a
                # cancel, never a failure the queue would retry (AG-024).
                return TaskOutcome(status=TaskStatus.CANCELLED, turn_id=turn_id, release_reservation=True)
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
            # Personal-OS proposals the person approves in the client, as /chat returns them (AG-013).
            "actions": [dict(a) for a in getattr(result, "actions", ())],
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
