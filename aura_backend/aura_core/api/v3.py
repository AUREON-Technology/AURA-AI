"""The v3 AI gateway (FastAPI adapter).

A thin adapter, deliberately. It authenticates, applies cost-weighted rate limits, translates
HTTP into :class:`~aura_core.kernel.kernel.TurnRequest`, and translates domain errors into
status codes. Every decision of substance happens in the kernel, which is why the same kernel
runs unchanged from a Celery worker and a CLI.

Mounted alongside v1/v2 (ADR-002): no route here replaces one there, and nothing in
``aura_core`` imports from ``aura_backend.services``. The Flutter client migrates one feature at
a time behind a flag.
"""

# NOTE: deliberately no ``from __future__ import annotations`` here. FastAPI resolves handler
# annotations with ``typing.get_type_hints``, which cannot see the request models defined inside
# ``build_router``'s scope; with postponed evaluation every one of them would be misread as a
# query parameter. Runtime annotations keep the models resolvable.
import asyncio
import base64
import binascii
import hashlib
from dataclasses import replace
import json
import os
from datetime import datetime, timedelta
from typing import Any, AsyncIterator, Literal, Mapping

from ..domain.errors import (
    AuraError,
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    DependencyUnavailableError,
    FeatureDisabledError,
    KnowledgeError,
    NotFoundError,
    OverloadedError,
    RateLimitedError,
    ValidationError,
)
from ..domain.caller_context import MAX_CALLER_CONTEXT, CallerContext
from ..domain.connectors import CONNECTOR_ID_PATTERN, Credential
from ..domain.agent_runs import AgentRunStatus
from ..domain.custom_agents import is_custom_agent_id
from ..domain.identifiers import AgentRunId, CorrelationId, DocumentId, SessionId, TurnId, UserId
from ..domain.cloud_sandbox import (
    CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER,
    CLOUD_CONSENT_NOTICE_KEY,
    CLOUD_CONSENT_NOTICE_VERSION,
)
from ..domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from ..domain.repository_identity import RepositoryIdentity
from ..domain.llm import RoutingPolicy, WorkloadClass
from ..domain.model_settings import SERVER_DEFAULTS, ModelSettings
from ..domain.plans import PlanLimitError
from ..llm.workload import workload_class_for_turn
from ..text.language import CLIENT_LANGUAGE_HEADER, normalize_language
from ..text.timezone import TIMEZONE_HEADER, normalize_timezone
from ..domain.memory import MemoryKind, MemoryQuery
from ..domain.output_schema import check_output_schema
from ..agents.registry import CONDITIONAL_TOOLS
from ..domain.reasoning import ReasoningStrategy
from ..domain.tools import withheld_capabilities
from ..domain.tenancy import WorkspaceContext, WorkspaceKind, workspace_scope
from ..domain.tenancy import can as can_in_workspace
from ..domain.untrusted import MAX_UNTRUSTED_CHARS
from ..kernel.kernel import TurnRequest
from ..tools.cloud_gate import ENGINEER_VIA_PLAN
from ..tools.policy import AUTONOMY_PROFILES
from ..observability.logging import get_logger
from ..ports.cloud_gate import CloudSubject
from ..ports.runtime import AuditEvent
from ..prompts import PIN_SYNC_INTERVAL_S
from ..tools.workspaces import WorkspaceCapacityError
from ..security.rate_limit import extract_client_ip
from .admin import register_admin_ops

__all__ = ["build_router", "build_app", "Principal"]

logger = get_logger("api.v3")

def _first(*values: Any) -> Any:
    """The first value that is not ``None`` (``False`` and ``0`` count as values)."""
    return next((v for v in values if v is not None), None)


#: Most documents one ``DELETE /knowledge/documents?confirm=true`` removes: each removal touches the
#: graph, the indexes and the plan, so a corpus of thousands is cleared by calling again.
BULK_DELETE_LIMIT = 100
#: What ``POST /knowledge/documents/upload`` accepts as a file, by extension (no extension means PDF,
#: as before). Text formats must be UTF-8.
UPLOAD_TYPES = ("pdf", "md", "txt", "html")

def upload_kind(filename: str | None) -> str | None:
    """Which of :data:`UPLOAD_TYPES` an uploaded file is, by extension; ``None`` when it is none of
    them. A name with no extension is a PDF, which is what every earlier client sent."""
    name = (filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if "." not in name:
        return "pdf"
    extension = name.rsplit(".", 1)[-1].lower()
    return {"pdf": "pdf", "md": "md", "markdown": "md", "txt": "txt", "text": "txt",
            "html": "html", "htm": "html"}.get(extension)


#: The role a service-key principal carries (AR-4). Never an admin role, so every admin check
#: refuses it before the route allowlist even has to.
SERVICE_ROLE = "Service"
#: Bound on a caller's response_schema (AR-6): it is rendered into the prompt, so it costs tokens.
_MAX_RESPONSE_SCHEMA_CHARS = 8000


#: A caller's own token for one ``DELEGATED`` connector (AP10, ADR-021): ``<connector id>=<token>``,
#: repeated (or comma-separated) for several. A header rather than the body, so it is never part
#: of what idempotency hashes or what a request log might keep, and it lives for this turn only.
CONNECTOR_TOKEN_HEADER = "x-aura-connector-token"
_MAX_CONNECTOR_TOKENS = 8
_MAX_CONNECTOR_TOKEN_CHARS = 8192


def _client_language(request: Any) -> str | None:
    """The app's display language from ``X-Client-Language`` (``"ar"``/``"en"``), or ``None``."""
    return normalize_language(request.headers.get(CLIENT_LANGUAGE_HEADER))


def _client_timezone(request: Any) -> str | None:
    """The user's IANA zone from ``X-Client-Timezone``, or ``None`` when absent or not a real zone."""
    return normalize_timezone(request.headers.get(TIMEZONE_HEADER))


def _connector_tokens(request: Any) -> dict[str, Credential]:
    """Parse ``X-Aura-Connector-Token``; every error names the problem, never the token."""
    tokens: dict[str, Credential] = {}
    for header in request.headers.getlist(CONNECTOR_TOKEN_HEADER):
        for entry in header.split(","):
            entry = entry.strip()
            if not entry:
                continue
            connector_id, sep, token = entry.partition("=")
            connector_id, token = connector_id.strip(), token.strip()
            if not sep or not CONNECTOR_ID_PATTERN.match(connector_id):
                raise ValidationError(f"{CONNECTOR_TOKEN_HEADER} entries are <connector id>=<token>")
            if not token or len(token) > _MAX_CONNECTOR_TOKEN_CHARS or any(c.isspace() for c in token):
                raise ValidationError("a connector token is empty, too long or contains whitespace",
                                      details={"connector": connector_id})
            if connector_id in tokens:
                raise ValidationError("one token per connector", details={"connector": connector_id})
            tokens[connector_id] = Credential(token)
            if len(tokens) > _MAX_CONNECTOR_TOKENS:
                raise ValidationError("too many connector tokens", details={"limit": _MAX_CONNECTOR_TOKENS})
    return tokens


#: The largest audio ``/voice/transcribe`` accepts. A voice note is short by nature; this is
#: generous headroom, not a target -- unlike ``knowledge.max_document_bytes`` there is no
#: per-deployment setting for it yet. The gateway's body cap for the route is derived from it
#: (``aura_service._apply_http_limits``, INT-112).
MAX_AUDIO_BYTES = 25 * 1024 * 1024


#: How often a quiet stream sends an SSE comment. nginx closes a proxied response after 300 s
#: with no bytes (``proxy_read_timeout``), and planning plus time-to-first-token on the CPU stack
#: can be silent for longer than that (audit F-22).
SSE_KEEPALIVE_S = 15.0


async def with_keepalive(frames: AsyncIterator[bytes], *, interval_s: float) -> AsyncIterator[bytes]:
    """Re-yield ``frames``, inserting an SSE comment line whenever ``interval_s`` passes without
    one. Comment lines (``: ...``) are part of the SSE format and ignored by every compliant
    parser, the client's ``SseFrameParser`` included, so they keep the connection alive without
    becoming events. The producer runs as its own task so a slow frame can be waited on with a
    timeout without cancelling it; it is cancelled if the client goes away."""
    queue: asyncio.Queue = asyncio.Queue()
    done = object()

    async def pump() -> None:
        try:
            async for frame in frames:
                await queue.put(frame)
        finally:
            await queue.put(done)

    producer = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=interval_s)
            except asyncio.TimeoutError:
                yield b": keepalive\n\n"
                continue
            if item is done:
                break
            yield item
        await producer
    finally:
        if not producer.done():
            producer.cancel()


class Principal:
    """The authenticated caller.

    Deliberately minimal: an identity, a role, and granted capabilities. Nothing about the
    transport, no raw token, no provider-specific claims -- so a change of identity provider
    touches only the authenticator.
    """

    __slots__ = (
        "user_id", "email", "role", "capabilities", "service_key", "workspace", "client_platform",
        "email_verified", "device_id",
    )

    def __init__(
        self,
        *,
        user_id: UserId,
        email: str = "",
        role: str = "User",
        capabilities: tuple[str, ...] = (),
        service_key: Any = None,
        workspace: WorkspaceContext | None = None,
        client_platform: str | None = None,
        email_verified: bool = False,
        device_id: str | None = None,
    ) -> None:
        self.user_id = user_id
        self.email = email
        self.role = role
        self.capabilities = capabilities
        # AR-4: set only for a non-human caller authenticated by a service key. Its routes,
        # rate and the absence of memory, session and tools are enforced by this module.
        self.service_key = service_key
        # ADR-034: the workspace this request acts in, membership already checked against the
        # store by the authenticator. ``None`` is the caller's personal scope. It carries a
        # *workspace* role only -- never a platform role or a capability.
        self.workspace = workspace
        # Whether the identity provider vouched for ``email`` (SaaS P1-B). Creating or joining a
        # team requires it; personal use does not.
        self.email_verified = email_verified
        # WP8: ``"desktop"`` only when the access token was issued to the desktop app (a signed
        # claim the authenticator copies); ``None`` for phone, web and every other caller.
        self.client_platform = client_platform
        # The paired device the access token was issued to (a signed claim the authenticator
        # copies), or ``None`` for a token that names none. Lets the host-agent socket say which
        # computer is connected (``execution/runtime_presence.py``).
        self.device_id = device_id

    @property
    def origin(self) -> str:
        """``"desktop"`` for the desktop app, ``"remote"`` for anything else (WP8, D-10). Derived
        only from the signed token, so a phone cannot claim to be the desktop in a request body."""
        return "desktop" if self.client_platform == "desktop" else "remote"

    @property
    def knowledge_owner(self) -> UserId:
        """The owner for shareable data (knowledge, graph): the team's scope inside a team
        workspace, the person's own subject everywhere else. Personal-life data (memory,
        Personal-OS, feedback, runs) always uses :attr:`user_id` instead."""
        if self.workspace is not None and self.workspace.kind is WorkspaceKind.TEAM:
            return UserId(workspace_scope(self.workspace.workspace_id))
        return self.user_id

    @classmethod
    def for_service(cls, key: Any) -> "Principal":
        return cls(user_id=UserId(key.principal_id), role=SERVICE_ROLE, service_key=key)

    @property
    def is_service(self) -> bool:
        return self.service_key is not None

    @property
    def is_admin(self) -> bool:
        return self.role in ("Admin", "SuperAdmin")

    @property
    def is_super_admin(self) -> bool:
        return self.role == "SuperAdmin"


