"""Provider router: selection, failover, load balancing, budgets (ADR-003).

The single most important component in the platform, because generation concurrency is the
binding constraint at every scaling stage (Scalability Report §6).

Responsibilities, in order:

1. **Filter** candidates by declared capability (tools, streaming, JSON mode, context window,
   quality tier, locality, and -- from the request's :class:`WorkloadHint` -- pool, modality,
   language, reasoning, minimum context) and by health -- an open circuit removes a provider.
2. **Order** them by the request's :class:`RoutingPolicy`, within pool tiers: providers that
   declare the requested pool first, generalists after them as fallback (P2.3).
3. **Admit** through the capacity group's bounded priority queue (P2.4, ``llm/admission.py``).
   Saturation raises :class:`OverloadedError` -- it does **not** fail over, because spilling to
   the next candidate whenever the preferred one is busy would silently turn ``local_first`` into
   "whichever is idle", sending turns to a provider the operator ranked last on purpose.
4. **Attempt** each candidate in turn, up to ``max_fallbacks``, with per-attempt timeout.
5. **Record** queue wait, time to first token, decode time, tokens and failures (P2.5) as a
   :class:`GenerationTiming` value handed to the metric catalogue, so the next decision is
   better informed and the latency is decomposed on the dashboard.

Data classification (ADR-030 Phase 4, ``llm/sensitivity.py``) is a step-1 filter like any
capability: a provider whose ``max_data_classification`` is below the request's is excluded
before ordering, and when that leaves nothing the turn fails rather than sending the content
somewhere it may not go. Every generation a third-party provider serves is written to the audit
log with its classification and token counts, never its content.

Quotas (ADR-030 Phase 2, ``llm/quota.py``) touch steps 1 and 4 without being health. A provider
whose declared budget this request would exceed, or which is cooling down after a ``429``, is
excluded at planning time and skipped if its budget runs out between planning and sending. A
``429`` benches the provider until the reset it named and moves on to the next candidate. It
never counts against the circuit breaker, because "come back in an hour" is not "broken".

Chat backups (``llm/backups.py``, 2026-12-24) are candidates appended after all of the above for a
person's chat only: providers named in ``AURA_CHAT_BACKUPS``, tried in that module's order once every
ordinary candidate is excluded or has failed.

Models a person picks (``llm/choices.py``, 2026-12-24): a pinned request is refused as ``not_offered``
when the model is not on offer, may reach a slot kept to other work, and counts towards the part of that
provider's daily cap picks may use. A ``pick_only`` provider serves nothing else.

Two rules that are not obvious and matter a great deal:

* **Failover happens only before the first token.** Once a stream has emitted output, switching
  providers would duplicate or contradict what the user already sees. The legacy code retries a
  whole generation after tokens have been sent (``services/agent.py:308``); this does not.
* **Exhausting candidates raises.** There is no synthetic answer of last resort. Fabricating a
  response that is indistinguishable from a real one -- what ``services/agent.py:349`` does --
  is worse than an honest 503.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import math
import time
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Iterator, Mapping, Sequence

from ..domain.errors import (
    AllProvidersFailedError,
    ModelNotOfferedError,
    ModelOverrideRequiredError,
    ModelUnavailableError,
    AuraError,
    BudgetExceededError,
    CapabilityUnavailableError,
    ProviderError,
    UserQuotaExhaustedError,
    ValidationError,
    attempt_label,
)
from ..domain.events import ProviderFailedOver, ProviderHealthChanged
from ..domain.llm import (
    FALLBACK_POOLS,
    CompletionRequest,
    CompletionResponse,
    DataClassification,
    GenerationTiming,
    Modality,
    RoutingPolicy,
    StreamChunk,
    TokenUsage,
    WorkloadHint,
)
from ..domain.messages import Conversation, Message
from ..context.tokenizer import Tokenizer, tokenizer_for
from ..observability.tracing import record_span
from ..ports.llm import LLMProvider
from .admission import AdmissionController, AdmissionTicket, PoolLimits
from .backups import (
    ANSWER_PURPOSES,
    CHAT_WORKLOADS,
    OWN,
    ChatBackups,
)
from .choices import ModelChoices
from .circuit import CircuitBreaker, CircuitState, LatencyTracker, ProviderStats
from .deadline import time_left
from .quota import QuotaReservation, QuotaTracker
from .sensitivity import effective_classification
from .spend import DailySpend
from .workload import current_workload, effective_workload

__all__ = [
    "GENERATION_PURPOSES",
    "ProviderRouter",
    "PurposeUsage",
    "RoutingDecision",
    "TurnBudget",
    "TurnUsage",
    "current_generation_purpose",
    "current_turn_budget",
    "generation_purpose",
    "no_turn_budget",
    "turn_budget_scope",
]

logger = logging.getLogger(__name__)

#: HTTP statuses that say this provider's credentials or permissions are wrong (F15): a fault of
#: the deployment's configuration for that one provider, not of the request and not of its health.
_CREDENTIAL_STATUSES = frozenset({401, 403})


def _fault_kind(exc: BaseException) -> str:
    """What a failed attempt says, and so what the router may learn from it (F15).

    * ``"health"`` -- the provider is down or struggling: 5xx, timeouts, transport failures, an
      adapter crash. Only these count toward the circuit breaker.
    * ``"credentials"`` -- 401/403, or a provider with no usable key. Says nothing about the
      request (another provider can serve it) nor about the provider's health.
    * ``"request"`` -- any other non-retryable failure (400, 404, 413, 422, ...): the request was
      refused. Counting it toward the breaker would let one malformed request take a healthy
      provider away from every other caller.
    """
    if not isinstance(exc, ProviderError):
        return "health"
    status = exc.details.get("status")
    if status in _CREDENTIAL_STATUSES or exc.details.get("operation") == "configure":
        return "credentials"
    if exc.retryable or status == 408:
        return "health"
    return "request"


def _image_tokens(request: CompletionRequest) -> int:
    """A coarse per-image estimate, so an image request is not routed to a provider whose
    context window the encoded image alone would fill."""
    return sum(i.approx_tokens for i in request.images)


#: Prompt counts memoised per (conversation, tokenizer): ``plan`` counts one request for every
#: candidate's filter, score and quota check, and the conversation is immutable.
_PROMPT_MEMO_LIMIT = 512

# Prior used to rank a provider with no latency history. Deliberately mid-range: a new provider
# should neither win by default (unknown == 0) nor be excluded (unknown == infinity). Scaled by the
# declared speed tier (tier 2, the default, keeps exactly this value).
_LATENCY_PRIOR_MS = 1500.0
_SPEED_TIER_PRIOR = {1: 2.0, 2: 1.0, 3: 0.5}


#: Exclusions caused by what a request *contains* rather than by a provider's health or
#: abilities. When one of these took a provider out and nothing else answered, the turn failed
#: for lack of capacity for this content, not because inference is down (CapabilityUnavailable).
_CONTENT_EXCLUSIONS = frozenset({"data_classification", "third_party_image"})


def _pinned_failure(
    pinned: str,
    decision: "RoutingDecision",
    attempts: Sequence[Mapping[str, Any]],
    *,
    ceiling: str,
    override_allowed: bool,
    limit: Mapping[str, Any] | None = None,
) -> AuraError:
    """The error for a turn whose pinned model did not answer. Never names another provider.
    ``limit`` says when the model is free again, if only a limit or a budget kept it from answering."""
    reason = decision.excluded.get(pinned)
    if reason is None:
        tried = next((a for a in attempts if a.get("provider") == pinned), None)
        reason = str((tried or {}).get("error") or "unavailable")
    if reason == "data_classification":
        return ModelOverrideRequiredError(
            "this model may not receive this conversation's content unless you confirm",
            details={
                "provider": pinned, "ceiling": ceiling,
                "data_classification": decision.data_classification,
                "override_allowed": override_allowed,
            },
        )
    if reason == "not_offered":
        return ModelNotOfferedError(
            "the model you chose is not on offer", details={"provider": pinned, "reason": reason}
        )
    return ModelUnavailableError(
        f"the model you chose ({pinned}) cannot answer this right now: {reason}",
        details={"provider": pinned, "reason": reason, **(limit or {})},
    )


def _exhausted(
    message: str,
    decision: "RoutingDecision",
    attempts: Sequence[Mapping[str, Any]],
    quota: QuotaTracker | None = None,
    pinned: tuple[str, str, bool] | None = None,
    no_local_provider: bool = False,
    limit: Mapping[str, Any] | None = None,
) -> AuraError:
    """The error for a request no provider answered, naming content refusals when there were any.

    A provider excluded for content would have been tried had the turn not contained what it
    does, so "the model is not answering, retry" is the wrong thing to tell the user: retrying
    sends the same content to the same refusal. The same holds for ``no_local_provider``: the
    request required a local model and none is configured, whatever its health.

    ``limit`` is set when a provider that could have answered is only out of requests or budget
    (:meth:`ProviderRouter._limit_details`). It is checked before content refusals: another
    provider refusing the content does not make the turn unanswerable, only not yet.
    """
    if pinned is not None:
        return _pinned_failure(
            pinned[0], decision, attempts, ceiling=pinned[1], override_allowed=pinned[2], limit=limit
        )
    if no_local_provider:
        return CapabilityUnavailableError(
            f"{message}; require_local was set and no local provider is configured",
            attempts=list(attempts),
            details={"reason": "no_local_provider"},
        )
    over_allowance = sorted(
        {n for n, r in decision.excluded.items() if r == "user_quota_tpd"}
        | {str(a.get("provider")) for a in attempts if a.get("error") == "user_quota_tpd"}
    )
    if over_allowance and quota is not None:
        # Checked before content refusals: the provider this person's allowance took out would
        # otherwise have answered, so "come back after the reset" is the true answer (WP2).
        return UserQuotaExhaustedError(
            f"{message}; today's token allowance for this user is spent",
            details=quota.user_quota_details(over_allowance),
        )
    if limit is not None:
        return AllProvidersFailedError(message, attempts=list(attempts), details=limit)
    refused = sorted(n for n, r in decision.excluded.items() if r in _CONTENT_EXCLUSIONS)
    if refused:
        return CapabilityUnavailableError(
            f"{message}; no provider permitted to receive this turn's content answered",
            attempts=list(attempts),
            details={
                "refused_for_content": refused,
                "data_classification": decision.data_classification,
            },
        )
    return AllProvidersFailedError(message, attempts=list(attempts))


def _quota_user(hint: WorkloadHint) -> str | None:
    """Whose per-user daily allowance a request counts against: the hint's user, or nobody for
    a person exempt from it (an Admin). Fair queueing still uses ``hint.user_key``."""
    return None if hint.user_quota_exempt else hint.user_key


def _failed_attempt(name: str, exc: BaseException, kind: str) -> dict[str, Any]:
    """One failed attempt's record, with the status and error code a :class:`ProviderError`
    carries (``details``), so a turn that failed says how, not only that it did."""
    attempt: dict[str, Any] = {"provider": name, "error": kind}
    details = getattr(exc, "details", None)
    if isinstance(details, Mapping):
        status = details.get("status")
        if isinstance(status, int):
            attempt["status"] = status
        code = details.get("error_code")
        if isinstance(code, str) and code:
            attempt["code"] = code[:48]
    return attempt


def _attempt_summary(attempts: Sequence[Mapping[str, Any]]) -> str:
    """Compact `` (name:error, ...)`` suffix so SSE error text names the failure, not just the count."""
    if not attempts:
        return ""
    return f" ({', '.join(attempt_label(a) for a in attempts)})"


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    """Why this ordering was chosen -- surfaced in telemetry and the admin API."""

    candidates: tuple[str, ...]
    policy: RoutingPolicy
    excluded: Mapping[str, str] = field(default_factory=dict)
    #: The requested pool ("default" when none), and which candidates are pool members rather
    #: than generalist fallbacks -- both surfaced so an operator can see a fallback happening.
    pool: str = "default"
    pool_members: tuple[str, ...] = ()
    #: The request's effective data classification (ADR-030 §4), so an operator can see why a
    #: hosted provider was skipped.
    data_classification: str = ""
    #: The candidates that are chat backups, in the order they will be tried (always the last of
    #: ``candidates``), and those of them that are AURA's own small model.
    backups: tuple[str, ...] = ()
    last_resort: tuple[str, ...] = ()

    @property
    def primary(self) -> str | None:
        return self.candidates[0] if self.candidates else None


#: Why a generation was made: the bounded label on usage breakdowns and on the
#: ``aura_llm_generation_*`` series (KAN-106/107). ``answer``/``repair`` are the kernel's own
#: generations (counted against ``max_generations``); the rest are made on the turn's behalf by
#: other engines (counted against ``max_engine_generations``). ``engine`` is any unlabelled one.
GENERATION_PURPOSES = frozenset(
    {"answer", "repair", "planner", "reasoning", "summary", "engine"}
)

_AMBIENT_PURPOSE: ContextVar[str | None] = ContextVar("aura_generation_purpose", default=None)


@contextlib.contextmanager
def generation_purpose(purpose: str) -> Iterator[None]:
    """Label every generation in the block (unless its request names its own purpose in
    ``metadata["purpose"]``). Ambient, like the turn budget, so the planner and the reasoner
    need no new argument."""
    token = _AMBIENT_PURPOSE.set(purpose)
    try:
        yield
    finally:
        try:
            _AMBIENT_PURPOSE.reset(token)
        except ValueError:  # pragma: no cover - finalised from another context (see deadline)
            pass


def current_generation_purpose() -> str | None:
    """The ambient purpose label, if a :func:`generation_purpose` block is active."""
    return _AMBIENT_PURPOSE.get()


def _purpose_of(request: CompletionRequest, explicit: bool) -> str:
    named = request.metadata.get("purpose") if request.metadata else None
    purpose = named or _AMBIENT_PURPOSE.get() or ("answer" if explicit else "engine")
    return purpose if purpose in GENERATION_PURPOSES else "engine"


@dataclass
class PurposeUsage:
    """Tokens and generations of one purpose within a turn."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    generations: int = 0
    estimated: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "generations": self.generations,
            "estimated": self.estimated,
        }


