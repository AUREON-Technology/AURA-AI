"""The agent task gateway (ADR-043, roadmap rows 84, 87 and 91).

* ``POST   /api/v3/agents/tasks``                 submit a task (202; 200 on an idempotent replay)
* ``GET    /api/v3/agents/tasks``                 the caller's tasks, filterable
* ``GET    /api/v3/agents/tasks/{id}``            status and result
* ``POST   /api/v3/agents/tasks/{id}/cancel``     cancel
* ``POST   /api/v3/agents/tasks/{id}/approve``    approve the held tool calls and resume
* ``POST   /api/v3/agents/tasks/{id}/plan/approve``   approve an analyst's plan: an Engineer task
* ``POST   /api/v3/agents/tasks/{id}/plan/feedback``  ask the analyst to revise its plan
* ``POST   /api/v3/agents/tasks/{id}/plan/reject``    close an analyst's plan; nothing runs
* ``GET    /api/v3/agents/tasks/{id}/artifact``       download a project task's ZIP (ADR-063)
* ``POST   /api/v3/agents/tasks/{id}/retry``          run a retryable failure again (ADR-065)

A task is one ``/chat`` turn that runs server-side. Submitting one is validated by the *same code*
``/chat`` uses -- the rate limit, ``to_turn`` (capability grant, caller context, session id),
``kernel.preflight`` (Engineer consent) and ``admit_turn`` (plan entitlement and the message
reservation) -- passed in from ``v3.py`` rather than re-implemented, so a check added to ``/chat``
reaches tasks too. What the kernel itself enforces while running (the per-user token allowance, the
tool policy, taint and confirmation gates) applies unchanged because the task runs through
``kernel.run``.

Owner scoping: every store call takes ``caller.user_id`` and the record is checked against it, so
another person's task id reads as 404, exactly like an id that never existed.

Idempotency (row 91): ``POST /agents/tasks`` and ``POST /agents/tasks/{id}/approve`` accept a client
generated ``client_request_id`` (alias ``idempotency_key``) in the body or an ``Idempotency-Key``
header. The same key from the same person returns the same task; a different request under a
reused key is 409 ``idempotency_key_reused``; a key still being processed is 409
``idempotency_in_progress`` (retryable). Keys are remembered ``AURA_AGENT_TASKS_IDEMPOTENCY_TTL_S``
(24 h by default) and are scoped by person, so two people's keys never meet.
"""

# No `from __future__ import annotations`: request models are defined inside the register
# function and FastAPI must resolve their annotations at decoration time (as in v3.py).
import asyncio
import hashlib
import json
import re
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Literal, Sequence

from ..domain.errors import (
    AuraError,
    PayloadTooLargeError,
    AuthorizationError,
    ConfirmationInvalidError,
    ConflictError,
    DependencyUnavailableError,
    NotFoundError,
    ValidationError,
)
from ..domain.caller_context import CallerContext, safe_context_source, split_context_text
from ..domain.custom_agents import is_custom_agent_id
from ..domain.agent_schedules import PLAN_ALLOWANCE, next_due
from ..domain.chat_files import shown_details
from ..domain.notifications import NotificationKind
from ..domain.plans import PlanLimitError
from ..domain.delivery import REPO_PATTERN, Delivery, is_valid_branch
from ..domain.project import plan_complexity
from ..domain.identifiers import CorrelationId
from ..domain.plans import PlanLimitError
from ..domain.untrusted import MAX_UNTRUSTED_CHARS
from ..history.run_search import parse_bound
from ..observability.logging import get_logger
from ..ports.runtime import AuditEvent
from ..security.rate_limit import extract_client_ip
from ..tasks.file_reading import Ticket
from ..tasks.schedules import OccurrenceRefused, ScheduleFirer, stop_mark_key
from ..tasks import (
    AgentTask,
    CustomAgentGone,
    IdempotencyInProgressError,
    IdempotencyKeyReusedError,
    TaskPriority,
    TaskStatus,
    custom_agent_id_of,
    is_stale,
    spec_to_turn,
    team_workspaces_of,
    turn_to_spec,
    with_custom_agent,
)
from .idempotency import IDEMPOTENCY_HEADER, REPLAYED_HEADER, parse_idempotency_key

__all__ = ["register_agent_task_ops"]

logger = get_logger("api.agent_tasks")

#: How long a retry waits for the request that holds the same key to finish being accepted.
_IN_PROGRESS_WAIT_S = 2.0


class TaskNotPlanReadyError(ConflictError):
    """409: plan actions apply only to an analyst task whose plan awaits the person."""

    kind = "task_not_plan_ready"


class PlanActionTakenError(ConflictError):
    """409: this plan was already approved, revised or rejected (or that is in progress)."""

    kind = "plan_action_taken"


class PersonaNotAcceptedError(ValidationError):
    """422: a task runs as the Engineer, the analyst or one of the person's own agents. Every other
    persona -- another built-in, ``auto``, or a name that is no agent at all -- is refused, so the
    API does not accept a middle state (BR-AG-02, AG-105)."""

    kind = "persona_not_accepted"


class PlanTruncatedError(ValidationError):
    """422: the analyst's answer was cut short, so there is no whole plan to approve."""

    kind = "plan_truncated"


class AttachmentsTooLargeError(ValidationError):
    """422: the attachments' text is more than one turn can carry; the details name them."""

    kind = "attachments_too_large"


class TaskNotRetryableError(ConflictError):
    """409: only a task that failed for a retryable reason (``interrupted``, a busy provider) can
    be retried; anything else is final or still going."""

    kind = "task_not_retryable"


class TaskNotFollowableError(ConflictError):
    """409: a build continues from its latest reply only. The task is still going, is an
    analyst's plan (which has its own review), or ended without a reply to answer."""

    kind = "task_not_followable"


class FollowUpTakenError(ConflictError):
    """409: this task was already continued; the conversation goes on from the newer task."""

    kind = "follow_up_taken"


class TaskNotAwaitingApprovalError(ConflictError):
    """409: the task is not stopped on a confirmation (it is queued, running, or finished)."""

    kind = "task_not_awaiting_approval"


def _fingerprint(payload: dict[str, Any]) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class _NoHeaders(dict):
    def getlist(self, _name: str) -> list[str]:
        return []


class _NoRequest:
    """What a run with no HTTP request says about its caller's request: nothing."""

    def __init__(self) -> None:
        self.headers = _NoHeaders()
        self.client = None


