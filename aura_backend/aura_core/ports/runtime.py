"""Runtime ports: tools, events, clock, audit, telemetry, rate limiting.

These are the seams for everything that is neither a model nor a datastore. Two deserve
explanation:

* **Clock.** Injecting time is what makes memory decay, TTLs, budget windows, and scheduling
  testable without ``sleep`` or ``freezegun``. Every engine that cares about time takes a
  :class:`Clock`.
* **EventBus.** Cross-cutting reactions (audit, metrics, cache invalidation) subscribe rather
  than being called from the engine that caused them. Publication must never fail the caller:
  a broken subscriber cannot break a user's turn.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Awaitable, Callable, Mapping, Protocol, Sequence, runtime_checkable

from ..domain.events import DomainEvent
from ..domain.identifiers import UserId
from ..domain.telemetry import TurnTelemetry
from ..domain.tools import ToolSensitivity, ToolSpec, tool_grant_permits
from ..domain.web_reads import WebReads

__all__ = [
    "Tool",
    "ToolContext",
    "EventBus",
    "Clock",
    "AuditSink",
    "AuditEvent",
    "TelemetrySink",
    "RateLimiter",
    "RateLimitDecision",
    "Closeable",
]


class ToolContext:
    """Everything a tool is allowed to know about its caller.

    Deliberately narrow. A tool receives the acting user, the correlation id, a deadline, and an
    explicit credential resolver -- never the raw request, never the conversation, never other
    users' data. Passing the whole request object into tools is how a tool ends up reading the
    system prompt.

    ``agent_id``, ``allowed_tools``, ``max_sensitivity`` and ``memory_scope`` are the one
    exception to "narrow": they are policy inputs, not caller data, carried here because
    :class:`ToolContext` is the one object that already flows unchanged from the kernel through
    the executor into :meth:`ToolPolicy.evaluate` (Phase C1, ``aura_core/agents/registry.py``).
    ``allowed_tools=None``/``max_sensitivity=None`` mean "no agent-level restriction beyond the
    caller's own capability grants" -- the pre-Phase-C1 behaviour, so every existing caller that
    builds a ``ToolContext`` without them is unaffected. ``allowed_tool_prefixes`` extends a
    non-``None`` ``allowed_tools`` by name prefix (audit T-03); ask :meth:`permits_tool`, never
    ``name in allowed_tools``, so both halves of the grant are honoured.
    """

    __slots__ = (
        "user_id", "correlation_id", "deadline_s", "tainted", "credentials", "metadata",
        "agent_id", "allowed_tools", "allowed_tool_prefixes", "max_sensitivity", "memory_scope",
        "capabilities", "delegation_depth", "knowledge_owner", "session_id", "autonomy", "cancel_event",
        "withheld_capabilities", "journal", "unattended", "taint_sources", "search_result_urls",
        "write_paths", "web_reads", "take_use",
    )

    def __init__(
        self,
        *,
        user_id: UserId,
        correlation_id: str,
        deadline_s: float,
        tainted: bool = False,
        credentials: Mapping[str, str] | None = None,
        metadata: Mapping[str, Any] | None = None,
        agent_id: str | None = None,
        allowed_tools: frozenset[str] | None = None,
        allowed_tool_prefixes: frozenset[str] = frozenset(),
        max_sensitivity: ToolSensitivity | None = None,
        memory_scope: str = "shared",
        capabilities: tuple[str, ...] = (),
        delegation_depth: int = 0,
        knowledge_owner: UserId | None = None,
        session_id: str | None = None,
        autonomy: str = "standard",
        cancel_event: Any = None,
        withheld_capabilities: frozenset[str] = frozenset(),
        unattended: bool = False,
        write_paths: frozenset[str] | None = None,
    ) -> None:
        self.user_id = user_id
        # The conversation this turn belongs to (``None`` for a turn without one). Carried for the
        # session tools (checkpoint save/recall) and the handoff builder; every one of them still
        # scopes by ``user_id`` as well, so a session id is never a capability on its own.
        self.session_id = session_id
        # The user's review profile (ADR-041): ``strict`` | ``standard`` | ``autonomous``. A policy
        # input like ``max_sensitivity``; ``ToolPolicy`` decides what each value means and falls
        # back to ``standard`` for one it does not honour.
        self.autonomy = autonomy
        # Set by the kill switch (``POST /agents/stop-all``) to say "this turn was stopped".
        # Tools never read it; the registry and kernel use it to cancel work in flight.
        self.cancel_event = cancel_event
        # ADR-034: the owner for shareable data (the knowledge tools). ``None`` means ``user_id``.
        self.knowledge_owner = knowledge_owner
        self.correlation_id = correlation_id
        self.deadline_s = deadline_s
        # True when this turn's context contains quarantined content. Side-effecting tools
        # refuse to run in a tainted context without confirmation (ADR-006).
        self.tainted = tainted
        self.credentials = dict(credentials or {})
        self.metadata = dict(metadata or {})
        self.agent_id = agent_id
        self.allowed_tools = allowed_tools
        self.allowed_tool_prefixes = frozenset(allowed_tool_prefixes)
        self.max_sensitivity = max_sensitivity
        self.memory_scope = memory_scope
        # The caller's own capability grants and how many `delegate_to_agent` hops produced this
        # turn -- both policy inputs for delegation (aura_core/tools/delegation.py), same
        # rationale as agent_id/allowed_tools/max_sensitivity above: carried here because
        # ToolContext is the one object that already flows from kernel to tool unchanged.
        self.capabilities = capabilities
        self.delegation_depth = delegation_depth
        #: Capabilities whose tools this turn's persona may not reach, whatever the caller holds
        #: (``domain/tools.py::PERSONA_BOUND_CAPABILITIES``): the persona-level half of a tool's
        #: ``required_capability`` gate, so one persona's tools never ride on another's turn.
        self.withheld_capabilities = frozenset(withheld_capabilities)
        #: The agent loop's :class:`~aura_core.tools.journal.ToolCallJournal` for this run, when it
        #: has one: the registry buffers per-call audit rows and events there instead of awaiting
        #: a write for each (KAN-14, problem 7). ``None`` for every other caller.
        self.journal: Any = None
        #: This run was started by a schedule or a trigger and nobody is there to confirm a side effect
        #: (ADR-077). It is the one input the pre-approval branch of ``ToolPolicy`` needs, so it is a
        #: constructor argument only a runner passes: no request field, header, metadata key or model
        #: output reaches it, and a delegated child context does not inherit it (a child starts held).
        self.unattended: bool = unattended is True
        #: Where this run's taint came from, in order: ``tool:<name>`` for a tool whose output was
        #: untrusted, ``output_guard:<name>`` for a suspected injection. Empty while the run is tainted
        #: only by what it started with (quarantined or third-party context). Recorded in the audit row
        #: of a pre-approved call on a tainted run (DATA-TL-01).
        self.taint_sources: list[str] = []
        #: Every URL ``web_search`` returned in this turn (``tools/websearch.py``). When
        #: ``fetch_url`` may read any public host (``AURA_TOOLS_HTTP_ALLOWED_HOSTS=*``), a turn that
        #: has read outside content may only open these, so injected text cannot steer a fetch to an
        #: address of its own choosing (ADR-042, amendment 1). Shared by nested calls, which run
        #: on this same object (``research_topic``).
        self.search_result_urls: set[str] = set()
        #: The workspace files a helper agent owns (ADR-090). Set, this agent may change nothing else:
        #: ``ToolPolicy`` refuses a side effect that does not name only these. ``None`` for every turn
        #: that is not one part of a divided task.
        self.write_paths: frozenset[str] | None = None if write_paths is None else frozenset(write_paths)
        #: What this turn found and opened on the web. The kernel puts the turn's own record here; a
        #: context built without one (a test, a direct call) has an empty one.
        self.web_reads: WebReads = WebReads()
        #: Set by the registry: ``await take_use(tool_name)`` counts one more use of a tool toward the
        #: person's daily limit and says whether it is allowed. For a tool that does more than one
        #: call's work in a call (``fetch_url`` moving on to another page). ``None``: nothing is counted.
        self.take_use: Any = None

    def for_part(
        self, *, tools: frozenset[str], write_paths: frozenset[str], deadline_s: float,
        own_tools: frozenset[str] = frozenset(),
    ) -> "ToolContext":
        """The context one helper agent works in: this one, with fewer tools and only its own files.
        ``own_tools`` are those the main agent has no grant for because it has a stronger one: ways to
        read the project, given only when this context may run commands there.

        A copy, so what one helper reads taints that helper and not the ones beside it; the kernel
        taints the main agent when the helper's report comes back. It holds no connector sign-ins and
        no prefix grant, and it is one hop further from the person, so it can hand nothing on."""
        child = ToolContext(
            user_id=self.user_id, correlation_id=self.correlation_id, deadline_s=deadline_s,
            tainted=self.tainted, metadata=self.metadata, agent_id=self.agent_id,
            allowed_tools=frozenset(t for t in tools if self.permits_tool(t))
            | (own_tools if self.permits_tool("run_command") else frozenset()),
            max_sensitivity=self.max_sensitivity, memory_scope=self.memory_scope,
            capabilities=self.capabilities, delegation_depth=self.delegation_depth + 1,
            knowledge_owner=self.knowledge_owner, session_id=self.session_id, autonomy=self.autonomy,
            cancel_event=self.cancel_event, withheld_capabilities=self.withheld_capabilities,
            unattended=self.unattended, write_paths=write_paths,
        )
        child.journal = self.journal
        child.taint_sources = list(self.taint_sources)
        child.search_result_urls = set(self.search_result_urls)
        child.web_reads = self.web_reads.for_helper()
        return child

    def permits_tool(self, name: str) -> bool:
        """Whether this turn's agent-level grant (names and prefixes) permits ``name``."""
        return tool_grant_permits(name, self.allowed_tools, self.allowed_tool_prefixes)

    @property
    def persona_ids(self) -> tuple[str, ...]:
        """Every persona id a policy rule scoped to ``personas`` may name for this turn.

        A custom agent runs under ``custom:<id>`` but is its base persona plus narrowing, so a rule
        written for the base must govern it too -- otherwise creating a custom agent would turn an
        operator's deny into a pass (ADR-041: a rule can only make a call stricter; audit AG-007).
        The base rides ``metadata["base_agent_id"]``, set by the kernel for a custom turn.
        """
        ids: list[str] = []
        for candidate in (self.agent_id, self.metadata.get("base_agent_id")):
            if isinstance(candidate, str) and candidate and candidate not in ids:
                ids.append(candidate)
        return tuple(ids)

    @property
    def team_scoped(self) -> bool:
        """Whether this turn runs in a team workspace (ADR-034): its shareable-data owner is a
        ``workspace:`` scope, not the person. A team turn's answer is read by teammates, so it may
        not draw on the person's never-shared data -- memory, goals, Personal-OS records, session
        history, agent runs (``PERSONAL_DATA_TAG``)."""
        return self.knowledge_owner is not None and self.knowledge_owner != self.user_id

    @property
    def timezone(self) -> str | None:
        """The user's IANA zone name for this turn, or ``None`` when the client sent none.

        Caller data rather than a policy input, so it rides ``metadata`` (like ``origin``) and not
        a dedicated slot. The kernel validates it before it gets here; a tool that turns it into a
        ``ZoneInfo`` should still go through ``aura_core.text.timezone.resolve_timezone``.
        """
        value = self.metadata.get("timezone")
        return value if isinstance(value, str) and value else None