@dataclass
class TurnUsage:
    """Every generation the turn made, summed, with a per-purpose breakdown (KAN-106).

    ``estimated`` is true when any generation's usage was AURA's own estimate rather than the
    provider's report, so a total is never presented as a measurement it is not.
    """

    prompt_tokens: int = 0
    completion_tokens: int = 0
    generations: int = 0
    estimated: bool = False
    by_purpose: dict[str, PurposeUsage] = field(default_factory=dict)
    #: The sum of each generation's ``TokenUsage.charged_tokens``: what token budgets count (ADR-089).
    charged_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def add(self, usage: TokenUsage, purpose: str) -> None:
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens
        self.charged_tokens += usage.charged_tokens
        self.generations += 1
        self.estimated = self.estimated or usage.estimated
        part = self.by_purpose.setdefault(purpose, PurposeUsage())
        part.prompt_tokens += usage.prompt_tokens
        part.completion_tokens += usage.completion_tokens
        part.generations += 1
        part.estimated = part.estimated or usage.estimated

    def as_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "generations": self.generations,
            "estimated": self.estimated,
            "by_purpose": {k: v.as_dict() for k, v in sorted(self.by_purpose.items())},
        }


@dataclass
class TurnBudget:
    """Per-turn generation and cost ceiling, and the turn's usage ledger.

    Replaces the legacy ``services/budget.py``, which caps Gemini calls at **2 per request** via
    a ``ContextVar`` -- making any agentic task needing three tool round-trips structurally
    impossible. Here the ceiling is expressed in generations *and* dollars, is per turn rather
    than global, and is configurable.

    Two generation counts, so neither kind can starve the other (KAN-107): ``max_generations``
    bounds the kernel's own (the answer, a schema repair); ``max_engine_generations`` bounds
    those other engines make on the turn's behalf (planning and replanning, reasoning samples
    and tree-of-thoughts nodes, summaries). Before it, the second kind was charged its cost but
    never counted, so a turn's generation count had no ceiling at all. 0 = no engine cap.
    """

    max_generations: int = 8
    max_cost_usd: float = 0.0  # 0 disables the cost ceiling
    generations_used: int = 0
    cost_used_usd: float = 0.0
    max_engine_generations: int = 0
    engine_generations_used: int = 0
    #: Ceiling on the tokens (prompt plus completion) of every generation in the turn; 0 disables.
    #: The cost ceiling cannot stand in for it: a provider that reports no price charges nothing
    #: to it however much it generates (KAN-194).
    max_tokens: int = 0
    #: Every generation charged to this turn (and to the turns it was started from), summed.
    usage: TurnUsage = field(default_factory=TurnUsage)
    #: Generations of this turn that a fallback provider served, because the one the router
    #: preferred failed or was skipped (audit C2). What the turn's ``fallback_count`` reports:
    #: the kernel hard-coded 0 before, so ``provider_fallback`` never marked a turn degraded.
    fallbacks: int = 0
    #: The kind of chat backup that wrote this turn's answer (``backups.PAID``/``OWN``), or ``""``.
    backup: str = ""
    #: Set when a model did this turn's work only because a better one is at its limit for now:
    #: ``{"reason": ..., "retry_at": ISO time}``. ``None`` while the usual model answers.
    stand_in: Mapping[str, Any] | None = None
    #: The provider that wrote this turn's latest generation, or ``""``: what a helper agent is shown to
    #: run on is the model that answered, not the one first asked (ADR-090).
    served_by: str = ""
    #: The budget of the turn this one was started from (a delegated sub-turn), which is
    #: charged every dollar and token this one spends: the same person is paying for both.
    parent: "TurnBudget | None" = field(default=None, repr=False, compare=False)

    def note_fallback(self) -> None:
        """Count one generation served by a fallback provider, on this turn only.

        Not walked up to the parent, unlike cost: a delegated sub-turn's fallback is the
        sub-turn's degradation, and the parent turn's answer did not come from it.
        """
        self.fallbacks += 1

    def check(self) -> None:
        if self.generations_used >= self.max_generations:
            raise BudgetExceededError(
                "turn exceeded its generation budget",
                details={"limit": self.max_generations, "used": self.generations_used},
            )
        self.check_cost()

    def start_engine_generation(self) -> None:
        """Count one engine generation before it is sent, or refuse it (KAN-107).

        Counted at the start, not on success, so concurrent samples (self-consistency gathers
        its samples at once) cannot all pass the check and overshoot the cap together.

        Checked and charged on this turn and on every turn it was started from, like cost
        (F30): a delegated sub-turn gets a fresh budget of its own, so without walking the
        parent chain each delegation would reset the root turn's engine ceiling.
        """
        chain: list[TurnBudget] = []
        budget: TurnBudget | None = self
        while budget is not None:
            chain.append(budget)
            budget = budget.parent
        for budget in chain:
            if (
                budget.max_engine_generations
                and budget.engine_generations_used >= budget.max_engine_generations
            ):
                raise BudgetExceededError(
                    "turn exceeded its engine generation budget",
                    details={
                        "limit": budget.max_engine_generations,
                        "used": budget.engine_generations_used,
                        "scope": "engine",
                    },
                )
        for budget in chain:
            budget.engine_generations_used += 1

    def check_cost(self) -> None:
        """The spend ceilings alone -- dollars, and tokens -- of this turn and of every turn it
        was started from (F30, KAN-194)."""
        budget: TurnBudget | None = self
        while budget is not None:
            if budget.max_tokens and budget.usage.charged_tokens >= budget.max_tokens:
                raise BudgetExceededError(
                    "turn exceeded its token budget",
                    details={"limit_tokens": budget.max_tokens, "used_tokens": budget.usage.charged_tokens},
                )
            if budget.max_cost_usd and budget.cost_used_usd >= budget.max_cost_usd:
                raise BudgetExceededError(
                    "turn exceeded its cost budget",
                    details={
                        "limit_usd": budget.max_cost_usd,
                        "used_usd": round(budget.cost_used_usd, 6),
                    },
                )
            budget = budget.parent

    def consume(
        self,
        *,
        cost_usd: float = 0.0,
        generation: bool = True,
        usage: TokenUsage | None = None,
        purpose: str = "answer",
    ) -> None:
        """Charge one generation's cost and usage; count it against ``max_generations`` if
        ``generation``.

        The count bounds the generations the kernel makes itself (the answer, a schema repair).
        Generations made on the turn's behalf by other engines (``generation=False``) are
        counted against ``max_engine_generations`` instead, when they start
        (:meth:`start_engine_generation`), so a long tool loop cannot leave the answer with no
        generation left. Cost and usage go to this turn and every turn it was started from.
        """
        if generation:
            self.generations_used += 1
        budget: TurnBudget | None = self
        while budget is not None:
            budget.cost_used_usd += cost_usd
            if usage is not None:
                budget.usage.add(usage, purpose)
            budget = budget.parent

    @property
    def remaining_generations(self) -> int:
        return max(0, self.max_generations - self.generations_used)


_AMBIENT_TURN_BUDGET: ContextVar[TurnBudget | None] = ContextVar(
    "aura_turn_budget", default=None
)


def current_turn_budget() -> TurnBudget | None:
    return _AMBIENT_TURN_BUDGET.get()


@contextlib.contextmanager
def turn_budget_scope(budget: TurnBudget) -> Iterator[TurnBudget]:
    """Make ``budget`` the turn budget every generation in the block is charged to (F30).

    Ambient, like the generation deadline and the data classification: the planner, the
    reasoner and the agentic loop call the router without a budget argument, so a budget only
    the kernel's own calls carried left the turn's cost ceiling unenforced for every other
    generation, and the turn's reported cost was that of its last generation alone.
    """
    token = _AMBIENT_TURN_BUDGET.set(budget)
    try:
        yield budget
    finally:
        try:
            _AMBIENT_TURN_BUDGET.reset(token)
        except ValueError:  # pragma: no cover - finalised from another context (see deadline)
            pass