def register_agent_task_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    enforce_rate_limit: Callable,
    build_turn: Callable[..., Awaitable[Any]],
    admit_turn: Callable[..., Awaitable[Any]],
    release_turn: Callable[..., Awaitable[None]],
    current_capabilities: Callable[[Any], Sequence[str]] | None = None,
    Depends: Any,
    JSONResponse: Any,
    Query: Any,
    Request: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field, field_validator

    class ContextEntry(BaseModel):
        id: str = Field(min_length=1, max_length=128)
        text: str = Field(min_length=1, max_length=MAX_UNTRUSTED_CHARS)
        source: str = Field(default="", max_length=128)

    class DeliveryRequest(BaseModel):
        """Where a project task's code goes (owner decisions D-1..D-4): a draft pull request on
        ``repo`` against ``base`` (the repository's default branch when omitted), or, with no
        repository, a ZIP (``cloud``) or the user's own folder (``desktop``)."""

        model_config = ConfigDict(extra="forbid")

        repo: str | None = Field(default=None, pattern=REPO_PATTERN)
        base: str | None = Field(default=None, max_length=200)
        #: Where the build works. ``github`` needs a ``repo`` and runs nothing.
        target: Literal["cloud", "desktop", "github"] = "cloud"

        @field_validator("base")
        @classmethod
        def _plain_branch(cls, value: str | None) -> str | None:
            if value is not None and not is_valid_branch(value):
                raise ValueError("base must be a plain branch name")
            return value

    class TaskCreateRequest(BaseModel):
        # Unknown fields are a 422, not silently dropped: a field this route does not support
        # (images, response_schema) must not look as if it had been honoured.
        model_config = ConfigDict(extra="forbid")

        goal: str = Field(min_length=1, max_length=32_000)
        persona: str = Field(default="orchestrator", max_length=64)
        priority: str = Field(default=TaskPriority.NORMAL, pattern="^(high|normal|low)$")
        #: Do not start before this time (ISO-8601; naive means UTC). In the past means now.
        run_at: datetime | None = None
        session_id: str | None = None
        use_knowledge: bool = True
        use_memory: bool = True
        use_tools: bool = True
        plan: bool | None = None
        #: ADR-040 plan modes, as on ``/chat``: ``review`` holds the plan for approval.
        plan_mode: Literal["auto", "plan", "fast", "review"] | None = None
        #: A project task's delivery intent; stored on the task, never sent to the model.
        delivery: DeliveryRequest | None = None
        #: ADR-047 (row 41): what "done" means, at most 20 statements of 300 characters; the
        #: task's ``result.agent_loop.acceptance`` reports which the run's tool results support.
        success_criteria: list[str] = Field(default_factory=list, max_length=20)
        strategy: str | None = None
        routing_policy: str | None = None
        require_local: bool = False
        max_output_tokens: int = Field(default=1024, ge=16, le=8192)
        temperature: float = Field(default=0.3, ge=0.0, le=2.0)
        desktop_task_isolation: bool = False
        workspace_root: str | None = Field(default=None, max_length=1024)
        context: list[ContextEntry] = Field(default_factory=list, max_length=16)
        #: Uploaded files to attach (``POST /agents/tasks/attachments``, ADR-064).
        attachments: list[str] = Field(default_factory=list, max_length=20)
        client_request_id: str | None = Field(default=None, max_length=255)
        idempotency_key: str | None = Field(default=None, max_length=255)

    class TaskApproveRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        approval_ids: list[str] = Field(min_length=1, max_length=32)
        client_request_id: str | None = Field(default=None, max_length=255)
        idempotency_key: str | None = Field(default=None, max_length=255)

    class PlanActionRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        client_request_id: str | None = Field(default=None, max_length=255)
        idempotency_key: str | None = Field(default=None, max_length=255)

    class PlanFeedbackRequest(PlanActionRequest):
        feedback: str = Field(min_length=1, max_length=4000)

    class FollowUpRequest(PlanActionRequest):
        #: The person's next message to the Engineer in this build.
        message: str = Field(min_length=1, max_length=8000)

    class AttachmentResponse(BaseModel):
        """An attachment: ``id``, ``name``, ``state``, how much was read, and why not all of it."""

        attachment: dict[str, Any]

    class TaskThreadResponse(BaseModel):
        #: Every turn of the build, oldest first, each as ``AgentTask.public()``.
        tasks: list[dict[str, Any]]
        count: int

    class FollowUpResponse(BaseModel):
        #: The new turn (``task``, its ``queue`` place, ``idempotent_replay``) and the turn it
        #: continues as ``plan_task``, as ``_plan_response`` writes them.
        task: dict[str, Any]
        queue: dict[str, Any] | None = None
        idempotent_replay: bool | None = None
        plan_task: dict[str, Any] | None = None

    store = container.agent_task_store
    settings = container.settings.agent_tasks

    def _queue() -> Any:
        queue = getattr(container, "task_queue", None)
        if queue is None:
            raise DependencyUnavailableError(
                "agent tasks are not enabled on this deployment (AURA_AGENT_TASKS_ENABLED)",
                dependency="task_queue",
            )
        return queue

    def _now() -> datetime:
        clock = getattr(container, "clock", None)
        return clock.now() if clock is not None and hasattr(clock, "now") else datetime.now(timezone.utc)

    def _idempotency_key(request: Any, *candidates: str | None) -> str | None:
        """The one key a request carries: body ``client_request_id`` / ``idempotency_key`` and the
        ``Idempotency-Key`` header are the same thing, and must agree if more than one is sent."""
        raw = [c for c in candidates if c]
        header = request.headers.get(IDEMPOTENCY_HEADER)
        if header:
            raw.append(header)
        keys = {parse_idempotency_key(r) for r in raw}
        if len(keys) > 1:
            raise ValidationError(
                "client_request_id, idempotency_key and Idempotency-Key must agree when more than "
                "one is sent", details={"field": "client_request_id"},
            )
        return next(iter(keys), None)

    async def _refused_by_person(task: AgentTask, ids: list[str]) -> bool:
        """Whether the ledger records the hold behind ``ids`` as refused. Anything unknown is ``False``."""
        ledger = getattr(container, "approval_ledger", None)
        if ledger is None:
            return False
        try:
            from ..domain.approvals import ApprovalStatus
            from ..domain.identifiers import UserId

            row = await ledger.get(UserId(task.owner), ids[0])
            return row is not None and row.status is ApprovalStatus.REJECTED
        except Exception:
            logger.debug("could not read a task's approval record", exc_info=True)
            return False

    async def _hold_expired(task: AgentTask) -> AgentTask:
        """AG-015: a task is ``awaiting_approval`` only while the hold behind it exists. The task
        record outlives the hold (7 days against ``AGENT_TASKS_APPROVAL_TTL_S``), so once the
        confirmations store no longer knows the held calls, the task is settled as ``failed`` with a
        retryable ``approval_expired`` instead of claiming to wait for six more days. Fails open on
        anything but the store saying the hold is gone: an unreadable spec or a store error leaves
        the task as it was."""
        if task.approval_deadline is not None and _now() >= task.approval_deadline:
            queue = getattr(container, "task_queue", None)
            if queue is not None:
                await queue.revoke_pending(task)
            return await _expire(task)
        confirmations = getattr(container, "tool_confirmations", None)
        ids = [
            str(p.get("approval_id")) for p in (task.result or {}).get("pending_tool_calls", [])
            if isinstance(p, dict) and p.get("approval_id")
        ]
        if confirmations is None or not ids:
            return task
        try:
            spec = await store.spec(task.owner, task.id)
            await confirmations.peek(
                ids, user_id=task.owner, session_id=(spec or {}).get("session_id") or None,
            )
            return task
        except ConfirmationInvalidError as exc:
            if (exc.details or {}).get("reason") == "session_mismatch":
                return task
        except Exception:
            logger.debug("could not check a task's hold", exc_info=True)
            return task
        now = _now()
        if await _refused_by_person(task, ids):
            # AP-05: the person said no (``POST /approvals/{id}/reject``); that is not a closed
            # window, and nothing is worth retrying.
            refused = task.with_(
                status=TaskStatus.CANCELLED, finished_at=now, updated_at=now,
                error={"kind": "approval_rejected", "retryable": False, "details": {},
                       "message": "you declined the held actions, so the task was stopped"},
            )
            try:
                await store.save(refused)
            except Exception:
                logger.debug("could not persist a refused approval", exc_info=True)
            return refused
        return await _expire(task)

    async def _expire(task: AgentTask) -> AgentTask:
        # Only over the record as it is now: an approval or a cancel that got there first stands.
        current, version = await store.get_versioned(task.owner, task.id)
        if current is None or current.status != TaskStatus.AWAITING_APPROVAL:
            return current or task
        task, now = current, _now()
        expired = task.with_(
            status=TaskStatus.FAILED, finished_at=now, updated_at=now,
            error={"kind": "approval_expired", "retryable": True, "details": {},
                   "message": "the approval window closed before the held actions were approved; "
                              "run the task again"},
        )
        try:
            if not await store.save_if(expired, version):
                return await store.get(task.owner, task.id) or expired
        except Exception:
            logger.debug("could not persist an expired approval", exc_info=True)
        return expired

    async def _fresh(task: AgentTask) -> AgentTask:
        """Report a queued or running task whose process went silent as ``failed``, and keep it
        that way: its owner (this worker's queue, or another's) stopped vouching for it."""
        if task.status == TaskStatus.AWAITING_APPROVAL:
            return await _hold_expired(task)
        queue = getattr(container, "task_queue", None)
        if queue is not None and queue.owns(task.id):
            return task
        if queue is not None and hasattr(queue, "settle_stale"):
            # Dealt with, not only reported (KAN-191): a waiting task is put back, an interrupted
            # one gets its reservation returned and its notification, once.
            return await queue.settle_stale(task)
        if not is_stale(task, now=_now(), stale_after_s=settings.stale_after_s):
            return task
        now = _now()
        stale = task.with_(
            status=TaskStatus.FAILED, finished_at=now, updated_at=now,
            error={"kind": "interrupted", "retryable": True, "details": {},
                   "message": "the server that was running this task stopped; submit it again"},
        )
        try:
            await store.save(stale)
        except Exception:
            logger.debug("could not persist a stale task's state", exc_info=True)
            return stale
        # A process that died (a deploy, a crash) never reached the queue's own "finished" hook, so
        # the person would learn of the loss only by opening the task. Tell them here, once: the
        # inbox dedupes on task, status and attempt, so every later read is a no-op.
        notify = getattr(container, "_notify_task_update", None)
        if notify is not None:
            try:
                await notify(stale)
            except Exception:
                logger.debug("could not notify an interrupted task", exc_info=True)
        return stale

    async def _owned(caller: Any, task_id: str) -> AgentTask:
        task = await store.get(caller.user_id.value, task_id)
        if task is None:
            # Another person's id and an unknown id read the same.
            raise NotFoundError("task not found")
        return await _fresh(task)

    async def _with_agent(turn: Any, spec: Any, task: AgentTask) -> Any:
        """``turn`` (rebuilt from a stored spec) with the task's custom agent attached.

        The spec is rewritten from this turn when a task is approved or retried, so the agent has
        to be on it or the next run would drop its narrowing (audit AG-005). One that is gone is
        refused (404), not carried on to the wider base persona.
        """
        try:
            return await with_custom_agent(turn, spec, task, getattr(container, "custom_agents", None))
        except CustomAgentGone:
            raise NotFoundError(
                "the custom agent this task was submitted with no longer exists",
                details={"agent_id": custom_agent_id_of(spec, task)},
            ) from None

    async def _still_member(task: AgentTask, spec: Any) -> None:
        """D-4 / AG-102: a task carries the team it was submitted in; approving, retrying or
        acting on its plan after the owner left that team is refused (403), before anything is
        rebuilt or queued. ``_regranted`` covers capabilities only; this covers the workspace."""
        tenancy = getattr(container, "tenancy", None)
        if tenancy is None or not spec:
            return
        for workspace_id in sorted(team_workspaces_of(spec)):
            if not await tenancy.is_member(task.owner, workspace_id):
                raise AuthorizationError(
                    "you are no longer a member of the workspace this task was submitted in",
                    details={"reason": "membership_ended", "workspace_id": workspace_id},
                )

    def _regranted(turn: Any, caller: Any) -> Any:
        """AG-027: ``turn`` (rebuilt from a stored spec) with only the capabilities its owner holds
        *now*. The spec keeps what the submitter held, possibly days ago; running under that copy
        would use a grant since revoked. The intersection never adds one the task was not submitted
        with. Anything the plan entitlement adds (the Engineer marker) is re-derived by ``admit_turn``
        from the current plan, after this."""
        if current_capabilities is None:
            return turn
        now = set(current_capabilities(caller))
        return replace(turn, capabilities=tuple(c for c in turn.capabilities if c in now))

    async def _audit(request: Any, caller: Any, action: str, task: AgentTask, **detail: Any) -> None:
        """Write the audit record of a task action that happened (SEC-003): who, which task, what. The
        goal text and the result are never in it; the task id is how to find them. A failure to write
        is logged and never undoes or blocks the action, as for every other audited route."""
        try:
            await container.audit.record(AuditEvent(
                action=f"agent_task.{action}", actor=caller.email or caller.user_id.value,
                actor_role=getattr(caller, "role", ""), resource=f"agent_task:{task.id}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=extract_client_ip(
                    request.headers, peer=request.client.host if request.client else None,
                    trusted_proxies=container.settings.security.trusted_proxy_count),
                detail={"task_id": task.id, "persona": task.persona, "status": task.status, **detail},
            ))
        except Exception:
            logger.warning("task audit write failed", exc_info=False)

    def _view(task: AgentTask, *, with_queue: bool = False, replay: bool | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"task": task.public()}
        if with_queue:
            queue = getattr(container, "task_queue", None)
            position = queue.position(task.id) if queue is not None else None
            body["queue"] = {"position": position, **(queue.stats() if queue is not None else {})}
        if replay is not None:
            body["idempotent_replay"] = replay
        return body

    async def _await_value(owner: str, scope: str, key: str) -> dict[str, Any] | None:
        deadline = _now() + timedelta(seconds=_IN_PROGRESS_WAIT_S)
        while True:
            value = await store.idempotency_value(owner, scope, key)
            if value is not None or _now() >= deadline:
                return value
            await asyncio.sleep(0.05)

    async def _claim(owner: str, scope: str, key: str, fingerprint: str) -> AgentTask | None:
        """Claim ``key`` or return the task its first holder produced. Raises 409 for a reused
        key with a different request, or while the first request is still being accepted."""
        won = await store.claim_idempotency(owner, scope, key)
        if won:
            return None
        value = await _await_value(owner, scope, key)
        return await _replay(owner, value, fingerprint)

    async def _replay(owner: str, value: dict[str, Any] | None, fingerprint: str) -> AgentTask:
        if value is None:
            raise IdempotencyInProgressError(
                "a request with this key is still being processed; send the same request again "
                "in a moment", details={"retry_after": 1},
            )
        if value.get("fp") != fingerprint:
            raise IdempotencyKeyReusedError(
                "this client_request_id was already used for a different request",
                details={"reason": "idempotency_key_reused"},
            )
        task = await store.get(owner, str(value.get("task_id")))
        if task is None:
            # The task's record outlived neither its TTL nor the key's; the replay has nothing
            # to return, and a fresh key is the only honest way forward.
            raise NotFoundError("the task this key created is no longer stored; use a new key")
        return await _fresh(task)

    def _replay_response(task: AgentTask) -> Any:
        return JSONResponse(
            status_code=200, content=_view(task, with_queue=True, replay=True),
            headers={REPLAYED_HEADER: "true"},
        )

    #: The built-in personas a task may run as (BR-AG-02). A custom agent is named by its own id.
    task_personas = ("engineer", "analyst")

    def _require_task_persona(persona: str) -> None:
        """422 for any persona but the two above and the id of a custom agent. The rule names what is
        allowed, not what is refused: the kernel runs a name it does not know as the orchestrator, so
        ``auto`` or a misspelt ``Engineer`` would otherwise be accepted and run as the very persona
        this refuses. A custom agent's id is looked up under the caller when the turn is built, and
        a missing one or another person's is 404 there."""
        if persona in task_personas or is_custom_agent_id(persona):
            return
        raise PersonaNotAcceptedError(
            "a task runs as the Engineer, the analyst or one of your own agents",
            details={"field": "persona", "reason": "persona_not_accepted",
                     "persona": persona, "accepted": list(task_personas)},
        )

    async def _submit_task(
        request: Any, caller: Any, *, goal: str, persona: str, priority: str,
        session_id: str | None, run_at: datetime | None, fields: dict[str, Any],
        delivery: Delivery | None = None, handoff: dict[str, Any] | None = None,
        carried_delivery: dict[str, Any] | None = None,
        complexity: str | None = None,
        extra_context: list[dict[str, Any]] | None = None,
        attachments: tuple[dict[str, Any], ...] = (),
        workspace_files: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        unattended: tuple[str, str, datetime] | None = None,
        approval_deadline: datetime | None = None,
    ) -> AgentTask:
        """Validate, admit and queue one task -- the path every new task takes, whether a person
        submitted it or an approved plan created it, so the checks are the same for both."""
        queue = _queue()
        now = _now()
        _require_task_persona(persona)
        turn = await build_turn(
            {**fields, "message": goal, "agent": persona, "session_id": session_id},
            caller, request,
        )
        if complexity is not None:
            turn = replace(turn, complexity=complexity)
        if extra_context:
            # Attachment text (ADR-064): more than the request model's 16 entries can hold, so it
            # joins the turn here -- caller context like any other, DATA, guarded and fenced.
            turn = replace(turn, caller_context=(
                *turn.caller_context,
                *(CallerContext.of(id=e["id"], text=e["text"], source=e.get("source", ""))
                  for e in extra_context),
            ))
        if workspace_files:
            # ADR-068: the attached files themselves, carried whole to the Engineer's workspace.
            turn = replace(turn, workspace_files=tuple(
                {"path": str(f["path"]), "text": str(f["text"]), "source": str(f.get("source", ""))}
                for f in workspace_files
            ))
        task_id = str(uuid.uuid4())
        # A follow-up keeps the build's delivery as it was (its branch above all), so the
        # conversation keeps working on one branch and one pull request.
        delivery_view = (
            dict(carried_delivery) if carried_delivery is not None
            else delivery.to_dict(task_id, goal) if delivery is not None else None
        )
        if delivery_view is not None:
            turn = replace(turn, delivery=delivery_view)
        # `turn.agent`, as /chat does: the persona the turn runs on (a custom agent's base).
        reservation, turn = await admit_turn(caller, turn.agent, turn)
        try:
            # Consent is refused here, at submission, not discovered later in a failed task.
            # After admission, because admission can grant a customer's Engineer capability
            # (their plan), and consent is asked of whoever will actually run as the Engineer.
            await container.kernel.preflight(turn)
            if unattended is not None:
                _require_capabilities(turn)
            origin, source_id, occurrence_at = unattended or (None, None, None)
            task = AgentTask(
                id=task_id, owner=caller.user_id.value, goal=goal,
                delivery=delivery_view,
                handoff=handoff, complexity=complexity, attachments=tuple(attachments),
                persona=persona, status=TaskStatus.QUEUED, priority=priority,
                created_at=now, updated_at=now, run_at=run_at, heartbeat_at=now,
                correlation_id=CorrelationId.new().value, attempts=1,
                session_id=session_id,
                origin=origin, source_id=source_id, occurrence_at=occurrence_at,
                approval_deadline=approval_deadline,
            )
            await queue.submit(task, turn_to_spec(turn), reservation=reservation,
                               release=release_turn)
        except BaseException:
            await release_turn(reservation)
            raise
        return task

    def _require_capabilities(turn: Any) -> None:
        """An unattended run is refused, not quietly weakened, when its owner no longer holds what
        the persona needs (ADR-087 section 7). ``turn`` is admitted, so a plan's grant is on it."""
        spec = container.agents.get(turn.agent) if turn.agent in container.agents else None
        if spec is not None and not spec.required_capabilities <= set(turn.capabilities):
            raise OccurrenceRefused("capability")

    async def fire_occurrence(
        *, agent_ref: str, owner: str, origin: str, source_id: str, occurrence_at: datetime,
        prompt: str, context: list[dict[str, Any]] | None = None, approval_deadline: datetime | None = None,
    ) -> AgentTask:
        """The only way a task no person started is created (ADR-087 section 1), and the only place
        one is marked. The owner's identity is derived now; nothing stored grants anything. Raises
        :class:`OccurrenceRefused` with the reason when the run may not happen."""
        resolve = getattr(container, "unattended_principal", None)
        if resolve is None:
            raise OccurrenceRefused("identity_unavailable")
        caller = await resolve(owner)
        if caller is None:
            raise OccurrenceRefused("owner_inactive")
        request = _NoRequest()
        try:
            task = await _submit_task(
                request, caller, goal=prompt, persona=agent_ref, priority=TaskPriority.NORMAL,
                session_id=None, run_at=None, fields={}, extra_context=context,
                unattended=(origin, source_id, occurrence_at),
                # Inside the task record's own life, with room for the ticker to read the expiry before the
                # record is gone: a vanished task could not be counted.
                approval_deadline=min(
                    approval_deadline or occurrence_at + timedelta(hours=24),
                    occurrence_at + timedelta(seconds=min(settings.record_ttl_s, 7 * 86_400) - 900)),
            )
        except NotFoundError as exc:
            raise OccurrenceRefused("agent_missing") from exc
        except PlanLimitError as exc:
            # A window means an allowance that refills by itself: it must not pause anything (ADR-087 4).
            raise OccurrenceRefused(PLAN_ALLOWANCE if exc.details.get("window") else exc.kind) from exc
        except AuraError as exc:
            if exc.retryable:  # a full queue or a store that is down: a failure, not a refusal
                raise
            raise OccurrenceRefused(exc.kind) from exc
        await _audit(request, caller, "unattended", task, origin=origin, source_id=source_id)
        return task

    async def fire_schedule(schedule: Any, due_at: datetime) -> str:
        following = next_due(schedule.rule, schedule.timezone, after=due_at, anchor=schedule.created_at,
                             previous=due_at)
        task = await fire_occurrence(
            approval_deadline=following,
            agent_ref=schedule.agent_ref, owner=schedule.owner_id, origin="schedule",
            source_id=schedule.id, occurrence_at=due_at, prompt=schedule.prompt,
        )
        return task.id

    async def stop_mark(owner: str) -> bytes | None:
        return await container.cache_backend.get(stop_mark_key(owner))

    async def cancel_task(owner: str, task_id: str) -> None:
        task, queue = await store.get(owner, task_id), getattr(container, "task_queue", None)
        if task is not None and queue is not None:
            await queue.cancel(task)

    async def read_task(owner: str, task_id: str) -> AgentTask | None:
        task = await store.get(owner, task_id)
        return None if task is None else await _fresh(task)

    async def tell_paused(schedule: Any) -> None:
        inbox = getattr(container, "inbox", None)
        if inbox is None:
            return
        stored = await inbox.notify(
            schedule.owner_id, NotificationKind.RUN_FAILED,
            {"schedule_id": schedule.id, "agent_id": schedule.agent_ref, "status": "auto_paused"},
            dedupe_key=f"schedule_paused:{schedule.id}:{schedule.updated_at.isoformat()}",
        )
        notifier = getattr(container, "push_notifier", None)
        if stored and notifier is not None:
            await notifier.notify_agent_paused(schedule.owner_id, agent_id=schedule.agent_ref)

    container.fire_occurrence = fire_occurrence
    container.agent_schedule_firer = ScheduleFirer(
        container.agent_schedules, container.clock, fire_schedule,
        read_task=read_task, on_auto_pause=tell_paused,
        stop_mark=stop_mark, cancel_task=cancel_task)

    #: Attachment text one turn may carry (ADR-064): 60 entries of MAX_UNTRUSTED_CHARS.
    max_attachment_entries = 60

    def attachment_fields(read: Any) -> dict[str, Any]:
        """What is kept of a file that has been read."""
        return {
            "kind": read.kind, "status": read.status, "chars": len(read.text), "notes": list(read.notes),
            "members": [{"name": m.name, "status": m.status, "kind": m.kind, "label": m.label}
                        for m in read.members][:200],
            "details": {k: v for k, v in read.details.items() if k != "members"},
            "text": read.text,
            "files": [[path, body] for path, body in read.files],
        }

    async def settle_attachment(owner: str, attachment_id: str, record: dict[str, Any], *,
                                wait_s: float = 0.0) -> dict[str, Any]:
        """Collect an attachment that has been read by now (ADR-096), else say how far it has got."""
        if record.get("state") != "reading":
            return record
        ticket, details, looked = Ticket.of(record["details"]), record["details"], None
        if ticket is not None:
            looked = await container.file_reading.look(record["name"], details, ticket, wait_s=wait_s)
            if looked.state == "reading":
                return {**record, "details": {**details, **looked.progress}}
        read = looked.read if looked is not None else None
        fields = {"state": "failed", "details": {k: v for k, v in details.items() if not k.startswith(("_", "progress_"))}}
        if read is not None:
            fields = {"state": "ready", **attachment_fields(read)}
        if await container.task_attachments.finish(owner, attachment_id, fields) and ticket is not None:
            await container.file_reading.close(owner, ticket, read)
        return {**record, **fields}

    def attachment_view(attachment_id: str, record: dict[str, Any]) -> dict[str, Any]:
        return {"id": attachment_id, **{k: v for k, v in record.items() if k not in ("id", "text")},
                "details": shown_details(record.get("details") or {})}

    async def _attachment_context(
        owner: str, ids: list[str],
    ) -> tuple[list[dict[str, Any]], tuple[dict[str, Any], ...], list[dict[str, Any]]]:
        """The caller-context entries for ``ids`` -- each attachment's text whole and in order,
        plus a plain note for what could not be read -- the task's record of them, and the files
        the Engineer's workspace gets (ADR-068: ``{path, text, source}`` under ``attachments/``).
        Another person's id, or one that expired, is 404; more text than a turn carries is 422
        naming the files, never a silent cut."""
        store_ = getattr(container, "task_attachments", None)
        unfinished: list[str] = []
        entries: list[dict[str, Any]] = []
        meta: list[dict[str, Any]] = []
        names: list[str] = []
        chars = 0
        files: list[dict[str, Any]] = []
        taken: set[str] = set()
        for n, attachment_id in enumerate(dict.fromkeys(ids), start=1):
            record = await store_.get(owner, attachment_id) if store_ is not None else None
            if record is None:
                raise NotFoundError("attachment not found", details={"attachment_id": attachment_id})
            record = await settle_attachment(owner, attachment_id, record)
            if record.get("state") == "reading":
                unfinished.append(str(record.get("name") or "attachment"))
                continue
            name = str(record.get("name") or "attachment")
            names.append(name)
            source = safe_context_source(f"attachment:{name}")
            text = str(record.get("text") or "")
            chars += len(text)
            status = str(record.get("status") or "unreadable")
            # The real name (any script) in the text; the source label may have had to lose it.
            entries.append({"id": f"att{n}-name", "source": source,
                            "text": f"Attached file: {name} ({record.get('kind')}, {status})"})
            for k, part in enumerate(split_context_text(text), start=1):
                entries.append({"id": f"att{n}-p{k}", "text": part, "source": source})
            if status != "read":
                note = "; ".join(str(x) for x in record.get("notes") or ())[:1500]
                said = ("its contents could not be read" if status == "unreadable"
                        else "only part of it could be read")
                entries.append({"id": f"att{n}-note", "source": source,
                                "text": f"The person attached {name} ({record.get('kind')}); {said}. {note}".strip()})
            meta.append({"id": attachment_id, "name": name, "kind": record.get("kind"), "status": status})
            # An archive's members under a folder named after it; any other file on its own.
            archive = (record.get("details") or {}).get("family") == "archive" or record.get("kind") == "zip"
            folder = re.sub(r"(?i)\.(?:zip|tgz|tar(?:\.(?:gz|bz2|xz))?)$", "", name) or name if archive else None
            for pair in record.get("files") or ():
                rel, body = str(pair[0]), str(pair[1])
                path = f"attachments/{folder}/{rel}" if folder else f"attachments/{rel}"
                stem, k = path, 2
                while path in taken:  # two attachments with one name: both kept
                    path, k = f"{stem}.{k}", k + 1
                taken.add(path)
                files.append({"path": path, "text": body, "source": source})
        if unfinished:
            raise ConflictError("some attached files are still being read; send the task again when they are done",
                                details={"reason": "attachments_reading", "attachments": unfinished})
        if len(entries) > max_attachment_entries:
            raise AttachmentsTooLargeError(
                "the attachments hold more text than one task can carry; attach fewer or shorter files",
                details={"attachments": names, "chars": chars,
                         "max_chars": max_attachment_entries * MAX_UNTRUSTED_CHARS},
            )
        return entries, tuple(meta), files

    from fastapi import File, UploadFile

    async def attachment_quota(caller: Any) -> tuple[int, str]:
        """What one person may hold in unexpired attachments, and the plan that says so: the
        deployment's ``attachment_user_quota_bytes``, lowered to the plan's ``storage_bytes`` when the
        person's workspace has a plan with less (KAN-234). ``unmetered`` where no plan applies."""
        quota, plan_id = settings.attachment_user_quota_bytes, "unmetered"
        plans = getattr(container, "plans", None)
        if plans is None:
            return quota, plan_id
        try:
            workspace = await plans.metered_workspace(caller)
            if workspace is not None:
                plan, _ = await plans.entitlement(workspace)
                plan_id = plan.id
                quota = min(quota, int(plan.storage_bytes))
        except Exception:  # a plan lookup that fails must not turn into "unlimited" or "refused"
            logger.warning("attachment quota: plan lookup failed; using the deployment limit", exc_info=True)
        return quota, plan_id

    @router.post("/agents/tasks/attachments", status_code=201)
    async def upload_attachment(
        request: Request, file: UploadFile = File(...), caller: Any = Depends(principal),
        any_type: bool = Query(default=False, description="The app can show a file that is still being read."),
    ) -> JSONResponse:
        """Attach a file of any type to a project (ADR-064, decision D-5): ``201`` with
        ``{id, name, bytes, kind, status, chars, notes, members, details}``. ``status`` is ``read``,
        ``partly_read`` or ``unreadable`` -- an image or audio file is accepted and named, its
        contents reported unreadable unless the deployment has an OCR engine, which reads an
        image's text (ADR-066). Send the ``id`` in ``attachments`` when submitting the
        task. Kept ``AGENT_TASKS_ATTACHMENT_TTL_S`` (24 h) until then."""
        from .uploads import daily_listening_s, read_upload

        await enforce_rate_limit(request, caller, "ingest")
        owner = caller.user_id.value
        limit = settings.attachment_max_bytes
        quota, plan_id = await attachment_quota(caller)
        held = await container.task_attachments.usage(owner)
        # Refused before the body is read when the declared size already cannot fit what is left.
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit + 64 * 1024:
            raise PayloadTooLargeError("the file is larger than the upload limit",
                                       details={"limit_bytes": limit, "reason": "attachment_too_large"})
        # Streamed: refused at the first byte past the limit, never held whole. 413, not 422 (KAN-234).
        data = await read_upload(file, limit, reason="attachment_too_large")
        if held + len(data) > quota:
            raise PlanLimitError(
                "you have reached the limit for attached files; they expire after a day, or send fewer",
                limit="attachment_storage", plan=plan_id, used=held, allowed=quota,
            )
        name = re.sub(r"[\\/\x00-\x1f]", "_", (file.filename or "attachment").rsplit("/", 1)[-1])[:200] or "attachment"
        # A project is built from what was sent, so a web page or notebook stays its own code, and a
        # repository in a ZIP is not cut short.
        record: dict[str, Any] = {"name": name, "bytes": len(data), "state": "ready"}
        if any_type:
            begun = await container.file_reading.begin(
                name, data, owner=owner, daily_listen_s=await daily_listening_s(container, caller),
                keep_source=True, max_chars=None)
            if begun.read is None:
                record |= {"state": "reading", "kind": begun.details["type"], "status": "unreadable", "chars": 0,
                           "notes": [], "members": [], "details": dict(begun.details), "text": "", "files": []}
            else:
                record |= {"state": "failed" if begun.failed else "ready", **attachment_fields(begun.read)}
        else:
            read = await container.file_reading.read(name, data, keep_source=True, max_chars=None)
            record |= attachment_fields(read)
        attachment_id = await container.task_attachments.put(owner, record)
        if record["state"] == "reading":
            async def settle(wait_s: float) -> bool:
                now = await container.task_attachments.get(owner, attachment_id)
                return now is None or (await settle_attachment(owner, attachment_id, now, wait_s=wait_s))["state"] != "reading"

            container.file_reading.follow(settle)
        return JSONResponse(status_code=201, content={"attachment": attachment_view(attachment_id, record)})

    @router.get("/agents/tasks/attachments/{attachment_id}", response_model=AttachmentResponse)
    async def get_attachment(
        attachment_id: str, request: Request, caller: Any = Depends(principal),
    ) -> Any:
        """One attachment as it stands: an app that got ``state: reading`` from the upload asks here
        until it is ``ready`` or ``failed`` (ADR-096). ``404`` once it has expired."""
        await enforce_rate_limit(request, caller, "read")
        owner = caller.user_id.value
        record = await container.task_attachments.get(owner, attachment_id)
        if record is None:
            raise NotFoundError("attachment not found", details={"attachment_id": attachment_id})
        record = await settle_attachment(owner, attachment_id, record)
        return {"attachment": attachment_view(attachment_id, record)}

    class GitHubNotConnectedError(ConflictError):
        kind = "github_not_connected"

    @router.get("/integrations/github/repos")
    async def list_github_repositories(
        request: Request, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """The repositories the person's linked GitHub account can push to, newest push first --
        what the New project composer offers as a delivery target (ADR-064, UX-09). ``409
        github_not_connected`` when no account is linked (the app offers Connect GitHub)."""
        await enforce_rate_limit(request, caller, "read")
        resolver = getattr(container, "github_client_resolver", None)
        client = await resolver(caller.user_id) if resolver is not None else None
        if client is None or not hasattr(client, "list_repositories"):
            raise GitHubNotConnectedError("connect a GitHub account to choose a repository")
        repos = await client.list_repositories(limit=100)
        return JSONResponse(content={"repositories": list(repos)})

    @router.get("/integrations/github/repos/{owner}/{repo}/branches")
    async def list_github_repository_branches(
        owner: str, repo: str, request: Request, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """The branches of one repository of the person's linked GitHub account, default first --
        what the app offers so the person picks the branch the Engineer works on. ``409
        github_not_connected`` when no account is linked."""
        await enforce_rate_limit(request, caller, "read")
        resolver = getattr(container, "github_client_resolver", None)
        client = await resolver(caller.user_id) if resolver is not None else None
        if client is None or not hasattr(client, "list_branches"):
            raise GitHubNotConnectedError("connect a GitHub account to choose a branch")
        slug = f"{owner}/{repo}"
        if not re.fullmatch(REPO_PATTERN, slug):
            raise ValidationError("repository must be an owner/name slug")
        try:
            branches = await client.list_branches(slug, limit=200)
        except DependencyUnavailableError:
            raise
        except Exception as exc:  # an allowlist refusal or an API error: the person's request is what failed
            raise ValidationError(f"could not list branches of {slug}: {str(exc)[:200]}") from exc
        return JSONResponse(content={
            "repository": slug,
            "default_branch": next((b.name for b in branches if b.is_default), None),
            "branches": [
                {"name": b.name, "commit_sha": b.commit_sha, "protected": b.protected,
                 "is_default": b.is_default}
                for b in branches
            ],
        })

    # -- submit --------------------------------------------------------------------------

    @router.post("/agents/tasks")
    async def create_task(
        request: Request, payload: TaskCreateRequest, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Submit a task: ``202`` with the task (``status: queued``), or ``200`` with the same
        task and ``idempotent_replay: true`` when ``client_request_id`` was already used by this
        person for this request. Refusals: ``429`` (rate limit, plan quota, ``task_queue_full``
        with ``Retry-After``), ``403`` (Engineer consent, plan entitlement), ``409``
        (``idempotency_key_reused`` / ``idempotency_in_progress``), ``422`` (invalid request, or
        ``persona_not_accepted``: ``persona`` must be ``engineer``, ``analyst`` or the id of one of
        the caller's own agents, and leaving it out is refused too), ``503`` (tasks disabled)."""
        _queue()  # 503 before any work when tasks are off
        owner = caller.user_id.value
        key = _idempotency_key(request, payload.client_request_id, payload.idempotency_key)
        run_at = payload.run_at
        if run_at is not None and run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=timezone.utc)
        now = _now()
        if run_at is not None and run_at > now + timedelta(seconds=settings.max_schedule_ahead_s):
            raise ValidationError(
                "run_at is too far ahead",
                details={"field": "run_at", "max_ahead_s": settings.max_schedule_ahead_s},
            )
        fields = payload.model_dump(exclude={"client_request_id", "idempotency_key", "run_at"})
        fingerprint = _fingerprint({**fields, "run_at": run_at.isoformat() if run_at else None})

        if key:
            # A replay costs nothing and takes nothing: answered before the rate limit and
            # before anything is reserved.
            known = await store.idempotency_value(owner, "create", key)
            if known is not None:
                return _replay_response(await _replay(owner, known, fingerprint))

        await enforce_rate_limit(request, caller, "chat")

        if key:
            existing = await _claim(owner, "create", key, fingerprint)
            if existing is not None:
                return _replay_response(existing)
        try:
            extra_context, attachment_meta, workspace_files = await _attachment_context(
                owner, payload.attachments)
            task = await _submit_task(
                request, caller,
                goal=payload.goal, persona=payload.persona, priority=payload.priority,
                session_id=payload.session_id, run_at=run_at,
                fields={
                    "use_knowledge": payload.use_knowledge,
                    "use_memory": payload.use_memory, "use_tools": payload.use_tools,
                    "plan": payload.plan, "plan_mode": payload.plan_mode,
                    "success_criteria": payload.success_criteria,
                    "strategy": payload.strategy,
                    "routing_policy": payload.routing_policy, "require_local": payload.require_local,
                    "max_output_tokens": payload.max_output_tokens,
                    "temperature": payload.temperature,
                    "desktop_task_isolation": payload.desktop_task_isolation,
                    "workspace_root": payload.workspace_root,
                    "context": [c.model_dump() for c in payload.context],
                },
                delivery=(
                    Delivery(payload.delivery.repo, payload.delivery.base, payload.delivery.target)
                    if payload.delivery is not None else None
                ),
                extra_context=extra_context, attachments=attachment_meta,
                workspace_files=workspace_files,
            )
        except BaseException:
            if key:
                try:
                    await store.release_idempotency(owner, "create", key)
                except Exception:
                    logger.debug("could not release an idempotency claim", exc_info=True)
            raise
        if key:
            await store.store_idempotency(owner, "create", key, {"fp": fingerprint, "task_id": task.id})
        await _audit(request, caller, "submit", task, scheduled=task.run_at is not None)
        return JSONResponse(status_code=202, content=_view(task, with_queue=True, replay=False))

    # -- read ----------------------------------------------------------------------------

    @router.get("/agents/tasks")
    async def list_tasks(
        request: Request,
        caller: Any = Depends(principal),
        status: str | None = Query(default=None, max_length=32),
        persona: str | None = Query(default=None, max_length=64),
        since: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> JSONResponse:
        """The caller's own tasks, newest first (the newest 200 are kept in the listing). Each
        row carries ``result_summary`` instead of the full ``result``; fetch one task for that."""
        await enforce_rate_limit(request, caller, "read")
        if status is not None and status not in TaskStatus.ALL:
            raise ValidationError("unknown status", details={"field": "status",
                                                              "allowed": list(TaskStatus.ALL)})
        rows = await store.list_tasks(
            caller.user_id.value, status=None, persona=persona,
            since=parse_bound(since, name="since"), limit=200,
        )
        fresh = [await _fresh(t) for t in rows]
        if status is not None:
            fresh = [t for t in fresh if t.status == status]
        out = []
        for task in fresh[:limit]:
            row = task.public()
            result = row.pop("result", None) or {}
            row["result_summary"] = result.get("summary")
            out.append(row)
        return JSONResponse(content={"tasks": out, "count": len(out)})

    @router.get("/agents/tasks/{task_id}")
    async def get_task(
        request: Request, task_id: str, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """One of the caller's tasks: ``status`` (``queued``, ``running``, ``awaiting_approval``,
        ``succeeded``, ``failed``, ``cancelled``), timestamps, ``result`` once it has one,
        ``error`` for a failure, ``run_id`` for ``GET /agents/runs/{run_id}``, and where it waits
        in this server's queue. A task survives a dropped connection; it does not survive a
        server restart (it then reads ``failed`` / ``interrupted`` and may be resubmitted)."""
        await enforce_rate_limit(request, caller, "read")
        task = await _owned(caller, task_id)
        body = _view(task, with_queue=True)
        if task.delivery is not None:
            body["task"]["delivered"] = await _delivered(caller, task)
        return JSONResponse(content=body)

    async def _delivered(caller: Any, task: AgentTask) -> dict[str, Any]:
        """What a project task has delivered so far (ADR-063): the draft PR its Engineer opened
        -- found in the Engineer run records by the task's correlation id, which every turn of
        the task carries, resumes included -- and the ZIP it packaged, if it is still kept."""
        owner = caller.user_id.value
        pr_url = None
        runs_store = getattr(container, "engineer_runs", None)
        if runs_store is not None and task.correlation_id:
            try:
                runs = await runs_store.list_for_user(caller.user_id, since=task.created_at)
            except Exception:
                logger.debug("could not read engineer runs for a task", exc_info=True)
                runs = ()
            for run in runs:
                if run.correlation_id == task.correlation_id and run.pr_url:
                    pr_url = run.pr_url
            # A follow-up works on the same branch as the turns before it: the draft pull
            # request one of them opened is this build's, even when this turn only pushed to it.
            earlier, seen = task, {task.id}
            while pr_url is None and (task.delivery or {}).get("continues") and len(seen) <= max_thread_tasks:
                prev_id = str((earlier.handoff or {}).get("from_task_id") or "")
                if not prev_id or prev_id in seen:
                    break
                seen.add(prev_id)
                prev = await store.get(owner, prev_id)
                if prev is None or not prev.correlation_id:
                    break
                try:
                    runs = await runs_store.list_for_user(caller.user_id, since=prev.created_at)
                except Exception:
                    logger.debug("could not read engineer runs for a task", exc_info=True)
                    break
                for run in runs:
                    if run.correlation_id == prev.correlation_id and run.pr_url:
                        pr_url = run.pr_url
                earlier = prev
        artifacts = getattr(container, "task_artifacts", None)
        artifact = await artifacts.meta(owner, task.id) if artifacts is not None else None
        return {"pr_url": pr_url, "artifact": artifact}

    @router.get("/agents/tasks/{task_id}/artifact")
    async def download_artifact(
        request: Request, task_id: str, caller: Any = Depends(principal),
    ) -> Any:
        """The ZIP a project task with no repository was delivered as (ADR-063, decision D-4).
        ``404`` for another person's task, a task with no package, or one whose package expired
        (``AGENT_TASKS_ARTIFACT_TTL_S``)."""
        from starlette.responses import Response

        await enforce_rate_limit(request, caller, "read")
        task = await _owned(caller, task_id)
        artifacts = getattr(container, "task_artifacts", None)
        found = await artifacts.get(caller.user_id.value, task.id) if artifacts is not None else None
        if found is None:
            raise NotFoundError("this task has no download, or it has expired",
                                details={"reason": "artifact_not_found"})
        data, meta = found
        name = re.sub(r"[^A-Za-z0-9._-]", "", str(meta.get("name") or "project.zip")) or "project.zip"
        return Response(
            content=data, media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{name}"',
                     "Cache-Control": "no-store"},
        )

    # -- cancel --------------------------------------------------------------------------

    @router.post("/agents/tasks/{task_id}/cancel")
    async def cancel_task(
        request: Request, task_id: str, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Cancel a task. Idempotent: cancelling a finished task changes nothing and says so.
        A running task is stopped (``cancelled`` once its turn unwinds, normally at once; on a
        different server it is flagged ``cancel_requested`` and stops within a few seconds)."""
        await enforce_rate_limit(request, caller, "cancel")
        queue = _queue()
        task = await _owned(caller, task_id)
        if task.is_terminal:
            return JSONResponse(content={**_view(task), "cancel": {
                "accepted": False, "note": f"the task already {task.status}"}})
        updated = await queue.cancel(task)
        await _audit(request, caller, "cancel", updated, prior_status=task.status)
        return JSONResponse(content={**_view(updated), "cancel": {
            "accepted": True,
            "note": ("cancelled" if updated.status == TaskStatus.CANCELLED
                     else "cancellation requested; the task stops shortly"),
        }})

    # -- approve -------------------------------------------------------------------------

    @router.post("/agents/tasks/{task_id}/approve")
    async def approve_task(
        request: Request, task_id: str, payload: TaskApproveRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Approve the confirm-gated tool calls a task is waiting on and resume it. Send the
        ``approval_id`` values from the task's ``result.pending_tool_calls``. The task returns to
        ``queued`` and runs again from its stored plan, executing only the approved calls, once
        (ADR-006). Idempotent with ``client_request_id``: a retry of the same approval returns
        the same task instead of ``409 confirmation_invalid`` (approvals are one-shot)."""
        queue = _queue()
        owner = caller.user_id.value
        key = _idempotency_key(request, payload.client_request_id, payload.idempotency_key)
        scope = f"approve:{task_id}"
        fingerprint = _fingerprint({"approval_ids": sorted(set(payload.approval_ids))})
        await _owned(caller, task_id)  # 404 for a task that is not the caller's, before anything else

        if key:
            known = await store.idempotency_value(owner, scope, key)
            if known is not None:
                return _replay_response(await _replay(owner, known, fingerprint))

        await enforce_rate_limit(request, caller, "chat")
        if key:
            existing = await _claim(owner, scope, key, fingerprint)
            if existing is not None:
                return _replay_response(existing)
        try:
            # Re-read under the claim: the task may have moved while this request waited.
            task = await _owned(caller, task_id)
            if task.status != TaskStatus.AWAITING_APPROVAL:
                raise TaskNotAwaitingApprovalError(
                    f"the task is {task.status}; only a task awaiting approval can be approved",
                    details={"status": task.status},
                )
            pending = {
                str(p.get("approval_id")) for p in (task.result or {}).get("pending_tool_calls", [])
                if isinstance(p, dict) and p.get("approval_id")
            }
            if not set(payload.approval_ids) <= pending:
                raise ConfirmationInvalidError(
                    "an approval id does not name a call this task is waiting on",
                    details={"pending": sorted(pending)},
                )
            spec = await store.spec(owner, task.id)
            if spec is None:
                raise NotFoundError("the task's request is no longer stored; submit it again")
            await _still_member(task, spec)
            turn = spec_to_turn({**spec, "approval_ids": list(payload.approval_ids)}, task=task)
            turn = await _with_agent(turn, spec, task)
            turn = _regranted(turn, caller)
            reservation, turn = await admit_turn(caller, turn.agent, turn)
            try:
                now = _now()
                queued = task.with_(
                    status=TaskStatus.QUEUED, updated_at=now, heartbeat_at=now, finished_at=None,
                    attempts=task.attempts + 1, result=None, error=None, cancel_requested=False,
                )
                await queue.requeue(queued, turn_to_spec(turn), reservation=reservation,
                                    release=release_turn, expected_status=task.status)
            except BaseException:
                await release_turn(reservation)
                raise
        except BaseException:
            if key:
                try:
                    await store.release_idempotency(owner, scope, key)
                except Exception:
                    logger.debug("could not release an idempotency claim", exc_info=True)
            raise
        if key:
            await store.store_idempotency(owner, scope, key, {"fp": fingerprint, "task_id": task.id})
        await _audit(request, caller, "approve", queued, approvals=len(payload.approval_ids))
        return JSONResponse(status_code=202, content=_view(queued, with_queue=True, replay=False))

    @router.post("/agents/tasks/{task_id}/retry")
    async def retry_task(
        request: Request, task_id: str, payload: PlanActionRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Run a task again that failed for a retryable reason -- a restart's ``interrupted``, a
        saturated provider (ADR-065). ``202``: the same task, ``queued``, as a new attempt from its
        stored request (its delivery, plan link and attachments unchanged). ``409
        task_not_retryable`` for anything else. Idempotent with ``client_request_id``; admitted
        like a submission (rate limit, plan entitlement, consent)."""
        queue = _queue()
        owner = caller.user_id.value
        key = _idempotency_key(request, payload.client_request_id, payload.idempotency_key)
        scope = f"retry:{task_id}"
        fingerprint = _fingerprint({"retry": True})
        await _owned(caller, task_id)
        if key:
            known = await store.idempotency_value(owner, scope, key)
            if known is not None:
                return _replay_response(await _replay(owner, known, fingerprint))
        await enforce_rate_limit(request, caller, "chat")
        if key:
            existing = await _claim(owner, scope, key, fingerprint)
            if existing is not None:
                return _replay_response(existing)
        try:
            task = await _owned(caller, task_id)
            if task.status != TaskStatus.FAILED or not (task.error or {}).get("retryable"):
                error_details = (task.error or {}).get("details") or {}
                raise TaskNotRetryableError(
                    f"the task is {task.status}; only a failure worth retrying can be retried",
                    details={"status": task.status, "error": (task.error or {}).get("kind"),
                             **{k: error_details[k] for k in ("dead_letter", "max_attempts",
                                                              "side_effects_ran", "side_effect_tools",
                                                              "outcome_unknown", "in_flight_tools")
                                if k in error_details},
                             **({"outcome_unknown": (task.result or {})["outcome_unknown"]}
                                if (task.result or {}).get("outcome_unknown") else {})},
                )
            cap = settings.max_attempts
            if cap and task.attempts >= cap:
                raise TaskNotRetryableError(
                    f"the task has been run {task.attempts} times (the limit is {cap}); "
                    "submit it again as a new task",
                    details={"status": task.status, "error": (task.error or {}).get("kind"),
                             "reason": "max_attempts", "max_attempts": cap, "attempts": task.attempts},
                )
            if task.side_effects:
                raise TaskNotRetryableError(
                    "the last attempt already changed something outside AURA, and running it again "
                    "from the start would repeat that; submit it again as a new task",
                    details={"status": task.status, "error": (task.error or {}).get("kind"),
                             "reason": "side_effects_ran"},
                )
            spec = await store.spec(owner, task.id)
            if spec is None:
                raise NotFoundError("the task's request is no longer stored; submit it again")
            await _still_member(task, spec)
            turn = spec_to_turn(spec, task=task)
            turn = await _with_agent(turn, spec, task)
            turn = _regranted(turn, caller)
            reservation, turn = await admit_turn(caller, turn.agent, turn)
            try:
                await container.kernel.preflight(turn)
                now = _now()
                queued = task.with_(
                    status=TaskStatus.QUEUED, updated_at=now, heartbeat_at=now, finished_at=None,
                    attempts=task.attempts + 1, result=None, error=None, cancel_requested=False, approval_deadline=None,
                )
                await queue.requeue(queued, turn_to_spec(turn), reservation=reservation,
                                    release=release_turn, expected_status=task.status)
            except BaseException:
                await release_turn(reservation)
                raise
        except BaseException:
            if key:
                try:
                    await store.release_idempotency(owner, scope, key)
                except Exception:
                    logger.debug("could not release an idempotency claim", exc_info=True)
            raise
        if key:
            await store.store_idempotency(owner, scope, key, {"fp": fingerprint, "task_id": task.id})
        await _audit(request, caller, "retry", queued, attempt=queued.attempts)
        return JSONResponse(status_code=202, content=_view(queued, with_queue=True, replay=False))

    # -- plan review (owner decision D-6) --------------------------------------------------

    #: Context entries the plan may fill; one more is kept free for revision feedback.
    max_plan_entries = 15

    def _plan_context(task: AgentTask) -> list[dict[str, Any]]:
        """The analyst's plan as caller context: DATA, fenced like any other evidence, never an
        instruction (ADR-006). Split in order into entries of at most ``MAX_UNTRUSTED_CHARS``."""
        result = task.result or {}
        if result.get("truncated"):
            raise PlanTruncatedError(
                "the plan was cut short, so it cannot be approved as it is; ask for a shorter "
                "revision instead", details={"reason": "plan_truncated"},
            )
        text = str(result.get("message") or "")
        if not text.strip():
            raise PlanTruncatedError("the analyst produced no plan to approve",
                                     details={"reason": "plan_empty"})
        chunks = split_context_text(text)
        if len(chunks) > max_plan_entries:
            raise PlanTruncatedError("the plan is too long to hand over",
                                     details={"reason": "plan_too_long"})
        return [{"id": f"plan-{n}", "text": chunk, "source": "approved_plan"}
                for n, chunk in enumerate(chunks, start=1)]

    async def _plan_ready(caller: Any, task_id: str) -> AgentTask:
        task = await _owned(caller, task_id)
        if task.status != TaskStatus.PLAN_READY:
            raise TaskNotPlanReadyError(
                f"the task is {task.status}; only a plan awaiting review can be acted on",
                details={"status": task.status},
            )
        return task

    async def _lock_plan(owner: str, task_id: str) -> None:
        """One decision per plan, even from two devices at once: the first claim wins."""
        if not await store.claim_idempotency(owner, "plan-decision", task_id):
            raise PlanActionTakenError("this plan has already been decided",
                                       details={"task_id": task_id})

    async def _unlock_plan(owner: str, task_id: str) -> None:
        try:
            await store.release_idempotency(owner, "plan-decision", task_id)
        except Exception:
            logger.debug("could not release a plan decision lock", exc_info=True)

    def _plan_response(new: AgentTask, plan_task: AgentTask | None, *, replay: bool) -> Any:
        content = {**_view(new, with_queue=True, replay=replay),
                   "plan_task": plan_task.public() if plan_task is not None else None}
        if replay:
            return JSONResponse(status_code=200, content=content, headers={REPLAYED_HEADER: "true"})
        return JSONResponse(status_code=202, content=content)

    async def _hand_off(
        request: Any, caller: Any, task_id: str, payload: Any, *, kind: str,
        feedback: str | None = None,
    ) -> Any:
        """``approved``: an Engineer task with the plan as context. ``revised``: a new analyst
        task with the plan and the person's feedback. Either way the plan task records where it
        led, and is changed only once the new task is queued: a refusal on the way (consent,
        quota, a full queue) leaves the plan awaiting review, to be tried again."""
        owner = caller.user_id.value
        key = _idempotency_key(request, payload.client_request_id, payload.idempotency_key)
        scope = f"plan:{task_id}"
        fingerprint = _fingerprint({"kind": kind, "feedback": feedback})
        await _owned(caller, task_id)  # 404 for another person's task, before anything else

        if key:
            known = await store.idempotency_value(owner, scope, key)
            if known is not None:
                new = await _replay(owner, known, fingerprint)
                return _plan_response(new, await store.get(owner, task_id), replay=True)

        await enforce_rate_limit(request, caller, "chat")
        if key:
            existing = await _claim(owner, scope, key, fingerprint)
            if existing is not None:
                return _plan_response(existing, await store.get(owner, task_id), replay=True)
        locked = False
        try:
            task = await _plan_ready(caller, task_id)
            context = _plan_context(task)
            await _lock_plan(owner, task_id)
            locked = True
            spec = await store.spec(owner, task.id) or {}
            await _still_member(task, spec)
            if kind == "approved":
                persona = "engineer"
                fields: dict[str, Any] = {"use_tools": True}
            else:
                persona = "analyst"
                context.append({"id": "feedback", "text": feedback, "source": "plan_feedback"})
                fields = {"use_tools": bool(spec.get("use_tools", True)), "plan": spec.get("plan"),
                          "plan_mode": spec.get("plan_mode"),
                          "max_output_tokens": spec.get("max_output_tokens") or 1024}
            fields.update({
                "use_knowledge": bool(spec.get("use_knowledge", True)),
                "use_memory": bool(spec.get("use_memory", True)),
                "desktop_task_isolation": bool(spec.get("desktop_task_isolation", False)),
                "workspace_root": spec.get("workspace_root"),
                "context": context,
            })
            carried = [
                dict(c) for c in spec.get("caller_context") or ()
                if str(c.get("source", "")).startswith("attachment:")
            ]
            new = await _submit_task(
                request, caller, goal=task.goal, persona=persona, priority=task.priority,
                session_id=task.session_id, run_at=None, fields=fields,
                extra_context=carried, attachments=tuple(dict(a) for a in task.attachments),
                workspace_files=tuple(dict(f) for f in spec.get("workspace_files") or ()),
                delivery=Delivery.from_dict(task.delivery) if task.delivery else None,
                handoff={"from_task_id": task.id, "kind": kind},
                # The analyst's rating picks the Engineer's model tier (D-3, ADR-062).
                complexity=(
                    plan_complexity(str((task.result or {}).get("message") or ""))
                    if kind == "approved" else None
                ),
            )
            now = _now()
            done = task.with_(
                status=TaskStatus.PLAN_APPROVED if kind == "approved" else TaskStatus.PLAN_REVISED,
                updated_at=now, handoff={"to_task_id": new.id, "kind": kind},
            )
            await store.save(done)
        except BaseException:
            if locked:
                await _unlock_plan(owner, task_id)
            if key:
                try:
                    await store.release_idempotency(owner, scope, key)
                except Exception:
                    logger.debug("could not release an idempotency claim", exc_info=True)
            raise
        if key:
            await store.store_idempotency(owner, scope, key, {"fp": fingerprint, "task_id": new.id})
        await _audit(request, caller, "plan_approve" if kind == "approved" else "plan_feedback",
                     done, new_task_id=new.id)
        return _plan_response(new, done, replay=False)

    @router.post("/agents/tasks/{task_id}/plan/approve")
    async def approve_plan(
        request: Request, task_id: str, payload: PlanActionRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Approve an analyst's plan: ``202`` with the Engineer task it became (``task``) and the
        plan task (``plan_task``, now ``plan_approved``). The plan travels to the Engineer as
        DATA context. Approving the plan approves no tool call: every push, commit and pull
        request is still confirmed on its own (owner decision D-7). Refusals: ``409``
        ``task_not_plan_ready`` / ``plan_action_taken``, ``422`` ``plan_truncated``, ``403``
        (Engineer consent or plan entitlement), ``429``."""
        return await _hand_off(request, caller, task_id, payload, kind="approved")

    @router.post("/agents/tasks/{task_id}/plan/feedback")
    async def plan_feedback(
        request: Request, task_id: str, payload: PlanFeedbackRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Ask for a revised plan: ``202`` with a new analyst task given the plan and
        ``feedback``; the plan task becomes ``plan_revised``."""
        return await _hand_off(request, caller, task_id, payload, kind="revised",
                               feedback=payload.feedback)

    @router.post("/agents/tasks/{task_id}/plan/reject")
    async def reject_plan(
        request: Request, task_id: str, payload: PlanActionRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Close a plan without running anything: the task becomes ``plan_rejected``."""
        await enforce_rate_limit(request, caller, "read")
        owner = caller.user_id.value
        task = await _plan_ready(caller, task_id)
        await _lock_plan(owner, task_id)
        now = _now()
        rejected = task.with_(status=TaskStatus.PLAN_REJECTED, updated_at=now)
        try:
            await store.save(rejected)
        except BaseException:
            await _unlock_plan(owner, task_id)
            raise
        await _audit(request, caller, "plan_reject", rejected)
        return JSONResponse(content=_view(rejected))

    # -- a build as a conversation: follow-up messages to the same Engineer ------------------

    #: How many tasks one build's conversation reaches, either way (a bound, not a quota).
    max_thread_tasks = 50
    #: Statuses a build can be continued from: the turn is over and has said what it did.
    followable = frozenset({TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED})
    #: Caller-context entries the conversation so far may fill in a follow-up turn (about 24,000
    #: characters), after the plan and attachments the build carries; the oldest exchanges give
    #: way first. The context engine still packs all of it to the model's prompt budget.
    max_conversation_entries = 12
    #: One reply's share of what is carried, so a single long answer cannot crowd out the rest.
    max_reply_chars = 8000

    async def _thread(caller: Any, task: AgentTask) -> list[AgentTask]:
        """The build ``task`` belongs to, oldest first: every task joined to it by ``handoff``
        links (the plan, its revisions, the Engineer task and each follow-up). Only the caller's
        own tasks are followed; a link to one that expired or is not theirs ends the walk."""
        owner = caller.user_id.value
        seen = {task.id}
        back: list[AgentTask] = []
        cur = task
        while len(seen) < max_thread_tasks:
            prev_id = str((cur.handoff or {}).get("from_task_id") or "")
            if not prev_id or prev_id in seen:
                break
            prev = await store.get(owner, prev_id)
            if prev is None:
                break
            seen.add(prev.id)
            back.append(await _fresh(prev))
            cur = prev
        forward: list[AgentTask] = []
        cur = task
        while len(seen) < max_thread_tasks:
            next_id = str((cur.handoff or {}).get("to_task_id") or "")
            if not next_id or next_id in seen:
                break
            nxt = await store.get(owner, next_id)
            if nxt is None:
                break
            seen.add(nxt.id)
            forward.append(await _fresh(nxt))
            cur = nxt
        return [*reversed(back), task, *forward]

    def _said_by_person(task: AgentTask, first: bool) -> bool:
        """Whether ``task.goal`` is a message the person wrote in the conversation: the build's
        first request, or a follow-up. An approved plan's Engineer task and a revised plan repeat
        the first request's goal, so they add no message of their own."""
        return first or (task.handoff or {}).get("kind") == "follow_up"

    def _conversation_text(history: Sequence[AgentTask]) -> str:
        """The build so far as plain text: what the person asked and what came back, in order.
        It travels as DATA (fenced caller context), never as an instruction (ADR-006)."""
        parts: list[str] = []
        for n, t in enumerate(history):
            if _said_by_person(t, n == 0):
                parts.append(f"The person wrote:\n{t.goal.strip()}")
            reply = str((t.result or {}).get("message") or "").strip()
            who = "The analyst's plan" if t.persona == "analyst" else "The Engineer replied"
            if reply:
                if len(reply) > max_reply_chars:
                    reply = reply[:max_reply_chars] + "\n[the rest of this reply is not carried]"
                parts.append(f"{who} ({t.status}):\n{reply}")
            else:
                why = str((t.error or {}).get("message") or "").strip()
                parts.append(f"The turn ended {t.status} with no reply" + (f": {why[:500]}" if why else "."))
        return "\n\n".join(parts)

    def _conversation_context(history: Sequence[AgentTask], room: int) -> list[dict[str, Any]]:
        """``history`` as caller-context entries (each at most ``MAX_UNTRUSTED_CHARS``), keeping
        the newest ``room`` of them: the latest exchanges matter most to the next message."""
        chunks = split_context_text(_conversation_text(history))
        dropped = max(0, len(chunks) - room)
        kept = chunks[dropped:]
        entries = [{"id": f"conversation-{n}", "text": chunk, "source": "build_conversation"}
                   for n, chunk in enumerate(kept, start=1)]
        if dropped:
            entries.insert(0, {"id": "conversation-0", "source": "build_conversation",
                               "text": "Earlier parts of this build's conversation are not carried."})
        return entries

    @router.get("/agents/tasks/{task_id}/thread", response_model=TaskThreadResponse)
    async def task_thread(
        request: Request, task_id: str, caller: Any = Depends(principal),
    ) -> JSONResponse:
        """The build ``task_id`` belongs to as one conversation, oldest first: ``{"tasks": [...]}``,
        each with its full ``result``. A task with no links is a build of one. ``404`` for another
        person's task."""
        await enforce_rate_limit(request, caller, "read")
        task = await _owned(caller, task_id)
        tasks = await _thread(caller, task)
        return JSONResponse(content={"tasks": [t.public() for t in tasks], "count": len(tasks)})

    @router.post(
        "/agents/tasks/{task_id}/follow-up", status_code=202, response_model=FollowUpResponse,
    )
    async def follow_up(
        request: Request, task_id: str, payload: FollowUpRequest,
        caller: Any = Depends(principal),
    ) -> JSONResponse:
        """Continue a build in conversation: ``202`` with a new task for the same agent, whose
        request is ``message`` and whose context is the build so far -- the person's messages and
        the replies, the approved plan, the attachments -- as DATA. It keeps the build's delivery
        (the same branch, so the same pull request), session and model tier, and is linked to the
        task it continues (``handoff.kind: follow_up``). Each task is continued once: the next
        message goes to the newest task. Every push, commit and pull request is still confirmed on
        its own. Refusals: ``409`` ``task_not_followable`` (still running, waiting on an approval,
        or an analyst's plan) / ``follow_up_taken``, ``403`` (consent, plan entitlement), ``429``."""
        owner = caller.user_id.value
        key = _idempotency_key(request, payload.client_request_id, payload.idempotency_key)
        scope = f"follow-up:{task_id}"
        fingerprint = _fingerprint({"message": payload.message})
        await _owned(caller, task_id)  # 404 for another person's task, before anything else

        if key:
            known = await store.idempotency_value(owner, scope, key)
            if known is not None:
                new = await _replay(owner, known, fingerprint)
                return _plan_response(new, await store.get(owner, task_id), replay=True)

        await enforce_rate_limit(request, caller, "chat")
        if key:
            existing = await _claim(owner, scope, key, fingerprint)
            if existing is not None:
                return _plan_response(existing, await store.get(owner, task_id), replay=True)
        locked = False
        try:
            task = await _owned(caller, task_id)
            if (task.handoff or {}).get("to_task_id"):
                raise FollowUpTakenError(
                    "this build already continues in a newer task; reply there",
                    details={"task_id": task.id, "to_task_id": (task.handoff or {}).get("to_task_id")},
                )
            if task.status not in followable or task.persona == "analyst":
                raise TaskNotFollowableError(
                    f"the task is {task.status}; a build can be continued once its latest turn has "
                    "finished, and a plan is answered with its own review",
                    details={"status": task.status, "persona": task.persona},
                )
            if not await store.claim_idempotency(owner, "follow-up-decision", task.id):
                raise FollowUpTakenError("this build is already being continued",
                                         details={"task_id": task.id})
            locked = True
            spec = await store.spec(owner, task.id) or {}
            await _still_member(task, spec)
            # What the build already carries: the approved plan and the attachments, as they
            # reached the turn being continued, ahead of the conversation itself.
            carried = [
                dict(c) for c in spec.get("caller_context") or ()
                if str(c.get("source", "")) == "approved_plan"
                or str(c.get("source", "")).startswith("attachment:")
            ]
            history = await _thread(caller, task)
            history = history[:history.index(task) + 1]
            context = [*carried, *_conversation_context(history, max_conversation_entries)]
            fields: dict[str, Any] = {
                "use_tools": bool(spec.get("use_tools", True)),
                "use_knowledge": bool(spec.get("use_knowledge", True)),
                "use_memory": bool(spec.get("use_memory", True)),
                "plan": spec.get("plan"), "plan_mode": spec.get("plan_mode"),
                "max_output_tokens": spec.get("max_output_tokens") or 1024,
                "desktop_task_isolation": bool(spec.get("desktop_task_isolation", False)),
                "workspace_root": spec.get("workspace_root"),
            }
            carried_delivery = (
                {**dict(task.delivery), "continues": True} if task.delivery is not None else None
            )
            new = await _submit_task(
                request, caller, goal=payload.message, persona=task.persona, priority=task.priority,
                session_id=task.session_id, run_at=None, fields=fields,
                extra_context=context, attachments=tuple(dict(a) for a in task.attachments),
                workspace_files=tuple(dict(f) for f in spec.get("workspace_files") or ()),
                carried_delivery=carried_delivery,
                handoff={"from_task_id": task.id, "kind": "follow_up"},
                complexity=task.complexity,
            )
            now = _now()
            # Beside any link it already has (an approved plan's Engineer task keeps its plan).
            link = {**dict(task.handoff or {}), "to_task_id": new.id, "to_kind": "follow_up"}
            done = task.with_(updated_at=now, handoff=link)
            await store.save(done)
        except BaseException:
            if locked:
                try:
                    await store.release_idempotency(owner, "follow-up-decision", task_id)
                except Exception:
                    logger.debug("could not release a follow-up lock", exc_info=True)
            if key:
                try:
                    await store.release_idempotency(owner, scope, key)
                except Exception:
                    logger.debug("could not release an idempotency claim", exc_info=True)
            raise
        if key:
            await store.store_idempotency(owner, scope, key, {"fp": fingerprint, "task_id": new.id})
        await _audit(request, caller, "follow_up", done, new_task_id=new.id)
        return _plan_response(new, done, replay=False)
