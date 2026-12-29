"""Turn telemetry (ADR-009).

``TurnTelemetry`` is a domain object returned alongside every kernel result, not a logging
side-effect. Making it part of the return value means it cannot be forgotten, and means the
kernel needs no metrics dependency -- keeping the core stdlib-only.

**No content.** Prompts, documents, memories, and outputs never appear here. Lengths, hashes,
counts, and scores do.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Mapping

from .identifiers import CorrelationId, SessionId, TurnId

__all__ = [
    "StageTiming",
    "CacheOutcome",
    "RetrievalTelemetry",
    "ToolTelemetry",
    "TurnOutcome",
    "TurnTelemetry",
    "usage_view_from",
]


class TurnOutcome(str, enum.Enum):
    SUCCESS = "success"
    #: The turn ended with a reply the person can read, but not the one it was meant to produce:
    #: the model returned nothing and nothing the turn did could stand in for an answer
    #: (``error_kind="empty_generation"``). Delivered like a success (HTTP 200, the fallback text),
    #: counted apart from one, and never written to history as the assistant's answer.
    DEGRADED = "degraded"
    BLOCKED = "blocked"
    ERROR = "error"
    RATE_LIMITED = "rate_limited"
    BUDGET_EXCEEDED = "budget_exceeded"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class StageTiming:
    """Per-stage durations in milliseconds.

    Kept as an explicit record rather than a free-form dict so a new stage cannot silently
    appear in dashboards under a typo'd key.
    """

    guards_in: float = 0.0
    prompt: float = 0.0
    memory: float = 0.0
    retrieval: float = 0.0
    context: float = 0.0
    #: Planning *and* the orchestration around it (the first plan generation, run recording,
    #: confirmation hold). Tool time and replan time are split out below, so the three sum to
    #: what ``planning`` alone used to report.
    planning: float = 0.0
    #: Time spent in the reasoning engine's multi-sample strategies (not a plain direct answer).
    reasoning: float = 0.0
    #: Wall-clock time the execution engine spent running tools, summed over every pass.
    tools: float = 0.0
    #: Time spent generating revised plans after a failed or blocked pass.
    replan: float = 0.0
    generation: float = 0.0
    guards_out: float = 0.0

    @property
    def overhead(self) -> float:
        """Everything except model time -- the number the p95 target in ADR-000 refers to."""
        return (
            self.guards_in
            + self.prompt
            + self.memory
            + self.retrieval
            + self.context
            + self.planning
            + self.tools
            + self.replan
            + self.guards_out
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "guards_in": self.guards_in,
            "prompt": self.prompt,
            "memory": self.memory,
            "retrieval": self.retrieval,
            "context": self.context,
            "planning": self.planning,
            "reasoning": self.reasoning,
            "tools": self.tools,
            "replan": self.replan,
            "generation": self.generation,
            "guards_out": self.guards_out,
        }


@dataclass(frozen=True, slots=True)
class CacheOutcome:
    hit: bool = False
    tier: str | None = None  # "exact" | "semantic"
    similarity: float | None = None


@dataclass(frozen=True, slots=True)
class RetrievalTelemetry:
    candidates: int = 0
    returned: int = 0
    top_score: float = 0.0
    below_threshold: int = 0
    #: Context items the guards quarantined this turn: retrieved chunks, recalled memories (F35)
    #: and caller-supplied evidence -- not only retrieval. A rise here is a poisoning signal for
    #: any of the three, not evidence that the knowledge base itself is poisoned.
    quarantined: int = 0
    citations: int = 0
    strategy: str = "none"
    #: The knowledge base could not be searched (index not ready), so the turn answered without
    #: it. Distinct from ``returned_nothing``: that one means it was searched and held nothing
    #: relevant.
    unavailable: bool = False

    @property
    def returned_nothing(self) -> bool:
        """Distinguishes "searched and found nothing" from "did not search"."""
        return self.candidates > 0 and self.returned == 0


#: What a chat chip may say about a tool call (UX-TL-01, owner decision R16). Exactly four, each with a
#: text label in the client, so a screen reader announces the state and colour is never the only cue.
TOOL_OUTCOMES = ("done", "failed", "refused", "awaiting_approval")

#: Failures that mean the call was turned away before anything ran, not that the tool broke.
_REFUSED_KINDS = frozenset({"policy_denied", "tool_not_found", "invalid_arguments", "validation_error",
                            "capability_denied", "not_granted", "daily_cap_reached"})


def tool_outcome(*, ok: bool, allowed: bool = True, needs_confirmation: bool = False,
                 error_kind: str | None = None) -> str:
    """One of :data:`TOOL_OUTCOMES` for a dispatched or held call. Held wins over everything (the
    call did not run), then a policy refusal, then success, and anything else is a failure."""
    if needs_confirmation or error_kind == "confirmation_required":
        return "awaiting_approval"
    if not allowed or (not ok and error_kind in _REFUSED_KINDS):
        return "refused"
    return "done" if ok else "failed"


@dataclass(frozen=True, slots=True)
class ToolTelemetry:
    name: str
    ok: bool
    duration_ms: float
    error_kind: str | None = None
    allowed: bool = True
    #: Whether the tool changes state outside AURA. What backs an action claim (audit A1) is a
    #: successful *side-effecting* step: a read that succeeded says nothing about a write. Unknown
    #: counts as side-effecting, so a tool whose spec cannot be read never causes a false hit.
    side_effecting: bool = True
    #: The call was held for the person's confirmation (it did not run). Set by the kernel from the
    #: execution report; ``ok=False, allowed=True`` alone cannot tell a held call from a failure.
    needs_confirmation: bool = False

    @property
    def outcome(self) -> str:
        return tool_outcome(ok=self.ok, allowed=self.allowed, needs_confirmation=self.needs_confirmation,
                            error_kind=self.error_kind)


@dataclass(frozen=True, slots=True)
class TurnTelemetry:
    """One turn's complete, content-free record."""

    correlation_id: CorrelationId
    turn_id: TurnId
    session_id: SessionId | None = None
    #: A keyed one-way reference to the turn's owner (``aura_core.security.owner_ref``), so the
    #: owner can read this turn's usage back and nobody else can. Not the user id, and
    #: deliberately absent from ``as_dict``: it goes to the sink's own column and nowhere else
    #: (no log line, no metric label, no payload JSON).
    owner_ref: str | None = None
    route: str = "chat"
    #: The persona that actually ran the turn: the *resolved* agent. A caller who asks for a persona
    #: they lack the capability for (or an unknown id) is answered by the orchestrator, and that is
    #: what this records, so per-persona dashboards describe what ran, not what was asked for.
    agent: str = "orchestrator"
    #: The persona the request named. Differs from ``agent`` exactly when the turn fell back
    #: (an Engineer request from a caller without ``engineer_agent`` runs as the orchestrator).
    #: Empty means "not recorded", read as "the same as ``agent``".
    requested_agent: str = ""
    strategy: str = "direct"
    outcome: TurnOutcome = TurnOutcome.SUCCESS
    error_kind: str | None = None

    provider: str | None = None
    model: str | None = None
    fallback_count: int = 0
    providers_attempted: tuple[str, ...] = ()

    cache: CacheOutcome = field(default_factory=CacheOutcome)
    #: Turn-wide totals over every generation the turn made -- planner, reasoning, the answer,
    #: a repair (KAN-106) -- the same scope as ``cost_usd``. A cache hit made none: 0.
    prompt_tokens: int = 0
    completion_tokens: int = 0
    #: ``total_tokens`` with re-used prompt text at its real price (``TokenUsage.charged_tokens``,
    #: ADR-089): what the person's plan is charged. ``None`` when it was not worked out.
    charged_tokens: int | None = None
    cost_usd: float = 0.0
    #: Some generation's usage was AURA's estimate, not the provider's report.
    usage_estimated: bool = False
    #: Generations that completed, and engine generations started against the engine cap
    #: (KAN-107).
    generations: int = 0
    engine_generations: int = 0
    #: ``{purpose: {prompt_tokens, completion_tokens, generations, estimated}}``.
    usage_by_purpose: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    #: The context engine's tokenizer and whether its counts are exact (KAN-103), so a budget
    #: overrun can be told apart from estimation error.
    tokenizer: str | None = None
    context_tokens_exact: bool = False

    total_ms: float = 0.0
    ttft_ms: float | None = None
    timings: StageTiming = field(default_factory=StageTiming)

    retrieval: RetrievalTelemetry = field(default_factory=RetrievalTelemetry)
    memories_recalled: int = 0
    cag_tokens: int = 0
    cag_docs: int = 0
    cag_identity: str | None = None
    cag_cache_hit: bool = False
    context_tokens: int = 0
    context_dropped: int = 0

    guards: tuple[Mapping[str, Any], ...] = ()
    tainted: bool = False
    tools: tuple[ToolTelemetry, ...] = ()

    plan_steps: int = 0
    plan_revisions: int = 0
    #: Planning or tool execution raised and the turn answered without tools (CB-14). Without
    #: this the turn reported plain success, and "create a task" read as done when nothing ran.
    planning_failed: bool = False
    #: A tool ran but its output did not fit the prompt (KAN-102). The model was told so by a
    #: pinned note; the turn still answered without what the tool returned.
    tool_output_dropped: bool = False
    #: The answer said an action was done (created, sent, scheduled...) while no tool ran and
    #: nothing awaits confirmation (audit A1). The kernel appended a correction to the answer.
    unbacked_action_claim: bool = False
    #: The model returned no text, and the kernel answered with a fixed fallback (audit C1).
    empty_generation_fallback: bool = False
    #: The kind of chat backup that wrote the answer (``llm/backups.py``): ``paid`` (a hosted
    #: provider standing in for the main one) or ``own`` (AURA's small model). Empty otherwise.
    backup: str = ""
    confidence: float | None = None
    groundedness: float | None = None

    prompt_template: str | None = None
    prompt_version: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def degraded(self) -> bool:
        """True when the turn completed but not on the happy path.

        Every degradation is counted (ADR-009). A system that degrades silently cannot be
        operated -- this property is what the ``aura_turn_degraded_total`` counter reads.
        """
        return bool(
            self.fallback_count
            or self.tainted
            or self.retrieval.returned_nothing
            or self.retrieval.unavailable
            or self.tool_failed
            or self.planning_failed
            or self.tool_output_dropped
            or self.unbacked_action_claim
            or self.empty_generation_fallback
            or self.backup
        )

    @property
    def tool_failed(self) -> bool:
        """Whether a tool call this turn really failed. A call held for the person's OK did not run, so it
        is waiting, not failed: counting it showed "A tool AURA used failed" under a turn that only asked."""
        return any(not t.ok and t.outcome != "awaiting_approval" for t in self.tools)

    @property
    def degraded_reasons(self) -> tuple[str, ...]:
        """Why :attr:`degraded` is true, as the same bounded slugs the counter is labelled by."""
        reasons = (
            ("provider_fallback", self.fallback_count),
            ("tainted_context", self.tainted),
            ("empty_retrieval", self.retrieval.returned_nothing),
            ("knowledge_unavailable", self.retrieval.unavailable),
            ("tool_failure", self.tool_failed),
            ("planning_failed", self.planning_failed),
            ("tool_output_dropped", self.tool_output_dropped),
            ("unbacked_action_claim", self.unbacked_action_claim),
            ("empty_generation_fallback", self.empty_generation_fallback),
            ("chat_backup", self.backup and self.backup != "own"),
            ("chat_backup_small", self.backup == "own"),
        )
        return tuple(reason for reason, hit in reasons if hit)

    def with_timing(self, **stages: float) -> "TurnTelemetry":
        return replace(self, timings=replace(self.timings, **stages))

    def usage_view(self) -> dict[str, Any]:
        """What the owner may read back about this turn's consumption: counts, cost, which model
        served it, how long it took. Nothing from the conversation and nothing that identifies
        anyone (``owner_ref`` is not here)."""
        return usage_view_from(self.as_dict(), started_at=self.started_at)

    def as_dict(self) -> dict[str, Any]:
        return {
            "correlation_id": self.correlation_id.value,
            "turn_id": self.turn_id.value,
            "session_id": self.session_id.value if self.session_id else None,
            "route": self.route,
            "agent": self.agent,
            "requested_agent": self.requested_agent or self.agent,
            "strategy": self.strategy,
            "outcome": str(self.outcome),
            "error_kind": self.error_kind,
            "provider": self.provider,
            "model": self.model,
            "fallback_count": self.fallback_count,
            "providers_attempted": list(self.providers_attempted),
            "backup": self.backup or None,
            "cache": {
                "hit": self.cache.hit,
                "tier": self.cache.tier,
                "similarity": self.cache.similarity,
            },
            "tokens": {
                "prompt": self.prompt_tokens,
                "completion": self.completion_tokens,
                "total": self.total_tokens,
                "charged": self.total_tokens if self.charged_tokens is None else self.charged_tokens,
                "estimated": self.usage_estimated,
                "generations": self.generations,
                "engine_generations": self.engine_generations,
                "by_purpose": {k: dict(v) for k, v in self.usage_by_purpose.items()},
            },
            "cost_usd": round(self.cost_usd, 6),
            "latency": {"total_ms": round(self.total_ms, 2), "ttft_ms": self.ttft_ms,
                        **{k: round(v, 2) for k, v in self.timings.as_dict().items()}},
            "retrieval": {
                "candidates": self.retrieval.candidates,
                "returned": self.retrieval.returned,
                "top_score": round(self.retrieval.top_score, 4),
                "below_threshold": self.retrieval.below_threshold,
                "quarantined": self.retrieval.quarantined,
                "citations": self.retrieval.citations,
                "strategy": self.retrieval.strategy,
            },
            "memories_recalled": self.memories_recalled,
            "cag": {
                "tokens": self.cag_tokens,
                "docs": self.cag_docs,
                "identity": self.cag_identity,
                "cache_hit": self.cag_cache_hit,
            },
            "context": {"tokens": self.context_tokens, "dropped": self.context_dropped,
                        "tokenizer": self.tokenizer, "exact": self.context_tokens_exact},
            "guards": list(self.guards),
            "tainted": self.tainted,
            "tools": [
                {"name": t.name, "ok": t.ok, "ms": round(t.duration_ms, 2),
                 "error_kind": t.error_kind, "allowed": t.allowed}
                for t in self.tools
            ],
            "plan": {"steps": self.plan_steps, "revisions": self.plan_revisions,
                     "failed": self.planning_failed},
            "confidence": self.confidence,
            "groundedness": self.groundedness,
            "prompt": {"template": self.prompt_template, "version": self.prompt_version},
            "degraded": self.degraded,
            "degraded_reasons": list(self.degraded_reasons),
            "started_at": self.started_at.isoformat(),
        }