@runtime_checkable
class Tool(Protocol):
    """An executable capability.

    ``spec`` is what the model sees; ``execute`` is what the runtime calls. They are separate so
    the model can never receive a callable, and so a spec can be published to a provider without
    the implementation being loaded.
    """

    @property
    def spec(self) -> ToolSpec:
        ...

    async def execute(self, arguments: Mapping[str, Any], context: ToolContext) -> str:
        """Run the tool and return a string result for the model.

        Arguments have already been validated against ``spec.json_schema()`` by the registry, so
        implementations may trust their shape -- but not their *values*: a validated string is
        still attacker-influenced text.

        Raise :class:`~aura_core.domain.errors.ToolExecutionError` on failure. The runtime
        applies the timeout; implementations should still respect ``context.deadline_s`` for
        cooperative cancellation of long operations.
        """
        ...


@runtime_checkable
class EventBus(Protocol):
    """Publish/subscribe for :class:`DomainEvent`."""

    def subscribe(self, event_type: type[DomainEvent], handler: Callable[[DomainEvent], Awaitable[None]]) -> None:
        ...

    async def publish(self, event: DomainEvent) -> None:
        """Deliver to subscribers.

        Must never raise. A subscriber that fails is logged and counted
        (``aura_event_handler_failures_total``) but cannot propagate into the publisher --
        audit logging must not be able to fail a user's request.
        """
        ...


