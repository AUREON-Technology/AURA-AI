"""Domain error taxonomy.

Every failure in AURA is one of these. Adapters translate vendor exceptions
(``qdrant_client.http.exceptions.UnexpectedResponse``, ``google.api_core.exceptions``,
``httpx.ConnectError``, ...) into a domain error at the adapter boundary, so no engine ever
sees a vendor type and no ``except Exception`` is needed to guess what went wrong.

This replaces the pattern found throughout ``aura_backend/services`` (47 sites) where any
failure is logged and an empty result is returned -- making "the vector store is down"
indistinguishable from "nothing matched". See ``docs/analysis/04-technical-debt-report.md``
TD-09.

Each error carries:
  ``kind``      -- a stable machine-readable slug used as a metric label and in API responses.
  ``retryable`` -- whether the *same* call could plausibly succeed on retry.
  ``details``   -- structured context, never free text the caller has to parse.

``kind`` values are deliberately low-cardinality: they are used as Prometheus labels.
"""

from __future__ import annotations

from typing import Any, Mapping

__all__ = [
    "AuraError",
    "ConfigurationError",
    "ValidationError",
    "ContextOverflowError",
    "OutputInvalidError",
    "NotFoundError",
    "ConflictError",
    "DataIntegrityError",
    "AuthenticationError",
    "AuthorizationError",
    "RateLimitedError",
    "BudgetExceededError",
    "TimeoutError",
    "DependencyUnavailableError",
    "InferenceUnavailableError",
    "FeatureDisabledError",
    "ProviderError",
    "AllProvidersFailedError",
    "CapabilityUnavailableError",
    "OverloadedError",
    "UserConcurrencyLimitError",
    "ConsentRequiredError",
    "ModelUnavailableError",
    "ModelNotOfferedError",
    "ModelOverrideRequiredError",
    "UserQuotaExhaustedError",
    "EmbeddingError",
    "ExtractionError",
    "ExtractionRefusedError",
    "VectorStoreError",
    "MemoryStoreError",
    "KnowledgeError",
    "IndexNotReadyError",
    "ToolError",
    "ToolNotFoundError",
    "ToolExecutionError", "ToolUpstreamError",
    "ToolTimeoutError",
    "SafetyViolationError",
    "PlanningError",
    "ReasoningError",
    "ExecutionError",
    "EvaluationError",
    "ApprovalRequiredError",
    "ConfirmationInvalidError",
    "TurnStoppedError",
    "CloudRefusedError",
    "CLOUD_REFUSAL_CODES",
    "ClientUpdateRequiredError",
]


