"""The agent task: one ``/chat`` turn that runs server-side and outlives the connection (ADR-043).

Plain data. A task is *not* a new execution model: when it runs it is a kernel turn made from the
request the owner submitted, with the owner's identity and the capabilities they held then
(never more). What the task adds is an identity, a lifecycle a client can poll, and a result that
is still there after the client has gone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Mapping

from ..domain.errors import ConflictError

__all__ = [
    "TaskStatus", "TaskPriority", "AgentTask", "TaskOutcome", "PRIORITIES", "TRANSIENT_ERROR_KINDS",
    "IdempotencyKeyReusedError", "IdempotencyInProgressError",
]


class IdempotencyKeyReusedError(ConflictError):
    """The same ``client_request_id`` / ``Idempotency-Key`` was sent with a different request.
    409, not retryable as sent: a key names one request for its whole TTL."""

    kind = "idempotency_key_reused"


class IdempotencyInProgressError(ConflictError):
    """The first request with this key has not finished being accepted. 409, retryable: send the
    same request again in a moment and it will return the task the first one created."""

    kind = "idempotency_in_progress"
    retryable = True


class TaskStatus:
    """Plain strings: stored verbatim and read by API clients."""

    QUEUED = "queued"
    RUNNING = "running"
    #: The run stopped on a confirm-gated tool call; ``result.pending_tool_calls`` lists what
    #: awaits approval, and ``POST /agents/tasks/{id}/approve`` resumes it. Not a failure.
    AWAITING_APPROVAL = "awaiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    #: An ``analyst`` task finished its project plan (``result.message``) and waits for the
    #: person: ``POST /agents/tasks/{id}/plan/approve`` hands it to the Engineer,
    #: ``.../plan/feedback`` asks for a revision, ``.../plan/reject`` closes it (owner decision D-6).
    PLAN_READY = "plan_ready"
    #: The plan was approved; ``handoff.to_task_id`` is the Engineer task it became.
    PLAN_APPROVED = "plan_approved"
    #: Changes were requested; ``handoff.to_task_id`` is the analyst task writing the revision.
    PLAN_REVISED = "plan_revised"
    PLAN_REJECTED = "plan_rejected"

    TERMINAL = frozenset({SUCCEEDED, FAILED, CANCELLED, PLAN_APPROVED, PLAN_REVISED, PLAN_REJECTED})
    #: States a live process of ours must be vouching for (heartbeat).
    LIVE = frozenset({QUEUED, RUNNING})
    ALL = (
        QUEUED, RUNNING, AWAITING_APPROVAL, SUCCEEDED, FAILED, CANCELLED,
        PLAN_READY, PLAN_APPROVED, PLAN_REVISED, PLAN_REJECTED,
    )


class TaskPriority:
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"

    ALL = (HIGH, NORMAL, LOW)


#: Lower runs first.
#: Failures that say nothing about the task and may clear on their own (KAN-192): a saturated or
#: down provider, a rate limit, a restart. Never a timeout, a refusal or a budget stop.
TRANSIENT_ERROR_KINDS = frozenset({"rate_limited", "overloaded", "all_providers_failed", "server_shutdown"})

PRIORITIES: Mapping[str, int] = {TaskPriority.HIGH: 0, TaskPriority.NORMAL: 1, TaskPriority.LOW: 2}


@dataclass(frozen=True, slots=True)
class AgentTask:
    id: str
    owner: str
    goal: str
    persona: str
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime
    #: When it may start; ``None`` means as soon as a slot is free.
    run_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    #: Refreshed by the process that holds the task while it is queued or running. A silent one
    #: has lost its process (see ``AgentTaskSettings.stale_after_s``).
    heartbeat_at: datetime | None = None
    #: The durable agent run (``GET /agents/runs/{id}``) the task's turn recorded; known when the
    #: turn finishes, ``None`` for a turn that planned nothing or has not finished.
    run_id: str | None = None
    turn_id: str | None = None
    #: Sent to the kernel as the turn's correlation id, so logs and audit lines name the task.
    correlation_id: str | None = None
    session_id: str | None = None
    #: How many times it has been queued (1, plus one per approval resume).
    attempts: int = 0
    cancel_requested: bool = False
    #: ``{"message", "summary", "truncated", "citations", "tools_used", "pending_tool_calls",
    #: "needs_confirmation", "plan", "actions", "usage", "provider", "model", "degraded", "agent_run_id"}``.
    result: Mapping[str, Any] | None = None
    #: ``{"kind", "message", "retryable", "details"}``.
    error: Mapping[str, Any] | None = None
    #: A project task's delivery intent (``domain/delivery.py``): ``{"repo", "base", "target",
    #: "mode"}`` plus ``"agent_branch"`` when there is a repository. ``None`` for any other task.
    delivery: Mapping[str, Any] | None = None
    #: The link between a plan and the task it led to: ``{"to_task_id", "kind"}`` on an analyst
    #: task whose plan was approved or revised, ``{"from_task_id", "kind"}`` on the task it made.
    #: A build continued in conversation (``POST /agents/tasks/{id}/follow-up``) links the same
    #: way with kind ``follow_up``: the new task gets ``{"from_task_id", "kind": "follow_up"}``
    #: and the task it continues gains ``to_task_id`` and ``to_kind`` beside any link it had.
    handoff: Mapping[str, Any] | None = None
    #: ``low`` / ``medium`` / ``high`` from the approved plan (ADR-062); ``None`` otherwise.
    complexity: str | None = None
    #: Files attached to this project task (ADR-064): ``[{id, name, kind, status}]``.
    attachments: tuple[Mapping[str, Any], ...] = ()
    #: How far a running task has got (ADR-066): ``{done, total, current, updated_at}``, written
    #: by the queue with each heartbeat and at the end. ``None`` before the first step.
    progress: Mapping[str, Any] | None = None
    #: Set by a clean shutdown on a task it did not get to: no process holds it any more, so the
    #: next one to start may claim it at once instead of waiting out the heartbeat (KAN-191).
    orphaned: bool = False
    #: A side-effecting tool was let through during this attempt (KAN-192): the task is not
    #: re-run from the top, because that would repeat it.
    side_effects: bool = False
    #: How many times a restart put this waiting task back in a queue (bounded by
    #: ``AgentTaskSettings.max_recoveries``).
    recoveries: int = 0
    #: How many times the queue itself ran this task again after a transient failure (KAN-192,
    #: bounded by ``AgentTaskSettings.auto_retry_attempts``); a person's ``/retry`` is not counted.
    auto_retries: int = 0
    #: ``"schedule"`` or ``"trigger"`` for a run no person started (ADR-087 section 1), else ``None``.
    #: Only ``fire_occurrence`` sets these three; the runner marks the turn unattended from them.
    origin: str | None = None
    source_id: str | None = None
    occurrence_at: datetime | None = None
    #: A held call of an unattended run can be approved until then: the next due time (ADR-087 section 6).
    approval_deadline: datetime | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TaskStatus.TERMINAL

    def with_(self, **changes: Any) -> "AgentTask":
        return replace(self, **changes)

    def to_record(self) -> dict[str, Any]:
        def iso(value: datetime | None) -> str | None:
            return value.isoformat() if value is not None else None

        return {
            "id": self.id, "owner": self.owner, "goal": self.goal, "persona": self.persona,
            "status": self.status, "priority": self.priority,
            "created_at": iso(self.created_at), "updated_at": iso(self.updated_at),
            "run_at": iso(self.run_at), "started_at": iso(self.started_at),
            "finished_at": iso(self.finished_at), "heartbeat_at": iso(self.heartbeat_at),
            "run_id": self.run_id, "turn_id": self.turn_id, "correlation_id": self.correlation_id,
            "session_id": self.session_id, "attempts": self.attempts,
            "cancel_requested": self.cancel_requested,
            "result": dict(self.result) if self.result is not None else None,
            "error": dict(self.error) if self.error is not None else None,
            "delivery": dict(self.delivery) if self.delivery is not None else None,
            "handoff": dict(self.handoff) if self.handoff is not None else None,
            "complexity": self.complexity,
            "attachments": [dict(a) for a in self.attachments],
            "progress": dict(self.progress) if self.progress is not None else None,
            "orphaned": self.orphaned, "recoveries": self.recoveries,
            "side_effects": self.side_effects, "auto_retries": self.auto_retries,
            "origin": self.origin, "source_id": self.source_id, "occurrence_at": iso(self.occurrence_at),
            "approval_deadline": iso(self.approval_deadline),
        }

    @classmethod
    def from_record(cls, data: Mapping[str, Any]) -> "AgentTask":
        def when(value: Any) -> datetime | None:
            return datetime.fromisoformat(value) if isinstance(value, str) and value else None

        created = when(data["created_at"])
        assert created is not None
        return cls(
            id=str(data["id"]), owner=str(data["owner"]), goal=str(data.get("goal", "")),
            persona=str(data.get("persona", "orchestrator")), status=str(data["status"]),
            priority=str(data.get("priority", TaskPriority.NORMAL)),
            created_at=created, updated_at=when(data.get("updated_at")) or created,
            run_at=when(data.get("run_at")), started_at=when(data.get("started_at")),
            finished_at=when(data.get("finished_at")), heartbeat_at=when(data.get("heartbeat_at")),
            run_id=data.get("run_id"), turn_id=data.get("turn_id"),
            correlation_id=data.get("correlation_id"), session_id=data.get("session_id"),
            attempts=int(data.get("attempts") or 0),
            cancel_requested=bool(data.get("cancel_requested")),
            result=data.get("result"), error=data.get("error"),
            delivery=data.get("delivery"), handoff=data.get("handoff"),
            complexity=data.get("complexity"),
            attachments=tuple(a for a in (data.get("attachments") or ()) if isinstance(a, Mapping)),
            progress=data.get("progress") if isinstance(data.get("progress"), Mapping) else None,
            orphaned=bool(data.get("orphaned")), recoveries=int(data.get("recoveries") or 0),
            side_effects=bool(data.get("side_effects")), auto_retries=int(data.get("auto_retries") or 0),
            origin=data.get("origin"), source_id=data.get("source_id"),
            occurrence_at=when(data.get("occurrence_at")),
            approval_deadline=when(data.get("approval_deadline")),
        )

    def public(self) -> dict[str, Any]:
        """What the API returns: the record without the owner (the caller is the owner)."""
        view = self.to_record()
        view.pop("owner", None)
        # Bookkeeping of the queue's recovery, not part of the API's task.
        view.pop("orphaned", None)
        view.pop("side_effects", None)
        view.pop("auto_retries", None)
        view.pop("recoveries", None)
        return view


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    """What running a task came to, as the queue records it."""

    status: str
    result: Mapping[str, Any] | None = None
    error: Mapping[str, Any] | None = None
    run_id: str | None = None
    turn_id: str | None = None
    #: Whether the plan reservation taken at submission should be given back (a task that did
    #: not produce an answer does not use up the owner's month -- the rule ``/chat`` applies).
    release_reservation: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)