@runtime_checkable
class Closeable(Protocol):
    """An adapter that holds a connection, pool or client and can release it.

    Optional on purpose, and separate from the storage and cache ports: an in-memory adapter has
    nothing to release, and making every port demand a no-op ``close`` would only invite adapters
    that pretend. The composition root closes whatever satisfies this at shutdown (R2.7).

    ``close`` must be idempotent and must not connect: an adapter that never built its client
    returns at once rather than building one to close it.
    """

    async def close(self) -> None: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime:
        """Current time, always timezone-aware UTC."""
        ...

    def monotonic(self) -> float:
        """Monotonic seconds, for durations. Wall-clock deltas are wrong across NTP steps."""
        ...

    async def sleep(self, seconds: float) -> None:
        ...


class AuditEvent:
    """A security-relevant action.

    Distinct from :class:`DomainEvent`: audit records answer "who did what to which resource,
    and what happened", have their own retention policy, and never contain prompt or document
    content.
    """

    __slots__ = ("action", "actor", "actor_role", "resource", "outcome", "correlation_id",
                 "at", "detail", "source_ip")

    def __init__(
        self,
        *,
        action: str,
        actor: str,
        outcome: str,
        resource: str = "",
        actor_role: str = "",
        correlation_id: str = "",
        at: datetime | None = None,
        detail: Mapping[str, Any] | None = None,
        source_ip: str | None = None,
    ) -> None:
        self.action = action
        self.actor = actor
        self.actor_role = actor_role
        self.resource = resource
        self.outcome = outcome
        self.correlation_id = correlation_id
        self.at = at
        self.detail = dict(detail or {})
        self.source_ip = source_ip

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "actor": self.actor,
            "actor_role": self.actor_role,
            "resource": self.resource,
            "outcome": self.outcome,
            "correlation_id": self.correlation_id,
            "at": self.at.isoformat() if self.at else None,
            "source_ip": self.source_ip,
            "detail": self.detail,
        }