def usage_view_from(record: Mapping[str, Any], *, started_at: Any) -> dict[str, Any]:
    """The owner-facing usage view of a stored ``TurnTelemetry.as_dict()``.

    One function for the in-memory and the Postgres sink, so the two cannot drift apart. ``record``
    is the stored payload, which never held content or identity.
    """
    tokens = record.get("tokens") or {}
    latency = record.get("latency") or {}
    when = started_at.isoformat() if hasattr(started_at, "isoformat") else started_at
    return {
        "turn_id": record.get("turn_id"),
        "session_id": record.get("session_id"),
        "started_at": when,
        "outcome": record.get("outcome"),
        "provider": record.get("provider"),
        "model": record.get("model"),
        "cached": bool((record.get("cache") or {}).get("hit")),
        "degraded": bool(record.get("degraded")),
        "usage": {
            "prompt_tokens": int(tokens.get("prompt") or 0),
            "completion_tokens": int(tokens.get("completion") or 0),
            "total_tokens": int(tokens.get("total") or 0),
            "estimated": bool(tokens.get("estimated")),
            "generations": int(tokens.get("generations") or 0),
            "by_purpose": tokens.get("by_purpose") or {},
            "cost_usd": float(record.get("cost_usd") or 0.0),
        },
        "latency_ms": latency.get("total_ms"),
    }