def build_router(container: Any, *, authenticator: Any, rate_limiter: Any = None) -> Any:
    """Construct the ``/api/v3`` router.

    ``authenticator`` is a callable ``(request) -> Principal``, injected rather than imported so
    the gateway works with the existing Firebase/JWT verification during migration and with
    whatever replaces it afterwards.
    """
    try:
        from fastapi import (
            APIRouter,
            Body,
            Depends,
            File,
            Form,
            HTTPException,
            Query,
            Request,
            Response,
            UploadFile,
        )
        from fastapi.responses import JSONResponse, StreamingResponse
        from pydantic import BaseModel, Field
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("FastAPI and pydantic are required for the HTTP gateway") from exc

    router = APIRouter(prefix="/api/v3", tags=["aura v3"])
    settings = container.settings

    # -- request models ----------------------------------------------------------------

    class ContextEntry(BaseModel):
        #: AR-5: one piece of caller-supplied evidence. Shape is re-checked by `CallerContext.of`.
        id: str = Field(min_length=1, max_length=128)
        text: str = Field(min_length=1, max_length=MAX_UNTRUSTED_CHARS)
        source: str = Field(default="", max_length=128)

    class ImageAttachment(BaseModel):
        #: ADR-031: one attached image, base64 (a ``data:...;base64,`` prefix is tolerated).
        #: ``media_type`` is the client's claim and is not trusted: the normalizer sniffs bytes.
        media_type: str = Field(default="", max_length=64)
        data_base64: str = Field(min_length=4)

    class ChatRequest(BaseModel):
        message: str = Field(min_length=1, max_length=32_000)
        session_id: str | None = None
        agent: str = "orchestrator"
        #: The id of one of the caller's own earlier agent runs that ended without achieving what it
        #: planned (failed, partial, budget exhausted, cancelled), which this turn retries. Only a
        #: link: the instruction is not stored, so a retry is this request, sent again. The new run
        #: records it as ``retry_of``.
        retry_of: str | None = Field(default=None, max_length=64)
        use_knowledge: bool = True
        use_memory: bool = True
        use_tools: bool = True
        plan: bool | None = None
        #: ADR-072 (WP-02): run this turn on the server, independent of this connection. The response
        #: is a follower of the run (``X-Run-Id``; frames carry ``id: <seq>``); closing it does not
        #: stop the turn. Only on ``/chat/stream``, only when ``AURA_SERVER_RUN_TURNS_ENABLED`` is on
        #: (else 400 ``server_run_disabled``). Absent/false is today's behaviour exactly.
        detach: bool = False
        #: ADR-040 (row 63): ``auto`` | ``plan`` | ``fast`` | ``review``. Wins over ``plan`` (kept:
        #: ``true`` means ``plan``, ``false`` means ``fast``). ``review`` plans and then returns the
        #: planned steps with ``approval_id``s instead of running them; send those ids back in
        #: ``approval_ids`` to run the stored plan. Absent (with no ``plan``) is today's behaviour.
        #: The response's ``plan_mode`` says what was decided and why.
        plan_mode: Literal["auto", "plan", "fast", "review"] | None = None
        #: ADR-047 (row 41): what "done" means for this request, one statement per item (at most
        #: 20 of 300 characters). The planner is told them; the response's
        #: ``agent_loop.acceptance`` says which the run's tool results show met, which they
        #: contradict and which nothing speaks to. Absent is today's behaviour exactly.
        success_criteria: list[str] = Field(default_factory=list, max_length=20)
        strategy: str | None = None
        routing_policy: str | None = None
        #: ``None`` = not specified: the caller's stored preference (``/me/model-settings``) applies,
        #: then the server default (False for ``require_local``, 1024 tokens, temperature 0.3).
        require_local: bool | None = None
        #: Chat model picker: the catalog ``id`` (``GET /models``) of the model this chat's answer
        #: must come from. No other model is tried: if it cannot answer, the turn fails with
        #: ``model_unavailable`` (503) or, when its data ceiling is below the content's
        #: classification, ``model_override_required`` (409). Absent = normal routing.
        model: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")
        #: The person confirmed sending this turn's content to ``model`` although its data ceiling
        #: is below the content's classification. Honoured only when the operator allows it
        #: (``AURA_ALLOW_USER_MODEL_OVERRIDE``), never for a provider that may train on prompts,
        #: and audited. Ignored without ``model``.
        confirm_model_override: bool = False
        #: F-04 (ADR-006): the `approval_id`s, from one turn's `pending_tool_calls`, of the held
        #: calls the user approved. The request then resumes *that* turn -- its stored plan, its
        #: own message -- and runs only calls identical to the approved ones, once. Unknown,
        #: expired, reused, or someone else's ids are a 409 `confirmation_invalid`. The former
        #: `confirmed_tools`/`confirmed_call_ids` fields confirmed by name or position; they are
        #: no longer read (an old client's field is ignored, so its call is simply held again).
        approval_ids: list[str] = Field(default_factory=list, max_length=32)
        max_output_tokens: int | None = Field(default=None, ge=16, le=8192)
        temperature: float | None = Field(default=None, ge=0.0, le=2.0)
        #: D8 (Desktop IDE only): ask the paired desktop daemon to isolate this task's writes into
        #: a dedicated git worktree keyed by `session_id`, rather than the user's live checkout.
        #: Silently a no-op for any caller without a live desktop pairing.
        desktop_task_isolation: bool = False
        #: Desktop IDE only (audit FSA-006): the workspace root the IDE currently shows, in the
        #: user's machine's own path syntax. Forwarded verbatim to the paired daemon as the `cwd`
        #: of every `run_command`, which runs there only if it lies inside a granted root. Ignored
        #: by the server-side sandbox; absent, the daemon uses its first granted root as before.
        workspace_root: str | None = Field(default=None, max_length=1024)
        #: Desktop IDE only (audit D1): the device id of the daemon paired on this computer, from
        #: its `/status`. The task then reaches that computer and no other one this person paired
        #: (a request can only ever name the caller's own computers: sessions are per user).
        #: Absent: the most recently connected computer, as before.
        host_device_id: str | None = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
        #: AR-5: evidence for this turn, carried on the DATA channel (fenced, guarded, tainting)
        #: -- never in `message`, which is the USER channel and is read as instructions.
        context: list[ContextEntry] = Field(default_factory=list, max_length=MAX_CALLER_CONTEXT)
        #: AR-6: ask for one JSON value matching this schema (the ADR-025 subset; top level an
        #: object). Validated, repaired at most once, else 422 `output_invalid`. `/chat` only.
        response_schema: dict[str, Any] | None = None
        #: ADR-031: images to understand alongside `message`. Described by the vision pool and
        #: given to the answer as DATA evidence (never USER text); never stored. The count and
        #: size limits are `AURA_VISION_*` settings, checked before anything is decoded.
        images: list[ImageAttachment] = Field(default_factory=list, max_length=8)

    class PlanFeedbackRequest(BaseModel):
        """ADR-047 (row 51): free-text feedback on a plan held by ``plan_mode: review``."""

        #: The ``pending_tool_calls[].approval_id`` s the held plan came back with (any subset).
        approval_ids: list[str] = Field(min_length=1, max_length=32)
        #: What to change, in the person's own words ("do the migration first, drop the docs step").
        feedback: str = Field(min_length=1, max_length=2000)
        #: The conversation the plan was held in: an approval is bound to it.
        session_id: str | None = None

    class IngestRequest(BaseModel):
        title: str = Field(min_length=1, max_length=500)
        #: INT-112: no more characters than the engine's byte ceiling (a character is at least a
        #: byte of UTF-8), so text no engine would store is refused before it is hashed or
        #: reserved against the plan. The engine still checks the exact UTF-8 size.
        content: str = Field(min_length=1, max_length=settings.knowledge.max_document_bytes)
        document_id: str | None = None
        metadata: dict[str, Any] = Field(default_factory=dict)

    class SpeakRequest(BaseModel):
        text: str = Field(min_length=1, max_length=4000)
        voice: str | None = None

    class CodeCompletionRequest(BaseModel):
        """D6 inline code completion (explicit-trigger, not continuous ghost-text -- see
        docs/architecture/015-desktop-ide.md's D6 plan, decision 3). ``prefix``/``suffix`` are the
        file content immediately before/after the cursor, not the whole file: bounding them here
        (rather than trusting the client) keeps a worst-case request bounded regardless of what a
        client sends."""

        prefix: str = Field(default="", max_length=8_000)
        suffix: str = Field(default="", max_length=4_000)
        language: str | None = Field(default=None, max_length=40)
        max_output_tokens: int = Field(default=64, ge=8, le=256)

    class SearchRequest(BaseModel):
        query: str = Field(min_length=1, max_length=1000)
        limit: int = Field(default=6, ge=1, le=25)

    class MemoryWriteRequest(BaseModel):
        content: str = Field(min_length=1, max_length=2000)
        subject: str | None = Field(default=None, max_length=64)
        kind: str = "semantic"
        # True when this write corrects what was saved about ``subject``: the earlier records on that
        # subject are superseded (kept for audit, no longer recalled). Needs a subject.
        corrects_subject: bool = False

    class FeedbackRequest(BaseModel):
        turn_id: str
        rating: int = Field(ge=1, le=5)
        correction: str | None = Field(default=None, max_length=8000)
        comment: str | None = Field(default=None, max_length=2000)
        prompt: str | None = Field(default=None, max_length=32_000)
        response: str | None = Field(default=None, max_length=32_000)

    # -- dependencies ------------------------------------------------------------------

    async def principal(request: Request) -> Principal:
        try:
            caller = await authenticator(request)
        except AuraError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.to_dict()) from exc
        if caller.is_service:
            # AR-4: a service key reaches only the routes it was issued for -- checked here, once,
            # for every route that authenticates, so a new route is closed to services by default.
            route = request.scope.get("route")
            path = getattr(route, "path", request.url.path)
            if not caller.service_key.allows(request.method, path):
                await audit_service(request, caller, "service.denied", "refused", {"route": f"{request.method} {path}"})
                raise HTTPException(
                    status_code=403,
                    detail=AuthorizationError("this service key is not permitted on this route").to_dict(),
                )
        return caller

    def client_ip(request: Request) -> str:
        # The one way this router names a caller's address, for the rate limiter and every audit
        # record alike. Never `request.client.host` on its own: with uvicorn's
        # `--forwarded-allow-ips *` (the Railway image) that is the *leftmost* X-Forwarded-For
        # entry, which the caller writes. `extract_client_ip` counts from the right instead.
        return extract_client_ip(
            request.headers,
            peer=request.client.host if request.client else None,
            trusted_proxies=settings.security.trusted_proxy_count,
        )

    async def audit_service(
        request: Request, caller: Principal, action: str, outcome: str, detail: Mapping[str, Any],
        *, correlation_id: str = "",
    ) -> None:
        key = caller.service_key
        try:
            await container.audit.record(AuditEvent(
                action=action, actor=key.name, actor_role=SERVICE_ROLE, outcome=outcome,
                resource=f"service_key:{key.key_id}",
                correlation_id=correlation_id or request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request),
                detail=dict(detail),
            ))
        except Exception:
            logger.warning("service audit write failed", extra={"action": action}, exc_info=True)

    async def audit_model_override(
        request: Request, caller: Principal, provider: str, outcome: str, turn_id: str
    ) -> None:
        """A person confirmed sending a turn's content to a model above its data ceiling. Recorded
        whether or not the turn needed the override, so the confirmation itself is traceable; the
        router's own third-party audit records the classification each generation carried."""
        try:
            await container.audit.record(AuditEvent(
                action="chat.model_override", actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"provider:{provider}", outcome=outcome,
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request),
                detail={"provider": provider, "turn_id": turn_id},
            ))
        except Exception:
            logger.warning("model override audit write failed", exc_info=True)

    def require_knowledge_write(caller: Principal) -> None:
        """Inside a team only Owners and Admins change the shared corpus (ADR-034); a Member
        reads it. Outside a team this is the caller's own corpus and nothing is checked."""
        workspace = caller.workspace
        if workspace is not None and workspace.kind is WorkspaceKind.TEAM and not can_in_workspace(
            workspace.role, "manage_knowledge"
        ):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("only a workspace owner or admin can change its knowledge").to_dict(),
            )

    plans = getattr(container, "plans", None)

    async def notify_plan_limit(caller: Principal, exc: Exception) -> None:
        """Tell the person, in their inbox, that their plan's allowance is used up -- once per
        period for messages, once a day for storage. The 402 still goes to the request; this only
        leaves a trace they can find later. Never raises."""
        inbox = getattr(container, "inbox", None)
        details = getattr(exc, "details", None) or {}
        if inbox is None or caller.is_service or not details.get("limit"):
            return
        window = details.get("resets_at") or container.clock.now().date().isoformat()
        try:
            await inbox.notify(
                caller.user_id, "usage_limit_reached",
                {"limit": details["limit"], "plan": details.get("plan"), "resets_at": details.get("resets_at")},
                dedupe_key=f"limit:{details['limit']}:{details.get('plan')}:{window}",
            )
        except Exception:  # noqa: BLE001 -- the 402 must still reach the caller
            logger.debug("could not notify about a plan limit", exc_info=True)

    async def admit_turn(caller: Principal, agent: str | None, turn: Any) -> tuple[Any, Any]:
        """SaaS P1-C: reserve one message against the workspace's plan. Returns the reservation
        to give back if the turn fails (None when unmetered) and the turn to run.

        Engineer is decided by the workspace's plan, not the persona name: an Engineer turn on a
        plan without it is refused, and any other turn loses the ``engineer_agent`` capability,
        so neither the orchestrator's coding tools nor a delegation to the Engineer can reach it
        (review C#2). Raises PlanLimitError (402)."""
        if plans is None:
            return None, turn
        workspace_id = await plans.metered_workspace(caller)
        if workspace_id is None:
            return None, turn
        plan, _seats = await plans.entitlement(workspace_id)
        if plan.engineer and container.settings.security.engineer_for_customers \
                and "engineer_agent" not in turn.capabilities:
            # SaaS P1-E: a customer's Engineer comes from their workspace's plan, not a role.
            # ADR-072: the marker is how the tool layer tells this customer from staff when it
            # reaches for the server sandbox. Only this line ever adds it, and a role-holder never
            # gets here (they already carry `engineer_agent`).
            turn = replace(turn, capabilities=(*turn.capabilities, "engineer_agent", ENGINEER_VIA_PLAN))
        if not plan.engineer:
            if agent == "engineer":
                await plans.require_engineer(workspace_id)
            if "engineer_agent" in turn.capabilities or ENGINEER_VIA_PLAN in turn.capabilities:
                turn = replace(turn, capabilities=tuple(
                    c for c in turn.capabilities if c not in ("engineer_agent", ENGINEER_VIA_PLAN)))
        try:
            # Tokens first: a person over their monthly tokens must not use up a message too.
            user = caller.user_id.value
            period = await plans.admit_tokens(workspace_id, user)
            reservation = await plans.admit_message(workspace_id)
        except PlanLimitError as exc:
            await notify_plan_limit(caller, exc)
            raise

        async def on_limit(exc: PlanLimitError) -> None:
            await notify_plan_limit(caller, exc)

        count_tokens, admit_child = plans.charge_hooks(workspace_id, user, period, on_limit)
        # ``plan_charge`` is the same thing as plain values: a queued task stores it and rebuilds
        # the two callables when it runs (KAN-197), which the callables themselves cannot do.
        return reservation, replace(
            turn, on_tokens=count_tokens, admit_child=admit_child,
            plan_charge={"workspace_id": workspace_id, "period": period},
        )

    async def engineer_granted(caller: Principal) -> bool:
        """Whether the caller has the Engineer outside a turn: by role (``granted``) or, with
        ``AURA_ENGINEER_FOR_CUSTOMERS``, by the active workspace's plan -- the same rule
        ``admit_turn`` applies to a turn. Routes that are not turns (``/agents``, ``/host/folders``,
        ``git-init``) need it, or a paying customer sees the Engineer greyed out and their phone
        refused (module readiness WP11). A plan lookup failure is 503, never "not entitled"."""
        if "engineer_agent" in granted(caller):
            return True
        if plans is None or not container.settings.security.engineer_for_customers:
            return False
        try:
            workspace_id = await plans.metered_workspace(caller)
            if workspace_id is None:
                return False
            plan, _seats = await plans.entitlement(workspace_id)
        except Exception as exc:
            logger.warning("could not read a customer's plan for the Engineer", exc_info=True)
            raise HTTPException(
                status_code=503,
                detail=DependencyUnavailableError(
                    "could not check your plan just now", dependency="plans"
                ).to_dict(),
            ) from exc
        return bool(plan.engineer)

    async def cloud_subject(caller: Principal) -> CloudSubject:
        """Who is asking, for the cloud gate (ADR-072): Engineer by *role* (staff) or only by the
        workspace's *plan* (a customer). Same two sources as ``engineer_granted``; a plan lookup
        failure is 503 there too, never "not entitled"."""
        if "engineer_agent" in granted(caller):
            return CloudSubject(caller.user_id, by_role=True, plan_engineer=False)
        return CloudSubject(caller.user_id, by_role=False, plan_engineer=await engineer_granted(caller))

    async def require_cloud(caller: Principal) -> None:
        """The per-request gate in front of every route that opens the server sandbox. Staff pass
        exactly as before; a customer needs the whole rule. Raises ``CloudRefusedError`` (403/429/503
        by code) -- it is not an HTTP-only check, so the same gate runs in the tool layer."""
        gate = getattr(container, "cloud_gate", None)
        if gate is None:  # a bare test container; the real one always has it
            return
        await gate.require_for_server_sandbox(await cloud_subject(caller))

    async def release_turn(reservation: Any) -> None:
        if reservation is not None:
            try:
                await plans.release(reservation)
            except Exception:
                logger.warning("could not give back a reserved message", exc_info=True)

    async def storage_workspace(caller: Principal) -> str | None:
        return None if plans is None else await plans.metered_workspace(caller)

    async def storage_to_reserve(caller: Principal, text: str) -> int:
        """Bytes an ingest may add: none when this exact content is already stored for this
        owner (the engine dedupes on the same hash, so a re-upload stores nothing new)."""
        stripped = text.strip()
        digest = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
        if await container.documents.get_by_hash(digest, owner_id=caller.knowledge_owner) is not None:
            return 0
        return len(stripped.encode("utf-8"))

    async def settle_storage(workspace_id: str | None, reserved: int, result: Any) -> None:
        """Correct the reserved estimate to what the store kept: nothing for a duplicate, the
        stored content's length otherwise -- so a delete later gives back exactly this much."""
        if workspace_id is None:
            return
        kept = 0
        if result is not None and getattr(result, "created", False) and result.document is not None:
            kept = len(result.document.content.encode("utf-8"))
            if result.document.version > 1:
                # A new version replaces the previous one: only the difference is new storage,
                # and deleting the document later frees the latest version's size (review C#1).
                previous = await container.documents.get(result.document.id, version=result.document.version - 1)
                if previous is not None:
                    kept -= len(previous.content.encode("utf-8"))
        if kept != reserved:
            await plans.meter.add(workspace_id, "storage_bytes", "all", kept - reserved)

    # Optional `Idempotency-Key` support (roadmap P1.4; see api/idempotency.py). Set before any
    # route is declared: APIRouter reads `route_class` at decoration time. A route opts in with
    # `dependencies=idempotent`; without the header the route behaves exactly as before.
    from .idempotency import build_idempotency

    router.route_class, _idempotency_guard = build_idempotency(container, principal=principal)
    idempotent = [_idempotency_guard]

    # A service key's own budget applies whether or not per-user limiting is enabled (AR-4).
    from ..security.rate_limit import ROUTE_COSTS, SlidingWindowRateLimiter

    service_limiter = rate_limiter or SlidingWindowRateLimiter(
        container.cache_backend, policies=(), metrics=getattr(container, "metrics", None)
    )

    async def enforce_rate_limit(request: Request, caller: Principal, route_class: str) -> None:
        if caller.is_service:
            cost = ROUTE_COSTS.get(route_class, 1)
            key = caller.service_key
            decision = await service_limiter.check_limit(
                key=key.key_id, scope="service", limit=key.rate_per_minute * max(cost, 1), cost=cost
            )
            if not decision.allowed:
                await audit_service(request, caller, "service.rate_limited", "refused", {"route_class": route_class})
                raise HTTPException(
                    status_code=429,
                    detail=RateLimitedError("rate limit exceeded", retry_after=decision.retry_after_s).to_dict(),
                    headers={"Retry-After": str(decision.retry_after_s)},
                )
            return
        if rate_limiter is None or not settings.security.rate_limit_enabled:
            return
        decision = await rate_limiter.check_all(
            user_key=caller.user_id.value,
            ip_key=client_ip(request),
            route_class=route_class,
        )
        if not decision.allowed:
            raise HTTPException(
                status_code=429,
                detail=RateLimitedError(
                    "rate limit exceeded", retry_after=decision.retry_after_s
                ).to_dict(),
                headers={"Retry-After": str(decision.retry_after_s)},
            )

    def require_admin(caller: Principal) -> None:
        if not caller.is_admin:
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError(
                    "this endpoint requires an administrator role"
                ).to_dict(),
            )

    def require_super_admin(caller: Principal) -> None:
        if not caller.is_super_admin:
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError(
                    "this endpoint requires a SuperAdmin role"
                ).to_dict(),
            )

    async def audit_admin(
        request: Request,
        caller: Principal,
        action: str,
        resource: str,
        outcome: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        try:
            await container.audit.record(
                AuditEvent(
                    action=action,
                    actor=caller.email or caller.user_id.value,
                    actor_role=caller.role,
                    resource=resource,
                    outcome=outcome,
                    correlation_id=request.headers.get("x-correlation-id") or "",
                    source_ip=client_ip(request),
                    detail=detail,
                )
            )
        except Exception:
            logger.debug("admin audit write failed", extra={"action": action}, exc_info=True)

    def granted(caller: Principal) -> tuple[str, ...]:
        """The caller's capabilities, plus what the live blueprint binds their role to (AP10)."""
        deployment = getattr(container, "blueprint_deployment", None)
        if deployment is None or caller.is_service:
            return tuple(caller.capabilities)
        return deployment.caller_capabilities(tuple(caller.capabilities), caller.role)

    def _success_criteria(raw: list[str]) -> tuple[str, ...]:
        """Validated ``success_criteria`` (ADR-047): each item a non-empty statement of at most
        300 characters; blanks dropped, duplicates collapsed. Too long is a 422, not a silent cut."""
        from ..execution.acceptance import MAX_CRITERION_CHARS, normalise_criteria

        for item in raw:
            if len(str(item)) > MAX_CRITERION_CHARS:
                raise ValidationError(
                    "a success criterion is too long",
                    details={"field": "success_criteria", "max_chars": MAX_CRITERION_CHARS},
                )
        return normalise_criteria(raw)

    async def standing_model_settings(caller: Principal) -> ModelSettings:
        """The caller's stored model preferences, or none. History-free and best effort: a person
        with no row, a service key, a deployment without the store and a store that is down all mean
        "no preference", and the turn goes on with the server's defaults."""
        store = getattr(container, "model_settings", None)
        if store is None or caller.is_service:
            return ModelSettings()
        try:
            return await store.get(caller.user_id) or ModelSettings()
        except Exception:  # noqa: BLE001 -- preferences must never stop a chat
            logger.warning("could not read model settings; using the server defaults", exc_info=True)
            return ModelSettings()

    async def to_turn(payload: ChatRequest, caller: Principal, request: Request) -> TurnRequest:
        # Phase I: shared transcript/message normalize before the kernel (same path live voice uses).
        from ..nlp import normalize_for_turn

        message = await normalize_for_turn(payload.message, engine=getattr(container, "nlp", None))
        if not message.strip():
            raise ValidationError("message contains nothing usable after normalization")
        if caller.is_service:
            # AR-4: a service has no memory, no conversation and no tools. Forced here rather
            # than trusted from the body, so no request shape can make a key write personal state.
            if payload.session_id:
                raise ValidationError("a service key cannot use a session; send each turn on its own")
            payload = payload.model_copy(update={
                "use_memory": False, "use_tools": False, "approval_ids": [],
            })
        if payload.response_schema is not None:
            check_output_schema(payload.response_schema)
            if payload.response_schema.get("type") != "object":
                raise ValidationError("response_schema must describe a JSON object at the top level")
            if len(json.dumps(payload.response_schema)) > _MAX_RESPONSE_SCHEMA_CHARS:
                raise ValidationError("response_schema is too large",
                                      details={"limit_chars": _MAX_RESPONSE_SCHEMA_CHARS})
        success_criteria = _success_criteria(payload.success_criteria)
        connector_tokens = _connector_tokens(request)
        if caller.is_service and connector_tokens:
            raise ValidationError("a service key cannot act with a person's connector sign-in")
        caller_context = tuple(CallerContext.of(id=e.id, text=e.text, source=e.source) for e in payload.context)
        if len({e.id for e in caller_context}) != len(caller_context):
            raise ValidationError("context ids must be unique within a turn")
        images = await normalize_images(payload.images, caller) if payload.images else ()
        # A custom agent is named by its id, which is only ever looked up under the caller's own
        # ownership: another person's id and a missing one both read as 404. The turn then runs
        # on its base persona (`agent`), narrowed by the custom agent (`custom_agent`).
        agent_id, custom_agent = payload.agent, None
        if is_custom_agent_id(agent_id):
            if caller.is_service:
                raise ValidationError("a service key cannot use a custom agent",
                                      details={"field": "agent"})
            agents_store = getattr(container, "custom_agents", None)
            custom_agent = await agents_store.get(caller.user_id, agent_id) if agents_store is not None else None
            if custom_agent is None:
                raise NotFoundError("agent not found", details={"agent_id": agent_id})
            agent_id = custom_agent.base_agent_id
        # F43: both are client-supplied; an identifier that fails its own validation is a bad
        # request (422), not a server error.
        retry_of = None
        if payload.retry_of:
            if caller.is_service:
                raise ValidationError("a service key has no runs to retry", details={"field": "retry_of"})
            run_store = getattr(container, "agent_runs", None)
            try:
                earlier = (await run_store.get_run(AgentRunId(payload.retry_of), user_id=caller.user_id)
                           if run_store is not None else None)
            except ValueError:
                earlier = None
            if earlier is None:
                raise NotFoundError("run not found", details={"retry_of": payload.retry_of})
            if earlier.status not in AgentRunStatus.RETRYABLE:
                raise ConflictError(
                    f"a run that is {earlier.status} cannot be retried",
                    details={"reason": "not_retryable", "status": earlier.status},
                )
            retry_of = earlier.id.value
        try:
            session_id = SessionId(payload.session_id) if payload.session_id else None
        except ValueError as exc:
            raise ValidationError("session_id is not a valid identifier",
                                  details={"field": "session_id"}) from exc
        try:
            correlation_id = CorrelationId(
                request.headers.get("x-correlation-id") or CorrelationId.new().value
            )
        except ValueError as exc:
            raise ValidationError("X-Correlation-Id is not a valid identifier",
                                  details={"field": "x-correlation-id"}) from exc
        preferences = await standing_model_settings(caller)
        if payload.model is not None:
            if caller.is_service:
                raise ValidationError("a service key cannot pin a model", details={"field": "model"})
            if payload.model not in container.router.provider_names:
                raise ValidationError("model is not one this deployment serves",
                                      details={"field": "model", "see": "GET /api/v3/models"})
        return TurnRequest(
            message=message,
            user_id=caller.user_id,
            knowledge_owner=caller.knowledge_owner,
            session_id=session_id,
            agent=agent_id,
            custom_agent=custom_agent,
            retry_of=retry_of,
            correlation_id=correlation_id,
            use_knowledge=payload.use_knowledge,
            # Spec §5.2 / ADR-034: a team turn draws on the team's corpus, never on the person's
            # private memory, which a teammate reading the answer must not see.
            use_memory=payload.use_memory and caller.knowledge_owner == caller.user_id,
            use_tools=payload.use_tools,
            plan=payload.plan,
            plan_mode=payload.plan_mode,
            success_criteria=success_criteria,
            strategy=_parse_enum(ReasoningStrategy, payload.strategy),
            # A value the request names wins; then the person's standing preference; then the
            # server's own default. A stored preference never overrides what the request says.
            routing_policy=_parse_enum(
                RoutingPolicy, payload.routing_policy if payload.routing_policy is not None else preferences.routing_policy,
            ),
            require_local=_first(payload.require_local, preferences.require_local, SERVER_DEFAULTS["require_local"]),
            pinned_model=payload.model,
            confirm_model_override=bool(payload.model) and payload.confirm_model_override,
            capabilities=granted(caller),
            approval_ids=tuple(payload.approval_ids),
            max_output_tokens=_first(payload.max_output_tokens, preferences.max_output_tokens, SERVER_DEFAULTS["max_output_tokens"]),
            temperature=_first(payload.temperature, preferences.temperature, SERVER_DEFAULTS["temperature"]),
            desktop_task_isolation=payload.desktop_task_isolation,
            workspace_root=payload.workspace_root,
            host_device_id=payload.host_device_id,
            # WP8: from the token's signed claim, never from the request body.
            origin=caller.origin,
            # Defence in depth behind use_tools=False: an empty grant intersects to no tools.
            delegated_tool_grant=frozenset() if caller.is_service else None,
            caller_context=caller_context,
            response_schema=payload.response_schema,
            connector_tokens=connector_tokens or None,
            images=images,
            # The app's display language (X-Client-Language), the fallback for a message with no
            # clear language of its own (prompts/language.py). A service key has no app.
            preferred_language=None if caller.is_service else _client_language(request),
            # The user's own zone (X-Client-Timezone): the record tools read a time written
            # without an offset in it. A service key has no user clock.
            timezone=None if caller.is_service else _client_timezone(request),
        )

    def vision_status() -> dict[str, bool]:
        engine = getattr(container, "vision", None)
        return {
            "enabled": engine is not None and engine.enabled,
            "available": engine is not None and engine.available,
        }

    def reject(reason: str) -> None:
        if container.metrics is not None:
            container.metrics.vision_rejections.labels(reason=reason).inc()

    async def normalize_images(attachments: list[Any], caller: Principal) -> tuple[Any, ...]:
        """Decode and normalize a turn's images (ADR-031), refusing before decoding when it can.

        Order matters: availability first (no point decoding for a 503), then the count and the
        *estimated* decoded total from the base64 length, so an oversized body costs no decode.
        """
        vision = settings.vision
        normalizer = getattr(container, "image_normalizer", None)
        engine = getattr(container, "vision", None)
        if engine is None or normalizer is None:
            raise DependencyUnavailableError(
                "image understanding is not enabled on this deployment", dependency="vision"
            )
        if caller.is_service:
            # A key with the chat route would otherwise turn the vision pool into a free OCR
            # service for whoever holds it; a per-key image grant is a deliberate follow-up.
            raise ValidationError("a service key cannot attach images",
                                  details={"reason": "service_images_not_allowed"})
        if len(attachments) > vision.max_images:
            raise ValidationError("too many images in one turn",
                                  details={"reason": "too_many_images", "limit": vision.max_images})
        payloads = [_strip_data_url(a.data_base64) for a in attachments]
        estimated = sum(len(p) * 3 // 4 for p in payloads)
        if estimated > vision.max_request_image_bytes:
            raise ValidationError("the attached images exceed the size limit",
                                  details={"reason": "request_too_large",
                                           "limit_bytes": vision.max_request_image_bytes})
        images = []
        for index, (attachment, data) in enumerate(zip(attachments, payloads)):
            try:
                raw = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError) as exc:
                reject("invalid_base64")
                raise ValidationError("an image is not valid base64",
                                      details={"reason": "invalid_base64", "index": index}) from exc
            try:
                images.append(await normalizer.normalize(raw, declared_type=attachment.media_type or None))
            except ValidationError as exc:
                reject(str(exc.details.get("reason", "invalid")))
                raise ValidationError(exc.message, details={**exc.details, "index": index}) from exc
        return tuple(images)

    # -- chat --------------------------------------------------------------------------

    @router.post("/chat", dependencies=idempotent)
    async def chat(
        request: Request,
        payload: ChatRequest,
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """One complete turn. Use ``/chat/stream`` for incremental output."""
        await enforce_rate_limit(request, caller, "chat")
        turn = await to_turn(payload, caller, request)
        reservation, turn = await admit_turn(caller, turn.agent, turn)
        try:
            result = await container.kernel.run(turn)
        except BaseException:
            await release_turn(reservation)
            raise
        if result.telemetry.outcome.value not in ("success", "degraded"):
            # A failed turn does not use up the month: the same rule as /chat/stream, where a
            # message counts once its first token is sent -- a failed turn sends this caller
            # no answer text at all (F6).
            await release_turn(reservation)
        if turn.confirm_model_override:
            await audit_model_override(request, caller, turn.pinned_model or "",
                                       result.telemetry.outcome.value, result.telemetry.turn_id.value)
        if caller.is_service:
            # Chat turns are not audited for people; a service's are, so one interpretation can be
            # traced from the calling system's correlation id to the turn that produced it.
            await audit_service(request, caller, "service.chat", result.telemetry.outcome.value,
                                {"turn_id": result.telemetry.turn_id.value},
                                correlation_id=result.telemetry.correlation_id.value)

        if result.telemetry.error_kind == "output_invalid":
            # AR-6: the model never produced JSON matching the caller's schema. Not retryable as
            # sent; the error paths are safe to return (they never carry values).
            return JSONResponse(
                status_code=422,
                content={
                    "error": "output_invalid",
                    "message": "The answer did not match the requested response_schema.",
                    "retryable": False,
                    "details": dict(result.error_details or {}),
                    "correlation_id": result.telemetry.correlation_id.value,
                },
            )
        if result.telemetry.outcome.value not in ("success", "degraded"):
            # The kernel already produced telemetry for the failure; surface the domain error's
            # status rather than a generic 500.
            status = {"blocked": 400, "budget_exceeded": 429, "rate_limited": 429}.get(
                result.telemetry.outcome.value, 503
            )
            if result.telemetry.error_kind in ("confirmation_invalid", "turn_stopped"):
                # F-04: a confirmation naming no pending call this caller may resume. One-shot,
                # so not retryable as sent -- the turn has to be asked again. `turn_stopped`
                # (ADR-041) is the caller's own stop-all: likewise a decision, not a fault.
                status = 409
            if result.telemetry.error_kind in ("model_override_required", "model_unavailable"):
                # Nothing was sent to any model. Neither clears by sending the same request: the
                # first needs the person's confirmation (details.override_allowed says whether this
                # deployment lets them give it), the second a different choice of model.
                return JSONResponse(
                    status_code=409 if result.telemetry.error_kind == "model_override_required" else 503,
                    content={
                        "error": result.telemetry.error_kind,
                        "message": "The turn did not run.",
                        "retryable": False,
                        "details": dict(result.error_details or {}),
                        "correlation_id": result.telemetry.correlation_id.value,
                    },
                )
            if result.telemetry.error_kind in ("consent_required", "user_quota_exhausted"):
                # D-03 / D-05: refused before anything was sent. Neither clears by retrying the
                # same request -- one needs the person to agree in the app, the other the next
                # UTC day (details.reset_at) -- so neither is offered as retryable.
                error_status = {"consent_required": 403, "user_quota_exhausted": 429}
                return JSONResponse(
                    status_code=error_status[result.telemetry.error_kind],
                    content={
                        "error": result.telemetry.error_kind,
                        "message": "The turn did not run.",
                        "retryable": False,
                        "details": dict(result.error_details or {}),
                        "correlation_id": result.telemetry.correlation_id.value,
                    },
                )
            # Admission refusals (P2.4) carry a Retry-After: 503 for a saturated pool, 429 for
            # a user over their concurrent-generation quota (outcome rate_limited above).
            retry_after = result.retry_after_s
            details = dict(result.error_details or {})
            if retry_after:
                details["retry_after"] = retry_after
            return JSONResponse(
                status_code=status,
                content={
                    "error": result.telemetry.error_kind or "turn_failed",
                    "message": "The turn did not complete.",
                    # A 503 that no retry can clear: the same request reaches the same providers.
                    "retryable": status in (429, 503)
                    and result.telemetry.error_kind != "capability_unavailable",
                    "details": details,
                    "correlation_id": result.telemetry.correlation_id.value,
                },
                headers={"Retry-After": str(retry_after)} if retry_after else None,
            )

        return JSONResponse(
            content={
                "message": result.text,
                "citations": list(result.citations),
                "confidence": result.confidence,
                "tools_used": list(result.tool_calls),
                "needs_confirmation": list(result.needs_confirmation),
                "pending_tool_calls": list(result.pending_tool_calls),
                # Personal-OS proposals the client applies after approval (same entries as the stream's
                # `actions` frame). Always present, empty when nothing was proposed.
                "actions": list(result.actions),
                "plan": list(result.plan_summary),
                "plan_mode": result.plan_mode,
                # ADR-047: the loop report appears only when the request asked for an
                # acceptance check, so a request without criteria keeps its old shape.
                **({"agent_loop": result.agent_loop}
                   if payload.success_criteria and result.agent_loop is not None else {}),
                "resolved_agent": result.resolved_agent,
                "agent_run_id": result.agent_run_id,
                "correlation_id": result.telemetry.correlation_id.value,
                "turn_id": result.telemetry.turn_id.value,
                "usage": {
                    "prompt_tokens": result.telemetry.prompt_tokens,
                    "completion_tokens": result.telemetry.completion_tokens,
                    "cost_usd": round(result.telemetry.cost_usd, 6),
                },
                "provider": result.telemetry.provider,
                "model": result.telemetry.model,
                "cached": result.telemetry.cache.hit,
                "degraded": result.degraded,
                **({"data": result.data} if payload.response_schema is not None else {}),
                **({"vision": result.vision,
                    "images_used": [{k: v for k, v in i.describe().items() if k != "bytes"}
                                    for i in turn.images]} if turn.images else {}),
            },
            headers={"X-Correlation-Id": result.telemetry.correlation_id.value},
        )

    @router.get("/capabilities")
    async def capabilities(caller: Principal = Depends(principal)) -> JSONResponse:
        """What optional features this deployment can serve right now, for any signed-in
        caller -- the client hides an attach-image button rather than offering one that 503s
        (ADR-031). ``available`` reflects configuration and provider declarations, not a probe.

        ``max_request_image_bytes`` is the decoded total ``/chat`` enforces across one turn's
        images (INT-026); without it a client checking only the per-image limit could build a
        turn of individually-fine images that the server refuses as a whole.

        ``knowledge.max_upload_bytes`` is the size ``/knowledge/documents/upload`` refuses above
        (its 422 reports the same number as ``limit_bytes``), read from the same setting so a
        client can check a file before sending it.

        ``agent_tasks.max_attachment_bytes`` is the same for ``/agents/tasks/attachments``
        (INT-001): the size that route refuses above, so the New project screen can say so
        before it uploads a file nginx or the gateway would reject.
        """
        vision = settings.vision
        return JSONResponse(content={
            "vision": {
                **vision_status(),
                "max_images": vision.max_images,
                "max_image_bytes": vision.max_image_bytes,
                "max_request_image_bytes": vision.max_request_image_bytes,
            },
            "knowledge": {"max_upload_bytes": settings.knowledge.max_document_bytes},
            "agent_tasks": {"max_attachment_bytes": settings.agent_tasks.attachment_max_bytes},
            # What a client may offer for choosing how a chat is answered (``GET /models``).
            "models": {
                "routing_policies": [p.value for p in RoutingPolicy],
                "local_available": any(m["local"] and m["available"] for m in container.router.catalog()),
                "settings_endpoint": "/api/v3/me/model-settings",
            },
        })

    @router.post("/chat/plan-feedback")
    async def chat_plan_feedback(
        request: Request,
        payload: PlanFeedbackRequest,
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Tell a plan held for approval what to change (ADR-047, row 51). Nothing runs.

        The comment is read, the held plan is replanned at most once for it (bounded by
        ``AURA_PLANNING_MAX_REPLANS``), and the revised plan comes back with **new**
        ``approval_ids``; the old ones stop working. An approval with no change, or a question,
        leaves the plan and its ids as they were (``revised: false``). A stranger's, expired or
        used ids are a 409 ``confirmation_invalid``, exactly as for an approval; a plan that cannot
        be revised any more (revision allowance used) is a 500 ``planning_error`` and the held plan
        stays approvable. Send the final ``approval_ids`` back on ``/chat`` to run it."""
        if caller.is_service:
            raise ValidationError("a service key has no held plans to give feedback on")
        await enforce_rate_limit(request, caller, "chat")
        turn = await to_turn(
            ChatRequest(message=payload.feedback, session_id=payload.session_id,
                        approval_ids=payload.approval_ids),
            caller, request,
        )
        result = await container.kernel.revise_held_plan(turn)
        body = result.as_dict()
        if "approval_ids" in result.extra:
            body["approval_ids"] = result.extra["approval_ids"]
        return JSONResponse(content=body)

    @router.post("/chat/stream")
    async def chat_stream(
        request: Request,
        payload: ChatRequest,
        caller: Principal = Depends(principal),
    ) -> StreamingResponse:
        """Server-sent events with typed frames.

        Frames are ``token``, ``citations``, ``tool_calls``, ``step``, ``actions``, ``revision``,
        ``done``, and ``error`` -- typed rather than a raw token stream the client must
        string-split for an ``[ACTIONS]`` marker, which is the v1 protocol's fragility (TD-12).

        An agentic turn adds the loop's own frames (ADR-039, ``execution/loop_events.py``):
        ``critic``, ``stuck``, ``budget``, ``context_pressure``, ``pause_timeout`` and
        ``redirected``. A client must ignore a frame type it does not know. The field tables are
        in ``docs/guides/api-reference.md``.
        """
        if payload.response_schema is not None:
            # A streamed answer reaches the client before it can be validated (AR-6).
            raise ValidationError("response_schema is supported on POST /api/v3/chat only, not on the stream")
        if payload.detach:
            from .turn_runs import detach_refusal

            refused = detach_refusal(container, caller, JSONResponse)
            if refused is not None:
                return refused
        await enforce_rate_limit(request, caller, "chat")
        turn = await to_turn(payload, caller, request)
        reservation, turn = await admit_turn(caller, turn.agent, turn)
        if turn.confirm_model_override:
            # A stream has no single outcome to wait for; the confirmation is what is recorded.
            await audit_model_override(request, caller, turn.pinned_model or "", "started", "")
        if payload.detach:
            # ADR-072: the server holds the turn; this response only follows it.
            from .turn_runs import start_detached_turn

            return await start_detached_turn(
                container, caller, turn, payload.session_id, reservation, release_turn=release_turn,
                StreamingResponse=StreamingResponse, JSONResponse=JSONResponse,
                correlation_id=(turn.correlation_id or CorrelationId.new()).value,
            )

        async def events() -> AsyncIterator[bytes]:
            counted = False
            try:
                async for frame in container.kernel.stream(turn):
                    event = frame.get("type", "message")
                    if event in ("token", "done"):
                        counted = True
                    yield f"event: {event}\ndata: {json.dumps(frame)}\n\n".encode()
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("stream failed")
                payload_ = {"type": "error", "error": "internal_error", "message": type(exc).__name__}
                yield f"event: error\ndata: {json.dumps(payload_)}\n\n".encode()
            finally:
                # The message counts once the first token frame is sent (or the turn reaches
                # `done` without one): the person has had an answer, so a failure or a client
                # gone after that point keeps it counted (F6). Only a turn that fails, errors or
                # loses its client before any token gives the message back.
                if not counted:
                    await release_turn(reservation)

        return StreamingResponse(
            with_keepalive(events(), interval_s=SSE_KEEPALIVE_S),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                # Without this, Nginx buffers the whole response and the stream arrives at once.
                "X-Accel-Buffering": "no",
                "X-Correlation-Id": (turn.correlation_id or CorrelationId.new()).value,
            },
        )

    @router.post("/complete")
    async def complete_code(
        request: Request,
        payload: CodeCompletionRequest,
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """D6 inline code completion -- one-shot, not a chat turn. Bypasses the kernel entirely
        (no retrieval/memory/tool-planning/safety-guard-output pass) and calls the router
        directly, the same low-level call ``PlanningEngine.plan()`` makes -- there is no session,
        history, or citation for a fill-in-the-blank completion to carry, and a smaller unguarded
        surface keeps this call's latency budget honest against the tighter deadline a human is
        actively waiting on (see the timeout comment below).
        """
        from ..domain.llm import CompletionRequest as LlmCompletionRequest
        from ..domain.llm import SamplingParams
        from ..domain.messages import Conversation, Message

        await enforce_rate_limit(request, caller, "complete")

        language = payload.language or "code"
        prompt = (
            f"Complete the following {language} at <CURSOR>. Return only the code to insert "
            "at <CURSOR> -- no explanation, no markdown code fences, no repetition of the "
            "surrounding code.\n\n"
            f"{payload.prefix}<CURSOR>{payload.suffix}"
        )

        try:
            response = await container.router.complete(
                LlmCompletionRequest(
                    conversation=Conversation.of([Message.user(prompt)]),
                    sampling=SamplingParams(temperature=0.2, max_output_tokens=payload.max_output_tokens),
                    require_local=True,
                    # Generous over the ~1-10s target the client's explicit-trigger UX promises
                    # (see D6 plan Part D.1/D.2), not the 60-180s a full chat turn gets -- this is
                    # a fill-in-the-blank, not a conversation, and a human is actively waiting.
                    timeout_s=20.0,
                )
            )
        except OverloadedError as exc:
            # No capacity (P2.4): tell the editor when to try again rather than a bare 503.
            return JSONResponse(
                status_code=exc.http_status,
                content=exc.to_dict(),
                headers={"Retry-After": str(exc.retry_after)},
            )
        except Exception as exc:
            logger.warning("inline completion failed", extra={"error": type(exc).__name__})
            return JSONResponse(
                status_code=503,
                content={"error": "completion_unavailable", "message": "Could not generate a completion."},
            )

        text = response.text.strip()
        # Small instruct models reliably wrap output in a code fence even when told not to --
        # strip one defensively rather than showing the fence markers as part of the suggestion.
        if text.startswith("```"):
            text = text.split("\n", 1)[-1] if "\n" in text else text.lstrip("`")
            if text.endswith("```"):
                text = text[: -3]
            text = text.strip("\n")

        return JSONResponse(
            content={
                "text": text,
                "truncated": len(text) >= payload.max_output_tokens * 4,  # rough chars-per-token heuristic
                "provider": response.provider,
                "model": response.model,
            }
        )

    # -- knowledge ---------------------------------------------------------------------

    async def _index_searchable() -> bool | None:
        """Whether a document written now can be found by search (KB-001).

        False while the published index was built by another embedding model: an upload is then
        stored and embedded into the unpublished index, and stays invisible to every query until
        an admin rebuilds. ``None`` when the index could not be asked.
        """
        try:
            return bool((await container.index_manager.status())["matches_embedder"])
        except Exception:
            return None

    @router.post("/knowledge/documents", dependencies=idempotent)
    async def ingest_document(
        request: Request, payload: IngestRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        storage_ws = await storage_workspace(caller)
        reserved = await storage_to_reserve(caller, payload.content) if storage_ws is not None else 0
        if storage_ws is not None:
            try:
                await plans.admit_storage(storage_ws, reserved)
            except PlanLimitError as exc:
                await notify_plan_limit(caller, exc)
                raise
        result = None
        try:
            result = await container.knowledge.ingest(
                content=payload.content,
                title=payload.title,
                document_id=DocumentId(payload.document_id) if payload.document_id else None,
                owner_id=caller.knowledge_owner,
                metadata=payload.metadata,
            )
        finally:
            await settle_storage(storage_ws, reserved, result)
        if container.cag is not None and result.document is not None:
            await container.cag.on_document_changed(
                result.document.id, owner_id=caller.knowledge_owner
            )
        return JSONResponse(
            content={
                "document_id": result.document.id.value if result.document else None,
                "version": result.document.version if result.document else None,
                "chunks": result.chunks,
                "created": result.created,
                "quarantined_chunks": result.quarantined,
                "skipped_reason": result.skipped_reason,
                "searchable": await _index_searchable(),
            }
        )

    @router.post("/knowledge/documents/upload", dependencies=idempotent)
    async def upload_document(
        request: Request,
        file: UploadFile = File(...),
        title: str = Form(..., min_length=1, max_length=500),
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Accept a file upload: a PDF (text and scanned pages alike, Phase F1) or a Markdown, text or
        HTML file, chosen by the file extension (none means PDF).

        The one HTTP entry point that was missing to reach `knowledge/documents.py`'s
        page-aware extraction (`extract_pdf` already tells a text page from a scanned one and
        keeps page numbers) and `apply_ocr`: both existed and were tested, but nothing in this
        router ever called them. `keep_images` is only requested when Pillow is actually present
        (`image_extraction_available()`), and OCR only runs when the container built a real
        `OcrEngine`; a deployment with neither still ingests every text page and marks scanned
        ones with the same honest "OCR is not configured" note `extract_pdf` always produces.
        """
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        data = await file.read()
        if len(data) > settings.knowledge.max_document_bytes:
            raise ValidationError(
                "uploaded file exceeds the configured size limit",
                details={"limit_bytes": settings.knowledge.max_document_bytes},
            )

        from ..knowledge.documents import (
            apply_ocr, extract_document, extract_pdf_async, image_extraction_available,
        )

        kind = upload_kind(file.filename)
        if kind is None:
            raise ValidationError(
                "this file type is not supported; upload a PDF, Markdown, text or HTML file",
                details={"filename": file.filename, "supported": list(UPLOAD_TYPES)},
            )
        if kind == "pdf":
            # In a worker thread (F40): parsing a long PDF held this worker's event loop. A PDF over
            # the page cap raises DocumentTooLargeError, which answers 413 naming the limit.
            extraction = await extract_pdf_async(
                data, title=title, keep_images=image_extraction_available()
            )
            if extraction.unreadable_pages and container.ocr_engine is not None:
                extraction = await apply_ocr(extraction, container.ocr_engine)
        else:
            # Text formats are read as UTF-8; anything else is refused with the reason
            # (``KnowledgeError``), not stored as garbled text.
            try:
                extraction = extract_document(
                    data, format={"md": "markdown", "txt": "text", "html": "html"}[kind], title=title,
                )
            except KnowledgeError as exc:
                raise ValidationError(exc.message, details={**exc.details, "filename": file.filename}) from exc

        storage_ws = await storage_workspace(caller)
        joined = "\n\n".join(block.text for block in extraction.blocks if block.text)
        reserved = await storage_to_reserve(caller, joined) if storage_ws is not None else 0
        if storage_ws is not None:
            try:
                await plans.admit_storage(storage_ws, reserved)
            except PlanLimitError as exc:
                await notify_plan_limit(caller, exc)
                raise
        result = None
        try:
            result = await container.knowledge.ingest(
                title=title, owner_id=caller.knowledge_owner, segments=extraction.blocks,
            )
        finally:
            await settle_storage(storage_ws, reserved, result)
        if container.cag is not None and result.document is not None:
            await container.cag.on_document_changed(
                result.document.id, owner_id=caller.knowledge_owner
            )
        return JSONResponse(
            content={
                "document_id": result.document.id.value if result.document else None,
                "version": result.document.version if result.document else None,
                "chunks": result.chunks,
                "created": result.created,
                "quarantined_chunks": result.quarantined,
                "skipped_reason": result.skipped_reason,
                "pages": extraction.pages,
                "unreadable_pages": list(extraction.unreadable_pages),
                "blank_pages": list(extraction.blank_pages),
                "ocr_used": container.ocr_engine.name if container.ocr_engine is not None else None,
                "searchable": await _index_searchable(),
            }
        )

    @router.post("/knowledge/search")
    async def search(
        request: Request, payload: SearchRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "search")
        result = await container.knowledge.retrieve(
            payload.query, owner_id=caller.knowledge_owner, limit=payload.limit
        )
        return JSONResponse(
            content={
                "query": payload.query,
                "strategy": result.strategy,
                "candidates_considered": result.candidates_considered,
                "results": [
                    {
                        "content": c.chunk.content,
                        "citation": c.citation(),
                        "score": round(c.score, 4),
                        "document_id": c.chunk.document_id.value,
                        "version": c.chunk.document_version,
                    }
                    for c in result.chunks
                ],
                # An empty result with candidates considered is the honest "I searched and found
                # nothing relevant" signal, and the client should render it as such.
                "searched_but_empty": result.is_empty_but_searched,
            }
        )

    async def remove_document(caller: Principal, stored: Any) -> int:
        """Remove one of the caller's own documents everywhere it lives, and give its bytes back to
        the plan. ``stored`` is the document as the store holds it, already checked as the caller's."""
        doc_id = stored.id
        removed = await container.knowledge.delete_document(doc_id, owner_id=caller.knowledge_owner)
        storage_ws = await storage_workspace(caller)
        if removed and storage_ws is not None:
            # Gives back what settle_storage counted for it (spec 5.3); never below 0.
            await plans.free_storage(storage_ws, len(stored.content.encode("utf-8")))
        if container.cag is not None:
            await container.cag.on_document_changed(doc_id, owner_id=caller.knowledge_owner)
        return removed

    @router.delete("/knowledge/documents/{document_id}", dependencies=idempotent)
    async def delete_document(
        request: Request, document_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        doc_id = DocumentId(document_id)
        stored = await container.documents.get(doc_id)
        if stored is None or stored.owner_id != caller.knowledge_owner:
            # INT-111: someone else's, a global or an unknown document is "not found" -- never a
            # 200 "deleted" for a document that is still there. Checked on the stored owner, not
            # on "0 chunks removed", which a fully quarantined document of one's own reports.
            raise NotFoundError(f"document {document_id!r} not found",
                                details={"document_id": document_id})
        removed = await remove_document(caller, stored)
        return JSONResponse(content={"deleted": True, "chunks_removed": removed})

    @router.delete("/knowledge/documents", dependencies=idempotent)
    async def delete_all_documents(
        request: Request,
        caller: Principal = Depends(principal),
        confirm: bool = Query(default=False, description="Must be true: this removes every document."),
    ) -> JSONResponse:
        """Delete every document in the caller's own corpus (a team's corpus for a team owner or
        admin), at most ``BULK_DELETE_LIMIT`` per call: ``remaining`` says whether to call again.

        Each document goes through the same removal as ``DELETE /knowledge/documents/{id}`` -- its
        graph facts, tombstone, index entries and plan storage -- one at a time, so one that fails
        is reported in ``failed`` and the rest still go. Never reaches another person's documents
        or the global corpus: the list it works from is the caller's owner scope alone.
        """
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if not confirm:
            raise ValidationError(
                "confirm=true is required: this deletes every document in the corpus",
                details={"field": "confirm"},
            )
        owner = caller.knowledge_owner
        mine = await container.documents.list_active(owner_id=owner, limit=BULK_DELETE_LIMIT)
        deleted, chunks_removed, failed = 0, 0, []
        for stored in mine:
            try:
                chunks_removed += await remove_document(caller, stored)
                deleted += 1
            except Exception:  # noqa: BLE001 -- report it and carry on with the rest
                logger.warning("bulk knowledge delete: a document could not be removed", exc_info=True)
                failed.append(stored.id.value)
        stats = await container.documents.owner_stats(owner_id=owner)
        return JSONResponse(content={
            "deleted": deleted, "chunks_removed": chunks_removed, "failed": failed,
            "remaining": stats.documents,
        })

    @router.get("/knowledge/documents/{document_id}")
    async def get_document(
        request: Request,
        document_id: str,
        caller: Principal = Depends(principal),
        content: bool = Query(default=False, description="Include the document's full text."),
    ) -> JSONResponse:
        """One of the caller's documents: what it is, its size and how many chunks it was split into.

        Someone else's, a global one and an unknown id all answer the same 404, like the delete.
        The text comes back only when asked for (``content=true``); it is the caller's own upload.
        """
        await enforce_rate_limit(request, caller, "read")
        stored = await container.documents.get(DocumentId(document_id))
        if stored is None or stored.owner_id != caller.knowledge_owner:
            raise NotFoundError(f"document {document_id!r} not found", details={"document_id": document_id})
        chunks = await container.documents.chunks_for(stored.id, stored.version)
        body = {
            "document_id": stored.id.value,
            "title": stored.title,
            "version": stored.version,
            "status": str(stored.status),
            "cag_pinned": stored.cag_pinned,
            "source_type": str(stored.source_type),
            "language": stored.language,
            "size_bytes": len(stored.content.encode("utf-8")),
            "chunks": len(chunks),
            "created_at": stored.created_at.isoformat(),
            "updated_at": stored.updated_at.isoformat(),
            "metadata": dict(stored.metadata),
        }
        if content:
            body["content"] = stored.content
        return JSONResponse(content=body)

    @router.get("/knowledge")
    async def knowledge_summary(
        request: Request, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """The caller's corpus at a glance: how many documents, their size, how many are pinned, what
        a single upload may be and how much of the plan's storage is used (when the workspace is
        metered). There is one corpus per person (or per team), not several named knowledge bases."""
        await enforce_rate_limit(request, caller, "read")
        stats = await container.documents.owner_stats(owner_id=caller.knowledge_owner)
        storage = None
        storage_ws = await storage_workspace(caller)
        if storage_ws is not None:
            usage = await plans.usage(storage_ws)
            storage = {
                "plan": usage["plan"], "used_bytes": usage["storage_used"], "allowed_bytes": usage["storage_allowed"],
            }
        return JSONResponse(content={
            "documents": stats.documents,
            "content_bytes": stats.content_bytes,
            "cag_pinned": stats.pinned,
            "max_document_bytes": settings.knowledge.max_document_bytes,
            "upload_types": list(UPLOAD_TYPES),
            "storage": storage,
        })

    @router.post("/knowledge/documents/{document_id}/cag-pin", dependencies=idempotent)
    async def pin_cag_document(
        request: Request, document_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Pin a user-owned document into the CAG prefix (ADR-010)."""
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if container.cag is None:
            raise DependencyUnavailableError(
                "CAG is disabled on this deployment",
                dependency="cag",
            )
        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=caller.knowledge_owner, pinned=True
        )
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.delete("/knowledge/documents/{document_id}/cag-pin", dependencies=idempotent)
    async def unpin_cag_document(
        request: Request, document_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Remove a document from the CAG prefix."""
        await enforce_rate_limit(request, caller, "ingest")
        require_knowledge_write(caller)
        if container.cag is None:
            raise DependencyUnavailableError(
                "CAG is disabled on this deployment",
                dependency="cag",
            )
        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=caller.knowledge_owner, pinned=False
        )
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.get("/knowledge/cag")
    async def cag_preview(
        request: Request, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Preview the caller's current CAG prefix (budget, docs, clipped text)."""
        await enforce_rate_limit(request, caller, "read")
        if container.cag is None:
            return JSONResponse(
                content={
                    "enabled": False,
                    "tokens": 0,
                    "budget": 0,
                    "documents": [],
                }
            )
        prefix = await container.cag.prefix_for(caller.knowledge_owner)
        if prefix is None:
            return JSONResponse(
                content={
                    "enabled": True,
                    "tokens": 0,
                    "budget": container.cag.max_tokens,
                    "global_budget": container.cag.global_tokens,
                    "user_budget": container.cag.user_tokens,
                    "documents": [],
                    "identity": None,
                    "text": "",
                }
            )
        return JSONResponse(content={"enabled": True, **prefix.preview()})

    @router.get("/knowledge/documents")
    async def list_documents(
        request: Request,
        caller: Principal = Depends(principal),
        limit: int = Query(default=50, ge=1, le=100),
        # Bounded: an offset past int64 reached the database and came back as an outage.
        offset: int = Query(default=0, ge=0, le=1_000_000_000),
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        documents = await container.documents.list_active(
            owner_id=caller.knowledge_owner, limit=limit, offset=offset
        )
        return JSONResponse(
            content={
                "documents": [
                    {
                        "document_id": d.id.value,
                        "title": d.title,
                        "version": d.version,
                        "status": str(d.status),
                        "cag_pinned": d.cag_pinned,
                        "created_at": d.created_at.isoformat(),
                    }
                    for d in documents
                ]
            }
        )

    # -- knowledge graph (Phase 11) --------------------------------------------------------

    def _entity_json(entity: Any) -> dict[str, Any]:
        return {
            "key": entity.key,
            "name": entity.name,
            "type": entity.type,
            "aliases": list(entity.aliases),
            "confidence": round(entity.confidence, 4),
            "mention_count": entity.mention_count,
            "sources": list(entity.sources),
            "valid_from": entity.valid_from.isoformat() if entity.valid_from else None,
            "valid_to": entity.valid_to.isoformat() if entity.valid_to else None,
        }

    def _relation_json(relation: Any) -> dict[str, Any]:
        return {
            "subject": relation.subject_key,
            "predicate": relation.predicate,
            "object": relation.object_key,
            "confidence": round(relation.confidence, 4),
            "sources": list(relation.sources),
            "valid_from": relation.valid_from.isoformat() if relation.valid_from else None,
            "valid_to": relation.valid_to.isoformat() if relation.valid_to else None,
        }

    @router.get("/knowledge/graph")
    async def knowledge_graph(
        request: Request,
        caller: Principal = Depends(principal),
        query: str = Query(default="", max_length=200),
        type: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=50, ge=1, le=200),
        include_expired: bool = Query(default=False),
    ) -> JSONResponse:
        """The caller's own entities and the relations between them.

        Owner-scoped by construction: every store call takes ``caller.user_id`` and nothing from
        the request can name another owner. Global (``owner_id=None``) facts are not listed --
        this is "what AURA has learned from *my* documents".
        """
        await enforce_rate_limit(request, caller, "read")
        enabled = container.settings.knowledge.graph_enabled
        entities = await container.graph.find_entities(
            owner_id=caller.knowledge_owner, name=query or None, type=type, limit=limit,
            include_expired=include_expired,
        )
        relations = await container.graph.list_relations(
            owner_id=caller.knowledge_owner,
            entity_keys=[e.key for e in entities] if query or type else None,
            limit=limit * 2,
            include_expired=include_expired,
        )
        return JSONResponse(
            content={
                "enabled": enabled,
                "entities": [_entity_json(e) for e in entities],
                "relations": [_relation_json(r) for r in relations],
            }
        )

    @router.get("/knowledge/graph/entities/{entity_key}")
    async def knowledge_graph_entity(
        request: Request,
        entity_key: str,
        caller: Principal = Depends(principal),
        depth: int = Query(default=1, ge=1, le=3),
    ) -> JSONResponse:
        """One of the caller's entities, its provenance, and its current neighbourhood.

        Another user's key is reported exactly like an absent one (404).
        """
        await enforce_rate_limit(request, caller, "read")
        entity = await container.graph.get_entity(entity_key, owner_id=caller.knowledge_owner)
        if entity is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        neighbours, relations = await container.graph.neighbours(
            entity_key, owner_id=caller.knowledge_owner, depth=depth, limit=100
        )
        provenance = await container.graph.provenance(
            owner_id=caller.knowledge_owner, entity_key=entity_key
        )
        return JSONResponse(
            content={
                "entity": _entity_json(entity),
                "provenance": [
                    {
                        "source": p.source_id,
                        "document_id": p.document_id,
                        "document_version": p.document_version,
                        "extractor": p.extractor,
                        "confidence": round(p.confidence, 4),
                        "retired_at": p.retired_at.isoformat() if p.retired_at else None,
                    }
                    for p in provenance
                ],
                "neighbours": [_entity_json(e) for e in neighbours if e.key != entity_key],
                "relations": [_relation_json(r) for r in relations],
            }
        )

    # -- voice (Phase F2) ----------------------------------------------------------------

    async def transcribe_upload(
        file: Any, language: str | None, *, detail: str = "text", words: bool = True
    ) -> tuple[Any, str | None, Any]:
        """Speech to text for one uploaded file: ``(result, language used, engine)``. The one
        place the STT engine is checked, the language hint validated and the size limit
        enforced, so ``/voice/transcribe`` and ``/voice/task`` cannot drift apart. ``result`` is
        the transcript text, or -- for ``detail="segments"`` (ADR-042) -- the response body."""
        from ..ports.speech import LanguageAwareSpeechToText, TimestampedSpeechToText
        from ..voice.session import normalise_language

        if detail not in ("text", "segments"):
            raise ValidationError(
                "detail must be 'text' or 'segments'",
                details={"field": "detail", "reason": "detail_unsupported"},
            )
        engine = container.stt_engine
        if engine is None:
            raise DependencyUnavailableError(
                "no speech-to-text engine is configured on this deployment",
                dependency="faster-whisper",
            )
        hint: str | None = None
        if language is not None and language.strip():
            hint = normalise_language(language)
            if hint is None:
                raise ValidationError(
                    "language is not a supported language code; send an ISO-639-1 code such "
                    "as en or ar",
                    details={"field": "language", "reason": "language_unsupported"},
                )
        language_aware = isinstance(engine, LanguageAwareSpeechToText)
        english_only = (
            not engine.multilingual if language_aware
            else settings.voice.stt_model.endswith(".en")
        )
        if english_only:
            hint = None
        data = await file.read()
        if len(data) > MAX_AUDIO_BYTES:
            raise ValidationError(
                "uploaded audio exceeds the size limit", details={"limit_bytes": MAX_AUDIO_BYTES}
            )
        if detail == "segments":
            if not isinstance(engine, TimestampedSpeechToText):
                raise DependencyUnavailableError(
                    "the configured speech-to-text engine does not report timestamps",
                    dependency="faster-whisper",
                )
            transcript = await engine.transcribe_segments(data, language=hint, word_timestamps=words)
            body = transcript.as_dict(include_words=words)
            if english_only:
                body["language"] = "en"
            body = {
                **body,
                "engine": engine.name,
                "detail": "segments",
                "diarization": {
                    "available": False,
                    "reason": "the speech engine does not identify speakers; every segment's speaker is null",
                },
            }
            return body, body.get("language"), engine
        if language_aware:
            text, used = await engine.transcribe_detect(data, language=hint)
        else:
            text, used = await engine.transcribe(data, language=hint), hint
        if english_only:
            used = "en"
        return text, used, engine

    @router.post("/voice/transcribe")
    async def transcribe_audio(
        request: Request,
        file: UploadFile = File(...),
        language: str | None = Form(default=None, max_length=40),
        detail: str = Form(default="text", max_length=16),
        words: bool = Form(default=True),
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Speech to text via the container's `SpeechToText` engine (self-hosted
        `faster-whisper`, Phase F2). 503s with a clear `dependency_unavailable` body when no
        engine is configured, rather than pretending an empty transcript is a real answer.

        ``language`` (optional, ISO-639-1 such as ``ar``; ``AR-eg`` folds to ``ar``) is a hint
        for a multilingual model, validated exactly as a live-voice start frame is; an unknown
        code is a 422. Without it the model detects the language itself. An English-only
        (``*.en``) model ignores the hint, exactly as before the field existed: clients already
        in use send ``ar`` whenever the app is in Arabic, and must keep getting a transcript
        (docs/plans/arabic-language_plan.md, stage 4).

        The response's ``language`` (Phase V, additive) is the language the engine used --
        the hint it honoured, or the one it detected -- or ``null`` when it cannot say.

        ``detail=segments`` (ADR-042, additive; the default ``text`` is unchanged) returns the
        timestamped transcript: ``segments`` with ``start``/``end`` seconds, ``text``,
        ``confidence`` (0-1) and, unless ``words=false``, per-word times and probabilities.
        Every segment's ``speaker`` is ``null`` and ``diarization.available`` is ``false``: the
        engine cannot say who is talking, and labels are never invented. An engine that cannot
        report timestamps answers 503 ``dependency_unavailable``.
        """
        await enforce_rate_limit(request, caller, "voice")
        result, used, engine = await transcribe_upload(file, language, detail=detail, words=words)
        if detail == "segments":
            return JSONResponse(content=result)
        return JSONResponse(content={"text": result, "engine": engine.name, "language": used})

    @router.post("/voice/speak")
    async def synthesize_speech(
        request: Request,
        payload: SpeakRequest,
        caller: Principal = Depends(principal),
    ) -> Response:
        """Text to speech via the container's `TextToSpeech` engine (self-hosted Piper
        Arabic + espeak-ng English, Phase F2). Returns WAV bytes directly rather than
        base64-in-JSON -- the client plays the response body as-is."""
        await enforce_rate_limit(request, caller, "voice")
        if container.tts_engine is None:
            raise DependencyUnavailableError(
                "no text-to-speech engine is configured on this deployment", dependency="espeak-ng",
            )
        audio = await container.tts_engine.synthesize(payload.text, voice=payload.voice)
        if not audio:
            raise ValidationError("text contains nothing speakable")
        return Response(
            content=audio, media_type="audio/wav",
            headers={"X-Engine": container.tts_engine.name},
        )

    @router.post("/voice/task")
    async def voice_to_task(
        request: Request,
        file: UploadFile | None = File(default=None),
        text: str | None = Form(default=None, max_length=8000),
        language: str | None = Form(default=None, max_length=40),
        refine: bool = Form(default=True),
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Spoken (``file``) or typed (``text``) request -> a structured task, **never started**.

        Send exactly one of ``file`` (audio, transcribed as ``/voice/transcribe`` does) or
        ``text`` (a transcript the client already has) as ``multipart/form-data`` or
        ``application/x-www-form-urlencoded``; ``language`` is the usual ``en``/``ar`` hint and
        ``refine=false`` skips the optional model refinement.

        The body is ``{goal, constraints[], repository, deliverable, priority, ambiguities[],
        needs_clarification, questions[]}`` plus ``transcript``, ``language``, ``source``
        (``deterministic`` or ``llm``), ``refinement`` (what the model stage did), ``assumptions``
        and -- only when nothing needs asking -- ``suggested_request``, a body for
        ``POST /api/v3/agents/tasks``. A gap (no goal, a code task with no repository, a repository
        without its owner, a goal that is only "fix it", a request with no stated deliverable) is
        never guessed: it becomes an ambiguity and a localized question, and
        ``needs_clarification`` is true. The client asks, then submits the task itself; this route
        starts nothing (``started`` is always false)."""
        from ..text.language import normalize_language
        from ..voice.task_extractor import TaskExtractor, task_goal_text

        await enforce_rate_limit(request, caller, "voice")
        typed = (text or "").strip()
        if file is not None and typed:
            raise ValidationError("send audio or text, not both", details={"field": "file"})
        if file is None and not typed:
            raise ValidationError("send audio in `file` or a transcript in `text`",
                                  details={"field": "text"})
        hint = normalize_language(language) if language else None
        if language and language.strip() and hint is None:
            raise ValidationError(
                "language is not a supported language code; send an ISO-639-1 code such as en or ar",
                details={"field": "language", "reason": "language_unsupported"},
            )
        transcript = typed
        spoken_language: str | None = None
        if file is not None:
            transcript, spoken_language, _engine = await transcribe_upload(file, language)
        extractor = TaskExtractor(
            container.router if settings.voice.task_refine_enabled else None,
        )
        task, refinement = await extractor.extract(
            transcript, language=spoken_language or hint, refine=refine and settings.voice.task_refine_enabled,
        )
        if refine and not settings.voice.task_refine_enabled:
            refinement = {"requested": True, "status": "disabled"}
        body = task.as_dict()
        suggested = None
        if not task.needs_clarification:
            suggested = {"goal": task_goal_text(task), "priority": task.priority or "normal"}
            if task.repository:
                suggested["persona_hint"] = "engineer"
        return JSONResponse(content={
            **body,
            "transcript": transcript,
            "refinement": refinement,
            "suggested_request": suggested,
            "started": False,
        })

    # -- memory ------------------------------------------------------------------------

    @router.get("/memory")
    async def list_memories(
        request: Request,
        caller: Principal = Depends(principal),
        query: str = Query(default="", max_length=500),
        limit: int = Query(default=20, ge=1, le=100),
        # The client pages with ``offset`` (INT-043); it used to be dropped, so every page was
        # page one. Bounded so a ranked search cannot be asked to over-fetch without limit.
        offset: int = Query(default=0, ge=0, le=1000),
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            return JSONResponse(content={"memories": [], "enabled": False})
        if query:
            # Recall ranks rather than pages, so take the first ``offset + limit`` by rank and
            # drop the ones already shown: the same ordering as the page before it.
            hits = await container.memory.recall(
                MemoryQuery(owner_id=caller.user_id, text=query, limit=offset + limit)
            )
            records = [h.record for h in hits][offset:offset + limit]
        else:
            records = await container.memory_store.list_for_owner(
                caller.user_id, limit=limit, offset=offset
            )
        return JSONResponse(
            content={
                "enabled": True,
                "memories": [
                    {
                        "id": r.id.value,
                        "kind": str(r.kind),
                        "content": r.content,
                        "subject": r.subject,
                        "confidence": round(r.confidence, 3),
                        "source": r.provenance.source,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in records
                ],
            }
        )

    @router.post("/memory", dependencies=idempotent)
    async def write_memory(
        request: Request, payload: MemoryWriteRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        record = await container.memory.remember(
            owner_id=caller.user_id,
            content=payload.content,
            subject=payload.subject,
            kind=_parse_enum(MemoryKind, payload.kind) or MemoryKind.SEMANTIC,
            source=f"api:v3:{caller.user_id.value}",
            corrects_subject=payload.corrects_subject,
        )
        return JSONResponse(content={"id": record.id.value, "content": record.content})

    @router.delete("/memory/{memory_id}", dependencies=idempotent)
    async def delete_memory(
        request: Request, memory_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        await enforce_rate_limit(request, caller, "read")
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        from ..domain.identifiers import MemoryId

        try:
            wanted = MemoryId(memory_id)
        except ValueError:  # no memory can have such an id
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        deleted = await container.memory.forget(wanted, owner_id=caller.user_id)
        if not deleted:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        return JSONResponse(content={"deleted": True})

    # -- automatic lessons awaiting review (ADR-040, row 60; ADR-008's human promotion) ------

    def _lessons_engine(caller: Principal) -> Any:
        if caller.is_service:
            # Memory is a person's (AR-4): a service key has none, so it has no lessons to review.
            raise HTTPException(status_code=403, detail={"error": "forbidden"})
        if container.memory is None:
            raise FeatureDisabledError("memory is not enabled on this install", feature="memory")
        return container.memory

    @router.get("/memory/lessons")
    async def list_pending_lessons(
        request: Request, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """The caller's Engineer lessons waiting for approval, newest first.

        Written by the lesson-extraction job after Engineer turns (``AURA_AUTO_LESSONS_ENABLED``);
        until approved they sit in a scope no persona's recall reads.
        """
        await enforce_rate_limit(request, caller, "read")
        from ..domain.lessons import ENGINEER_SCOPE

        records = await _lessons_engine(caller).list_pending_lessons(caller.user_id, scope=ENGINEER_SCOPE)
        return JSONResponse(content={"lessons": [
            {
                "id": r.id.value,
                "content": r.content,
                "kind": r.metadata.get("lesson_kind"),
                "turn_outcome": r.metadata.get("turn_outcome"),
                "created_at": r.created_at.isoformat(),
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            }
            for r in records
        ]})

    @router.post("/memory/lessons/{memory_id}/approve", dependencies=idempotent)
    async def approve_lesson(
        request: Request, memory_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Promote one pending lesson into the Engineer's memory. The approval names the caller
        and the time, on the record and in the audit log. Not the caller's lesson: 404."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.identifiers import MemoryId
        from ..domain.lessons import ENGINEER_SCOPE

        engine = _lessons_engine(caller)
        approver = caller.email or caller.user_id.value
        try:
            lesson_id = MemoryId(memory_id)
        except ValueError:
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        record = await engine.approve_lesson(
            lesson_id, owner_id=caller.user_id, scope=ENGINEER_SCOPE, approved_by=approver,
        )
        if record is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        await audit_admin(request, caller, "memory.lesson.approve", f"memory:{record.id.value}", "success")
        return JSONResponse(content={"id": record.id.value, "approved": True, "content": record.content})

    @router.post("/memory/lessons/{memory_id}/reject", dependencies=idempotent)
    async def reject_lesson(
        request: Request, memory_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Discard one pending lesson. Not the caller's lesson: 404."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.identifiers import MemoryId
        from ..domain.lessons import ENGINEER_SCOPE

        engine = _lessons_engine(caller)
        try:
            lesson_id = MemoryId(memory_id)
        except ValueError:
            raise HTTPException(status_code=404, detail={"error": "not_found"}) from None
        deleted = await engine.reject_lesson(lesson_id, owner_id=caller.user_id, scope=ENGINEER_SCOPE)
        if not deleted:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        await audit_admin(request, caller, "memory.lesson.reject", f"memory:{memory_id}", "success")
        return JSONResponse(content={"id": memory_id, "rejected": True})

    # -- personal data key (ADR-032) ---------------------------------------------------

    #: Own budget, independent of the general limiter (which may be disabled): a DEK changes
    #: rarely, and a client fetches it once per install plus once per rotation.
    data_key_limiter = SlidingWindowRateLimiter(
        container.cache_backend, policies=(), metrics=getattr(container, "metrics", None)
    )
    data_key_headers = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}

    @router.get("/keys/data")
    async def personal_data_key(
        request: Request, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """The caller's own data keys, for encrypting the synced personal-OS fields (ADR-032).

        Always the authenticated subject's keys -- nothing in the request can name another user.
        Never cached (``no-store``), never logged (only the key ids reach the audit log), refused
        to service keys, and refused over plain HTTP in staging/production.
        """
        if caller.is_service:
            await audit_service(request, caller, "data_key.denied", "refused", {})
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("data keys are issued to users only").to_dict(),
                headers=data_key_headers,
            )
        forwarded = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        if settings.environment.is_production_like and (forwarded or request.url.scheme) == "http":
            raise HTTPException(
                status_code=403,
                detail={"error": "tls_required", "message": "data keys are only served over TLS"},
                headers=data_key_headers,
            )
        decision = await data_key_limiter.check_limit(
            key=caller.user_id.value, scope="data_key", limit=10
        )
        if not decision.allowed:
            raise HTTPException(
                status_code=429,
                detail=RateLimitedError(
                    "rate limit exceeded", retry_after=decision.retry_after_s
                ).to_dict(),
                headers={**data_key_headers, "Retry-After": str(decision.retry_after_s)},
            )
        keyring = await container.user_data_keys.keyring(caller.user_id, create=True)
        try:
            await container.audit.record(AuditEvent(
                action="data_key.read", actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"user:{caller.user_id.value}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request),
                detail={"kids": [k.kid for k in keyring.keys], "primary": keyring.primary.kid},
            ))
        except Exception:
            logger.warning("data key audit write failed", exc_info=False)
        return JSONResponse(
            content={
                "format": "gcm2",
                "primary": keyring.primary.kid,
                "keys": [
                    {
                        "kid": k.kid,
                        "key": base64.b64encode(k.key).decode("ascii"),
                        "created_at": k.created_at.isoformat(),
                    }
                    for k in keyring.keys
                ],
            },
            headers=data_key_headers,
        )

    # -- sessions ----------------------------------------------------------------------

    def _checkpoint_session(session_id: str, caller: Principal) -> SessionId:
        if caller.is_service:
            # A service key has no conversation (AR-4); same refusal as a session id on /chat.
            raise ValidationError("a service key cannot use a session")
        try:
            return SessionId(session_id)
        except ValueError as exc:
            raise ValidationError("session id is not a valid identifier") from exc

    @router.delete("/sessions/{session_id}", dependencies=idempotent)
    async def delete_session(
        request: Request, session_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Forget the server's transcript of one conversation (audit F-07).

        Deleting a chat on the client removed its local rows and tombstoned their sync copies, but
        the episodic transcript the kernel injects into every later turn of that session (cache,
        30-day TTL) stayed: the assistant kept "remembering" a conversation the user had deleted.
        Owner-scoped like every episodic call, so naming another user's session id clears nothing
        of theirs; idempotent, so a client retrying a delete it could not confirm gets 200 again.
        """
        await enforce_rate_limit(request, caller, "read")
        try:
            session = SessionId(session_id)
        except ValueError as exc:
            raise ValidationError("session id is not a valid identifier") from exc
        await container.episodic.clear(session, caller.user_id)
        return JSONResponse(content={"deleted": True})

    @router.get("/sessions/{session_id}/checkpoint")
    async def get_session_checkpoint(
        request: Request, session_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """The last saved checkpoint of one of the caller's conversations (row 26).

        Decisions, completed work, blockers and next steps, as ``memory/checkpoint.py`` writes them.
        Owner-scoped: the checkpoint key is namespaced by the caller's own id, so naming another
        user's session id reads an empty slot of the caller's own namespace and answers 404 --
        indistinguishable from a session that was never checkpointed.
        """
        await enforce_rate_limit(request, caller, "read")
        session = _checkpoint_session(session_id, caller)
        checkpoint = await container.episodic.latest_checkpoint(session, caller.user_id)
        if checkpoint is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        return JSONResponse(content={"session_id": session.value, "checkpoint": checkpoint.as_dict()})

    @router.post("/sessions/{session_id}/checkpoint", dependencies=idempotent)
    async def write_session_checkpoint(
        request: Request, session_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Write (and save) a checkpoint of one of the caller's conversations now.

        Model-written when the deployment has a model that answers, extractive otherwise
        (``checkpoint.source`` says which). A conversation with nothing saved in it answers 404:
        there is nothing to write down. Counts against the chat budget because it may be a model
        call.
        """
        await enforce_rate_limit(request, caller, "chat")
        session = _checkpoint_session(session_id, caller)
        checkpoint = await container.episodic.checkpoint(session, caller.user_id, save=True)
        if checkpoint.covers_messages == 0 and checkpoint.is_empty():
            raise HTTPException(status_code=404, detail={"error": "not_found", "reason": "empty_session"})
        return JSONResponse(content={"session_id": session.value, "checkpoint": checkpoint.as_dict()})

    # -- per-turn usage ----------------------------------------------------------------

    @router.get("/turns/{turn_id}/usage")
    async def turn_usage(
        request: Request, turn_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """What one of the caller's own turns consumed: tokens by purpose, cost, model, latency.

        ``turn_id`` is the one ``/chat`` and the stream's ``done`` frame return. The same numbers
        come back inline on that response; this is for reading them later, when the client did
        not keep them. Content-free, like the telemetry it reads.

        Owner-scoped by a keyed reference stamped on the turn (``aura_core.security.owner_ref``),
        because the telemetry table holds no user id. A turn that does not exist, is someone
        else's, or was recorded before ownership was tracked all answer the same 404, so a turn
        id cannot be probed for existence. A deployment with no signing secret has no references
        and therefore answers 404 for every turn: it fails closed.
        """
        await enforce_rate_limit(request, caller, "read")
        try:
            TurnId(turn_id)
        except ValueError as exc:
            raise ValidationError("turn id is not a valid identifier") from exc
        make_ref = getattr(container, "owner_ref", None)
        owner_ref = make_ref(caller.user_id.value) if make_ref is not None else None
        usage = (
            await container.telemetry_sink.get_turn_usage(turn_id, owner_ref) if owner_ref else None
        )
        if usage is None:
            raise NotFoundError(f"turn {turn_id!r} not found", details={"turn_id": turn_id})
        return JSONResponse(content=usage)

    # -- feedback ----------------------------------------------------------------------

    @router.post("/feedback", dependencies=idempotent)
    async def submit_feedback(
        request: Request, payload: FeedbackRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Record a rating or correction.

        Feeds the curation pipeline (ADR-008 Loop B). A correction is the highest-signal
        training example the system can obtain, which is why the endpoint accepts one.
        """
        await enforce_rate_limit(request, caller, "read")
        from datetime import datetime, timezone
        from uuid import uuid4

        from ..learning.curation import FeedbackRecord

        record = FeedbackRecord(
            id=str(uuid4()),
            prompt=payload.prompt or "",
            response=payload.response or "",
            rating=payload.rating,
            correction=payload.correction,
            user_ref=caller.user_id.value,
            created_at=datetime.now(timezone.utc),
            metadata={
                "turn_id": payload.turn_id,
                "comment": payload.comment or "",
            },
        )
        await container.feedback.put(record, owner_id=caller.user_id)
        container.metrics.feedback_total.labels(rating=str(payload.rating)).inc()
        logger.info(
            "feedback recorded",
            extra={"turn_id": payload.turn_id, "rating": payload.rating,
                   "has_correction": bool(payload.correction)},
        )
        return JSONResponse(content={"recorded": True})

    @router.get("/feedback")
    async def list_feedback(
        request: Request,
        caller: Principal = Depends(principal),
        turn_id: str | None = Query(default=None, max_length=64),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> JSONResponse:
        """The caller's own ratings, newest first, optionally for one turn.

        Content-free on purpose: the stored record also holds the prompt, the reply and any
        correction the person typed, and those stay out of this answer (``has_correction`` says
        whether there is one). Owner-scoped in the store, which has no unscoped list.
        """
        await enforce_rate_limit(request, caller, "read")
        if caller.is_service:
            raise AuthorizationError("a service key has no ratings of its own to list")
        rows = await container.feedback.list_for_owner(caller.user_id, limit=200)
        wanted = [r for r in rows if turn_id is None or r.metadata.get("turn_id") == turn_id]
        wanted.sort(key=lambda r: r.created_at, reverse=True)
        return JSONResponse(content={"feedback": [
            {
                "id": r.id,
                "turn_id": r.metadata.get("turn_id"),
                "rating": r.rating,
                "comment": r.metadata.get("comment") or "",
                "has_correction": bool(r.correction),
                "created_at": r.created_at.isoformat(),
            }
            for r in wanted[:limit]
        ]})

    # -- introspection -----------------------------------------------------------------

    @router.get("/tools")
    async def list_tools(caller: Principal = Depends(principal)) -> JSONResponse:
        caps = frozenset(granted(caller))
        # INT-002: the Engineer a customer's plan includes (WP11) is usable on ``/agents``, so its tools
        # belong in the catalog the app reads for its chips and confirmation cards. Display only (a
        # call is still checked at dispatch), so a failed plan lookup lists what the role grants
        # instead of failing the whole catalog -- unlike ``/agents``, which must not report "not
        # entitled" for a customer who is.
        if "engineer_agent" not in caps:
            try:
                if await engineer_granted(caller):
                    caps = caps | {"engineer_agent"}
            except HTTPException:
                logger.warning("could not read the caller's plan for the tool catalog", exc_info=True)
        specs = container.tools.available(capabilities=tuple(caps))
        return JSONResponse(
            content={
                "tools": [
                    {
                        "name": s.name,
                        "description": s.description,
                        "category": str(s.category),
                        "side_effecting": s.side_effecting,
                        "requires_confirmation": s.requires_confirmation,
                        "parameters": s.json_schema(),
                    }
                    for s in specs
                ]
            }
        )

    async def _engineer_consent_current(caller: Principal) -> bool:
        store = getattr(container, "engineer_consent", None)
        if store is None:
            return True
        consent = await store.get(caller.user_id)
        return consent is not None and consent.is_current(ENGINEER_CONSENT_NOTICE_VERSION)

    async def _custom_agents_summary(caller: Principal) -> list[dict[str, Any]]:
        """The caller's own agents, without their instruction text (``GET /agents/{id}`` has it).
        A service key has none."""
        agents_store = getattr(container, "custom_agents", None)
        if caller.is_service or agents_store is None:
            return []
        return [a.as_dict(include_instruction=False) for a in await agents_store.list_for_owner(caller.user_id)]

    async def _execution_block(caller: Principal, *, by_role: bool, entitled: bool) -> dict[str, Any]:
        """What the new-session sheet may offer (ADR-072 decision 7), from the same gate the cloud
        routes enforce, so the client never offers a choice the server will refuse. Additive: an
        older app ignores it. Fields that WP-05 supplies (consent, hours) are ``null`` until then;
        ``reason`` is the refusal code the server would answer with, or ``null`` when cloud is
        available."""
        gate = getattr(container, "cloud_gate", None)
        if gate is None:
            return {"cloud_available": False, "reason": "cloud_unavailable", "customer": not by_role,
                    "consent_required": None, "github_connected": None, "hours_left": None}
        subject = CloudSubject(caller.user_id, by_role=by_role, plan_engineer=entitled and not by_role)
        decision = await gate.evaluate(subject)
        return {
            "cloud_available": decision.eligible,
            "reason": decision.code,
            "customer": decision.customer,
            "consent_required": decision.consent_required,
            "github_connected": decision.github_connected,
            "hours_left": decision.hours_left,
        }

    @router.get("/agents")
    async def list_agents(caller: Principal = Depends(principal)) -> JSONResponse:
        caps = frozenset(granted(caller))
        if "engineer_agent" not in caps and await engineer_granted(caller):
            caps = caps | {"engineer_agent"}  # a customer's Engineer comes from their plan (WP11)
        # Not here, but in another of the caller's workspaces: name them, so the app can offer to
        # switch (a turn uses the active workspace; sign-in and pairing accept any of them).
        engineer_elsewhere: list[dict[str, Any]] = []
        if ("engineer_agent" not in caps and plans is not None
                and container.settings.security.engineer_for_customers):
            try:
                engineer_elsewhere = [
                    {"id": ws.id, "kind": ws.kind.value, "name": ws.name, "role": m.role.value}
                    for ws, m in await plans.engineer_workspaces(caller.user_id.value)
                ]
            except Exception:
                # A pointer, not a gate: the list still loads without it.
                logger.warning("could not list the caller's Engineer workspaces", exc_info=True)
        # D-03: whether this caller must agree to the Anthropic notice before the persona runs,
        # so a client can show the notice before the first send instead of after a refusal.
        consent_current = await _engineer_consent_current(caller)

        def _agent_tools(spec: Any) -> tuple[list[str], list[dict[str, str]]]:
            """What this persona can actually use for this caller, and what its grant names but
            the caller cannot (audit F-tools, ADR-058).

            A grant is a ceiling, not a promise: a tool that is not registered here (a deployment
            opt-in, ``CONDITIONAL_TOOLS``) or that the caller's capabilities or the persona's risk
            ceiling exclude must not be advertised as usable, or the client offers a capability
            the turn will refuse.
            """
            withheld = withheld_capabilities(spec.required_capabilities)
            usable = sorted(
                t.name for t in container.tools.available(
                    capabilities=caps, max_sensitivity=spec.risk_ceiling
                )
                if spec.permits_tool(t.name)
                and not (t.required_capability and t.required_capability in withheld)
            )
            if spec.allowed_tools is None:
                return usable, []
            have = set(usable)
            unavailable: list[dict[str, str]] = []
            for name in sorted(spec.allowed_tools):
                if name in have:
                    continue
                if name in container.tools:
                    unavailable.append({"name": name, "reason": "not_permitted"})
                    continue
                entry = {"name": name, "reason": "not_registered"}
                if name in CONDITIONAL_TOOLS:
                    entry["condition"] = CONDITIONAL_TOOLS[name]
                unavailable.append(entry)
            return usable, unavailable

        agent_tools = {spec.id: _agent_tools(spec) for spec in container.agents}
        execution = await _execution_block(caller, by_role="engineer_agent" in granted(caller),
                                           entitled="engineer_agent" in caps)
        serves_sensitive = bool(getattr(container.router, "serves_sensitive", True))
        return JSONResponse(
            content={
                "agents": [
                    {
                        "id": spec.id,
                        "name": spec.name,
                        "prompt": spec.prompt_template_id,
                        "version": container.prompts.get(spec.prompt_template_id).version,
                        "description": container.prompts.get(spec.prompt_template_id).description,
                        # None means "no restriction beyond your own capabilities" (the
                        # orchestrator); a list is this persona's actual tool grant (Phase C1).
                        "allowed_tools": (
                            agent_tools[spec.id][0] if spec.allowed_tools is not None else None
                        ),
                        # What this caller can use as this persona, and what the grant names but
                        # is not usable here (not registered on this deployment, or not permitted).
                        "available_tools": agent_tools[spec.id][0],
                        "unavailable_tools": agent_tools[spec.id][1],
                        # Name prefixes extending that grant (the engineer's `mcp_`, audit T-03).
                        "allowed_tool_prefixes": sorted(spec.allowed_tool_prefixes),
                        "risk_ceiling": spec.risk_ceiling.name,
                        "required_capabilities": sorted(spec.required_capabilities),
                        # Whether *this* caller can actually select this persona -- a persona
                        # under-privileged for the caller silently resolves to the orchestrator
                        # at turn time (AgentRegistry.resolve), so surfacing it here lets a client
                        # grey it out instead of offering a choice that quietly does something else.
                        "usable": spec.required_capabilities.issubset(caps),
                        "consent_required": (
                            workload_class_for_turn("chat", spec.id) is WorkloadClass.ENGINEER
                            and not consent_current
                        ),
                        # Audit E1: whether this deployment has a model allowed to receive this
                        # persona's turns at all. Every Engineer turn starts SENSITIVE; with no
                        # provider permitted SENSITIVE content, each one is refused.
                        "servable": (
                            serves_sensitive
                            if workload_class_for_turn("chat", spec.id) is WorkloadClass.ENGINEER
                            else True
                        ),
                    }
                    for spec in container.agents
                ],
                "engineer_workspaces": engineer_elsewhere,
                "custom_agents": await _custom_agents_summary(caller),
                "execution": execution,
            }
        )

    def _workspace_body(w: Any, ttl_hours: float) -> dict[str, Any]:
        """One workspace as the routes show it. ``expires_at`` is computed from the deployment's TTL
        rather than stored, so changing the TTL does not leave rows advertising the old one."""
        return {
            "id": w.id.value,
            "repo": w.repo,
            "status": w.status,
            "branch": w.branch,
            "created_at": w.created_at.isoformat(),
            "last_active_at": w.last_active_at.isoformat(),
            "expires_at": (w.last_active_at + timedelta(hours=ttl_hours)).isoformat(),
        }

    @router.get("/engineering/workspaces")
    async def list_agent_workspaces(caller: Principal = Depends(principal)) -> JSONResponse:
        """The caller's persistent engineer-agent workspaces.

        Read on demand rather than synced: a workspace is live host state, and a client replica
        would be stale the moment the reaper ran. `expires_at` is computed from the deployment's
        configured TTL rather than stored, so changing the TTL does not leave every existing row
        advertising the old one.
        """
        if container.workspace_manager is None:
            return JSONResponse(content={"workspaces": [], "enabled": False})
        ttl_hours = container.settings.sandbox.workspace_ttl_hours
        rows = await container.workspace_manager.list_for_user(caller.user_id)
        body: dict[str, Any] = {
            "enabled": True,
            "ttl_hours": ttl_hours,
            "workspaces": [_workspace_body(w, ttl_hours) for w in rows],
        }
        usage = await _cloud_usage_body(caller)
        if usage is not None:
            body["usage"] = usage
        return JSONResponse(content=body)

    async def _cloud_usage_body(caller: Principal) -> dict[str, Any] | None:
        """Sandbox hours used and left this month, for a deployment running cloud sandboxes
        (ADR-072 decision 6). ``None`` otherwise, so the Docker deployment's answer is unchanged."""
        allowance = getattr(container, "cloud_allowance", None)
        if allowance is None or getattr(container, "cloud_sandbox_runner", None) is None:
            return None
        try:
            status = await allowance.hours_left(caller.user_id)
        except Exception:
            logger.warning("could not read sandbox hours", exc_info=True)
            return None
        return {
            "period": status.period, "resets_at": status.resets_at.isoformat(),
            "used_hours": status.used_hours, "allowed_hours": status.allowed_hours,
            "left_hours": status.left_hours,
        }

    class CreateWorkspaceRequest(BaseModel):
        repo: str = Field(
            min_length=3, max_length=400,
            description="The repository this workspace is for: 'owner/name' or a GitHub URL.",
        )

    @router.post("/engineering/workspaces", dependencies=idempotent)
    async def create_agent_workspace(
        payload: CreateWorkspaceRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Create (or resume) the caller's persistent workspace for a repository, outside a chat turn.

        This is the server-side workspace of ADR-013: a durable checkout directory keyed by
        (user, repository), the one ``open_workspace`` opens for the agent. **It creates the
        workspace, it does not clone into it** -- the repository arrives when the agent (or a
        ``run_command``) clones it, which needs the user's GitHub connection. It is empty until then.

        Opening is an admission decision (memory, how many exist); a host that cannot afford another
        is 503 rather than a workspace that dies mid-build. The workspace is stopped again straight
        away -- nothing is using it yet, and a stopped one holds no memory (the next turn resumes
        it). 201 when it is new, 200 when it already existed.
        """
        if not await engineer_granted(caller):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("the Engineer is not available to this account").to_dict(),
            )
        manager = container.workspace_manager
        if manager is None:
            raise HTTPException(status_code=404, detail="workspaces are not enabled")
        await require_cloud(caller)  # ADR-072: a customer needs every cloud rule, per request
        identity = RepositoryIdentity.parse_or_none(payload.repo)
        if identity is None:
            raise ValidationError("repo must be 'owner/name' or a GitHub URL", details={"field": "repo"})
        existed = await manager.get(caller.user_id, identity.slug) is not None
        try:
            opened = await manager.open(caller.user_id, identity.slug)
        except WorkspaceCapacityError as exc:  # the host cannot afford another workspace right now
            raise DependencyUnavailableError(str(exc), dependency="workspace_capacity") from exc
        await manager.pause(opened.record.id)
        record = await manager.get(caller.user_id, identity.slug) or opened.record
        ttl_hours = container.settings.sandbox.workspace_ttl_hours
        return JSONResponse(
            status_code=200 if existed else 201,
            content={
                "workspace": _workspace_body(record, ttl_hours),
                "created": not existed,
                "evicted": list(opened.evicted),
            },
        )

    @router.delete("/engineering/workspaces/{workspace_id}", dependencies=idempotent)
    async def delete_agent_workspace(
        workspace_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Delete one of the caller's workspaces and everything in it.

        Ownership is checked against the caller rather than trusted from the path: a workspace id
        is guessable enough that treating it as a capability would let one user delete another's
        checkout. A workspace belonging to someone else is reported as absent, not forbidden --
        the same answer either way tells an unauthorised caller nothing about what exists.
        """
        if container.workspace_manager is None:
            raise HTTPException(status_code=404, detail="workspaces are not enabled")
        mine = await container.workspace_manager.list_for_user(caller.user_id)
        target = next((w for w in mine if w.id.value == workspace_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="workspace not found")
        await container.workspace_manager.destroy(target)
        return JSONResponse(content={"deleted": workspace_id, "repo": target.repo})

    # ADR-043: start/stop/restart, resource stats and the read-only paired-desktop status.
    from .engineering_ops import register_engineering_ops

    register_engineering_ops(
        router, container, principal=principal, enforce_rate_limit=enforce_rate_limit,
        idempotent=idempotent, Depends=Depends, HTTPException=HTTPException,
        JSONResponse=JSONResponse, Request=Request,
        engineer_granted=engineer_granted, AuthorizationError=AuthorizationError,
        require_cloud=require_cloud,
    )

    class EngineerConsentRequest(BaseModel):
        notice_version: str = Field(min_length=1, max_length=64)

    def _consent_body(consent: Any) -> dict[str, Any]:
        current = consent is not None and consent.is_current(ENGINEER_CONSENT_NOTICE_VERSION)
        return {
            "accepted": current,
            "notice_version": consent.notice_version if current else None,
            "current_version": ENGINEER_CONSENT_NOTICE_VERSION,
            "accepted_at": consent.accepted_at.isoformat() if current else None,
        }

    def _consent_store_or_refuse(caller: Principal) -> Any:
        if caller.is_service:
            # A service key is not a person; it cannot agree to anything on someone's behalf.
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("a service key cannot give consent").to_dict(),
            )
        store = getattr(container, "engineer_consent", None)
        if store is None:
            raise FeatureDisabledError("the consent store is not configured on this install", feature="consent")
        return store

    @router.get("/engineering/consent")
    async def get_engineer_consent(caller: Principal = Depends(principal)) -> JSONResponse:
        """Whether the caller agreed to the current Engineer notice (D-03, WP1)."""
        store = _consent_store_or_refuse(caller)
        return JSONResponse(content=_consent_body(await store.get(caller.user_id)))

    async def _audit_consent(request: Request, caller: Principal, action: str, version: str | None) -> None:
        """Who agreed to or withdrew the Engineer notice, and when (audit 2026-12-08, ENG-B08):
        consent is what lets a person's code reach Anthropic, so its changes belong in the audit
        log. Best-effort: a failed audit write never undoes the person's choice."""
        try:
            await container.audit.record(AuditEvent(
                action=action, actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"user:{caller.user_id.value}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request), detail={"notice_version": version},
            ))
        except Exception:
            logger.warning("engineer consent audit write failed", exc_info=False)

    @router.post("/engineering/consent")
    async def accept_engineer_consent(
        request: Request, payload: EngineerConsentRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Record agreement to the notice the client showed. Only the current version counts: an
        out-of-date client must not record agreement to text the server no longer presents."""
        store = _consent_store_or_refuse(caller)
        if payload.notice_version != ENGINEER_CONSENT_NOTICE_VERSION:
            return JSONResponse(
                status_code=409,
                content={
                    "error": "consent_version_mismatch",
                    "message": "This app shows an older Engineer notice; update the app.",
                    "retryable": False,
                    "details": {"current_version": ENGINEER_CONSENT_NOTICE_VERSION},
                },
            )
        await enforce_rate_limit(request, caller, "read")
        consent = await store.accept(
            caller.user_id, payload.notice_version, at=container.clock.now()
        )
        await _audit_consent(request, caller, "engineer.consent_accepted", payload.notice_version)
        return JSONResponse(content=_consent_body(consent))

    @router.delete("/engineering/consent")
    async def withdraw_engineer_consent(
        request: Request, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Withdraw agreement. Idempotent; the next Engineer turn is refused until agreed again."""
        store = _consent_store_or_refuse(caller)
        await enforce_rate_limit(request, caller, "read")
        consent = await store.withdraw(caller.user_id, at=container.clock.now())
        await _audit_consent(request, caller, "engineer.consent_withdrawn", None)
        return JSONResponse(content=_consent_body(consent))

    # -- cloud consent (ADR-072 decision 6, WP-05) ---------------------------------------
    #
    # A separate notice from the Engineer's: it is about the *server* running and keeping a
    # person's code. The wording is the owner's to supply; until then the notice key and version
    # are marked as placeholders and `notice_is_placeholder` says so, so a client can refuse to
    # present it. A turn in the cloud without a current record is refused `cloud_consent_required`.

    class CloudConsentRequest(BaseModel):
        notice_version: str = Field(min_length=1, max_length=64)

    def _cloud_consent_body(consent: Any) -> dict[str, Any]:
        current = consent is not None and consent.is_current(CLOUD_CONSENT_NOTICE_VERSION)
        return {
            "accepted": current,
            "notice_version": consent.notice_version if current else None,
            "current_version": CLOUD_CONSENT_NOTICE_VERSION,
            "notice_key": CLOUD_CONSENT_NOTICE_KEY,
            "notice_is_placeholder": CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER,
            "accepted_at": consent.accepted_at.isoformat() if current else None,
        }

    def _cloud_consent_store_or_refuse(caller: Principal) -> Any:
        if caller.is_service:
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("a service key cannot give consent").to_dict(),
            )
        store = getattr(container, "cloud_consent", None)
        if store is None:
            raise FeatureDisabledError(
                "the cloud consent store is not configured on this install", feature="cloud_consent")
        return store

    @router.get("/engineering/cloud-consent")
    async def get_cloud_consent(caller: Principal = Depends(principal)) -> JSONResponse:
        store = _cloud_consent_store_or_refuse(caller)
        return JSONResponse(content=_cloud_consent_body(await store.get(caller.user_id)))

    @router.post("/engineering/cloud-consent")
    async def accept_cloud_consent(
        payload: CloudConsentRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Record agreement to the notice the client showed. Only the current version counts: an
        out-of-date client must not record agreement to text the server no longer presents."""
        store = _cloud_consent_store_or_refuse(caller)
        if payload.notice_version != CLOUD_CONSENT_NOTICE_VERSION:
            return JSONResponse(
                status_code=409,
                content={
                    "error": "consent_version_mismatch",
                    "message": "This app shows an older cloud notice; update the app.",
                    "retryable": False,
                    "details": {"current_version": CLOUD_CONSENT_NOTICE_VERSION},
                },
            )
        consent = await store.accept(
            caller.user_id, payload.notice_version, at=container.clock.now())
        return JSONResponse(content=_cloud_consent_body(consent))

    @router.delete("/engineering/cloud-consent")
    async def withdraw_cloud_consent(caller: Principal = Depends(principal)) -> JSONResponse:
        """Withdraw agreement. Idempotent; the next cloud turn is refused until agreed again.
        Saved workspaces are not deleted by this (they expire on their own, or on erasure)."""
        store = _cloud_consent_store_or_refuse(caller)
        consent = await store.withdraw(caller.user_id, at=container.clock.now())
        return JSONResponse(content=_cloud_consent_body(consent))

    # -- review profile (ADR-041) -------------------------------------------------------

    class AutonomyRequest(BaseModel):
        profile: str = Field(min_length=1, max_length=32)

    async def _autonomy_body(caller: Principal) -> dict[str, Any]:
        store = container.autonomy
        record = await store.get_record(caller.user_id)
        allowed = container.settings.tools.allow_autonomous_profile
        stored = record["profile"]
        return {
            "profile": stored,
            "source": record["source"],
            "updated_at": record["updated_at"],
            "default": store.default,
            "profiles": list(AUTONOMY_PROFILES),
            "autonomous_enabled": allowed,
            # What turns actually run under: ``autonomous`` is honoured only when the deployment
            # enabled it, and otherwise behaves as ``standard``.
            "effective": "standard" if stored == "autonomous" and not allowed else stored,
        }

    def _refuse_service_key(caller: Principal, what: str) -> None:
        if caller.is_service:
            # A service key is not a person; it has no review preferences to set and must not be
            # able to stop, or loosen, a person's agent.
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError(f"a service key cannot {what}").to_dict(),
            )

    @router.get("/engineering/policy")
    async def get_autonomy_profile(caller: Principal = Depends(principal)) -> JSONResponse:
        """How much the caller wants to be asked before the agent acts: ``strict``, ``standard``
        (today's behaviour, the default) or ``autonomous``. The caller's own, never anyone else's."""
        _refuse_service_key(caller, "read a review profile")
        return JSONResponse(content=await _autonomy_body(caller))

    @router.put("/engineering/policy")
    async def set_autonomy_profile(
        request: Request, payload: AutonomyRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Choose the review profile. ``strict`` confirms every side effect and refuses network
        tools; ``autonomous`` is accepted only where the operator enabled it, and even then never
        skips a taint, remote-origin or tool-declared confirmation. Audited."""
        _refuse_service_key(caller, "set a review profile")
        profile = payload.profile.strip().lower()
        if profile not in AUTONOMY_PROFILES:
            raise HTTPException(
                status_code=422,
                detail=ValidationError(
                    f"profile must be one of {', '.join(AUTONOMY_PROFILES)}",
                    details={"allowed": list(AUTONOMY_PROFILES)},
                ).to_dict(),
            )
        if profile == "autonomous" and not container.settings.tools.allow_autonomous_profile:
            return JSONResponse(
                status_code=409,
                content={
                    "error": "autonomy_not_enabled",
                    "message": "The autonomous profile is not enabled on this deployment.",
                    "retryable": False,
                    "details": {"setting": "AURA_AUTONOMY_ALLOW_AUTONOMOUS"},
                },
            )
        before = (await container.autonomy.get_record(caller.user_id))["profile"]
        await container.autonomy.put(caller.user_id, profile, at=container.clock.now().isoformat())
        try:
            await container.audit.record(AuditEvent(
                action="autonomy.profile_changed", actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"user:{caller.user_id.value}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request), detail={"from": before, "to": profile},
            ))
        except Exception:
            logger.warning("autonomy audit write failed", exc_info=False)
        return JSONResponse(content=await _autonomy_body(caller))

    # -- kill switch (ADR-041) ----------------------------------------------------------

    class StopAllRequest(BaseModel):
        revoke_devices: bool = False

    @router.post("/agents/stop-all")
    async def stop_all_agents(
        request: Request, payload: StopAllRequest | None = None,
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Stop everything the caller's agent is doing, now.

        Cancels every turn of the caller running on this server (the cancellation reaches a
        running tool, and a host-routed call sends its ``cancel`` frame to the desktop), closes
        the caller's paired-desktop connection, and -- with ``revoke_devices`` -- revokes their
        paired desktop devices so the daemon cannot reconnect. It also cancels every pending task
        in the caller's task queue (ADR-043): queued, scheduled, running, awaiting approval and
        plan ready, reported per prior status in ``tasks_cancelled_by_status``; a task whose
        cancel failed is counted in ``tasks_cancel_failed``. Idempotent: with nothing running it
        answers with zeros. Owner-scoped: it acts only on the caller's own turns, sessions and
        devices. Audited. Not replayed by the idempotency cache: a second press must act again.

        Limits, reported rather than hidden: turns held in another gateway worker are not seen
        (``scope: "this_process"``) unless the deployment shares a Redis cache across workers, in which
        case they are told too and ``scope`` is ``"all_workers"`` (the count is of this process's
        turns only). A confirmation held by an interactive turn stays answerable; one held by a queued
        task is revoked when that task is cancelled.
        """
        _refuse_service_key(caller, "stop a person's agent")
        revoke = bool(payload.revoke_devices) if payload is not None else False
        user_id = caller.user_id

        # The HTTP task queue (ADR-043) is a separate system: its queued, scheduled, waiting and
        # running tasks of this person all end up cancelled (owner decision D-5). Swept first, so a
        # running task is counted as running and not as whatever the turn stop leaves behind.
        queue = getattr(container, "task_queue", None)
        tasks_by_status: dict[str, int] = {}
        tasks_failed = 0
        if queue is not None:
            try:
                tasks_by_status, tasks_failed = await queue.cancel_all(user_id.value)
            except Exception:
                tasks_failed = 1
                logger.warning("cancelling queued agent tasks failed", exc_info=True)
        tasks_cancelled = sum(tasks_by_status.values())

        stopped = container.kernel.active_turns.stop_user(user_id.value)
        # With a shared cache the other workers' turns of this person are told too (ADR-059).
        published = await container.kernel.active_turns._publish(user_id.value, "stop")

        # Delegated background sub-tasks (ADR-040) are tasks of their own; their records end up cancelled.
        subtasks = getattr(container, "agent_tasks", None)
        subtasks_cancelled = 0
        if subtasks is not None:
            try:
                subtasks_cancelled = await subtasks.cancel_all(user_id.value)
            except Exception:
                logger.warning("cancelling background sub-tasks failed", exc_info=True)

        registry = getattr(container, "host_agent_registry", None)
        sessions_closed = 0
        if registry is not None:
            try:
                sessions_closed = await registry.stop_user(user_id, reason="stopped by the user")
            except Exception:
                logger.warning("closing the desktop session failed", exc_info=True)

        devices: dict[str, Any] = {"requested": revoke}
        if revoke:
            revoker = getattr(container, "device_revoker", None)
            if revoker is None:
                devices.update(available=False, revoked=[])
            else:
                try:
                    devices.update(available=True, revoked=list(await revoker(user_id.value)))
                except Exception:
                    logger.warning("device revocation failed", exc_info=True)
                    devices.update(available=True, revoked=[], error="revocation_failed")

        try:
            await container.audit.record(AuditEvent(
                action="agents.stop_all", actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"user:{user_id.value}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request),
                detail={
                    "turns_stopped": len(stopped), "background_tasks_cancelled": subtasks_cancelled,
                    "tasks_cancelled": tasks_cancelled,
                    "tasks_cancelled_by_status": tasks_by_status,
                    "tasks_cancel_failed": tasks_failed,
                    "desktop_sessions_closed": sessions_closed,
                    "revoke_devices": revoke,
                    "devices_revoked": len(devices.get("revoked", [])),
                },
            ))
        except Exception:
            logger.warning("stop-all audit write failed", exc_info=False)

        return JSONResponse(content={
            "stopped": True,
            "scope": "all_workers" if published else "this_process",
            "other_workers_signalled": published,
            "turns": [
                {"turn_id": s.turn_id, "kind": s.kind, "running_s": s.running_s} for s in stopped
            ],
            "turns_stopped": len(stopped),
            "background_tasks_cancelled": subtasks_cancelled,
            "tasks_cancelled": tasks_cancelled,
            "tasks_cancelled_by_status": tasks_by_status,
            "tasks_cancel_failed": tasks_failed,
            "desktop_sessions_closed": sessions_closed,
            "devices": devices,
        })

    # -- delegated background sub-tasks (ADR-040, AG-016) --------------------------------

    def _subtasks() -> Any:
        manager = getattr(container, "agent_tasks", None)
        if manager is None:
            raise NotFoundError("background delegation is not enabled on this deployment")
        return manager

    def _subtask_view(task: Any) -> dict[str, Any]:
        view: dict[str, Any] = {
            "agent_task_id": task.id, "agent": task.agent_id, "status": task.status, "subtask": task.subtask,
            "created_at": task.created_at, "finished_at": task.finished_at,
            "cancel_requested": task.cancel_requested,
        }
        if task.result is not None:
            view["result"] = task.result
        if task.error:
            view["error"] = task.error
        return view

    @router.get("/agents/subtasks")
    async def list_subtasks(limit: int = 20, caller: Principal = Depends(principal)) -> JSONResponse:
        """The caller's delegated background sub-tasks, newest first (the tasks ``delegate_to_agent`` with
        ``background=true`` starts; not the queue behind ``/agents/tasks``). Owner-scoped."""
        _refuse_service_key(caller, "list a person's background tasks")
        tasks = await _subtasks().list(caller.user_id.value, limit=max(1, min(limit, 100)))
        return JSONResponse(content={"tasks": [_subtask_view(t) for t in tasks]})

    @router.get("/agents/subtasks/{task_id}")
    async def get_subtask(task_id: str, caller: Principal = Depends(principal)) -> JSONResponse:
        _refuse_service_key(caller, "read a person's background task")
        task = await _subtasks().get(caller.user_id.value, task_id)
        if task is None:
            raise NotFoundError("no such background task")
        return JSONResponse(content=_subtask_view(task))

    @router.post("/agents/subtasks/{task_id}/cancel")
    async def cancel_subtask(
        request: Request, task_id: str, caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Cancel one background sub-task. A finished one is returned unchanged; another person's id is
        indistinguishable from one that does not exist."""
        _refuse_service_key(caller, "cancel a person's background task")
        task = await _subtasks().cancel(caller.user_id.value, task_id)
        if task is None:
            raise NotFoundError("no such background task")
        await _audit_control(request, caller, "agents.subtask_cancel", {"task_id": task_id, "status": task.status})
        return JSONResponse(content=_subtask_view(task))

    # -- push notification devices (ADR-060) --------------------------------------------

    class PushDeviceRequest(BaseModel):
        device_id: str = Field(min_length=1, max_length=128)
        token: str = Field(min_length=1, max_length=4096)
        platform: str = Field(min_length=1, max_length=16)

    @router.post("/push/devices")
    async def register_push_device(
        payload: PushDeviceRequest, caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Register this install for push notifications (its FCM token). Owner-scoped. The same token
        registered under another account moves here. ``delivering`` says whether this server can send
        pushes at all; a device may register before it can."""
        _refuse_service_key(caller, "register a push device")
        notifier = container.push_notifier
        try:
            device = await notifier.register(caller.user_id.value, payload.device_id, payload.token, payload.platform)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return JSONResponse(content={
            "registered": True, "device_id": device.device_id, "platform": device.platform,
            "delivering": bool(notifier.delivering),
        })

    @router.delete("/push/devices/{device_id}")
    async def unregister_push_device(device_id: str, caller: Principal = Depends(principal)) -> JSONResponse:
        """Stop pushes to one install (sign-out). Owner-scoped; idempotent."""
        _refuse_service_key(caller, "remove a push device")
        removed = await container.push_notifier.unregister(caller.user_id.value, device_id)
        return JSONResponse(content={"removed": bool(removed)})

    # -- pause / resume / redirect (ADR-059) --------------------------------------------

    class RedirectRequest(BaseModel):
        instruction: str = Field(min_length=1, max_length=1000)

    async def _audit_control(request: Request, caller: Principal, action: str, detail: dict[str, Any]) -> None:
        try:
            await container.audit.record(AuditEvent(
                action=action, actor=caller.email or caller.user_id.value, actor_role=caller.role,
                resource=f"user:{caller.user_id.value}", outcome="ok",
                correlation_id=request.headers.get("x-correlation-id") or "",
                source_ip=client_ip(request), detail=detail,
            ))
        except Exception:
            logger.warning("%s audit write failed", action, exc_info=False)

    @router.post("/agents/pause")
    async def pause_agents(request: Request, caller: Principal = Depends(principal)) -> JSONResponse:
        """Hold the caller's running agent turns at their next checkpoint (between steps, never
        inside a tool call). Idempotent; auto-resumes after 4 minutes. Same scope as stop-all:
        this process's turns, plus other workers' when a shared cache is configured."""
        _refuse_service_key(caller, "pause a person's agent")
        sent = await container.kernel.active_turns.signal(caller.user_id.value, "pause")
        n = sent["local"]
        await _audit_control(request, caller, "agents.pause", {"turns_paused": n, "published": sent["published"]})
        return JSONResponse(content={
            "paused": n > 0 or sent["published"], "turns_paused": n,
            "scope": "all_workers" if sent["published"] else "this_process"})

    @router.post("/agents/resume")
    async def resume_agents(request: Request, caller: Principal = Depends(principal)) -> JSONResponse:
        """Let paused turns continue."""
        _refuse_service_key(caller, "resume a person's agent")
        sent = await container.kernel.active_turns.signal(caller.user_id.value, "resume")
        n = sent["local"]
        await _audit_control(request, caller, "agents.resume", {"turns_resumed": n, "published": sent["published"]})
        return JSONResponse(content={
            "resumed": n > 0 or sent["published"], "turns_resumed": n,
            "scope": "all_workers" if sent["published"] else "this_process"})

    @router.post("/agents/redirect")
    async def redirect_agents(
        request: Request, payload: RedirectRequest, caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Send an instruction to the caller's running agent turns. At the next checkpoint the agent
        replans with it as the person's own words (it also resumes a paused turn). The text is
        audited by length only, not stored."""
        _refuse_service_key(caller, "redirect a person's agent")
        sent = await container.kernel.active_turns.signal(caller.user_id.value, "redirect", payload.instruction)
        n = sent["local"]
        await _audit_control(request, caller, "agents.redirect", {
            "turns_redirected": n, "instruction_chars": len(payload.instruction), "published": sent["published"]})
        return JSONResponse(content={
            "redirected": n > 0 or sent["published"], "turns_redirected": n,
            "scope": "all_workers" if sent["published"] else "this_process"})

    @router.get("/host/folders")
    async def host_folders(caller: Principal = Depends(principal)) -> JSONResponse:
        """The paired computer's granted folders, for the phone and web folder picker (WP8).

        Asked of the daemon itself (``list_roots``), through the cross-worker relay like every
        other desktop call, so it is what the computer currently allows -- not a copy that could
        go stale. ``connected: false`` when no paired desktop is online; ``remote_control`` is
        whether the person allowed control from other devices *on the computer*.
        """
        if not await engineer_granted(caller):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("the Engineer is not available to this account").to_dict(),
            )
        offline = {"connected": False, "remote_control": None, "roots": []}
        registry = getattr(container, "host_agent_registry", None)
        session = await registry.resolve(caller.user_id) if registry is not None else None
        if session is None:
            return JSONResponse(content=offline)
        try:
            result = await session.call("list_roots", {}, timeout_s=10.0)
        except Exception:
            # An older daemon without list_roots, or one that went away mid-call: the picker
            # shows "not connected" rather than an error the person cannot act on.
            logger.info("desktop did not answer list_roots", exc_info=True)
            return JSONResponse(content=offline)
        payload = result if isinstance(result, dict) else {}
        roots = [
            {
                "path": str(r.get("path")),
                "trusted": bool(r.get("trusted")),
                # WP4 / D-13: isolation needs git, so the picker offers "Initialize git here" for
                # a folder that is not a repository. None from a daemon that predates the field.
                "is_git": r.get("is_git") if isinstance(r.get("is_git"), bool) else None,
            }
            for r in payload.get("roots") or []
            if isinstance(r, dict) and r.get("path")
        ]
        return JSONResponse(content={
            "connected": True,
            "remote_control": bool(payload.get("remote_control", False)),
            "roots": roots,
        })

    @router.get("/runtime/status")
    async def runtime_status(caller: Principal = Depends(principal)) -> JSONResponse:
        """Whether the caller's computer (``aura_hostd``) is connected right now, and which one.

        ``connected`` is the registry's own answer -- a live session, on this worker or another --
        so it is true exactly when a tool call could reach the computer. ``device_id`` and
        ``connected_since`` come from a best-effort shared record (``execution/runtime_presence.py``)
        and are ``null`` when it is missing, which does **not** mean disconnected. Match
        ``device_id`` against ``GET /api/v2/auth/desktop/devices`` for the name. For the folders the
        computer allows and whether it takes control from other devices, ``GET /host/folders``.

        Nothing here is a heartbeat reading: the daemon's keep-alive is a WebSocket ping the server
        library answers, so there is no "last seen" to report.
        """
        if not await engineer_granted(caller):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("the Engineer is not available to this account").to_dict(),
            )
        registry = getattr(container, "host_agent_registry", None)
        session = await registry.resolve(caller.user_id) if registry is not None else None
        if session is None:
            return JSONResponse(content={"connected": False, "device_id": None, "connected_since": None})
        presence = getattr(container, "runtime_presence", None)
        known = await presence.get(caller.user_id.value) if presence is not None else None
        return JSONResponse(content={
            "connected": True,
            "device_id": known["device_id"] if known else None,
            "connected_since": known["connected_since"] if known else None,
        })

    class GitInitRequest(BaseModel):
        path: str = Field(min_length=1, max_length=1024)

    @router.post("/host/folders/git-init")
    async def host_folder_git_init(
        payload: GitInitRequest, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Ask the paired computer to make a granted folder a git repository (WP4, D-13).

        Isolation needs git, so the Engineer will not work in a folder that is not a repository;
        this is the one-tap way out from the phone or the web. It is the person's own explicit
        action, so it reaches the daemon as confirmed. The daemon still decides: the path must be
        a granted folder, not already a repository, and -- from a phone or the web -- remote
        control must be on at the computer. Its refusal comes back as ``desktop_refused``.
        """
        if not await engineer_granted(caller):
            raise HTTPException(
                status_code=403,
                detail=AuthorizationError("the Engineer is not available to this account").to_dict(),
            )
        registry = getattr(container, "host_agent_registry", None)
        session = await registry.resolve(caller.user_id) if registry is not None else None
        if session is None:
            raise HTTPException(
                status_code=503,
                detail=DependencyUnavailableError(
                    "your computer is not connected", dependency="host_agent"
                ).to_dict(),
            )
        params: dict[str, Any] = {"path": payload.path, "confirmed": True}
        try:
            # The daemon bounds each step (init, add, commit) at 45 s; a large folder's `git add -A`
            # needs most of that, so this waits for all three rather than giving up first.
            result = await session.call("init_git", params, timeout_s=150.0)
        except Exception as exc:
            return JSONResponse(
                status_code=409,
                content={
                    "error": "desktop_refused",
                    "message": str(exc)[:500],
                    "retryable": False,
                    "details": {},
                },
            )
        return JSONResponse(content=result if isinstance(result, dict) else {"ok": True})

    @router.get("/engineering/runs")
    async def list_engineer_runs(
        request: Request, caller: Principal = Depends(principal),
        since: str | None = Query(default=None),
    ) -> JSONResponse:
        """Durable history of engineer-agent tool outcomes for the caller (Engineer Task History).

        Not part of the generic `/api/v3/sync` cursor protocol: `EngineerRun` rows are keyed by
        the `UserId` value object's string form, not the v2 relational `users.id` UUID every
        `SYNCABLE_MODELS` table assumes -- see `adapters/postgres_engineer_runs.py`.
        """
        # As the per-run routes do (`_own_engineer_run`), and rate-limited like every other
        # read of a person's data (audit 2026-12-08, ENG-B08).
        _refuse_service_key(caller, "read engineer runs")
        await enforce_rate_limit(request, caller, "read")
        if container.engineer_runs is None:
            return JSONResponse(content={"runs": []})
        since_dt = None
        if since:
            try:
                since_dt = datetime.fromisoformat(since)
            except ValueError:
                raise HTTPException(
                    status_code=422,
                    detail=ValidationError("`since` must be an ISO-8601 timestamp").to_dict(),
                )
        runs = await container.engineer_runs.list_for_user(caller.user_id, since=since_dt)
        return JSONResponse(content={"runs": [_engineer_run_view(r) for r in runs]})

    def _engineer_run_view(r: Any) -> dict[str, Any]:
        """One run as the clients read it. ``path``/``added``/``removed``/``diff``/``blocks`` are the
        structured detail the phone shows (``domain/engineer_output.py``); null/empty when the tool has none."""
        return {
            "id": r.id.value,
            "turn_id": r.turn_id,
            "correlation_id": r.correlation_id,
            "persona": r.persona,
            "tool": r.tool,
            "call_id": r.call_id,
            "status": r.status,
            "pr_url": r.pr_url,
            "branch": r.branch,
            "commit_sha": r.commit_sha,
            "sandbox_transcript": r.sandbox_transcript,
            "path": r.path,
            "added": r.added,
            "removed": r.removed,
            "diff": r.diff,
            "blocks": [dict(b) for b in r.blocks],
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }

    from ..domain.engineer_output import is_secret_path

    async def _own_engineer_run(caller: Principal, run_id: str) -> Any:
        _refuse_service_key(caller, "read engineer runs")
        store = container.engineer_runs
        found = await store.get_for_user(caller.user_id, run_id) if store is not None else None
        if found is None:
            raise HTTPException(
                status_code=404, detail=NotFoundError("run not found", details={"run_id": run_id}).to_dict(),
            )
        return found

    @router.get("/engineering/runs/{run_id}")
    async def get_engineer_run(run_id: str, caller: Principal = Depends(principal)) -> JSONResponse:
        """One of the caller's own runs, in the same shape as the list. Another person's id is a 404."""
        return JSONResponse(content=await _engineer_run_view_for(caller, run_id))

    async def _engineer_run_view_for(caller: Principal, run_id: str) -> dict[str, Any]:
        return _engineer_run_view(await _own_engineer_run(caller, run_id))

    @router.get("/engineering/runs/{run_id}/file")
    async def get_engineer_run_file(run_id: str, caller: Principal = Depends(principal)) -> JSONResponse:
        """The file an edit call changed and its diff, for the phone's file view. ``content`` is always
        null: a run records the change, not the file (an IDE session's ``files/content`` has the body).
        404 when the run changed no file."""
        run = await _own_engineer_run(caller, run_id)
        if run.path is None:
            raise HTTPException(
                status_code=404,
                detail=NotFoundError("this run changed no file", details={"run_id": run_id}).to_dict(),
            )
        if is_secret_path(run.path):
            raise AuthorizationError(
                "this file is not shown", details={"run_id": run_id, "reason": "secret_file"},
            )
        return JSONResponse(content={
            "path": run.path, "added": run.added, "removed": run.removed,
            "diff": run.diff or "", "content": None,
        })

    # -- agent tasks (ADR-043) ----------------------------------------------------------
    from .agent_tasks import register_agent_task_ops

    async def build_task_turn(fields: dict[str, Any], caller: Principal, request: Request) -> TurnRequest:
        """A task's request, validated by exactly the code ``/chat`` uses (``to_turn``). A
        background task has no live caller to hold a connector sign-in, so none is carried."""
        turn = await to_turn(ChatRequest(**fields), caller, request)
        return replace(turn, connector_tokens=None)

    register_agent_task_ops(
        router, container, principal=principal, enforce_rate_limit=enforce_rate_limit,
        build_turn=build_task_turn, admit_turn=admit_turn, release_turn=release_turn,
        current_capabilities=granted,
        Depends=Depends, JSONResponse=JSONResponse, Query=Query, Request=Request,
    )

    # -- usage dashboard and run history (ADR-043) -------------------------------------
    # Before ``/agents/runs/{run_id}``: a path parameter would swallow "search" and "timeline".
    from .usage_history import register_usage_history

    register_usage_history(
        router, container, principal=principal, enforce_rate_limit=enforce_rate_limit,
        Depends=Depends, JSONResponse=JSONResponse, Query=Query, Request=Request,
    )

    # -- agent runs (GAP-024) -----------------------------------------------------------

    @router.get("/agents/runs")
    async def list_agent_runs(
        request: Request,
        caller: Principal = Depends(principal),
        agent: str | None = Query(default=None, max_length=64),
        status: str | None = Query(default=None, max_length=32),
        limit: int = Query(default=50, ge=1, le=200),
        cursor: str | None = Query(default=None, max_length=512),
        since: datetime | None = Query(default=None, description="Only runs created at or after this instant."),
        until: datetime | None = Query(default=None, description="Only runs created before this instant."),
        retry_of: str | None = Query(default=None, max_length=64, description="Only the retries of this run."),
    ) -> JSONResponse:
        """The caller's own agent runs, newest first, with run-level metrics. Owner-scoped in
        the store (``user_id`` is a required argument of every read), not filtered here.

        Keyset-paged: pass ``next_cursor`` back as ``cursor`` with the same filters (a cursor made
        for other filters is a 422). ``agent`` is a built-in id or ``custom:<id>``."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.agent_runs import run_metrics
        from .agent_runs import decode_run_cursor, encode_run_cursor, run_list_fingerprint

        store = getattr(container, "agent_runs", None)
        if store is None or caller.is_service:
            return JSONResponse(content={"runs": [], "next_cursor": None})
        fingerprint = run_list_fingerprint(agent=agent, status=status, since=since, until=until, retry_of=retry_of)
        before = decode_run_cursor(cursor, fingerprint) if cursor is not None else None
        runs = list(await store.list_runs(
            caller.user_id, agent_id=agent, status=status, limit=limit + 1, since=since, until=until,
            retry_of=retry_of, before=before,
        ))
        page, more = runs[:limit], len(runs) > limit
        next_cursor = (
            encode_run_cursor(fingerprint, created_at=page[-1].created_at, run_id=page[-1].id.value)
            if more else None
        )
        return JSONResponse(
            content={"runs": [{**r.as_dict(), "metrics": run_metrics(r)} for r in page],
                     "next_cursor": next_cursor}
        )

    @router.get("/agents/runs/{run_id}")
    async def get_agent_run(
        request: Request, run_id: str, caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """One of the caller's runs with its steps. Another user's run id reads as 404 --
        indistinguishable from an id that never existed."""
        await enforce_rate_limit(request, caller, "read")
        from ..domain.agent_runs import run_metrics
        from ..domain.identifiers import AgentRunId

        store = getattr(container, "agent_runs", None)
        try:
            ident = AgentRunId(run_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="run not found")
        run = await store.get_run(ident, user_id=caller.user_id) if store is not None else None
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        steps = await store.list_steps(ident, user_id=caller.user_id)
        return JSONResponse(
            content={
                **run.as_dict(),
                "metrics": run_metrics(run),
                "steps": [s.as_dict() for s in steps],
            }
        )

    # -- admin -------------------------------------------------------------------------

    async def _shared_prompt_inventory() -> list[dict[str, Any]]:
        """The prompt inventory with pins re-read from the shared store first, so whichever
        worker answers reports the same pins (INT-004). A store error degrades to this worker's
        last synced view rather than failing the whole status page."""
        try:
            await container.prompts.refresh_pins()
        except Exception:
            logger.warning("prompt pin refresh failed; reporting this worker's last synced pins")
        return container.prompts.describe()

    @router.get("/admin/status")
    async def admin_status(caller: Principal = Depends(principal)) -> JSONResponse:
        require_admin(caller)
        report = getattr(container.refresh_pipeline, "last_report", None)
        extras = getattr(container, "status_extras", None)
        extra_payload = extras() if callable(extras) else {}
        return JSONResponse(
            content={
                "health": await container.health(),
                "providers": container.router.stats(),
                # Circuit-breaker state above is this worker's own (INT-004); pins below are
                # shared, re-read here so every worker reports the same thing.
                "providers_scope": "worker",
                "worker_pid": os.getpid(),
                "prompts": await _shared_prompt_inventory(),
                "tools": container.tools.describe(),
                "mcp": container.mcp_status(detail=True),
                "persona_grants": container.persona_grant_status(detail=True),
                "settings": container.settings.as_dict(),
                "learning": extra_payload.get("learning") or {},
                "refresh": report.as_dict() if report else None,
                "vision": vision_status(),
            }
        )

    @router.post("/admin/index/rebuild", dependencies=idempotent)
    async def rebuild_index(
        request: Request, caller: Principal = Depends(principal),
        background: bool = Query(default=False),
    ) -> JSONResponse:
        """Build a candidate index and promote it if the gates pass (ADR-007). With
        ``?background=true`` the answer is ``202`` and an operation to poll at
        ``GET /admin/operations/{id}`` (audit A6): a large corpus outlasts a proxy's timeout."""
        require_admin(caller)
        if not background:
            return JSONResponse(content=await _rebuild(request, caller))
        from .admin_operations import operations_for

        identity = container.index_manager.identity_for_current_embedder()
        operation = await operations_for(container).start(
            "index_rebuild", target=identity.physical_name,
            started_by=caller.email or caller.user_id.value,
            work=lambda: _rebuild(request, caller),
        )
        if operation is None:
            raise ConflictError("an index rebuild is already running", details={"kind": "index_rebuild"})
        return JSONResponse(status_code=202, content={"operation": operation.as_dict()})

    async def _rebuild(request: Request, caller: Principal) -> dict[str, Any]:
        identity = container.index_manager.identity_for_current_embedder()
        report = await container.index_manager.build(identity=identity)
        gate = await container.index_manager.evaluate_promotion(identity, report=report)
        promoted = False
        if gate.passed:
            await container.index_manager.promote(identity, gate=gate, reason="manual_rebuild")
            promoted = True
        await audit_admin(
            request, caller, "admin.index.rebuild", identity.physical_name,
            "promoted" if promoted else "gated",
            detail={"gate_failures": list(gate.failures)},
        )
        return {
            "index": identity.physical_name,
            "documents": report.documents,
            "chunks": report.chunks,
            "failures": report.failures,
            "promoted": promoted,
            "gate_failures": list(gate.failures),
            "measurements": dict(gate.measurements),
        }

    @router.post("/admin/prompts/{template_id}/pin")
    async def pin_prompt(
        request: Request,
        template_id: str,
        version: str = Body(embed=True),
        caller: Principal = Depends(principal),
    ) -> JSONResponse:
        """Pin a prompt version -- the rollback mechanism for a bad prompt change (TD-11).

        Written to the shared pin store (INT-004): this worker serves it at once, every other
        worker within ``PIN_SYNC_INTERVAL_S``, and it survives a restart."""
        require_admin(caller)
        await container.prompts.set_pin(template_id, version, pinned_by=str(caller.user_id))
        await audit_admin(request, caller, "admin.prompt.pin", f"{template_id}@{version}", "ok")
        return JSONResponse(
            content={
                "pinned": f"{template_id}@{version}",
                "shared": container.prompts.pins_shared,
                "propagation_s": PIN_SYNC_INTERVAL_S,
            }
        )

    @router.delete("/admin/prompts/{template_id}/pin")
    async def unpin_prompt(
        request: Request, template_id: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Release a pin: the template goes back to its highest registered version everywhere.

        Without this, the only way out of a rollback was pinning forward, which freezes the
        template against the next release."""
        require_admin(caller)
        if template_id not in container.prompts:
            raise HTTPException(status_code=404, detail=f"unknown prompt template {template_id!r}")
        existed = await container.prompts.clear_pin(template_id)
        await audit_admin(
            request, caller, "admin.prompt.unpin", template_id, "ok" if existed else "noop"
        )
        return JSONResponse(
            content={
                "unpinned": template_id,
                "was_pinned": existed,
                "active": container.prompts.get(template_id).version,
                "propagation_s": PIN_SYNC_INTERVAL_S,
            }
        )

    @router.post("/admin/providers/{name}/reset-circuit")
    async def reset_circuit(
        request: Request, name: str, caller: Principal = Depends(principal)
    ) -> JSONResponse:
        """Close one provider's circuit breaker -- **in the worker that serves this request only**.

        Breaker state is per worker by design: each worker opens its breaker from the failures
        it observed itself, and every breaker half-opens on its own after
        ``circuit_open_seconds``. A cross-worker reset would need a broadcast channel the router
        does not have (and Redis is optional), so the response says what it did rather than
        imply a fleet-wide reset (INT-004). Repeat it, or wait for the half-open probe."""
        require_admin(caller)
        container.router.reset_circuit(name)
        await audit_admin(
            request, caller, "admin.provider.reset_circuit", name, "ok",
            detail={"scope": "worker", "worker_pid": os.getpid()},
        )
        return JSONResponse(
            content={
                "reset": name,
                "scope": "worker",
                "worker_pid": os.getpid(),
                "note": (
                    "Reset in this gateway worker only; other workers keep their own breaker "
                    "state and half-open on their own after the circuit cool-down."
                ),
            }
        )

    register_admin_ops(
        router,
        container,
        principal=principal,
        require_admin=require_admin,
        require_super_admin=require_super_admin,
        audit_admin=audit_admin,
        idempotent=idempotent,
        Body=Body,
        Depends=Depends,
        HTTPException=HTTPException,
        JSONResponse=JSONResponse,
        Query=Query,
        Request=Request,
    )

    from .admin_adaptation import register_adaptation_ops

    register_adaptation_ops(
        router,
        container,
        principal=principal,
        require_super_admin=require_super_admin,
        idempotent=idempotent,
        Depends=Depends,
        HTTPException=HTTPException,
        JSONResponse=JSONResponse,
        Query=Query,
        Request=Request,
    )

    from .admin_control import register_control_ops

    register_control_ops(
        router,
        container,
        principal=principal,
        require_super_admin=require_super_admin,
        audit_admin=audit_admin,
        Depends=Depends,
        JSONResponse=JSONResponse,
        Request=Request,
    )

    from .admin_engineer import register_engineer_activity_ops

    register_engineer_activity_ops(
        router,
        container,
        principal=principal,
        require_admin=require_admin,
        audit_admin=audit_admin,
        Depends=Depends,
        JSONResponse=JSONResponse,
        Query=Query,
        Request=Request,
    )

    from .admin_service_keys import register_service_key_ops

    register_service_key_ops(
        router,
        container,
        principal=principal,
        require_super_admin=require_super_admin,
        Depends=Depends,
        JSONResponse=JSONResponse,
    )

    from .billing import register_billing_ops

    register_billing_ops(
        router,
        container,
        principal=principal,
        require_super_admin=require_super_admin,
        Depends=Depends,
        JSONResponse=JSONResponse,
        Request=Request,
        Response=Response,
        idempotent=idempotent,
    )

    from .admin_plans import register_plan_ops

    register_plan_ops(
        router,
        container,
        principal=principal,
        require_super_admin=require_super_admin,
        idempotent=idempotent,
        Depends=Depends,
        JSONResponse=JSONResponse,
    )

    from .shared_conversations import register_sharing_ops

    register_sharing_ops(router, container, principal=principal, Depends=Depends,
                         JSONResponse=JSONResponse, Response=Response, idempotent=idempotent)

    from .workspaces import register_workspace_ops

    register_workspace_ops(
        router,
        container,
        principal=principal,
        idempotent=idempotent,
        Depends=Depends,
        JSONResponse=JSONResponse,
        Response=Response,
    )

    from .agents import register_agent_ops

    register_agent_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse,
    )

    from .turn_runs import register_turn_run_routes

    register_turn_run_routes(router, container, principal=principal, Depends=Depends, JSONResponse=JSONResponse)

    from .agent_runs import register_run_ops

    register_run_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .export import register_export_ops

    register_export_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .notifications import register_notification_ops

    register_notification_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .remote_control import register_remote_ops

    register_remote_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .cloud_sessions import register_cloud_retention_admin, register_cloud_session_ops

    register_cloud_session_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
        require_cloud=require_cloud,
    )
    register_cloud_retention_admin(
        router, container, principal=principal, require_super_admin=require_super_admin, Depends=Depends,
        JSONResponse=JSONResponse,
    )

    from .cloud_session_files import register_cloud_session_file_ops

    async def cloud_capabilities(caller: Principal) -> tuple[str, ...]:
        """What a cloud request's tool call runs with: the caller's grants, and for a customer the
        Engineer their plan gives (plus the marker ``admit_turn`` stamps), so the tool layer applies
        the same rules to an Undo tap as to a turn (ADR-072 WP-08)."""
        caps = tuple(granted(caller))
        if "engineer_agent" not in caps and await engineer_granted(caller):
            caps = (*caps, "engineer_agent", ENGINEER_VIA_PLAN)
        return caps

    register_cloud_session_file_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request, Query=Query,
        engineer_granted=engineer_granted, require_cloud=require_cloud, capabilities_for=cloud_capabilities,
    )

    from .usage import register_usage_ops

    register_usage_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .models import register_model_ops

    register_model_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    from .approvals import register_approval_ops

    register_approval_ops(
        router, container, principal=principal, idempotent=idempotent, Depends=Depends,
        JSONResponse=JSONResponse, enforce_rate_limit=enforce_rate_limit, Request=Request,
    )

    # The WebSocket routes authenticate per frame without the `principal` dependency, so the
    # service-key route gate never sees them. A service key opens neither (AR-4).
    async def person_authenticator(request: Any) -> Principal:
        caller = await authenticator(request)
        if caller.is_service:
            raise AuthenticationError("a service key cannot open this connection")
        return caller

    from .voice_live import register_voice_live

    register_voice_live(
        router,
        container,
        authenticator=person_authenticator,
        rate_limiter=rate_limiter,
        admit_turn=admit_turn,
        release_turn=release_turn,
    )

    from .host_agent import register_host_agent

    register_host_agent(router, container, authenticator=person_authenticator)

    return router


def build_app(
    container: Any, *, authenticator: Any, rate_limiter: Any = None, http_metrics: bool = True
) -> Any:
    """Standalone FastAPI app exposing v3 plus health and metrics.

    Used by the CLI, tests, and any deployment that runs the AI gateway as its own service. The
    integrated deployment mounts :func:`build_router` on the existing app instead (ADR-002).

    ``http_metrics=False`` leaves the per-route request metrics to the caller, which must then
    add :class:`~aura_core.api.http_metrics.HttpMetricsMiddleware` *last* (outermost) itself --
    ``aura_service`` does, so the requests its own outer middlewares refuse are counted too.
    """
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, Response

    # The interactive docs and the schema are development tooling. Served in production they are
    # a complete route map (every admin route, every request field) for anyone who asks -- found
    # live on the Railway target on 2026-11-07, where `/docs` and `/openapi.json` answered 200
    # anonymously (tests/unit/test_openapi_exposure.py). The routes behind them keep their auth;
    # the map itself is what goes.
    publish_schema = not container.settings.environment.is_production_like
    app = FastAPI(
        title="AURA AI Gateway",
        version="3.0.0",
        description="Enterprise AI platform gateway. See docs/architecture/00-overview.md",
        docs_url="/docs" if publish_schema else None,
        redoc_url="/redoc" if publish_schema else None,
        openapi_url="/openapi.json" if publish_schema else None,
    )
    app.include_router(build_router(container, authenticator=authenticator, rate_limiter=rate_limiter))

    # The header floor and the metrics gate live here, not only in nginx: build_app is the whole
    # edge on any target that runs the gateway as its own service (Railway, the CLI), and a live
    # probe of the Railway Control Plane found no security headers at all and /metrics readable by
    # anyone. See aura_core/api/security_headers.py for why CSP is not sent from here.
    from .request_hygiene import RejectNulMiddleware
    from .security_headers import MetricsAuthMiddleware, SecurityHeadersMiddleware

    # Innermost of the edge layers, so its 422 still carries the security headers and is counted.
    app.add_middleware(RejectNulMiddleware)

    # Fail closed where the app may be the edge: a production-like deployment without a token
    # hides the endpoint (token=None answers 404 to everyone) instead of publishing it.
    metrics_token = container.settings.observability.metrics_token
    if metrics_token or container.settings.environment.is_production_like:
        app.add_middleware(
            MetricsAuthMiddleware,
            path=container.settings.observability.metrics_path,
            token=metrics_token or None,
            challenge=container.settings.observability.metrics_challenge,
        )
    if container.settings.security.security_headers_enabled:
        app.add_middleware(
            SecurityHeadersMiddleware, csp=container.settings.security.content_security_policy
        )
    if http_metrics:
        from .http_metrics import HttpMetricsMiddleware

        app.add_middleware(HttpMetricsMiddleware, metrics=container.metrics)

    @app.exception_handler(AuraError)
    async def domain_error_handler(request: Request, exc: AuraError) -> JSONResponse:
        """Map domain errors to status codes.

        Every error carries its own ``http_status`` and a stable ``kind`` slug, so clients
        branch on a machine-readable value rather than parsing prose.
        """
        if exc.http_status >= 500 and not isinstance(exc, OverloadedError):
            logger.error("request failed", extra={"error": exc.kind, "details": exc.details})
        retry_after = getattr(exc, "retry_after", None)
        return JSONResponse(
            status_code=exc.http_status,
            content=exc.to_dict(),
            headers={"Retry-After": str(retry_after)} if retry_after else None,
        )

    from fastapi.exception_handlers import http_exception_handler
    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    async def wrapped_domain_error_handler(request: Request, exc: StarletteHTTPException) -> Response:
        """One error envelope for errors raised from dependencies (auth, service-key scope, rate
        limit, idempotency), which carry ``AuraError.to_dict()`` in ``HTTPException.detail``.

        The domain fields go at the top level, as ``domain_error_handler`` and ``/chat`` already
        send them, so a caller reads ``error``/``retryable`` in one place. ``detail`` keeps the same
        dict because the Flutter client and the console read it there today (both accept either).
        Any other ``HTTPException`` keeps FastAPI's own body.
        """
        detail = exc.detail
        if isinstance(detail, dict) and isinstance(detail.get("error"), str):
            return JSONResponse(
                status_code=exc.status_code, content={**detail, "detail": detail},
                headers=getattr(exc, "headers", None),
            )
        return await http_exception_handler(request, exc)

    @app.get("/health/live")
    async def liveness() -> JSONResponse:
        """Process is running. Deliberately checks nothing else -- a liveness probe that fails
        on a dependency outage causes the orchestrator to restart a healthy process, turning a
        degradation into an outage."""
        return JSONResponse(content={"status": "alive"})

    @app.get("/health/ready")
    async def readiness() -> JSONResponse:
        """Dependencies are usable. This is what a load balancer should gate traffic on."""
        health = await container.health()
        # Carried on the readiness payload too, so an operator reading a 503 can tell which
        # build produced it without a second request.
        health["release"] = container.settings.release.to_public_dict()
        # Informational only: a stopped background plane is an alert (ADR-074), not a reason to take
        # this gateway out of rotation, so it never touches ``healthy``.
        health["background"] = await background_readiness(container)
        # ADR-075, informational like the block above. The replica ids stay out of this public
        # payload; the gauge and the alert carry the fact.
        replicas = await replica_readiness(container)
        health["replicas"] = {k: v for k, v in replicas.items() if k in ("single", "other_age_s", "error")}
        return JSONResponse(
            status_code=200 if health["healthy"] else 503, content=health
        )

    @app.get("/health/version")
    async def version() -> JSONResponse:
        """Which build is answering (BLOCK-03).

        Unauthenticated and dependency-free on purpose: a deploy's smoke test has to be able to
        assert "the SHA I just shipped is the SHA now serving" before any credential exists, and
        it must keep answering while a dependency is down -- the moment you most need to know
        what is running. Serves only what ReleaseSettings.to_public_dict() allows, which is
        build provenance and no configuration.
        """
        return JSONResponse(content=container.settings.release.to_public_dict())

    @app.get(container.settings.observability.metrics_path)
    async def metrics() -> Response:
        await refresh_scrape_gauges(container)
        return Response(
            content=container.metrics.render(), media_type=container.metrics.content_type
        )

    @app.on_event("startup")
    async def on_startup() -> None:
        await container.startup()
        # The gateway, not a Celery worker, watches control-center changes (ADR-037).
        start = getattr(container, "start_control_reconciler", None)
        if start is not None:
            start()

    @app.on_event("shutdown")
    async def on_shutdown() -> None:
        # uvicorn sends lifespan shutdown only after its graceful drain
        # (--timeout-graceful-shutdown) has let in-flight requests and streams finish, so closing
        # the pools and clients here cannot pull them out from under a live turn (R2.7).
        await container.shutdown()

    return app


#: A scrape must answer even when the outbox's database is slow or down; the gauges then keep
#: their previous values for one more interval, which is the honest reading.
SCRAPE_REFRESH_TIMEOUT_S = 2.0


async def refresh_scrape_gauges(container: Any) -> None:
    """Gauges read from storage when Prometheus scrapes, rather than pushed by a worker.

    The outbox is drained by the Celery worker, a different process (on the VPS, a different
    container) from the gateway Prometheus scrapes, so a gauge the worker set would not be in
    this process's exposition. The backlog is a fact of the database, so it is read here.

    The reads run at the same time, each with its own bound and its own error handling: a scrape
    has to answer when things are down, so its worst case is the slowest read, not their sum.
    """
    from .scrape_health import refresh_datastore_gauges, refresh_provider_gauges
    from .cloud_scrape import refresh_cloud_gauges

    async def guarded(what: str, read: Any) -> None:
        try:
            await read(container)
        except Exception:
            logger.debug("%s gauge refresh failed", what, exc_info=True)

    await asyncio.gather(
        guarded("billing", _refresh_billing_gauges),
        guarded("gpu", _refresh_gpu_gauges),
        guarded("model drift", _refresh_model_drift_gauges),
        guarded("knowledge refresh", _refresh_knowledge_gauges),
        guarded("datastore", refresh_datastore_gauges),
        guarded("provider", refresh_provider_gauges),
        guarded("outbox", _refresh_outbox_gauges),
        guarded("cloud sandbox", refresh_cloud_gauges),
        guarded("task queue", _refresh_task_queue_gauges),
        guarded("background plane", _refresh_background_gauges),
        guarded("replicas", _refresh_replica_gauges),
    )


async def replica_readiness(container: Any) -> dict[str, Any]:
    """Take or refresh this replica's lease and report a second replica (ADR-075). Never raises."""
    from ..observability.replicas import check_single_replica

    cache = getattr(container, "cache_backend", None)
    if cache is None:
        return {"error": "no_cache"}
    try:
        return await asyncio.wait_for(
            check_single_replica(
                cache, replica=container.settings.release.replica_id, now=container.clock.now().timestamp(),
            ),
            timeout=SCRAPE_REFRESH_TIMEOUT_S,
        )
    except Exception:
        logger.warning("single-replica lease could not be checked", exc_info=True)
        return {"error": "unavailable"}


async def _refresh_replica_gauges(container: Any) -> None:
    status = await replica_readiness(container)
    if "error" not in status:
        container.metrics.gateway_replica_conflict.set(0 if status["single"] else 1)


async def background_readiness(container: Any) -> dict[str, Any]:
    """Beat, its schedule and each job's last success, from the shared cache (ADR-074).

    Bounded like a scrape read and never raises: readiness must answer while the cache is down, and
    then says so instead of guessing.
    """
    from ..observability.background_jobs import background_status

    expected = bool(container.settings.observability.background_jobs_expected)
    cache = getattr(container, "cache_backend", None)
    if cache is None:
        return {"expected": expected, "error": "no_cache"}
    try:
        return await asyncio.wait_for(
            background_status(cache, now=container.clock.now().timestamp(), expected=expected),
            timeout=SCRAPE_REFRESH_TIMEOUT_S,
        )
    except Exception:
        logger.warning("background plane status could not be read", exc_info=True)
        return {"expected": expected, "error": "unavailable"}


async def _refresh_background_gauges(container: Any) -> None:
    status = await background_readiness(container)
    if "error" in status:
        # The expectation is set regardless, so an unreadable cache cannot silence the alerts; the
        # job gauges keep their last reading, and a long outage then shows as staleness.
        container.metrics.background_jobs_expected.set(1 if status["expected"] else 0)
        return
    container.metrics.set_background(status)


async def _refresh_gpu_gauges(container: Any) -> None:
    try:  # read-only and cached; a host without a GPU leaves the gauges unset (ADR-055)
        from ..adapters.gpu_probe import GpuProbe

        probe = getattr(container, "_gpu_probe", None)
        if probe is None:
            probe = container._gpu_probe = GpuProbe()
        await asyncio.wait_for(probe.refresh_gauges(container.metrics), timeout=SCRAPE_REFRESH_TIMEOUT_S + 2)
    except Exception:
        logger.debug("gpu gauge refresh failed", exc_info=True)


async def _refresh_model_drift_gauges(container: Any) -> None:
    try:  # the monitor runs in a worker; its report is in the shared cache, so read it here (ADR-052)
        from datetime import datetime, timezone

        from ..learning.model_monitor import last_report

        cache = getattr(container, "cache_backend", None)
        report = await asyncio.wait_for(last_report(cache), timeout=SCRAPE_REFRESH_TIMEOUT_S) if cache else None
        if report and report.get("generated_at"):
            made = datetime.fromisoformat(str(report["generated_at"]))
            container.metrics.set_model_drift(report, age_s=(datetime.now(timezone.utc) - made).total_seconds())
    except Exception:
        logger.debug("model drift gauge refresh failed", exc_info=True)


async def _refresh_knowledge_gauges(container: Any) -> None:
    try:  # the nightly refresh runs in a worker too; its result is in the shared cache
        from ..learning.refresh_state import last_state

        cache = getattr(container, "cache_backend", None)
        state = await asyncio.wait_for(last_state(cache), timeout=SCRAPE_REFRESH_TIMEOUT_S) if cache else None
        if state:
            container.metrics.set_refresh_state(
                last_attempt=float(state.get("last_attempt") or 0),
                last_success=float(state.get("last_success") or 0),
                held=int(state.get("held") or 0),
            )
    except Exception:
        logger.debug("knowledge refresh gauge refresh failed", exc_info=True)


async def _refresh_task_queue_gauges(container: Any) -> None:
    """KAN-198: the fleet's queue depth, running count, silent runners and oldest wait, read from the
    shared task store so every worker's scrape reports the same fleet, not its own slice."""
    queue = getattr(container, "task_queue", None)
    if queue is None:
        return
    try:
        health = await asyncio.wait_for(queue.fleet_health(), timeout=SCRAPE_REFRESH_TIMEOUT_S)
        metrics = container.metrics
        metrics.agent_tasks_queued.set(health["queued"])
        metrics.agent_tasks_running.set(health["running"])
        metrics.agent_tasks_stale.set(health["stale"])
        metrics.agent_task_oldest_queued_age_seconds.set(health["oldest_queued_age_s"])
    except Exception:
        logger.debug("task queue gauge refresh failed", exc_info=True)


async def _refresh_outbox_gauges(container: Any) -> None:
    outbox = getattr(container, "event_outbox", None)
    stats = getattr(outbox, "stats", None)
    if not callable(stats):
        return
    try:
        snapshot = await asyncio.wait_for(stats(), timeout=SCRAPE_REFRESH_TIMEOUT_S)
        container.metrics.set_outbox(
            pending=int(snapshot["pending"]),
            dead_lettered=int(snapshot["dead_lettered"]),
            oldest_age_s=float(snapshot["oldest_age_s"]),
        )
    except Exception:
        logger.debug("outbox gauge refresh failed", exc_info=True)


async def _refresh_billing_gauges(container: Any) -> None:
    """The billing cycle's heartbeat, left in the shared cache by the cron process (SaaS P1-H).
    No heartbeat reads as 0, never as healthy: with billing on, "never ran" must alert."""
    from ..billing.service import BILLING_HEARTBEAT_KEY

    enabled = bool(container.settings.billing.enabled)
    try:
        # The switch first: a cache outage must not read as "billing off", which would silence
        # every billing rule at once (review H#2).
        container.metrics.billing_enabled.set(1 if enabled else 0)
        if not enabled:
            container.metrics.set_billing(enabled=False, last_run=0, errors=0, email_failures=0)
            return
        raw = await asyncio.wait_for(container.cache_backend.get(BILLING_HEARTBEAT_KEY),
                                     timeout=SCRAPE_REFRESH_TIMEOUT_S)
    except Exception:
        # The other gauges keep their last reading; a long outage then shows as a stale cycle.
        logger.warning("billing heartbeat could not be read", exc_info=True)
        return
    try:
        beat = json.loads(raw) if raw else {}
        container.metrics.set_billing(
            enabled=True, last_run=float(beat.get("at") or 0), errors=int(beat.get("errors") or 0),
            email_failures=int(beat.get("email_failures") or 0),
        )
    except Exception:
        logger.warning("billing heartbeat unreadable", exc_info=True)


def _strip_data_url(value: str) -> str:
    """The base64 payload of ``value``, tolerating a ``data:<type>;base64,`` prefix and the
    whitespace some encoders wrap lines with."""
    if value.startswith("data:"):
        _, _, value = value.partition(",")
    return "".join(value.split())


def _parse_enum(enum_type: Any, value: str | None) -> Any:
    """Tolerant enum parsing: an unknown value falls back to the default rather than 422-ing.

    A client sending a strategy name this build does not know should get a sensible answer, not
    an error -- the field is an optimisation hint, not a semantic requirement.
    """
    if not value:
        return None
    try:
        return enum_type(value.lower())
    except (ValueError, AttributeError):
        logger.debug("ignoring unknown enum value", extra={"type": enum_type.__name__})
        return None


def mapping_or_empty(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(value or {})