@runtime_checkable
class AuditSink(Protocol):
    """Append-only audit log."""

    async def record(self, event: AuditEvent) -> None:
        ...

    async def query(
        self,
        *,
        actor: str | None = None,
        action: str | None = None,
        since: datetime | None = None,
        before: datetime | None = None,
        limit: int = 100,
    ) -> Sequence[AuditEvent]:
        """Newest first. ``before`` (exclusive) pages back: pass the oldest ``at`` of the page
        you hold to get the next one (the console's "Load more", audit A5)."""
        ...

    async def purge_before(self, cutoff: datetime) -> int:
        """Delete events recorded before ``cutoff``; returns how many (retention, audit FSA-016)."""
        ...

    async def pseudonymise_actor(self, actor: str, replacement: str) -> int:
        """Replace ``actor`` with ``replacement`` and drop the source IP on every event it made
        (erasure). The events stay: who did what to the system is a security record; the identity
        in it is personal data. Returns how many were changed."""
        ...


@runtime_checkable
class TelemetrySink(Protocol):
    """Where :class:`TurnTelemetry` goes: Prometheus, structured logs, and durable storage."""

    async def record_turn(self, telemetry: TurnTelemetry) -> None:
        ...

    async def purge_before(self, cutoff: datetime) -> int:
        """Delete turns started before ``cutoff``; returns how many (retention, audit FSA-016)."""
        ...

    async def purge_sessions(self, session_ids: Any) -> int:
        """Delete every turn of the given conversations (erasure); returns how many."""
        ...

    async def get_turn_usage(self, turn_id: str, owner_ref: str) -> dict[str, Any] | None:
        """The usage view of ``turn_id`` if -- and only if -- ``owner_ref`` is its owner's.

        ``None`` for an unknown turn, someone else's turn, a turn recorded without an owner, and
        an empty ``owner_ref``: the caller cannot tell these apart, so a turn id cannot be probed
        for existence. Content-free (see ``TurnTelemetry.usage_view``).
        """
        ...

    async def usage_by_day(
        self, owner_ref: str, *, since: datetime, until: datetime
    ) -> list[dict[str, Any]]:
        """One owner's token use, a row per UTC day (newest first) for turns started in
        ``[since, until)``: ``{day, turns, prompt_tokens, completion_tokens, cost_usd,
        estimated_turns}``. Content-free, like the telemetry it reads, and bounded by its
        retention. An empty ``owner_ref`` has no turns."""
        ...

    async def purge_owner(self, owner_ref: str) -> int:
        """Delete every turn owned by ``owner_ref`` (account erasure); returns how many."""
        ...


class RateLimitDecision:
    """Outcome of a rate-limit check, with the numbers needed for response headers."""

    __slots__ = ("allowed", "limit", "remaining", "retry_after_s", "scope")

    def __init__(
        self,
        *,
        allowed: bool,
        limit: int,
        remaining: int,
        retry_after_s: int = 0,
        scope: str = "",
    ) -> None:
        self.allowed = allowed
        self.limit = limit
        self.remaining = remaining
        self.retry_after_s = retry_after_s
        self.scope = scope

    def __bool__(self) -> bool:
        return self.allowed


@runtime_checkable
class RateLimiter(Protocol):
    """Cost-weighted limiting.

    ``cost`` exists because a health check and a full agent turn are not the same request. The
    legacy limiter counts both as 1 (``main.py:47``), so 100 agent turns per minute per IP is
    the actual limit -- far beyond what the hardware can serve.
    """

    async def check(self, *, key: str, scope: str, cost: int = 1) -> RateLimitDecision:
        ...

    async def reset(self, *, key: str, scope: str) -> None:
        ...