class AuraError(Exception):
    """Base class for every error raised by AURA's own code.

    Anything that escapes as a non-``AuraError`` is, by definition, a bug or an
    untranslated vendor exception -- the gateway logs those at ``error`` with a stack trace and
    returns 500, while ``AuraError`` subclasses map to specific status codes.
    """

    kind: str = "internal_error"
    retryable: bool = False
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        cause: BaseException | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = dict(details or {})
        self.cause = cause
        if retryable is not None:
            self.retryable = retryable

    def to_dict(self) -> dict[str, Any]:
        """Serialisable form for API responses. Never includes the cause's message, which
        may contain vendor internals or fragments of user content."""
        return {
            "error": self.kind,
            "message": self.message,
            "retryable": self.retryable,
            "details": self.details,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"{type(self).__name__}(kind={self.kind!r}, message={self.message!r}, details={self.details!r})"


# --------------------------------------------------------------------------------------
# Configuration and input
# --------------------------------------------------------------------------------------


class ConfigurationError(AuraError):
    """The deployment is misconfigured. Raised at startup wherever possible, so the process
    fails fast rather than serving degraded traffic (see ``config/settings.py``)."""

    kind = "configuration_error"
    http_status = 500


class ValidationError(AuraError):
    kind = "validation_error"
    http_status = 422


class ClientUpdateRequiredError(AuraError):
    """An installed app's build is below the minimum a SuperAdmin set for its platform (426).

    Raised by the gateway's client-version check (``api/client_updates.py``) before any route runs.
    ``details`` carries ``platform``, ``build`` and ``min_build``; the app shows its update screen."""

    kind = "client_update_required"
    http_status = 426


class PayloadTooLargeError(AuraError):
    """An upload is larger than the route accepts (413). Raised by ``api/uploads.read_upload`` the moment
    the bytes read pass the limit, so an oversized body is refused without being held in memory.
    ``details`` carry ``limit_bytes`` and a ``reason`` code, never any of the content."""

    kind = "payload_too_large"
    http_status = 413


class ContextOverflowError(AuraError):
    """A turn's irreducible prompt -- instructions, fence rules, pinned notes and the user's own
    message, after every history message, summary, memory, document and tool output that could
    go has gone -- does not fit the context window with room left to answer (KAN-99).

    Raised instead of sending a prompt the provider would reject or truncate. ``details`` names
    token counts only, never content.
    """

    kind = "context_overflow"
    http_status = 413


class OutputInvalidError(AuraError):
    """A turn asked for structured output and the model's answer did not match the schema even
    after one repair (AR-6). ``details["errors"]`` names paths, never values."""

    kind = "output_invalid"
    http_status = 422


class NotFoundError(AuraError):
    kind = "not_found"
    http_status = 404


class ConflictError(AuraError):
    kind = "conflict"
    http_status = 409


class DataIntegrityError(AuraError):
    """Stored data failed an integrity check -- e.g. an encrypted-at-rest value whose
    authentication tag does not verify (tampered, truncated, copied from another row, or sealed
    under a key that is no longer configured; see ``adapters/field_crypto.py``).

    Not retryable: the same bytes will fail the same way. Never recovered from by returning the
    raw stored value, which would present ciphertext (or an attacker's substitution) as data.
    """

    kind = "data_integrity_error"
    http_status = 500


# --------------------------------------------------------------------------------------
# Access control
# --------------------------------------------------------------------------------------


class AuthenticationError(AuraError):
    kind = "authentication_error"
    http_status = 401


class AuthorizationError(AuraError):
    kind = "authorization_error"
    http_status = 403


class RateLimitedError(AuraError):
    """Includes ``retry_after`` seconds so the gateway can set the header rather than
    leaving the client to guess."""

    kind = "rate_limited"
    http_status = 429
    retryable = True

    def __init__(self, message: str, *, retry_after: int = 60, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("retry_after", retry_after)
        super().__init__(message, details=details, **kwargs)
        self.retry_after = retry_after


class BudgetExceededError(AuraError):
    """A cost or token budget was exhausted -- distinct from a rate limit, which is about
    request frequency. Retrying immediately will not help; the budget must reset or be raised."""

    kind = "budget_exceeded"
    http_status = 429


class ApprovalRequiredError(AuraError):
    """A privileged transition (promoting a model version, launching a fine-tune) needs a
    recorded human decision. See ADR-008."""

    kind = "approval_required"
    http_status = 409


class ConfirmationInvalidError(ConflictError):
    """A tool-call confirmation names no pending call this caller may approve: unknown, expired,
    already used, issued to someone else or for another session (ADR-006, F-04).

    Not retryable: a confirmation is one-shot, so the same ids will be refused again. The turn
    has to be re-asked so the server can issue a fresh confirmation for what it would now run.
    """

    kind = "confirmation_invalid"
    http_status = 409


class TurnStoppedError(ConflictError):
    """The caller stopped this turn (``POST /agents/stop-all``, ADR-041). Not retryable as sent:
    the person asked for it to end, so repeating the same request is a new decision, not a retry."""

    kind = "turn_stopped"
    http_status = 409


# --------------------------------------------------------------------------------------
# Infrastructure
# --------------------------------------------------------------------------------------


class TimeoutError(AuraError):  # noqa: A001 - deliberately shadows the builtin within this package
    kind = "timeout"
    http_status = 504
    retryable = True


class DependencyUnavailableError(AuraError):
    """A required downstream (Redis, Postgres, Qdrant, an inference host) is unreachable.

    Raised instead of silently falling back, so the caller decides whether a degraded mode is
    acceptable for *this* operation. Some callers legitimately degrade (a cache miss); none
    should degrade by inventing data.
    """

    kind = "dependency_unavailable"
    http_status = 503
    retryable = True

    def __init__(self, message: str, *, dependency: str, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("dependency", dependency)
        super().__init__(message, details=details, **kwargs)
        self.dependency = dependency


class InferenceUnavailableError(DependencyUnavailableError):
    """A vector store's hosted inference could not embed a write (ADR-081): the model is not
    enabled on the cluster, a quota ran out, or the call timed out. Distinct from the store being
    down, because the caller can still write the same points with vectors it computed itself."""


# --------------------------------------------------------------------------------------
# LLM / embeddings
# --------------------------------------------------------------------------------------


class FeatureDisabledError(AuraError):
    """A capability this install does not have switched on (memory, CAG, the adaptation layer...).

    The one answer for "not configured", so a client reads ``error == "feature_disabled"`` and
    ``details["feature"]`` instead of matching prose. Unlike :class:`DependencyUnavailableError`
    it is not retryable: nothing is down, an operator has not turned it on. A *list* read still
    answers ``200`` with ``"enabled": false`` so a screen can show an empty state; this is for a
    write, or a read of one named thing.
    """

    kind = "feature_disabled"
    http_status = 503
    retryable = False

    def __init__(self, message: str, *, feature: str, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("feature", feature)
        super().__init__(message, details=details, **kwargs)
        self.feature = feature


class ProviderError(AuraError):
    """One provider failed. The router catches this and tries the next candidate; it escapes
    to the caller only via :class:`AllProvidersFailedError`."""

    kind = "provider_error"
    http_status = 502
    retryable = True

    def __init__(self, message: str, *, provider: str, model: str | None = None, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("provider", provider)
        if model:
            details.setdefault("model", model)
        super().__init__(message, details=details, **kwargs)
        self.provider = provider
        self.model = model


def attempt_label(attempt: Mapping[str, Any]) -> str:
    """``provider:error``, then the HTTP status and the provider's own short error code when the
    failure carried them: ``hosted1:provider_error:400:tool_use_failed``. Never message text."""
    parts = [
        str(attempt.get("provider") or "?"),
        str(attempt.get("error") or attempt.get("reason") or "unknown"),
    ]
    if attempt.get("status"):
        parts.append(str(attempt["status"]))
    if attempt.get("code"):
        parts.append(str(attempt["code"]))
    return ":".join(parts)


class AllProvidersFailedError(AuraError):
    """Every candidate provider failed or was unhealthy.

    Unlike the current system -- which falls through to hard-coded mock strings that are
    indistinguishable from a real answer (``services/agent.py:349``) -- this surfaces as an
    explicit error. Fabricating a response is never a fallback.
    """

    kind = "all_providers_failed"
    http_status = 503
    retryable = True

    def __init__(self, message: str, *, attempts: list[dict[str, Any]] | None = None, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("attempts", attempts or [])
        super().__init__(message, details=details, **kwargs)
        self.attempts = attempts or []

    @property
    def reasons(self) -> list[str]:
        """Each attempt in a few words for a log, never message text (:func:`attempt_label`)."""
        return [attempt_label(a) for a in self.attempts if isinstance(a, Mapping)][:8]


class CapabilityUnavailableError(AllProvidersFailedError):
    """No provider allowed to receive this turn's content produced an answer.

    Raised instead of a bare :class:`AllProvidersFailedError` when at least one provider was
    excluded *because of what the turn contains* -- its data classification (ADR-030 §4) or a
    user image a third party may not see (ADR-031) -- and every provider that would accept that
    content was unavailable or failed. The deployment is up; it simply has no capacity for this
    class of content, which is what a chat-only launch looks like when memory, documents, tools
    or images are involved.

    Also raised when a request sets ``require_local`` and no local provider is configured at all
    (``details["reason"] == "no_local_provider"``). A configured local provider that is down is
    the parent's case.

    Not retryable, unlike its parent: sending the same turn again reaches the same providers with
    the same content, and a "try again" button that can never work is worse than none. A
    subclass rather than a sibling so every existing ``except AllProvidersFailedError`` still
    catches it.
    """

    kind = "capability_unavailable"
    http_status = 503
    retryable = False


class OverloadedError(AuraError):
    """A generation was refused at admission because its serving pool is saturated (P2.4).

    Distinct from :class:`AllProvidersFailedError`: nothing is broken, there is simply no capacity
    right now. The request was never sent to a model, so retrying after ``retry_after`` seconds is
    safe and is exactly what the client should do. ``reason`` is one of ``queue_full``,
    ``queue_timeout``, ``preempted`` (evicted from a full queue by a higher-priority request) or
    ``user_quota``.

    Maps to **503** with ``Retry-After``: the server is temporarily unable to serve, not the
    caller misbehaving.
    """

    kind = "overloaded"
    http_status = 503
    retryable = True

    def __init__(
        self,
        message: str,
        *,
        retry_after: int,
        pool: str,
        reason: str,
        **kwargs: Any,
    ) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("retry_after", retry_after)
        details.setdefault("pool", pool)
        details.setdefault("reason", reason)
        super().__init__(message, details=details, **kwargs)
        self.retry_after = retry_after
        self.pool = pool
        self.reason = reason


class UserConcurrencyLimitError(OverloadedError):
    """One user already has their quota of generations running and queued.

    **429**, not 503: capacity may well exist for other users -- this caller is the one who must
    back off. Kept a subclass so code that handles "no capacity, retry later" handles both.
    """

    kind = "user_concurrency_limit"
    http_status = 429


class ConsentRequiredError(AuraError):
    """An Engineer turn from someone who has not agreed to the current Anthropic notice (D-03).

    **403** and not retryable: sending the same turn again changes nothing until the person agrees
    in the app. ``details["current_version"]`` names the notice they need to see.
    """

    kind = "consent_required"
    http_status = 403
    retryable = False


class ModelUnavailableError(AuraError):
    """The model the person pinned for this chat cannot answer it, and nothing else was tried.

    **503**, not retryable as sent: AURA never swaps in a model the person did not choose, so the
    app offers "retry" or "use automatic" instead. ``details["provider"]`` is the pinned id and
    ``details["reason"]`` says why (``circuit_open``, ``modality_unsupported``, ``timeout``, ...).
    """

    kind = "model_unavailable"
    http_status = 503
    retryable = False


class ModelNotOfferedError(ModelUnavailableError):
    """The model a chat asked for is not on offer: unknown here, taken off, hidden or above the price
    line (``llm/choices.py``). The person is told only that; the console says why.

    **409**, with ``details["reason"] == "not_offered"``: another model, or automatic, has to be chosen.
    """

    http_status = 409


class ModelOverrideRequiredError(AuraError):
    """The pinned model may not receive this turn's content unless the person confirms.

    **409**: nothing was sent. ``details`` names the provider, its ceiling and the turn's
    classification, and ``override_allowed`` says whether this deployment lets the person confirm
    at all (``AURA_ALLOW_USER_MODEL_OVERRIDE``). Sent again with ``confirm_model_override`` it runs,
    when allowed.
    """

    kind = "model_override_required"
    http_status = 409
    retryable = False


class UserQuotaExhaustedError(AuraError):
    """This person has used today's token allowance on every provider that could answer (D-05).

    **429**, not retryable as sent: it clears at ``details["reset_at"]`` (the next UTC midnight),
    not after a short back-off. Distinct from :class:`UserConcurrencyLimitError`, which is about
    generations running *at once* and clears in seconds.
    """

    kind = "user_quota_exhausted"
    http_status = 429
    retryable = False


class EmbeddingError(AuraError):
    """Embedding generation failed.

    Critically, this is an *error* and not a zero vector. ``services/rag.py:154`` substitutes
    ``[0.0] * dim`` on failure, which is then written to the vector store and used for search --
    producing a silently unsearchable corpus. See TD-03.
    """

    kind = "embedding_error"
    http_status = 502
    retryable = True


class ExtractionError(AuraError):
    """A structured-extraction call failed upstream (ADR-038): a timeout, a 5xx, a response that
    could not be read. Retryable, because the same call may succeed later.

    ``details`` names the status and a short reason, never the text that was sent, the answers or
    the credential.
    """

    kind = "extraction_error"
    http_status = 502
    retryable = True


class ExtractionRefusedError(ExtractionError):
    """The call was refused before anything left the process: the data scope is above ``internal``
    (``reason="data_ceiling"``) or the capability is off (``reason="not_enabled"``).

    **403** and not retryable: sending the same call again meets the same refusal. A spent daily
    cap is :class:`BudgetExceededError` and a cooldown is :class:`RateLimitedError`, so each keeps
    the status code and the ``retry_after`` the rest of the gateway already understands.
    """

    kind = "extraction_refused"
    http_status = 403
    retryable = False

    def __init__(self, message: str, *, reason: str, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("reason", reason)
        super().__init__(message, details=details, **kwargs)
        self.reason = reason


class VectorStoreError(AuraError):
    kind = "vector_store_error"
    http_status = 502
    retryable = True


class MemoryStoreError(AuraError):
    kind = "memory_store_error"
    http_status = 502
    retryable = True


# --------------------------------------------------------------------------------------
# Knowledge
# --------------------------------------------------------------------------------------


class KnowledgeError(AuraError):
    kind = "knowledge_error"
    http_status = 500


class IndexNotReadyError(KnowledgeError):
    """The index identity required by the current embedding model does not exist yet.

    The correct response is to build it (ADR-007), never to delete and recreate whatever is
    there -- which is what the legacy code does on a dimension mismatch (TD-04/SEC-03).
    """

    kind = "index_not_ready"
    http_status = 503
    retryable = False


# --------------------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------------------


class ToolError(AuraError):
    kind = "tool_error"
    http_status = 500

    def __init__(self, message: str, *, tool: str, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("tool", tool)
        super().__init__(message, details=details, **kwargs)
        self.tool = tool


class ToolNotFoundError(ToolError):
    kind = "tool_not_found"
    http_status = 404


class ToolExecutionError(ToolError):
    kind = "tool_execution_error"
    http_status = 502
    retryable = True


class ToolUpstreamError(ToolExecutionError):
    """A tool failed because a service it called refused or failed, with that failure's own kind.

    ``kind`` is chosen per instance (``authentication_error``, ``authorization_error``,
    ``not_found``, ``rate_limited``, ...) so recovery and the replanner can tell "reconnect the
    account" from "try again later" from "that does not exist" -- all of which used to collapse
    into ``tool_execution_error`` (AG-036).
    """

    def __init__(self, message: str, *, tool: str, kind: str, retryable: bool = False, **kwargs: Any) -> None:
        super().__init__(message, tool=tool, retryable=retryable, **kwargs)
        self.kind = kind


class ToolTimeoutError(ToolError):
    kind = "tool_timeout"
    http_status = 504
    retryable = True


# --------------------------------------------------------------------------------------
# Safety
# --------------------------------------------------------------------------------------


class SafetyViolationError(AuraError):
    """A guard blocked the request or response.

    ``details`` names the guard and the action but deliberately does **not** echo the offending
    content back to the caller -- that would turn the error channel into an oracle for probing
    guard thresholds.
    """

    kind = "safety_violation"
    http_status = 400

    def __init__(self, message: str, *, guard: str, action: str, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details.setdefault("guard", guard)
        details.setdefault("action", action)
        super().__init__(message, details=details, **kwargs)
        self.guard = guard
        self.action = action


# --------------------------------------------------------------------------------------
# Cognition
# --------------------------------------------------------------------------------------


class PlanningError(AuraError):
    kind = "planning_error"
    http_status = 500


class ReasoningError(AuraError):
    kind = "reasoning_error"
    http_status = 500


class ExecutionError(AuraError):
    kind = "execution_error"
    http_status = 500


class EvaluationError(AuraError):
    kind = "evaluation_error"
    http_status = 500


# --------------------------------------------------------------------------------------
# Cloud sessions (ADR-072 decision 2)
# --------------------------------------------------------------------------------------

#: The six reasons a cloud session is refused, each its own code so a client explains it in words.
CLOUD_REFUSAL_CODES: dict[str, int] = {
    "engineer_not_entitled": 403,
    "cloud_unavailable": 503,
    "cloud_not_in_plan": 403,
    "github_not_connected": 403,
    "cloud_consent_required": 403,
    "sandbox_hours_exhausted": 429,
    "sandbox_capacity": 503,
}


class CloudRefusedError(AuraError):
    """A person is not (or is no longer) eligible for the server-side cloud sandbox.

    ``kind`` is the code itself (``engineer_not_entitled``, ``cloud_unavailable``,
    ``cloud_not_in_plan``, ``github_not_connected``, ``cloud_consent_required``, ``sandbox_hours_exhausted`` or
    ``sandbox_capacity``), so a client reads ``error`` instead of matching prose. Only
    ``sandbox_capacity`` is worth retrying. The message never names another person or workspace.
    """

    def __init__(self, code: str, message: str, *, details: Mapping[str, Any] | None = None) -> None:
        if code not in CLOUD_REFUSAL_CODES:
            raise ValueError(f"unknown cloud refusal code {code!r}")
        super().__init__(message, details=details, retryable=code == "sandbox_capacity")
        self.kind = code
        self.http_status = CLOUD_REFUSAL_CODES[code]
        self.code = code