@contextlib.contextmanager
def no_turn_budget() -> Iterator[None]:
    """Run the block charged to no turn: for work that outlives the turn that started it."""
    token = _AMBIENT_TURN_BUDGET.set(None)
    try:
        yield
    finally:
        try:
            _AMBIENT_TURN_BUDGET.reset(token)
        except ValueError:  # pragma: no cover - see `turn_budget_scope`
            pass


def _resolve_budget(budget: TurnBudget | None) -> tuple[TurnBudget | None, bool]:
    """The budget a call is charged to, and whether the caller passed it explicitly.

    An explicit budget is checked in full (generations and cost); the ambient one for cost and
    for its engine-generation cap, which this call then counts against (KAN-107).
    """
    if budget is not None:
        budget.check()
        return budget, True
    ambient = _AMBIENT_TURN_BUDGET.get()
    if ambient is not None:
        ambient.check_cost()
        ambient.start_engine_generation()
    return ambient, False


class ProviderRouter:
    """Routes completion requests across a pool of providers."""

    def __init__(
        self,
        providers: Sequence[LLMProvider],
        *,
        default_policy: RoutingPolicy = RoutingPolicy.BALANCED,
        max_fallbacks: int = 2,
        circuit_failure_threshold: int = 5,
        circuit_open_seconds: float = 30.0,
        clock: Callable[[], float] | None = None,
        metrics: Any = None,
        event_bus: Any = None,
        admission: AdmissionController | None = None,
        default_max_queue: int = -1,
        default_queue_timeout_s: float = 0.0,
        group_limits: Mapping[str, PoolLimits] | None = None,
        user_max_concurrent: int = 0,
        admission_shared: Any = None,
        admission_fallback_divisor: int = 1,
        quota: QuotaTracker | None = None,
        audit: Any = None,
        default_timeout_s: float = 60.0,
        stream_max_s: float = 0.0,
        allow_classification_override: bool = False,
        backups: ChatBackups | None = None,
        spend: DailySpend | None = None,
        choices: ModelChoices | None = None,
    ) -> None:
        """``default_max_queue``/``default_queue_timeout_s``/``user_max_concurrent`` default to
        the pre-P2.4 behaviour (unbounded wait, no per-user quota). Each capacity group's slot
        count is the smallest ``max_concurrency`` among its providers unless ``group_limits``
        names it explicitly. ``quota`` defaults to a tracker with no declared limits: nothing is
        refused by budget, and a ``429`` still benches its provider instead of tripping the
        breaker."""
        if not providers:
            raise ValidationError("ProviderRouter requires at least one provider")
        #: The deadline for a request that names none (``CompletionRequest.timeout_s=None``).
        self._default_timeout_s = default_timeout_s
        #: Whether a request may carry ``classification_override`` (operator switch, off by default).
        self._allow_override = allow_classification_override
        #: The most a stream may run after its first chunk (PP-07); 0 = no total limit. Each
        #: chunk is separately bounded by the request's own timeout, whatever this is.
        self._stream_max_s = stream_max_s
        self._providers: dict[str, LLMProvider] = {p.name: p for p in providers}
        if len(self._providers) != len(providers):
            raise ValidationError("provider names must be unique")

        self._default_policy = default_policy
        self._max_fallbacks = max_fallbacks
        self._clock = clock or time.monotonic
        self._metrics = metrics
        self._events = event_bus

        self._stats: dict[str, ProviderStats] = {
            name: ProviderStats(
                name=name,
                breaker=CircuitBreaker(
                    failure_threshold=circuit_failure_threshold,
                    open_seconds=circuit_open_seconds,
                    now=self._clock,
                    on_change=self._make_circuit_observer(name),
                ),
                latency=LatencyTracker(),
                ttft=LatencyTracker(),
            )
            for name in self._providers
        }
        self._groups: dict[str, str] = {
            name: (p.capabilities.capacity_group or name) for name, p in self._providers.items()
        }
        if admission is None:
            limits: dict[str, PoolLimits] = {}
            for name, provider in self._providers.items():
                group = self._groups[name]
                cap = max(1, provider.capabilities.max_concurrency)
                if group in limits:
                    cap = min(cap, limits[group].max_concurrent)
                limits[group] = PoolLimits(
                    max_concurrent=cap,
                    max_queue=default_max_queue,
                    queue_timeout_s=default_queue_timeout_s,
                )
            limits.update(group_limits or {})
            admission = AdmissionController(
                limits,
                user_max_concurrent=user_max_concurrent,
                clock=self._clock,
                metrics=metrics,
                # R6: fleet-wide slots in the shared cache; None keeps the per-process controller.
                shared=admission_shared,
                fallback_divisor=admission_fallback_divisor,
            )
        self._admission = admission
        self._quota = quota or QuotaTracker(metrics=metrics)
        self._audit = audit
        #: Each provider's own tokenizer (KAN-103/104): the context-window check, the routing
        #: score, the quota reservation and the usage fallback all count with it.
        self._tokenizers: dict[str, Tokenizer] = {
            name: tokenizer_for(p.capabilities.tokenizer, model_id=p.capabilities.model_id)
            for name, p in self._providers.items()
        }
        self._prompt_memo: dict[tuple[int, int], tuple[Any, int]] = {}
        self._quota.track(self._providers)
        #: Who may answer a chat when none of the ordinary candidates can (none by default).
        self._backups = backups or ChatBackups()
        #: Each paid provider's daily dollar cap, over all its work (none by default).
        self._spend = spend or DailySpend()
        declared = {name: p.capabilities for name, p in self._providers.items()}
        self._spend.bind(declared)
        self._backups.bind(declared)
        #: Which models a person may pick. ``None`` (a bare router): any configured one.
        self._choices = choices
        if choices is not None:
            choices.bind(declared, spend=self._spend, backups=self._backups)
        for provider in self._providers.values():
            observe = getattr(provider, "observe_rate_limits", None)
            if callable(observe):
                observe(self._quota.observe_headers)
        #: The last full provider probe, as ``(monotonic time it started, report)``, and the probe
        #: running now. Readiness reads the report instead of calling every provider itself
        #: (``health(max_age_s=...)``); the background refresher keeps it current.
        self._health_report: tuple[float, dict[str, Any]] | None = None
        self._health_probe: asyncio.Task[dict[str, Any]] | None = None
        self._health_refresher: asyncio.Task[None] | None = None
        self._publish_health()

    # -- observation -------------------------------------------------------------------

    def _make_circuit_observer(self, name: str) -> Callable[[CircuitState], None]:
        def observe(state: CircuitState) -> None:
            if self._metrics is not None:
                self._metrics.provider_healthy.labels(provider=name).set(
                    0 if state is CircuitState.OPEN else 1
                )
                if state is CircuitState.OPEN:
                    self._metrics.provider_circuit_opens_total.labels(provider=name).inc()
            if self._events is not None:
                stats = self._stats.get(name)
                self._schedule_event(
                    ProviderHealthChanged(
                        provider=name,
                        healthy=state is not CircuitState.OPEN,
                        circuit_state=str(state),
                        consecutive_failures=stats.breaker.consecutive_failures if stats else 0,
                    )
                )

        return observe

    def _schedule_event(self, event: Any) -> None:
        """Publish without awaiting.

        The circuit-breaker observer is called from synchronous code, and an event bus must never
        be able to fail or delay a routing decision. If no loop is running (unit tests
        constructing a router outside async context), the event is simply dropped.
        """
        if self._events is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._events.publish(event))

    def _publish_health(self) -> None:
        if self._metrics is None:
            return
        for name, stats in self._stats.items():
            self._metrics.provider_healthy.labels(provider=name).set(1 if stats.healthy else 0)

    # -- token estimation (KAN-104) -----------------------------------------------------

    def tokenizer(self, provider: str | LLMProvider | None = None) -> Tokenizer:
        """``provider``'s tokenizer; the first provider's when none is named."""
        name = provider.name if provider is not None and not isinstance(provider, str) else provider
        if name is None:
            name = next(iter(self._providers))
        tokenizer = self._tokenizers.get(name)
        if tokenizer is None:
            caps = self._providers[name].capabilities
            tokenizer = tokenizer_for(caps.tokenizer, model_id=caps.model_id)
        return tokenizer

    def prompt_tokens(
        self, request: CompletionRequest, provider: str | LLMProvider | None = None
    ) -> int:
        """The prompt tokens ``request`` costs ``provider``, images included.

        The one figure the window check, the score and the quota reservation use: the
        provider's tokenizer counting the prompt as sent (``Tokenizer.count_messages``). For the
        provider the context engine was built for, that is the engine's own tokenizer; the
        engine's ``prompt_tokens`` sums parts it counted once each (KAN-105), so it agrees with
        this to within a rounding step per rendered part rather than to the token.
        """
        tokenizer = self.tokenizer(provider)
        conversation = request.conversation
        if provider is not None:
            conversation = conversation.for_provider(
                provider if isinstance(provider, str) else provider.name
            )
        key = (id(conversation), id(tokenizer))
        hit = self._prompt_memo.get(key)
        if hit is not None and hit[0] is conversation:
            count = hit[1]
        else:
            count = tokenizer.count_messages(conversation.messages)
            if len(self._prompt_memo) >= _PROMPT_MEMO_LIMIT:
                self._prompt_memo.clear()
            self._prompt_memo[key] = (conversation, count)
        return count + _image_tokens(request)

    def _settled_usage(
        self,
        request: CompletionRequest,
        name: str,
        usage: TokenUsage | None,
        completion_text: str = "",
        *,
        reported_estimated: bool = False,
    ) -> TokenUsage:
        """The usage to charge the turn: the provider's, or AURA's marked estimate (KAN-106).

        A provider that reported nothing (no usage, or an all-zero one -- no real generation
        costs zero prompt tokens) is charged the router's own figure for the prompt and the
        provider's tokenizer's count of the text it produced, flagged ``estimated``.
        """
        if usage is not None and usage.total_tokens > 0:
            if reported_estimated and not usage.estimated:
                return replace(usage, estimated=True)
            return usage
        tokenizer = self.tokenizer(name)
        return TokenUsage(
            prompt_tokens=self.prompt_tokens(request, name),
            completion_tokens=tokenizer.count(completion_text),
            estimated=True,
        )

    # -- selection ---------------------------------------------------------------------

    def _capability_filter(
        self,
        request: CompletionRequest,
        provider: LLMProvider,
        hint: WorkloadHint | None = None,
        classification: DataClassification | None = None,
        *,
        chat_backup: bool = False,
    ) -> str | None:
        """Return a rejection reason, or ``None`` if the provider qualifies.

        ``chat_backup`` asks for a provider's part as a chat backup, or as a model the person
        picked for a chat although its slot is kept to other work: its workload fence, which
        describes its everyday work, does not apply, and a third party may then receive at most
        INTERNAL content, whatever ceiling its slot was given for that everyday work.

        Every hint-driven check passes a provider that declares nothing, so a configuration
        written before model-level metadata existed filters exactly as it always did.
        """
        caps = provider.capabilities
        hint = hint or effective_workload(request)
        if not caps.is_generative:
            return "not_generative"
        if request.pinned_provider is not None and provider.name != request.pinned_provider:
            return "not_pinned"
        # Before anything else content-related: an unhinted request is INTERACTIVE here
        # (DEFAULT_WORKLOAD), so a provider fenced to the Engineer never receives it (WP6a).
        if not chat_backup and not caps.serves_workload(hint.workload):
            return "workload_not_allowed"
        # Before the content rules below: a provider ``require_local`` already ruled out must not
        # be reported as a content refusal, which would make a down local model look permanent.
        if request.require_local and not caps.is_local:
            return "not_local"
        if hint.modalities and not set(hint.modalities) <= caps.effective_modalities:
            return "modality_unsupported"
        if request.images:
            # Derived from the request itself, not the hint: a caller that attaches images and
            # forgets the hint must still never reach a text-only model (ADR-031).
            if Modality.IMAGE not in caps.effective_modalities:
                return "modality_unsupported"
            # A user's photos never go to a third party, whatever ceiling it was configured with.
            if caps.third_party:
                return "third_party_image"
        if hint.needs_reasoning and caps.pools and not caps.supports_reasoning:
            return "no_reasoning_support"
        if not caps.serves_language(hint.language):
            return "language_unsupported"
        if hint.min_context and caps.context_window < hint.min_context:
            return "context_window_too_small"
        classification = classification or effective_classification(request)
        if chat_backup and caps.third_party and not DataClassification.INTERNAL.permits(classification):
            return "data_classification"
        if not caps.max_data_classification.permits(classification):
            # The one place a ceiling can be passed: this exact provider, named by the person,
            # confirmed by them, with the operator's switch on, and not one that trains on prompts.
            overridden = (
                request.classification_override
                and self._allow_override
                and request.pinned_provider == provider.name
                and not caps.may_train_on_prompts
            )
            if not overridden:
                return "data_classification"
        if request.needs_tools and not caps.supports_tools:
            return "no_tool_support"
        if request.needs_json and not caps.supports_json_mode:
            return "no_json_mode"
        if caps.quality_tier < request.min_quality_tier:
            return "quality_tier_too_low"
        prompt_tokens = self.prompt_tokens(request, provider)
        # The output size this provider would actually be asked for (KAN-99): the payload is
        # clamped to its own max_output_tokens (`ProviderCapabilities.output_budget`, the same
        # call the payload makes), so checking the unclamped request excluded a provider that
        # could serve it -- a 7K-token prompt asking for 2048 on an 8K window whose model
        # answers at most 512. An unset size keeps the 512 assumption it always had.
        output = caps.output_budget(
            request.sampling.max_output_tokens or 512,
            request.preferred_max_output_tokens,
            request.timeout_s,
        )
        needed = prompt_tokens + output
        if caps.context_window < needed:
            return "context_window_too_small"
        return None

    def _score(self, request: CompletionRequest, stats: ProviderStats, policy: RoutingPolicy) -> float:
        """Lower is better. Each policy is a different objective over the same signals.

        The P2.3 metadata enters only through terms that are zero (or unchanged) at their
        defaults: ``speed_tier`` scales the latency *prior* (tier 2 = unchanged), and
        ``gpu_cost``/``memory_cost`` add a resource term (0 = unchanged). Everything self-hosted
        costs $0 per token, so without the resource term CHEAPEST could not tell a 7B from a 70B.
        """
        provider = self._providers[stats.name]
        caps = provider.capabilities
        prior = _LATENCY_PRIOR_MS * _SPEED_TIER_PRIOR.get(caps.speed_tier, 1.0)
        latency = stats.latency.estimate_ms(prior)
        prompt_tokens = self.prompt_tokens(request, provider)
        cost = caps.projected_cost_usd(prompt_tokens, request.sampling.max_output_tokens or 512)
        resource = caps.resource_cost
        # Saturation matters as much as raw speed: a fast provider with a full queue is slow.
        # Queued waiters count too -- they are load the provider has not started yet.
        group = self._groups[stats.name]
        capacity = max(1, self._admission.capacity(group))
        load = (self._admission.inflight(group) + self._admission.queued(group)) / capacity
        load = max(load, stats.inflight / max(1, caps.max_concurrency))

        if policy is RoutingPolicy.LOCAL_FIRST:
            return (0.0 if caps.is_local else 1000.0) + load * 10.0 + latency / 1000.0
        if policy is RoutingPolicy.CHEAPEST:
            return cost * 1000.0 + resource * 10.0 + load * 0.5
        if policy is RoutingPolicy.FASTEST:
            return latency * (1.0 + load)
        if policy is RoutingPolicy.QUALITY_FIRST:
            return (3 - caps.quality_tier) * 1000.0 + cost * 100.0 + resource + load * 5.0
        # BALANCED: normalise each signal to roughly [0, 1] and weight by what users notice.
        # Latency dominates perceived quality; cost is the operational constraint; tier is a
        # tiebreak rather than a driver.
        return (
            0.45 * min(latency / 4000.0, 1.0)
            + 0.30 * min(cost / 0.05, 1.0)
            + 0.15 * load
            + 0.10 * ((3 - caps.quality_tier) / 2.0)
            + 0.05 * min(resource / 10.0, 1.0)
        )

    def _attempt_timeout(
        self, request: CompletionRequest, own_backup: bool = False
    ) -> tuple[float, bool]:
        """This attempt's deadline, and whether the turn's generation budget set it (PP-06).

        The budget only ever shortens an attempt. When it is the binding limit and fires, the
        provider was not given its normal deadline, so the timeout says nothing about its health:
        callers record it as ``turn_deadline``, not as a breaker failure.

        AURA's own backup is exempt from that budget: it is tried because nothing faster is left,
        and it is known to be slow. ``request`` already carries its own deadline.
        """
        assert request.timeout_s is not None  # filled in by `_with_timeout`
        left = None if own_backup else time_left(self._clock)
        if left is not None and left < request.timeout_s:
            return max(left, 0.0), True
        return request.timeout_s, False

    def _budget_spent(self) -> bool:
        left = time_left(self._clock)
        return left is not None and left <= 0

    def _next_chunk_wait(
        self, request: CompletionRequest, started: float, own_backup: bool = False
    ) -> float:
        """How long to wait for a stream's next chunk once output has begun (PP-07).

        A gap longer than the request's own deadline is a stall, whatever the provider's HTTP
        read timeout is (an SDK-based provider may have none). ``stream_max_s`` additionally
        caps the whole stream.
        """
        assert request.timeout_s is not None
        wait = request.timeout_s
        if self._stream_max_s > 0 and not own_backup:
            wait = min(wait, self._stream_max_s - (self._clock() - started))
        return max(wait, 0.0)

    def _with_timeout(self, request: CompletionRequest) -> CompletionRequest:
        """``request`` with its deadline filled in: a request that names none gets this
        router's configured one, never a constant buried in the dataclass."""
        if request.timeout_s is not None:
            return request
        return replace(request, timeout_s=self._default_timeout_s)

    def plan(self, request: CompletionRequest, *, purpose: str | None = None) -> RoutingDecision:
        """Compute the candidate ordering without executing anything.

        Exposed separately so the admin API can answer "what would you do with this request?"
        and so routing can be tested without a provider call.

        ``purpose`` is what the generation is for (:data:`GENERATION_PURPOSES`); ``None`` plans an
        answer. Helper generations never reach a chat backup, and leave a provider's last few
        requests to answers.
        """
        request = self._with_timeout(request)
        policy = request.policy or self._default_policy
        hint = effective_workload(request)
        classification = effective_classification(request)
        wanted = hint.pool
        excluded: dict[str, str] = {}
        members: list[ProviderStats] = []
        fallbacks: list[ProviderStats] = []
        roles = self._backups.roles(request, hint)
        backups: list[str] = []
        helper = purpose is not None and purpose not in ANSWER_PURPOSES
        chatting = hint.workload in CHAT_WORKLOADS
        pinned = request.pinned_provider

        assigned = hint.assigned
        for name, provider in self._providers.items():
            if assigned and name not in assigned:
                # A helper agent's request (ADR-090): only the models named for work this hard.
                excluded[name] = "not_assigned"
                continue
            if provider.capabilities.pick_only and pinned != name and not assigned:
                excluded[name] = "pick_only"
                continue
            if pinned == name and self._choices is not None and self._choices.refusal(name):
                excluded[name] = "not_offered"
                continue
            if name in roles and not assigned:
                reason = self._backup_exclusion(name, request, hint, classification, purpose)
                if reason:
                    excluded[name] = reason
                else:
                    backups.append(name)
                continue
            if self._backups.is_own(name) and pinned != name:
                # Small and slow, and there to be free when everything else is not: no other work.
                excluded[name] = "backup_only"
                continue
            reason = self._capability_filter(
                request, provider, hint, classification,
                chat_backup=self._picked_for_chat(name, request, hint),
            )
            if reason:
                excluded[name] = reason
                continue
            caps = provider.capabilities
            # Pool tiering. With no pool requested, or a generalist provider (no pools
            # declared), there is nothing to tier on -- the legacy behaviour.
            if (
                wanted is not None and caps.pools and wanted not in caps.pools and pinned is None
                and not assigned
            ):
                if hint.strict_pool or not any(p in FALLBACK_POOLS for p in caps.pools):
                    excluded[name] = "pool_mismatch"
                    continue
            stats = self._stats[name]
            if stats.breaker.state is CircuitState.OPEN:
                excluded[name] = "circuit_open"
                continue
            refusal = self._quota.refusal(
                name, self._estimated_tokens(request, provider), user_key=_quota_user(hint)
            )
            if refusal is not None:
                excluded[name] = refusal
                continue
            refusal = self._spend.refusal(
                name, self._worst_case_usd(name, request), pick=pinned is not None
            )
            if refusal is not None:
                excluded[name] = refusal
                continue
            if helper and chatting and self._quota.kept_for_answers(name):
                excluded[name] = "kept_for_answers"
                continue
            if wanted is not None and wanted in caps.pools:
                members.append(stats)
            elif wanted is not None and hint.strict_pool and not assigned:
                excluded[name] = "pool_mismatch"
            else:
                fallbacks.append(stats)

        # Stable secondary sort by name keeps ordering deterministic when scores tie, which
        # makes routing tests reproducible.
        def key(s: ProviderStats) -> tuple[float, str]:
            return (self._score(request, s, policy), s.name)

        members.sort(key=key)
        fallbacks.sort(key=key)
        if assigned:
            # The operator's order is the choice; scores would undo it.
            fallbacks, members = sorted(members + fallbacks, key=lambda s: assigned.index(s.name)), []
        in_order = self._backups.order(
            backups, {n: self.prompt_tokens(request, self._providers[n]) for n in backups}
        ) if backups else ()
        return RoutingDecision(
            candidates=(*(s.name for s in members + fallbacks), *in_order),
            policy=policy,
            excluded=excluded,
            pool=hint.pool_label,
            pool_members=tuple(s.name for s in members),
            data_classification=classification.value,
            backups=in_order,
            last_resort=tuple(n for n in in_order if roles.get(n) == OWN),
        )

    def _picked_for_chat(self, name: str, request: CompletionRequest, hint: WorkloadHint) -> bool:
        """Whether ``request`` is a chat whose person picked ``name``, a slot kept to other work."""
        return (
            self._choices is not None
            and request.pinned_provider == name
            and self._choices.chats(hint.workload, name)
        )

    async def refresh_limits(self, *, choices: bool = True) -> None:
        """Bring what the other processes know up to date: requests and money used, and (for a
        request that names a model, or a list of them) which models are on offer."""
        await self._quota.refresh()
        await self._spend.refresh()
        if choices and self._choices is not None:
            await self._choices.refresh()

    def _backup_exclusion(
        self,
        name: str,
        request: CompletionRequest,
        hint: WorkloadHint,
        classification: DataClassification,
        purpose: str | None,
    ) -> str | None:
        """Why chat backup ``name`` cannot take this request now, or ``None``.

        Not tiered by pool: the pools say what a provider is for on an ordinary day. The person's
        own daily allowance is not charged either: it is their coding allowance.
        """
        provider = self._providers[name]
        reason = self._capability_filter(request, provider, hint, classification, chat_backup=True)
        if reason:
            return reason
        if self._stats[name].breaker.state is CircuitState.OPEN:
            return "circuit_open"
        return (
            self._backups.refusal(name, hint=hint, purpose=purpose)
            or self._quota.refusal(name, self._estimated_tokens(request, provider))
            or self._spend.refusal(name, self._worst_case_usd(name, request))
        )

    def _worst_case_usd(self, name: str, request: CompletionRequest) -> float:
        """The most this request can cost at ``name``: its prompt plus the whole answer allowed,
        by the provider's own account where it has one. 0 for a provider with no daily cap."""
        if not self._spend.capped(name):
            return 0.0
        provider = self._providers[name]
        prompt = self.prompt_tokens(request, provider)
        ask = getattr(provider, "most_it_can_cost_usd", None)
        if callable(ask):
            return ask(request, prompt)
        return provider.capabilities.projected_cost_usd(
            prompt, self._estimated_tokens(request, provider) - prompt
        )

    def _attempt_order(self, decision: RoutingDecision) -> tuple[str, ...]:
        """The providers to try: ordinary candidates up to ``max_fallbacks``, then every backup.

        The backups are not counted against ``max_fallbacks``, which was sized before they
        existed: with two ordinary providers failing first, the last backup would never be tried.
        """
        ordinary = [n for n in decision.candidates if n not in decision.backups]
        return (*ordinary[: self._max_fallbacks + 1], *decision.backups)

    def _for_attempt(
        self, name: str, request: CompletionRequest, decision: RoutingDecision
    ) -> CompletionRequest:
        """``request`` as ``name`` should receive it. A backup answers with its own model, never
        one that was chosen for the provider it stands in for, and AURA's own backup has the
        longer deadline it was configured with. A model the person picked answers as itself too: a
        model promoted for the default provider is not what they chose. A large coding prompt carries a
        shorter version for each provider that could not take the whole of it (ADR-089)."""
        if name in request.conversation.per_provider:
            request = replace(request, conversation=request.conversation.for_provider(name))
        if name not in decision.backups:
            if request.model is not None and request.pinned_provider == name and self._choices is not None:
                return replace(request, model=None)
            return request
        return replace(
            request, model=None, timeout_s=self._backups.timeout_s(name) or request.timeout_s
        )

    def _stands_in(
        self, request: CompletionRequest, decision: RoutingDecision, attempts: Sequence[Mapping[str, Any]],
        served: str,
    ) -> dict[str, Any] | None:
        """Why ``served`` did this instead of a better provider that is only at its limit, and when that one
        is free again; ``None`` when it was the better one's turn to answer or no limit was involved."""
        wanted = effective_workload(request).pool

        def rank(name: str) -> tuple[int, int, int]:
            caps = self._providers[name].capabilities
            return (int(name not in decision.backups), int(wanted is not None and wanted in caps.pools), caps.quality_tier)

        reasons = {**decision.excluded, **{str(a.get("provider")): str(a.get("error") or "") for a in attempts}}
        waits: list[tuple[float, str]] = []
        for name, reason in reasons.items():
            if name == served or name not in self._providers or rank(name) <= rank(served):
                continue
            # A person's own allowance starts again with the day, as the money does.
            wait = (self._spend.wait_s() if reason in ("daily_budget", "user_quota_tpd")
                    else self._quota.wait_s(name, reason))
            if wait is not None:
                waits.append((wait, reason))
        if not waits:
            return None
        wait, reason = min(waits)
        at = datetime.fromtimestamp(math.ceil(self._quota.now() + wait), tz=timezone.utc)
        return {"reason": reason, "retry_at": at.isoformat()}

    def _limit_details(
        self, decision: RoutingDecision, attempts: Sequence[Mapping[str, Any]]
    ) -> dict[str, Any] | None:
        """When some provider could have answered but for a request limit or a budget: that, and
        when the first of them is free again. ``None`` when no limit was involved."""
        reasons = {**decision.excluded}
        for attempt in attempts:
            reasons[str(attempt.get("provider"))] = str(
                attempt.get("error") or attempt.get("reason") or ""
            )
        now = self._quota.now()
        waits = [
            self._spend.wait_s() if reason == "daily_budget"
            else self._quota.wait_s(name, reason)
            for name, reason in reasons.items()
        ]
        known = [w for w in waits if w is not None]
        if not known:
            return None
        wait = max(1.0, min(known))
        return {
            "reason": "limit_reached",
            "retry_after": int(wait) + 1,
            # Whole seconds, rounded up: 23:59:59.999 would be shown as 23:59, not midnight.
            "retry_at": datetime.fromtimestamp(math.ceil(now + wait), tz=timezone.utc).isoformat(),
        }

    def _billed_usd(
        self, name: str, usage: TokenUsage | None, billed: bool
    ) -> float | None:
        """What an attempt really cost, or ``None`` when that is not known (cut off before
        the provider reported it). A request the provider refused cost nothing (``billed``)."""
        if usage is not None and usage.billed_usd is not None:
            return usage.billed_usd
        if usage is not None and usage.total_tokens > 0:
            caps = self._providers[name].capabilities
            return usage.cost_usd(caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd)
        return None if billed else 0.0

    def _estimated_tokens(self, request: CompletionRequest, provider: LLMProvider) -> int:
        """The most this request can cost ``provider`` in tokens: prompt plus the full output cap.

        Matches what the provider will actually be asked for (``BaseProvider``'s effective max
        output), so a budget check never admits a request the provider could then bill past it.
        The prompt is counted with ``provider``'s tokenizer (:meth:`prompt_tokens`), never
        ``len/4``: a ``USER_TPD`` allowance must refuse an Arabic request its real cost exceeds.
        """
        caps = provider.capabilities
        return self.prompt_tokens(request, provider) + caps.output_budget(
            request.sampling.max_output_tokens,
            request.preferred_max_output_tokens,
            request.timeout_s,
        )

    @staticmethod
    def _is_rate_limited(exc: BaseException) -> bool:
        return isinstance(exc, ProviderError) and exc.details.get("status") == 429

    def _record_rate_limited(self, name: str, exc: ProviderError) -> dict[str, Any]:
        """Bench ``name`` until the reset its ``429`` named. Not a health failure.

        Returns the attempt record, so the caller's error names the cooldown rather than reading
        like a crash.
        """
        retry_after = exc.details.get("retry_after_s")
        applied = self._quota.cooldown(name, retry_after)
        # Which limit it was used to be unanswerable afterwards: the reason was in the body only.
        logger.warning(
            "provider is rate limited",
            extra={
                "provider": name,
                "limit": exc.details.get("limit") or "not_named",
                "cooldown_s": round(applied, 1),
                "requests_left": self._quota.requests_left(name),
            },
        )
        stats = self._stats[name]
        stats.total_requests += 1
        if self._metrics is not None:
            self._metrics.llm_requests_total.labels(
                provider=name,
                model=self._providers[name].capabilities.model_id,
                outcome="rate_limited",
            ).inc()
        return {"provider": name, "error": "rate_limited", "cooldown_s": round(applied, 1)}

    def _reserve(
        self, name: str, request: CompletionRequest, *, backup: bool = False
    ) -> tuple[QuotaReservation | None, str | None]:
        return self._quota.try_reserve(
            name, self._estimated_tokens(request, self._providers[name]),
            user_key=None if backup else _quota_user(effective_workload(request)),
        )

    @property
    def restricts_data_classification(self) -> bool:
        """Whether any provider refuses some content (ADR-030 §4).

        False for every self-hosted deployment, which lets callers skip classification work that
        could not change a routing decision. A paid chat backup counts: it takes no private chat.
        So does a paid model that people may pick for a chat although its slot is kept to other work.
        """
        return self._backups.third_party_in_use or (
            self._choices is not None and self._choices.restricts_data
        ) or any(
            p.capabilities.max_data_classification is not DataClassification.SENSITIVE
            for p in self._providers.values()
        )

    @property
    def serves_sensitive(self) -> bool:
        """Whether any configured provider may receive SENSITIVE content -- the class every
        Engineer turn starts at (kernel ``_initial_classification``). Configuration, not a probe:
        a provider that is down still counts, as ``/capabilities`` counts it. Audit E1: without one,
        every Engineer turn is refused, and ``/agents`` now says so before the first send."""
        return any(
            p.capabilities.max_data_classification is DataClassification.SENSITIVE
            for p in self._providers.values() if not p.capabilities.pick_only
        )

    async def _audit_third_party(
        self,
        name: str,
        request: CompletionRequest,
        hint: WorkloadHint,
        usage: TokenUsage | None,
        *,
        streamed: bool,
        result: str = "success",
    ) -> None:
        """Record that a third party received this generation. Never its content.

        Called for every attempt that was dispatched, whatever became of it (F29): a request that
        reached a hosted provider and then failed, timed out or was cancelled still left the
        deployment. ``result`` is the attempt's outcome (``success``, ``error``, ``timeout``,
        ``rate_limited``, ``cancelled``, ``turn_deadline``).

        Best-effort: an audit sink that is down must not fail a generation that already
        happened. The record is the evidence an operator needs to answer "what left, when, for
        whom, at what classification", which is the question the opt-in exists to answer.
        """
        provider = self._providers[name]
        if self._audit is None or not provider.capabilities.third_party:
            return
        from ..ports.runtime import AuditEvent

        try:
            await self._audit.record(
                AuditEvent(
                    action="llm.third_party_generation",
                    actor=hint.user_key or "system",
                    outcome="success" if result == "success" else "failure",
                    resource=name,
                    detail={
                        "result": result,
                        "model": provider.capabilities.model_id,
                        "data_classification": effective_classification(request).value,
                        "prompt_tokens": usage.prompt_tokens if usage else None,
                        "completion_tokens": usage.completion_tokens if usage else None,
                        "streamed": streamed,
                        "workload": hint.workload.value,
                        "may_train_on_prompts": provider.capabilities.may_train_on_prompts,
                    },
                )
            )
        except Exception:  # pragma: no cover - audit must never fail a generation
            pass

    # -- execution ---------------------------------------------------------------------

    async def _admit(self, name: str, hint: WorkloadHint) -> AdmissionTicket:
        """Take a slot in ``name``'s capacity group, waiting in priority order if necessary.

        Raises :class:`OverloadedError` (or :class:`UserConcurrencyLimitError`) straight to the
        caller -- deliberately outside the failover loop's ``except``: saturation is not a
        provider failure, must not count against the circuit breaker, and must not reroute.
        """
        return await self._admission.acquire(
            self._groups[name], priority=hint.priority, user_key=hint.user_key
        )

    def _observe_timing(self, timing: GenerationTiming) -> None:
        # One span per provider attempt (Phase R2). GenerationTiming carries no prompt or
        # response content, so neither does the span.
        record_span(
            "llm.generate",
            duration_ms=timing.total_ms,
            attributes={
                "aura.llm.provider": timing.provider,
                "aura.llm.model": timing.model,
                "aura.llm.pool": timing.pool,
                "aura.llm.outcome": timing.outcome,
                "aura.llm.streamed": timing.streamed,
                "aura.llm.queue_wait_ms": round(timing.queue_wait_ms, 1),
                "aura.llm.ttft_ms": None if timing.ttft_ms is None else round(timing.ttft_ms, 1),
                "aura.llm.prompt_tokens": timing.prompt_tokens,
                "aura.llm.completion_tokens": timing.completion_tokens,
            },
            error=timing.outcome not in ("success", "rate_limited", "cancelled"),
        )
        if self._metrics is None:
            return
        observe = getattr(self._metrics, "observe_generation", None)
        if observe is None:
            return
        try:
            observe(timing)
        except Exception:  # pragma: no cover - metrics must never fail a generation
            pass

    def _timing(
        self,
        name: str,
        hint: WorkloadHint,
        *,
        outcome: str,
        streamed: bool,
        queue_wait_ms: float,
        service_ms: float,
        ttft_ms: float | None = None,
        decode_ms: float | None = None,
        usage: TokenUsage | None = None,
        model: str | None = None,
        purpose: str = "engine",
    ) -> GenerationTiming:
        return GenerationTiming(
            provider=name,
            model=model or self._providers[name].capabilities.model_id,
            pool=hint.pool_label,
            priority=hint.priority,
            outcome=outcome,
            streamed=streamed,
            queue_wait_ms=queue_wait_ms,
            service_ms=service_ms,
            ttft_ms=ttft_ms,
            decode_ms=decode_ms,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            purpose=purpose,
            usage_estimated=bool(usage.estimated) if usage else False,
            cost_usd=self._billed_usd(name, usage, True) or 0.0,
        )

    def _record_success(self, name: str, *, latency_ms: float, ttft_ms: float | None,
                        response: CompletionResponse | None) -> None:
        stats = self._stats[name]
        stats.breaker.record_success()
        stats.latency.observe(latency_ms)
        if ttft_ms is not None:
            stats.ttft.observe(ttft_ms)
        stats.total_requests += 1
        if response is not None:
            stats.total_tokens += response.usage.total_tokens
            stats.total_cost_usd += response.cost_usd
        if self._metrics is not None:
            model = response.model if response else self._providers[name].capabilities.model_id
            self._metrics.llm_requests_total.labels(
                provider=name, model=model, outcome="success"
            ).inc()
            self._metrics.llm_duration.labels(provider=name, model=model).observe(latency_ms / 1000.0)

    @staticmethod
    def _release_probe(stats: ProviderStats, probe: bool) -> None:
        """Give back the half-open probe slot of an attempt that ended without a verdict.

        Only the attempt that took the slot releases it. A non-probe attempt that started while
        the circuit was closed and finished after it half-opened must not free the slot a later
        probe now holds, or two probes would run at once.
        """
        if probe:
            stats.breaker.release_probe()

    def _record_failure(self, name: str, error: BaseException, *, health: bool = True) -> None:
        """Count a failed attempt. Only a ``health`` failure is a verdict for the breaker (F15);
        the caller releases a held probe slot otherwise."""
        stats = self._stats[name]
        if health:
            stats.breaker.record_failure()
        stats.total_requests += 1
        stats.total_failures += 1
        if self._metrics is not None:
            self._metrics.llm_requests_total.labels(
                provider=name,
                model=self._providers[name].capabilities.model_id,
                outcome="error",
            ).inc()

    @staticmethod
    def _log_credential_fault(name: str, exc: BaseException) -> None:
        # An operator's problem, not a provider outage: say so loudly, once per attempt, without
        # opening the circuit for everyone (F15).
        details = getattr(exc, "details", None) or {}
        logger.warning(
            "provider refused its credentials; failing over without opening its circuit",
            extra={
                "provider": name,
                "status": details.get("status"),
                "operation": details.get("operation"),
            },
        )

    async def complete(
        self, request: CompletionRequest, *, budget: TurnBudget | None = None
    ) -> CompletionResponse:
        """Generate, failing over across candidates.

        Raises :class:`AllProvidersFailedError` when every candidate fails, with the per-attempt
        detail an operator needs to tell "all nodes down" from "this request is malformed".
        """
        budget, explicit = _resolve_budget(budget)

        request = self._with_timeout(request)
        purpose = _purpose_of(request, explicit)
        await self.refresh_limits(choices=request.pinned_provider is not None)
        decision = self.plan(request, purpose=purpose)
        if not decision.candidates:
            raise _exhausted(
                "no provider satisfies this request's requirements",
                decision,
                [{"provider": n, "reason": r} for n, r in decision.excluded.items()],
                quota=self._quota,
                pinned=self._pinned_args(request),
                no_local_provider=self._lacks_local_provider(request),
                limit=self._limit_details(decision, ()),
            )

        attempts: list[dict[str, Any]] = []
        order = self._attempt_order(decision)
        hint = effective_workload(request)
        asked = request

        for index, name in enumerate(order):
            backup = name in decision.backups
            own_backup = name in decision.last_resort
            request = self._for_attempt(name, asked, decision)
            if self._budget_spent() and not own_backup:
                # The turn's generation budget is gone (PP-06): no attempt starts that could
                # only be cut short.
                attempts.append({"provider": name, "error": "turn_deadline"})
                if decision.last_resort:
                    continue
                break
            stats = self._stats[name]
            # Read before `allows_request`, which takes the half-open probe slot as a side
            # effect. Nothing awaits in between, so this is the attempt that holds the slot.
            probe = stats.breaker.state is CircuitState.HALF_OPEN
            if not stats.breaker.allows_request():
                attempts.append({"provider": name, "error": "circuit_open"})
                continue

            provider = self._providers[name]
            try:
                ticket = await self._admit(name, hint)
            except BaseException:
                self._release_probe(stats, probe)
                raise
            reservation, refusal = self._reserve(name, request, backup=backup)
            if reservation is None:
                # Another turn spent the budget between planning and admission. Skipped, not
                # failed: nothing was sent, so there is nothing for the breaker to learn.
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                attempts.append({"provider": name, "error": refusal})
                continue
            try:
                spend = await self._spend.reserve(
                    name, self._worst_case_usd(name, request),
                    pick=request.pinned_provider is not None,
                )
            except BaseException:
                self._quota.settle(reservation, 0)
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                raise
            if spend is None:
                self._quota.settle(reservation, 0)
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                attempts.append({"provider": name, "error": "daily_budget"})
                continue
            started = self._clock()
            stats.inflight += 1
            if self._metrics is not None:
                self._metrics.llm_inflight.labels(provider=name).set(stats.inflight)
            outcome = "error"
            response: CompletionResponse | None = None
            used_tokens: int | None = None
            verdict = False
            billed = True
            attempt_timeout, budget_bound = self._attempt_timeout(request, own_backup)
            try:
                response = await asyncio.wait_for(provider.complete(request), timeout=attempt_timeout)
                outcome = "success"
                used_tokens = response.usage.charged_tokens
                elapsed = (self._clock() - started) * 1000.0
                verdict = True
                self._record_success(name, latency_ms=elapsed, ttft_ms=None, response=response)
                if budget is not None:
                    budget.served_by = name
                    budget.stand_in = self._stands_in(request, decision, attempts, name)
                    budget.consume(
                        cost_usd=response.cost_usd,
                        generation=explicit,
                        usage=self._settled_usage(
                            request, name, response.usage, response.text,
                            reported_estimated=bool(
                                (response.raw_metadata or {}).get("usage_estimated")
                            ),
                        ),
                        purpose=purpose,
                    )
                    if backup:
                        budget.backup = self._backups.roles(asked, hint).get(name, "")
                if index > 0:
                    # Attribute the fallback to the provider that actually failed, not to the
                    # one that succeeded -- otherwise the metric points at the healthy node.
                    self._note_fallback(order[index - 1], attempts, budget)
                return replace(response, queue_wait_ms=ticket.queue_wait_ms)
            except asyncio.TimeoutError as exc:
                if budget_bound:
                    # Cut short by the turn's budget, not by the provider's own deadline: no
                    # verdict on its health, and nothing left for a fallback either.
                    outcome = "turn_deadline"
                    attempts.append({
                        "provider": name, "error": "turn_deadline",
                        "timeout_s": round(attempt_timeout, 1),
                    })
                    if decision.last_resort:
                        continue
                    break
                outcome = "timeout"
                verdict = True
                self._record_failure(name, exc)
                attempts.append({"provider": name, "error": "timeout", "timeout_s": request.timeout_s})
            except ProviderError as exc:
                if self._is_rate_limited(exc):
                    outcome = "rate_limited"
                    used_tokens = 0
                    billed = False
                    attempts.append(self._record_rate_limited(name, exc))
                else:
                    fault = _fault_kind(exc)
                    verdict = billed = fault == "health"
                    self._record_failure(name, exc, health=verdict)
                    attempts.append({**_failed_attempt(name, exc, exc.kind), "detail": exc.message})
                    if fault == "credentials":
                        self._log_credential_fault(name, exc)
                        # This provider's configuration, not the request: another can serve it.
                        continue
                    if not exc.retryable and not any(n in decision.backups for n in order[index + 1:]):
                        # A malformed request fails identically everywhere; trying more
                        # providers just multiplies latency and cost. With a chat backup still
                        # to come it is tried all the same: providers differ in what they refuse
                        # (a model id, a format), and a refusal costs nothing.
                        break
            except Exception as exc:  # adapter bug or unexpected transport failure
                verdict = True
                self._record_failure(name, exc)
                attempts.append({"provider": name, "error": type(exc).__name__})
            except asyncio.CancelledError:
                outcome = "cancelled"
                raise
            finally:
                if not verdict:
                    # Cancelled, rate-limited or refused as a bad request: nothing was learned
                    # about the provider's health, but a held probe slot must be given back.
                    self._release_probe(stats, probe)
                self._quota.settle(reservation, used_tokens)
                self._spend.settle(
                    spend,
                    self._billed_usd(name, response.usage if response is not None else None, billed),
                )
                stats.inflight -= 1
                self._admission.release(ticket)
                if self._metrics is not None:
                    self._metrics.llm_inflight.labels(provider=name).set(stats.inflight)
                self._observe_timing(
                    self._timing(
                        name, hint, outcome=outcome, streamed=False, purpose=purpose,
                        queue_wait_ms=ticket.queue_wait_ms,
                        service_ms=(self._clock() - started) * 1000.0,
                        usage=response.usage if response is not None else None,
                        model=response.model if response is not None else None,
                    )
                )
                # Last, after every slot is given back: this await can itself be cancelled, and
                # a cancel landing here must not leak the admission ticket, quota or inflight.
                await self._audit_third_party(
                    name, request, hint, response.usage if response is not None else None,
                    streamed=False, result=outcome,
                )

        raise _exhausted(
            f"all {len(attempts)} provider attempt(s) failed" + _attempt_summary(attempts),
            decision,
            attempts,
            quota=self._quota,
            pinned=self._pinned_args(request),
            limit=self._limit_details(decision, attempts),
        )

    def _lacks_local_provider(self, request: CompletionRequest) -> bool:
        """Whether ``require_local`` can never be met here. Configuration, not health: a local
        provider that is down still counts, so that turn stays retryable."""
        return request.require_local and not any(
            p.capabilities.is_local and p.capabilities.is_generative
            for p in self._providers.values()
        )

    def _pinned_args(self, request: CompletionRequest) -> tuple[str, str, bool] | None:
        """What `_exhausted` needs to explain a pinned turn: the id, its ceiling, and whether this
        deployment lets a person confirm past it. ``None`` for a turn that pinned nothing."""
        name = request.pinned_provider
        if name is None or name not in self._providers:
            return None
        caps = self._providers[name].capabilities
        if caps.third_party and self._picked_for_chat(name, request, effective_workload(request)):
            # The slot's own ceiling is for its everyday work; nobody can confirm past this one.
            return name, DataClassification.INTERNAL.value, False
        allowed = self._allow_override and not caps.may_train_on_prompts
        return name, caps.max_data_classification.value, allowed

    def _note_fallback(
        self,
        failed_provider: str,
        attempts: Sequence[Mapping[str, Any]],
        budget: TurnBudget | None = None,
    ) -> None:
        if budget is not None:
            budget.note_fallback()
        reason = "unknown"
        for attempt in attempts:
            if attempt.get("provider") == failed_provider:
                reason = str(attempt.get("error", "unknown"))
                break
        if self._metrics is not None:
            self._metrics.llm_fallbacks_total.labels(
                from_provider=failed_provider, reason=reason
            ).inc()
        self._schedule_event(
            ProviderFailedOver(from_provider=failed_provider, error_kind=reason)
        )

    async def stream(
        self, request: CompletionRequest, *, budget: TurnBudget | None = None
    ) -> AsyncIterator[StreamChunk]:
        """Stream, failing over **only before the first chunk**.

        The provider port requires adapters to establish their upstream connection before
        yielding, which is what makes a clean pre-first-token failover possible. After the first
        chunk reaches the caller, a failure propagates as an error -- the caller has already seen
        partial output and silently restarting would corrupt it.
        """
        budget, explicit = _resolve_budget(budget)

        request = self._with_timeout(request)
        purpose = _purpose_of(request, explicit)
        await self.refresh_limits(choices=request.pinned_provider is not None)
        decision = self.plan(request, purpose=purpose)
        if not decision.candidates:
            raise _exhausted(
                "no provider satisfies this request's requirements",
                decision,
                [{"provider": n, "reason": r} for n, r in decision.excluded.items()],
                quota=self._quota,
                pinned=self._pinned_args(request),
                no_local_provider=self._lacks_local_provider(request),
                limit=self._limit_details(decision, ()),
            )

        attempts: list[dict[str, Any]] = []
        order = self._attempt_order(decision)
        hint = effective_workload(request)
        asked = request

        for index, name in enumerate(order):
            backup = name in decision.backups
            own_backup = name in decision.last_resort
            request = self._for_attempt(name, asked, decision)
            if self._budget_spent() and not own_backup:
                attempts.append({"provider": name, "error": "turn_deadline"})
                if decision.last_resort:
                    continue
                break
            stats = self._stats[name]
            # As in `complete`: whether this attempt holds the half-open probe slot.
            probe = stats.breaker.state is CircuitState.HALF_OPEN
            if not stats.breaker.allows_request():
                attempts.append({"provider": name, "error": "circuit_open"})
                continue

            provider = self._providers[name]
            # The slot is held for the whole stream: decode is when the model server is busiest.
            # Released in `finally`, which also runs when the consumer stops iterating early
            # (client disconnect -> aclose()) -- that is what keeps a dropped stream from leaking.
            try:
                ticket = await self._admit(name, hint)
            except BaseException:
                self._release_probe(stats, probe)
                raise
            reservation, refusal = self._reserve(name, request, backup=backup)
            if reservation is None:
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                attempts.append({"provider": name, "error": refusal})
                continue
            try:
                spend = await self._spend.reserve(
                    name, self._worst_case_usd(name, request),
                    pick=request.pinned_provider is not None,
                )
            except BaseException:
                self._quota.settle(reservation, 0)
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                raise
            if spend is None:
                self._quota.settle(reservation, 0)
                self._admission.release(ticket)
                self._release_probe(stats, probe)
                attempts.append({"provider": name, "error": "daily_budget"})
                continue
            verdict = False
            billed = True
            used_tokens: int | None = None
            started = self._clock()
            first_chunk_at: float | None = None
            last_chunk_at: float | None = None
            emitted = False
            outcome = "error"
            usage: TokenUsage | None = None
            observed: TokenUsage | None = None
            #: The streamed text, kept only to estimate completion tokens when the provider
            #: reports no usage (KAN-106).
            deltas: list[str] = []
            stats.inflight += 1
            if self._metrics is not None:
                self._metrics.llm_inflight.labels(provider=name).set(stats.inflight)
            attempt_timeout, budget_bound = self._attempt_timeout(request, own_backup)

            try:
                iterator = provider.stream(request).__aiter__()
                # Pull the first chunk here, inside the failover loop: an error raised now is
                # still recoverable because nothing has reached the caller.
                try:
                    first = await asyncio.wait_for(iterator.__anext__(), timeout=attempt_timeout)
                except StopAsyncIteration:
                    first = None

                if index > 0:
                    self._note_fallback(order[index - 1], attempts, budget)
                if backup and budget is not None:
                    budget.backup = self._backups.roles(asked, hint).get(name, "")

                if first is not None:
                    first_chunk_at = last_chunk_at = self._clock()
                    emitted = True
                    usage = first.usage
                    if first.delta:
                        deltas.append(first.delta)
                    yield first
                    while True:
                        # Bounded per chunk and in total (PP-07). The timeout scopes only the
                        # wait for the provider, never the `yield`, so time the consumer spends
                        # with a chunk is not charged to the provider.
                        try:
                            async with asyncio.timeout(
                                self._next_chunk_wait(request, started, own_backup)
                            ):
                                chunk = await iterator.__anext__()
                        except StopAsyncIteration:
                            break
                        last_chunk_at = self._clock()
                        if chunk.usage is not None:
                            usage = chunk.usage
                        if chunk.delta:
                            deltas.append(chunk.delta)
                        yield chunk

                outcome = "success"
                if usage is not None:
                    used_tokens = usage.charged_tokens
                elapsed = (self._clock() - started) * 1000.0
                ttft = (first_chunk_at - started) * 1000.0 if first_chunk_at else None
                verdict = True
                stats.breaker.record_success()
                stats.latency.observe(elapsed)
                if ttft is not None:
                    stats.ttft.observe(ttft)
                    if self._metrics is not None:
                        self._metrics.llm_ttft.labels(
                            provider=name, model=provider.capabilities.model_id
                        ).observe(ttft / 1000.0)
                stats.total_requests += 1
                if usage is not None:
                    stats.total_tokens += usage.total_tokens
                if self._metrics is not None:
                    self._metrics.llm_requests_total.labels(
                        provider=name, model=provider.capabilities.model_id, outcome="success"
                    ).inc()
                # What the series count when the provider reported nothing: the same marked estimate the
                # turn is charged. ``usage`` stays as reported, which is what the daily cap settles on.
                charged = self._settled_usage(request, name, usage, "".join(deltas))
                observed = charged
                if budget is not None:
                    caps = provider.capabilities
                    cost = (
                        charged.billed_usd if charged.billed_usd is not None
                        else charged.cost_usd(caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd)
                    )
                    budget.served_by = name
                    budget.stand_in = self._stands_in(request, decision, attempts, name)
                    budget.consume(
                        cost_usd=cost, generation=explicit, usage=charged, purpose=purpose
                    )
                return
            except asyncio.CancelledError:
                outcome = "cancelled"
                raise
            except GeneratorExit:
                # The consumer closed the stream early (client went away). Not a provider
                # failure; the slot is released below.
                outcome = "cancelled"
                raise
            except Exception as exc:
                # asyncio.CancelledError is a BaseException and deliberately not caught -- a
                # cancelled turn must unwind, not fail over to another provider.
                if not emitted and self._is_rate_limited(exc):
                    # A 429 arrives before any output, so moving on is still clean.
                    outcome = "rate_limited"
                    used_tokens = 0
                    billed = False
                    attempts.append(self._record_rate_limited(name, exc))
                    continue
                if not emitted and budget_bound and isinstance(exc, asyncio.TimeoutError):
                    # As in `complete`: the turn's budget cut this short, not the provider.
                    outcome = "turn_deadline"
                    attempts.append({
                        "provider": name, "error": "turn_deadline",
                        "timeout_s": round(attempt_timeout, 1),
                    })
                    if decision.last_resort:
                        continue
                    break
                fault = _fault_kind(exc)
                verdict = fault == "health"
                billed = verdict or emitted
                self._record_failure(name, exc, health=verdict)
                kind = getattr(exc, "kind", None) or (
                    "timeout" if isinstance(exc, asyncio.TimeoutError) else type(exc).__name__
                )
                attempts.append(_failed_attempt(name, exc, kind))
                if emitted:
                    # Output already reached the caller. Failover here would duplicate text.
                    raise ProviderError(
                        f"{name}: stream failed after partial output",
                        provider=name,
                        model=provider.capabilities.model_id,
                        cause=exc,
                        retryable=False,
                        details={"partial_output": True},
                    ) from exc
                if fault == "credentials":
                    self._log_credential_fault(name, exc)
                    continue
                if (
                    isinstance(exc, ProviderError) and not exc.retryable
                    and not any(n in decision.backups for n in order[index + 1:])
                ):
                    break  # as in `complete`
            finally:
                if not verdict:
                    # Cancelled, closed by the consumer, rate-limited or refused as a bad
                    # request: see `complete`.
                    self._release_probe(stats, probe)
                self._quota.settle(reservation, used_tokens)
                self._spend.settle(spend, self._billed_usd(name, usage, billed))
                stats.inflight -= 1
                self._admission.release(ticket)
                if self._metrics is not None:
                    self._metrics.llm_inflight.labels(provider=name).set(stats.inflight)
                self._observe_timing(
                    self._timing(
                        name, hint, outcome=outcome, streamed=True, purpose=purpose,
                        queue_wait_ms=ticket.queue_wait_ms,
                        service_ms=(self._clock() - started) * 1000.0,
                        ttft_ms=(first_chunk_at - started) * 1000.0 if first_chunk_at else None,
                        decode_ms=(
                            (last_chunk_at - first_chunk_at) * 1000.0
                            if first_chunk_at is not None and last_chunk_at is not None
                            else None
                        ),
                        usage=observed or usage,
                    )
                )
                # Last, after every slot is given back: see `complete`.
                await self._audit_third_party(
                    name, request, hint, usage, streamed=True, result=outcome
                )

        raise _exhausted(
            f"all {len(attempts)} provider attempt(s) failed before streaming began"
            + _attempt_summary(attempts),
            decision,
            attempts,
            quota=self._quota,
            pinned=self._pinned_args(request),
            limit=self._limit_details(decision, attempts),
        )

    # -- introspection and lifecycle ---------------------------------------------------

    @property
    def allows_classification_override(self) -> bool:
        """Whether a person may confirm sending content above a pinned model's data ceiling."""
        return self._allow_override

    @property
    def provider_names(self) -> tuple[str, ...]:
        """The providers AURA may use by itself. A model only a person can pick is not one of them
        (:meth:`get` finds it by name all the same)."""
        return tuple(n for n, p in self._providers.items() if not p.capabilities.pick_only)

    def get(self, name: str) -> LLMProvider | None:
        return self._providers.get(name)

    def stats(self) -> list[dict[str, Any]]:
        admission = self._admission.snapshot()
        out: list[dict[str, Any]] = []
        for name, s in self._stats.items():
            snap = s.snapshot()
            caps = self._providers[name].capabilities
            snap["pools"] = [p.value for p in caps.pools]
            snap["model_revision"] = caps.model_revision or None
            snap["capacity_group"] = self._groups[name]
            snap["admission"] = admission.get(self._groups[name])
            snap["quota"] = self._quota.snapshot(name)
            snap["max_data_classification"] = caps.max_data_classification.value
            snap["third_party"] = caps.third_party
            snap["pick_only"] = caps.pick_only
            snap["may_train_on_prompts"] = caps.may_train_on_prompts
            out.append(snap)
        return out

    def catalog(self) -> list[dict[str, Any]]:
        """What each provider can do and whether it is serving right now, for a *person* to see.

        Capabilities and circuit state only. Never an endpoint, a key, a cost, a capacity or an
        operator's pool and group settings: those are ``stats()``'s, for administrators. ``state`` is
        this worker's own circuit view, like ``stats()``'s.
        """
        out: list[dict[str, Any]] = []
        for name, provider in self._providers.items():
            caps = provider.capabilities
            state = self._stats[name].breaker.state
            out.append({
                "id": name,
                "model": caps.model_id,
                "local": caps.is_local,
                "state": str(state),
                "available": state is not CircuitState.OPEN,
                "context_window": caps.context_window,
                "max_output_tokens": caps.max_output_tokens,
                "supports": {
                    "streaming": caps.supports_streaming,
                    "tools": caps.supports_tools,
                    "json_mode": caps.supports_json_mode,
                    "vision": caps.supports_vision,
                    "reasoning": caps.supports_reasoning,
                },
                "modalities": [str(m) for m in caps.modalities],
                "languages": list(caps.languages),
                "quality_tier": caps.quality_tier,
                "speed_tier": caps.speed_tier,
                "privacy": {
                    "third_party": caps.third_party,
                    "max_data_classification": caps.max_data_classification.value,
                    "may_train_on_prompts": caps.may_train_on_prompts,
                },
            })
        return out

    @property
    def admission(self) -> AdmissionController:
        return self._admission

    @property
    def quota(self) -> QuotaTracker:
        return self._quota

    def room_tokens(self, name: str) -> int | None:
        """What today's token allowances leave ``name`` for the turn being served now, whose person the
        ambient workload names (:meth:`QuotaTracker.room_tokens`)."""
        hint = current_workload()
        return self._quota.room_tokens(name, user_key=_quota_user(hint) if hint is not None else None)

    @property
    def backups(self) -> ChatBackups:
        return self._backups

    @property
    def spend(self) -> DailySpend:
        return self._spend

    @property
    def choices(self) -> ModelChoices | None:
        return self._choices

    def pick_limit(self, name: str) -> dict[str, Any] | None:
        """When ``name`` is out of requests or budget for picks right now: when it is free again, as
        :meth:`_limit_details` words it. Judged by a short message, so it can still refuse a long one."""
        probe = self._with_timeout(CompletionRequest(
            conversation=Conversation.of([Message.user("")]), pinned_provider=name,
        ))
        refusal = self._quota.refusal(
            name, self._estimated_tokens(probe, self._providers[name])
        ) or self._spend.refusal(name, self._worst_case_usd(name, probe), pick=True)
        if refusal is None:
            return None
        return self._limit_details(
            RoutingDecision(candidates=(), policy=self._default_policy, excluded={name: refusal}), ()
        )

    async def health(self, *, max_age_s: float | None = None) -> dict[str, Any]:
        """Every provider's health, updating the health gauge.

        With no ``max_age_s`` this probes every provider now. With one, it returns the last full
        probe if that started no more than ``max_age_s`` ago, and otherwise waits for a fresh
        one -- joining a probe already running rather than starting a second.

        Readiness passes ``max_age_s``. Probing live on every ``/health/ready`` made the check as
        slow as the slowest provider, and right after a deploy each worker's first probe also
        opened every provider's connection: measured on Railway, that pushed readiness to
        2.5-3.0 s and the 3 s synthetic check timed out (Dec 2026). The refresher
        (``start_health_refresh``) keeps the report fresh in the background.
        """
        if max_age_s is None:
            return await self._probe_all()
        last = self._health_report
        if last is not None and self._clock() - last[0] <= max_age_s:
            return copy.deepcopy(last[1])
        return copy.deepcopy(await self._shared_probe())

    async def _shared_probe(self) -> dict[str, Any]:
        """One full probe at a time: callers that arrive while one runs wait for that one."""
        task = self._health_probe
        if task is None or task.done():
            task = self._health_probe = asyncio.get_running_loop().create_task(self._probe_all())
        # Shielded: a caller that gives up (a readiness request cancelled by its client) must not
        # cancel the probe the refresher and other callers are waiting on.
        return await asyncio.shield(task)

    def start_health_refresh(self, interval_s: float) -> bool:
        """Probe every provider now and then every ``interval_s``, in the background.

        The first probe runs at once, so a new worker opens its provider connections while it
        starts rather than inside the first readiness check after a deploy. Idempotent; returns
        whether it started a refresher. Needs a running event loop.
        """
        if interval_s <= 0:
            return False
        if self._health_refresher is not None and not self._health_refresher.done():
            return False
        self._health_refresher = asyncio.get_running_loop().create_task(
            self._refresh_health(interval_s), name="provider-health-refresh"
        )
        return True

    async def _refresh_health(self, interval_s: float) -> None:
        while True:
            try:
                await self._shared_probe()
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - defensive; each probe catches its own errors
                logger.exception("provider health refresh failed; readiness will probe on its own")
            await asyncio.sleep(interval_s)

    async def stop_health_refresh(self) -> None:
        """Stop the refresher and any probe it started. Idempotent; never raises."""
        tasks = [t for t in (self._health_refresher, self._health_probe) if t is not None]
        self._health_refresher = self._health_probe = None
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    async def _probe_all(self) -> dict[str, Any]:
        """Probe every provider AURA uses by itself concurrently, updating the health gauge. A model
        only a person can pick runs on the account of one of those, and its host being down is no reason
        to call this deployment unready."""
        started = self._clock()

        async def probe(name: str, provider: LLMProvider) -> tuple[str, dict[str, Any]]:
            # `is_local` is what `require_local` filters on, so a caller that needs a local
            # provider can tell from readiness whether one is up.
            is_local = provider.capabilities.is_local
            if provider.capabilities.passive_health:
                return name, self._passive_health(name, is_local=is_local)
            try:
                status = await asyncio.wait_for(provider.health(), timeout=10.0)
                return name, {
                    "healthy": status.healthy,
                    "detail": status.detail,
                    "latency_ms": round(status.latency_ms, 1),
                    "is_local": is_local,
                }
            except Exception as exc:
                return name, {"healthy": False, "detail": type(exc).__name__, "latency_ms": None,
                              "is_local": is_local}

        results = await asyncio.gather(*(probe(n, self._providers[n]) for n in self.provider_names))
        report = dict(results)
        if self._metrics is not None:
            for name, status in report.items():
                self._metrics.dependency_up.labels(dependency=f"provider:{name}").set(
                    1 if status["healthy"] else 0
                )
        # Stamped with when it started, so a report is never younger than what it saw.
        self._health_report = (started, report)
        return report

    def _passive_health(self, name: str, *, is_local: bool) -> dict[str, Any]:
        """What readiness may say about a provider it must not call (``health_probe=passive``).

        Only real generations move the breaker, so this is the provider's health as traffic
        last found it. A provider no turn has used yet reads healthy: "not known to be broken"
        is the honest reading of a sleeping server, and calling it to find out would wake it.
        The ``probe`` field tells a reader that this was not a live check.
        """
        stats = self._stats.get(name)
        if stats is None:
            return {"healthy": True, "detail": "passive: no traffic yet", "latency_ms": None,
                    "is_local": is_local, "probe": "passive"}
        latency = stats.latency.value_ms
        if stats.total_requests == 0:
            detail = "passive: no traffic yet"
        else:
            detail = (
                f"passive: circuit {stats.breaker.state}, "
                f"{stats.breaker.consecutive_failures} consecutive failures"
            )
        return {
            "healthy": stats.healthy,
            "detail": detail,
            "latency_ms": round(latency, 1) if latency else None,
            "is_local": is_local,
            "probe": "passive",
        }

    def reset_circuit(self, name: str) -> None:
        """Manual recovery, exposed to admins for when a provider is known to be fixed."""
        stats = self._stats.get(name)
        if stats is None:
            raise ValidationError(f"unknown provider {name!r}", details={"known": list(self._providers)})
        stats.breaker.reset()

    async def close(self) -> None:
        await self.stop_health_refresh()
        await asyncio.gather(
            *(p.close() for p in self._providers.values()), return_exceptions=True
        )
