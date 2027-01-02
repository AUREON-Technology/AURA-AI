"""Typed configuration with fail-fast validation.

Deliberately built on dataclasses and ``os.environ`` rather than pydantic-settings. Two reasons:

1. ``aura_core`` stays importable with zero third-party packages, which is what lets the whole
   cognitive core be unit-tested on bare CPython.
2. The validation this system needs is cross-field and environment-aware ("``debug`` must be
   false when ``environment`` is production"), which is imperative logic either way.

Every setting is read from ``AURA_``-prefixed environment variables. The production profile
**refuses to start** on insecure combinations -- the direct fix for SEC-05, where a single
``debug_mode`` flag silently turns every endpoint into an unauthenticated one.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from typing import ClassVar, Any, Mapping, Sequence
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from ..domain.client_updates import CLIENT_PLATFORMS, MAX_BUILD
from ..domain.errors import ConfigurationError
from ..domain.generated_documents import (
    DEFAULT_MAX_DOCUMENT_BYTES,
    DEFAULT_MAX_DOCUMENTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DocumentLimits,
)
from ..domain.knowledge import DEFAULT_ALLOWED_LICENSES
from ..domain.llm import DataClassification, Modality, ModelPool, RoutingPolicy, WorkloadClass
from ..domain.model_choices import (
    DEFAULT_PICKER_MAX_INPUT_USD_PER_M,
    DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M,
    MODEL_USES,
)
from ..domain.tool_usage import parse_daily_caps
from .external_inference import (
    CLAUDE_PROVIDER_KIND,
    is_claude_model,
    is_cloudflare_account_id,
    is_external_inference_host,
    is_hosted_open_weight_host,
    is_open_weight_model,
    is_remote_inference_host,
)

# Stdlib logging rather than aura_core.observability: settings is the lowest layer here and
# the observability module reads configuration, so importing it would risk a cycle for the
# sake of one warning.
logger = logging.getLogger("aura_core.config")

__all__ = [
    "Environment",
    "AuraSettings",
    "AgentRoutingSettings",
    "ParallelAgentsSettings",
    "TenancySettings",
    "BillingSettings",
    "LLMSettings",
    "ProviderConfig",
    "KnowledgeSettings",
    "CagSettings",
    "MemorySettings",
    "SafetySettings",
    "ToolSettings",
    "ReasoningSettings",
    "ObservabilitySettings",
    "SecuritySettings",
    "InfrastructureSettings",
    "LearningSettings",
    "VoiceSettings",
    "VisionSettings",
    "ChatFilesSettings",
    "McpServerConfig",
    "McpSettings",
    "OpenToolsSettings",
    "GeneratedDocumentsSettings",
    "PdfSettings",
    "ExtractionSettings",
    "ServerRunTurnSettings",
    "AdvisorySettings",
    "OpsSettings",
    "GitHubSettings",
    "SandboxSettings",
    "AgentTaskSettings",
    "UsageSettings",
    "DATA_ENCRYPTION_KEYS_ENV",
    "data_encryption_keys",
    "SECRETS_ENCRYPTION_KEYS_ENV",
    "secrets_encryption_keys",
    "AdaptationSettings",
    "load_settings",
]

_TRUE = {"1", "true", "yes", "on"}

#: Keys for server-side encryption at rest of memory content and personal-OS record fields
#: (``adapters/field_crypto.py``). Comma- or whitespace-separated Fernet keys, **newest first**:
#: the first encrypts, all decrypt. Like ``GitHubSettings.token`` it is read straight from the
#: environment and never stored on a settings dataclass, so ``as_dict()`` cannot leak it.
#: Required in staging/production (see ``AuraSettings.validate``); optional elsewhere, where its
#: absence means plaintext storage and a startup warning (``container.build_field_cipher``).
DATA_ENCRYPTION_KEYS_ENV = "AURA_DATA_ENCRYPTION_KEYS"


def data_encryption_keys() -> list[str]:
    """The configured data keys, newest first. Empty when none is configured."""
    raw = os.environ.get(DATA_ENCRYPTION_KEYS_ENV, "") or ""
    return [part for part in re.split(r"[\s,]+", raw.strip()) if part]


#: Keys for third-party credentials at rest -- the GitHub OAuth tokens (``secrets_crypto.py``)
#: and connector credentials (``adapters/credential_vault.py``). One key for the former; the
#: vault also accepts a comma/whitespace-separated list, newest first, to rotate.
SECRETS_ENCRYPTION_KEYS_ENV = "AURA_SECRETS_ENCRYPTION_KEY"


def secrets_encryption_keys() -> list[str]:
    """The configured third-party-credential keys, newest first. Empty when none is set."""
    raw = os.environ.get(SECRETS_ENCRYPTION_KEYS_ENV, "") or ""
    return [part for part in re.split(r"[\s,]+", raw.strip()) if part]


def _is_fernet_key(key: str) -> bool:
    """The same check ``cryptography.fernet.Fernet`` makes, done with the stdlib so the config
    layer stays free of vendor imports: urlsafe base64 decoding to exactly 32 bytes."""
    try:
        return len(base64.urlsafe_b64decode(key.encode("ascii"))) == 32
    except (binascii.Error, ValueError):
        return False
_FALSE = {"0", "false", "no", "off"}

#: What an account id (``users.auth_subject``) can look like: a Firebase uid or a Google ``sub``. No
#: ``@``, so an email address is caught, and no ``*``, so there is no "everyone".
_ACCOUNT_ID = re.compile(r"[A-Za-z0-9_\-.:]{1,255}")


class Environment(str, Enum):
    LOCAL = "local"
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"

    def __str__(self) -> str:
        return self.value

    @property
    def is_production_like(self) -> bool:
        return self in {Environment.STAGING, Environment.PRODUCTION}


def _env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(f"AURA_{key}", default)


#: R15 (owner decision 2026-12-10): one user may hold at most 2 of the 4 tool slots in staging and
#: production, so one user's burst (or a burst of their unattended runs) cannot stall everyone else.
PRODUCTION_USER_MAX_PARALLEL = 2


def _production_like_environment() -> bool:
    """Whether ``AURA_ENVIRONMENT`` names a staging or production environment. An unknown value is
    left to ``AuraSettings.from_env`` to refuse; here it reads as "not"."""
    raw = (_env("ENVIRONMENT", "local") or "local").lower()
    try:
        return Environment(raw).is_production_like
    except ValueError:
        return False


def _default_user_max_parallel() -> int:
    """The per-user tool-slot default when ``AURA_TOOLS_USER_MAX_PARALLEL`` is unset: R15's 2 in a
    staging or production environment, 0 (one shared pool) anywhere else."""
    return PRODUCTION_USER_MAX_PARALLEL if _production_like_environment() else 0


def _parse_daily_caps_setting(raw: str) -> tuple[tuple[str, int], ...]:
    """``AURA_TOOLS_DAILY_CAPS`` as pairs; a malformed list stops startup naming the variable."""
    try:
        return parse_daily_caps(raw)
    except ValueError as exc:
        raise ConfigurationError(f"AURA_TOOLS_DAILY_CAPS: {exc}") from exc


def _embedding_prefix(kind: str) -> str:
    """``AURA_EMBEDDING_<kind>_PREFIX`` if set (even to empty), else the model family's own:
    ``query: `` / ``passage: `` for E5 models, nothing for anything else."""
    explicit = _env(f"EMBEDDING_{kind}_PREFIX")
    if explicit is not None:
        return explicit
    model = (_env("EMBEDDING_MODEL", "") or "").rsplit("/", 1)[-1].lower()
    if model.startswith(("e5-", "multilingual-e5-")):
        return "query: " if kind == "QUERY" else "passage: "
    return ""


def _bool(key: str, default: bool) -> bool:
    raw = _env(key)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ConfigurationError(
        f"AURA_{key} must be a boolean", details={"value": raw, "accepted": sorted(_TRUE | _FALSE)}
    )


def _bool_aliased(key: str, default: bool) -> bool:
    """Read ``AURA_{key}``, then the unprefixed ``{key}``.

    Compose historically exported a handful of security flags without the
    ``AURA_`` prefix (``ALLOW_MOCK_ATTESTATION``). Prefer the prefixed name
    when both are set.
    """
    raw = os.environ.get(f"AURA_{key}")
    if raw is None:
        raw = os.environ.get(key)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ConfigurationError(
        f"{key} must be a boolean", details={"value": raw, "accepted": sorted(_TRUE | _FALSE)}
    )


def _int(key: str, default: int, *, minimum: int | None = None, maximum: int | None = None) -> int:
    raw = _env(key)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"AURA_{key} must be an integer", details={"value": raw}) from exc
    if minimum is not None and value < minimum:
        raise ConfigurationError(f"AURA_{key} must be >= {minimum}", details={"value": value})
    if maximum is not None and value > maximum:
        raise ConfigurationError(f"AURA_{key} must be <= {maximum}", details={"value": value})
    return value


def _float(key: str, default: float, *, minimum: float | None = None, maximum: float | None = None) -> float:
    raw = _env(key)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"AURA_{key} must be a number", details={"value": raw}) from exc
    if minimum is not None and value < minimum:
        raise ConfigurationError(f"AURA_{key} must be >= {minimum}", details={"value": value})
    if maximum is not None and value > maximum:
        raise ConfigurationError(f"AURA_{key} must be <= {maximum}", details={"value": value})
    return value


def _choice(key: str, default: str, accepted: Sequence[str]) -> str:
    raw = _env(key)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value not in accepted:
        raise ConfigurationError(f"AURA_{key} must be one of {', '.join(accepted)}",
                                 details={"value": raw, "accepted": list(accepted)})
    return value


def _list(key: str, default: Sequence[str] = ()) -> tuple[str, ...]:
    raw = _env(key)
    if raw is None:
        return tuple(default)
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _int_list(key: str) -> tuple[int, ...]:
    """``AURA_{key}`` as comma-separated positive integers (Paymob's integration ids)."""
    values = []
    for item in _list(key):
        try:
            value = int(item)
        except ValueError as exc:
            raise ConfigurationError(f"AURA_{key} must be comma-separated integers",
                                     details={"value": item}) from exc
        if value <= 0:
            raise ConfigurationError(f"AURA_{key} must be positive integers", details={"value": value})
        values.append(value)
    return tuple(values)


def _host_list(key: str) -> tuple[str, ...]:
    """Like :func:`_list`, but whitespace and newlines separate entries too -- the same split
    ``deploy/scripts/render-sandbox-filter.sh`` applies to the same variable."""
    raw = _env(key)
    if raw is None:
        return ()
    return tuple(item for item in re.split(r"[,\s]+", raw) if item)


def egress_host_problem(host: str) -> str | None:
    """Why ``host`` is not an acceptable sandbox egress host, or ``None`` when it is.

    The same rules as ``deploy/scripts/render-sandbox-filter.sh``, which is what turns the
    setting into the proxy's allowlist (``tests/unit/test_render_sandbox_filter.py`` runs both over
    one corpus and requires them to agree). Here it is the start-up check: a value the renderer
    would refuse must stop the gateway too, not be discovered when the proxy container exits.
    """
    h = host.strip().lower()
    if "*" in h:
        return "wildcards are not supported; list each host"
    if "://" in h or "/" in h:
        return "give a bare host name, not a URL or a path"
    if "@" in h:
        return "credentials are not allowed in a host"
    if ":" in h:
        return "a port is not allowed (the proxy only ever connects to 443)"
    if not h or not re.fullmatch(r"[a-z0-9.-]+", h):
        return "only letters, digits, hyphens and dots are allowed"
    if h.startswith((".", "-")) or h.endswith((".", "-")) or ".." in h or ".-" in h or "-." in h:
        return "malformed (empty label, or a label starting or ending with a hyphen)"
    if len(h) > 253:
        return "longer than 253 characters"
    labels = h.split(".")
    if len(labels) < 2:
        return "needs at least two labels (a single name such as 'localhost' is an internal host)"
    if any(len(label) > 63 for label in labels):
        return "a label is longer than 63 characters"
    if labels[-1].isdigit():
        return "an IP address is not a host name"
    return None


def _redact_url_userinfo(value: str) -> str:
    """Replace username/password in a URL so DSNs can be shown without leaking secrets.

    ``postgresql+asyncpg://aura:secret@postgres/aura`` becomes
    ``postgresql+asyncpg://***@postgres/aura``. Strings that are not URLs, or URLs
    with no userinfo, are returned unchanged.
    """
    if "://" not in value:
        return value
    try:
        parsed = urlsplit(value)
    except ValueError:
        return value
    if parsed.username is None and parsed.password is None:
        return value
    hostname = parsed.hostname or ""
    if ":" in hostname:
        host = f"[{hostname}]"
    else:
        host = hostname
    if parsed.port:
        host = f"{host}:{parsed.port}" if host else str(parsed.port)
    netloc = f"***@{host}" if host else "***"
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


# --------------------------------------------------------------------------------------
# Sections
# --------------------------------------------------------------------------------------


#: Largest accepted prompt cap, global or per provider (KAN-98). Was 32768 for the global, which
#: made a long-context provider (a 200K-window Engineer model) unreachable: the global is the
#: upper bound of every per-provider cap, and each turn is still bounded by its providers'
#: context windows, so a large global no longer widens a small model's prompt.
_MAX_PROMPT_TOKENS_CEILING = 2_000_000

#: How readiness may learn a provider's health (``ProviderConfig.health_probe``).
HEALTH_PROBE_MODES = frozenset({"active", "passive"})

@dataclass(frozen=True, slots=True)
class ProviderConfig:
    """One configured model endpoint.

    Providers are declared in ``AURA_LLM_PROVIDERS`` as a comma-separated list of names, each
    configured by ``AURA_PROVIDER_<NAME>_*`` variables. Declaring them as data rather than code
    is what makes "add an inference node" a config change (ADR-003).
    """

    name: str
    kind: str  # openai_compatible | ollama | echo | claude (ADR-033, gated)
    base_url: str = ""
    model: str = ""
    api_key_env: str = ""
    is_local: bool = False
    quality_tier: int = 2
    context_window: int = 8192
    max_output_tokens: int = 2048
    supports_tools: bool = True
    supports_json_mode: bool = False
    supports_streaming: bool = True
    cost_per_1k_input_usd: float = 0.0
    cost_per_1k_output_usd: float = 0.0
    max_concurrency: int = 8
    timeout_s: float = 60.0
    #: How long the liveness probe waits, separate from `timeout_s`. Raise it for an
    #: endpoint that scales to zero: a 5s probe can never observe a sleeping Hugging Face
    #: Space or cold serverless GPU waking, because waking takes minutes.
    health_timeout_s: float = 5.0
    weight: int = 1
    enabled: bool = True
    # Model-level metadata (roadmap P2.3) -- AURA_PROVIDER_<NAME>_{POOLS,SPEED_TIER,MEMORY_COST,
    # GPU_COST,MODALITIES,SUPPORTS_REASONING,LANGUAGES,MODEL_REVISION,CAPACITY_GROUP}. Every
    # default is "undeclared", which never excludes a provider: an env file written before these
    # existed routes exactly as it did.
    pools: tuple[str, ...] = ()
    speed_tier: int = 2
    memory_cost: float = 0.0
    gpu_cost: float = 0.0
    modalities: tuple[str, ...] = ("text",)
    supports_reasoning: bool = False
    languages: tuple[str, ...] = ()
    model_revision: str = ""
    capacity_group: str = ""
    # AURA_PROVIDER_<NAME>_WORKLOADS (module readiness WP6a): the workload classes this provider
    # may serve, e.g. ``engineer``. Empty = all, as every provider configured before it.
    workloads: tuple[str, ...] = ()
    # Admission (roadmap P2.4) -- AURA_PROVIDER_<NAME>_{MAX_QUEUE,QUEUE_TIMEOUT_S}. None = inherit
    # AURA_LLM_ADMISSION_MAX_QUEUE / AURA_LLM_ADMISSION_QUEUE_TIMEOUT_S. The concurrency cap is
    # the existing max_concurrency.
    max_queue: int | None = None
    queue_timeout_s: float | None = None
    # Quotas (ADR-030 Phase 2) -- AURA_PROVIDER_<NAME>_{RPM,RPD,TPM,TPD}: the provider's published
    # requests/tokens per minute/day. 0 = undeclared, which never refuses a request; a hosted
    # free tier declares them so the router skips it *before* sending rather than learning from
    # a 429. See aura_core/llm/quota.py.
    rpm: int = 0
    rpd: int = 0
    tpm: int = 0
    tpd: int = 0
    # AURA_PROVIDER_<NAME>_USER_TPD (module readiness WP2, D-05): tokens one user may spend on
    # this provider per UTC day. 0 = no per-user cap.
    user_tpd: int = 0
    #: The liveness probe's path under base_url. ``/models`` is universal for OpenAI-compatible
    #: servers; override it for a hosted API that does not serve it at the chat base URL.
    health_path: str = "/models"
    #: How readiness learns this provider's health. ``active`` (default) calls ``health_path``
    #: on every ``/health/ready``. ``passive`` never calls it: readiness reports the circuit
    #: breaker, which only real generations move. For a server that sleeps when idle and wakes
    #: on any request -- a Hugging Face Space -- an active probe is a request, so a load
    #: balancer or uptime check polling readiness keeps a paid GPU awake around the clock.
    #: AURA_PROVIDER_<NAME>_HEALTH_PROBE.
    health_probe: str = "active"
    #: The most private content this provider may receive -- public | internal | sensitive
    #: (ADR-030 §4). Empty = the category default: ``internal`` for a hosted open-weight API,
    #: ``sensitive`` (everything) for anything else. AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION.
    max_data_classification: str = ""
    #: Declared decode throughput, output tokens/s (ADR-030 Phase 3). 0 = undeclared: the
    #: provider is never given a request's larger *preferred* output size. Set it for a fast
    #: hosted API; leave it unset for a CPU provider. AURA_PROVIDER_<NAME>_TOKENS_PER_SECOND.
    tokens_per_second: float = 0.0
    #: Extra top-level fields merged into every OpenAI-compatible request body, as a JSON object
    #: -- e.g. ``{"reasoning_effort": "low"}`` so a reasoning model does not spend its output
    #: budget, and its per-minute token quota, on hidden reasoning. Fields AURA itself sets
    #: (model, messages, max_tokens, tools, response_format, ...) are refused: those decide what
    #: the request is, and a provider override there would make the router's capability checks
    #: untrue. AURA_PROVIDER_<NAME>_EXTRA_BODY.
    extra_body: str = ""
    #: The operator accepts that this hosted provider may train on, or retain, the prompts it
    #: receives (ADR-030 §3, as amended). Off by default, and required for a ``:free`` model ID:
    #: aggregators serve free endpoints under a "free model training" data policy. A provider with
    #: this consent is capped below ``sensitive`` and is named as such in every audit record.
    #: AURA_PROVIDER_<NAME>_ALLOW_PROMPT_TRAINING.
    allow_prompt_training: bool = False
    #: Which tokenizer counts this provider's tokens (KAN-103): ``qwen2`` | ``o200k`` |
    #: ``cl100k`` | ``claude`` | ``generic``, optionally ``<family>@<path to tokenizer.json>``
    #: for exact counts (e.g. the Qwen Space's own file). Empty = inferred from the model id,
    #: and ``claude`` for the ``claude`` kind. AURA_PROVIDER_<NAME>_TOKENIZER.
    tokenizer: str = ""
    #: This provider's own assembled-prompt cap (KAN-98). 0 = undeclared: the global
    #: ``AURA_LLM_MAX_PROMPT_TOKENS`` applies. Never above the global, which stays the upper
    #: bound, so a per-provider value can only narrow a turn's prompt. A turn is sized to the
    #: smallest cap among the providers that are healthy and eligible for it.
    #: AURA_PROVIDER_<NAME>_MAX_PROMPT_TOKENS.
    max_prompt_tokens: int = 0
    #: The most this provider may cost per UTC day over everything it serves, in every process that
    #: shares the cache (``llm/spend.py``). 0 = no cap. Needs ``COST_INPUT`` and ``COST_OUTPUT``: with a
    #: cap and no price the provider is not used. AURA_PROVIDER_<NAME>_DAILY_USD, set to the same value on
    #: every service that lists the provider.
    daily_usd: float = 0.0
    #: The provider this one is set up like, for a model offered in the model picker
    #: (``AURA_PICKER_MODELS``): it takes that provider's address, key, data rules and limits, and its
    #: spending counts towards that provider's ``daily_usd``. AURA_PROVIDER_<NAME>_LIKE. Set only for a
    #: name in ``AURA_PICKER_MODELS``; such a slot answers only a person who picked it.
    like: str = ""
    #: How the model picker shows this model: its everyday name, who made it, who runs it, and what it
    #: is good for (codes the app translates: ``MODEL_USES``). Empty = the app works out what it can.
    #: AURA_PROVIDER_<NAME>_{LABEL,MAKER,HOSTED_BY,GOOD_FOR}.
    label: str = ""
    maker: str = ""
    hosted_by: str = ""
    good_for: tuple[str, ...] = ()

    #: Request-body fields an ``extra_body`` may not set. See :attr:`extra_body`.
    _RESERVED_BODY_FIELDS: ClassVar[frozenset[str]] = frozenset({
        "model", "messages", "stream", "stream_options", "max_tokens", "max_completion_tokens",
        "tools", "tool_choice", "functions", "function_call", "response_format", "n",
    })
    #: Further fields reserved for ``kind=claude`` (ADR-033), whose request shape differs. Its
    #: ``extra_body`` may carry ``output_config`` (effort), ``fallbacks``, ``inference_geo`` and
    #: the like; it may not decide what the request is.
    _CLAUDE_RESERVED_BODY_FIELDS: ClassVar[frozenset[str]] = frozenset({
        "system", "thinking", "betas", "stop_sequences", "cache_control", "container",
        "mcp_servers", "thread",
    })

    # Self-hosted runtimes, plus one gated vendor. `ollama` and `openai_compatible` between them
    # cover Ollama, vLLM, llama.cpp's server, LocalAI, TGI and anything else exposing the OpenAI
    # wire format, all of which run on our own hardware. `claude` is the single closed-model kind
    # ADR-033 sanctions; `_gate_claude` refuses it unless AURA_ALLOW_CLAUDE_INFERENCE=true.
    _KINDS = frozenset({"openai_compatible", "ollama", "echo", CLAUDE_PROVIDER_KIND})

    def __post_init__(self) -> None:
        if self.kind not in self._KINDS:
            raise ConfigurationError(
                f"provider {self.name!r} has unknown kind {self.kind!r}",
                details={
                    "supported": sorted(self._KINDS),
                    "note": "external inference providers are not supported; run the model locally",
                },
            )
        if self.kind != "echo" and not self.model:
            raise ConfigurationError(f"provider {self.name!r} must declare a model")
        if self.kind in {"openai_compatible", "ollama"} and not self.base_url:
            raise ConfigurationError(f"provider {self.name!r} must declare a base_url")
        if self.kind == CLAUDE_PROVIDER_KIND:
            self._gate_claude()
        self._validate_model_metadata()
        if not self.health_path.startswith("/"):
            raise ConfigurationError(
                f"provider {self.name!r} health_path must start with '/'",
                details={"provider": self.name, "health_path": self.health_path},
            )
        if self.health_probe not in HEALTH_PROBE_MODES:
            raise ConfigurationError(
                f"provider {self.name!r} health_probe must be one of "
                f"{sorted(HEALTH_PROBE_MODES)}",
                details={"provider": self.name, "health_probe": self.health_probe},
            )
        self._validate_extra_body()
        unknown_uses = sorted(set(self.good_for) - MODEL_USES)
        if unknown_uses:
            raise ConfigurationError(
                f"provider {self.name!r} good_for has unknown values {unknown_uses}",
                details={"provider": self.name, "supported": sorted(MODEL_USES)},
            )
        known_classes = {c.value for c in DataClassification}
        if self.max_data_classification and self.max_data_classification not in known_classes:
            raise ConfigurationError(
                f"provider {self.name!r} has unknown max_data_classification "
                f"{self.max_data_classification!r}",
                details={"supported": sorted(known_classes)},
            )
        self._reject_external_base_url()
        if self.allow_prompt_training and not self.third_party:
            raise ConfigurationError(
                f"provider {self.name!r} sets allow_prompt_training but is not a hosted "
                f"open-weight API; the consent only means something for a third party.",
                details={"provider": self.name, "base_url": self.base_url},
            )

    def _validate_model_metadata(self) -> None:
        """Fail at boot on a pool or modality name that would otherwise silently never match."""
        known_pools = {p.value for p in ModelPool}
        unknown = [p for p in self.pools if p not in known_pools]
        if unknown:
            raise ConfigurationError(
                f"provider {self.name!r} declares unknown pool(s) {unknown}",
                details={"supported": sorted(known_pools)},
            )
        known_workloads = {w.value for w in WorkloadClass}
        bad_workloads = [w for w in self.workloads if w not in known_workloads]
        if bad_workloads:
            raise ConfigurationError(
                f"provider {self.name!r} declares unknown workload(s) {bad_workloads}",
                details={"supported": sorted(known_workloads)},
            )
        known_mods = {m.value for m in Modality}
        bad_mods = [m for m in self.modalities if m not in known_mods]
        if bad_mods or not self.modalities:
            raise ConfigurationError(
                f"provider {self.name!r} declares unknown or empty modalities {bad_mods}",
                details={"supported": sorted(known_mods)},
            )

    def _reject_external_base_url(self) -> None:
        """Refuse banned hosts; gate hosted open-weight APIs and rented compute behind opt-ins.

        ``openai_compatible`` speaks the same protocol as several hosted APIs, so deleting the
        vendor adapters was not on its own sufficient -- a base_url is all it would take to route
        every turn back out to a third party. The host lists are shared with the architecture
        fitness tests so the runtime check and the static scan cannot disagree.

        Three categories, and the difference matters:

        * A **banned** host runs somebody else's model. Always refused, no override.
        * A **hosted open-weight** host runs a model with published weights on the provider's
          servers (ADR-030). Refused unless ``AURA_ALLOW_HOSTED_INFERENCE`` is true, and even
          then only for an open-weight model ID and never as ``is_local``. The flag is separate
          from the rented-compute one because it is a separate consent: here a third party
          reads every prompt.
        * A **gated** host runs *your* container and *your* weights on rented infrastructure --
          a Hugging Face Space, Cloud Run, Fly. Refused *unless* ``AURA_ALLOW_REMOTE_INFERENCE``
          is true, because it is a topology an operator may legitimately choose and should have
          to choose on purpose. Two rules stop holding when they do, and the error says which.
        """
        if not self.base_url:
            return
        host = urlsplit(self.base_url).hostname or ""

        banned = is_external_inference_host(host)
        if banned:
            raise ConfigurationError(
                f"provider {self.name!r} points at {host!r}, which is a hosted inference "
                f"service. All inference must run on our own infrastructure.",
                details={"provider": self.name, "host": host, "matched": banned},
            )

        hosted = is_hosted_open_weight_host(host)
        if hosted:
            self._gate_hosted_open_weight(host, hosted)
            return

        gated = is_remote_inference_host(host)
        if gated and not _bool("ALLOW_REMOTE_INFERENCE", False):
            raise ConfigurationError(
                f"provider {self.name!r} points at {host!r}, which is rented infrastructure "
                f"rather than your own. This is allowed, but not by accident: inference there "
                f"means the system stops working without internet, and prompts plus retrieved "
                f"document content leave infrastructure you control. Set "
                f"AURA_ALLOW_REMOTE_INFERENCE=true to accept that, or point at a host you own.",
                details={"provider": self.name, "host": host, "matched": gated},
            )
        if gated:
            # Logged at warning on every boot, deliberately. A trade-off accepted once should
            # stay visible to whoever operates the system afterwards, who may not have been the
            # person who accepted it.
            logger.warning(
                "remote inference host permitted by AURA_ALLOW_REMOTE_INFERENCE",
                extra={"provider": self.name, "host": host, "matched": gated},
            )

    def _validate_extra_body(self) -> None:
        if not self.extra_body:
            return
        try:
            parsed = json.loads(self.extra_body)
        except json.JSONDecodeError as exc:
            raise ConfigurationError(
                f"provider {self.name!r} extra_body is not valid JSON",
                details={"provider": self.name, "error": str(exc)},
            ) from exc
        if not isinstance(parsed, dict):
            raise ConfigurationError(
                f"provider {self.name!r} extra_body must be a JSON object",
                details={"provider": self.name},
            )
        reserved_fields = self._RESERVED_BODY_FIELDS
        if self.kind == CLAUDE_PROVIDER_KIND:
            reserved_fields = reserved_fields | self._CLAUDE_RESERVED_BODY_FIELDS
            output_config = parsed.get("output_config")
            if output_config is not None and (
                not isinstance(output_config, dict) or "format" in output_config
            ):
                raise ConfigurationError(
                    f"provider {self.name!r} extra_body.output_config must be an object without "
                    f"'format': AURA sets the response format from the request's schema",
                    details={"provider": self.name},
                )
        reserved = sorted(set(parsed) & reserved_fields)
        if reserved:
            raise ConfigurationError(
                f"provider {self.name!r} extra_body may not set {reserved}: AURA sets those, and "
                f"the router's capability checks depend on them being what AURA sent",
                details={"provider": self.name, "reserved": reserved},
            )

    @property
    def extra_body_fields(self) -> dict[str, Any]:
        """:attr:`extra_body` parsed (validated at construction)."""
        return json.loads(self.extra_body) if self.extra_body else {}

    @property
    def pick_only(self) -> bool:
        """Whether this slot exists only for people who pick it (``AURA_PICKER_MODELS``)."""
        return bool(self.like)

    @property
    def third_party(self) -> bool:
        """Whether a third party runs this provider and can read its prompts (ADR-030, ADR-033)."""
        if self.kind == CLAUDE_PROVIDER_KIND:
            return True
        if not self.base_url:
            return False
        return is_hosted_open_weight_host(urlsplit(self.base_url).hostname or "") is not None

    @property
    def data_classification_ceiling(self) -> DataClassification:
        """The declared ceiling, or the category default when none is declared."""
        if self.max_data_classification:
            return DataClassification(self.max_data_classification)
        return DataClassification.INTERNAL if self.third_party else DataClassification.SENSITIVE

    def _gate_claude(self) -> None:
        """ADR-033: Anthropic's Claude, allowed only on purpose and only through the gated path.

        Every refusal names its own reason, because each has a different fix. What this keeps
        true even with the opt-in set:

        * the endpoint is the SDK's own -- no ``base_url`` may redirect the key or the prompts;
        * the key comes only from the per-slot ``AURA_PROVIDER_<NAME>_API_KEY_ENV`` variable, so
          the SDK can never fall back to an ambient credential it finds lying around;
        * the provider is third-party (``third_party`` is true for this kind), which gives it
          ADR-030's ``internal`` data ceiling by default, the router's refusal of user images,
          and an audit record per generation;
        * it is never ``is_local``, so ``local_first`` and ``require_local`` never pick it.
        """
        details = {"provider": self.name, "kind": self.kind, "model": self.model}
        if not _bool("ALLOW_CLAUDE_INFERENCE", False):
            raise ConfigurationError(
                f"provider {self.name!r} is kind {CLAUDE_PROVIDER_KIND!r}: Anthropic's hosted Claude "
                f"models. This is allowed, but not by accident: every prompt, and any retrieved "
                f"content the data ceiling admits, is sent to Anthropic, and these turns stop "
                f"working without internet. Set AURA_ALLOW_CLAUDE_INFERENCE=true to accept that "
                f"(ADR-033). AURA_ALLOW_HOSTED_INFERENCE does not cover it.",
                details=details,
            )
        if self.base_url:
            raise ConfigurationError(
                f"provider {self.name!r} is kind {CLAUDE_PROVIDER_KIND!r} and must not set a "
                f"base_url: it always uses the Anthropic SDK's own endpoint, so a configuration "
                f"value can never redirect its key or its prompts elsewhere (ADR-033).",
                details={**details, "base_url": self.base_url},
            )
        if not is_claude_model(self.model):
            raise ConfigurationError(
                f"provider {self.name!r} names model {self.model!r}, which is not a Claude model ID "
                f"(expected e.g. 'claude-opus-5-5', exactly as Anthropic's API names it).",
                details=details,
            )
        if not self.api_key_env:
            raise ConfigurationError(
                f"provider {self.name!r} must name the variable holding its key: set "
                f"AURA_PROVIDER_{self.name.upper()}_API_KEY_ENV. The SDK's ambient credential "
                f"lookup is never used (ADR-033).",
                details=details,
            )
        if self.is_local:
            raise ConfigurationError(
                f"provider {self.name!r} is a hosted Claude model but declares is_local=true. A "
                f"hosted provider is never local; the flag would let local_first prefer it and let "
                f"local-only routing send it data it must not see.",
                details=details,
            )
        if self.allow_prompt_training and (
            self.data_classification_ceiling is DataClassification.SENSITIVE
        ):
            raise ConfigurationError(
                f"provider {self.name!r} may train on its prompts and is also allowed SENSITIVE "
                f"content. Lower its MAX_DATA_CLASSIFICATION, or drop ALLOW_PROMPT_TRAINING.",
                details=details,
            )
        logger.warning(
            "Claude inference permitted by AURA_ALLOW_CLAUDE_INFERENCE (ADR-033); prompts within "
            "this provider's data ceiling are sent to Anthropic",
            extra={**details, "max_data_classification": self.data_classification_ceiling.value},
        )
        if self.data_classification_ceiling is DataClassification.SENSITIVE:
            logger.warning(
                "Claude provider may receive SENSITIVE content (documents, memory, tool output, "
                "Engineer workspaces): AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION=sensitive",
                extra=details,
            )
            if not self.workloads:
                # Module readiness G-26: a ceiling without a fence makes this slot eligible for
                # every unhinted generation, which counts as SENSITIVE. D-02 sent the Engineer's
                # code to Anthropic, not everything else.
                logger.warning(
                    "Claude provider at the sensitive ceiling serves every workload: set "
                    "AURA_PROVIDER_<NAME>_WORKLOADS (e.g. engineer) to fence it",
                    extra=details,
                )

    def _gate_hosted_open_weight(self, host: str, matched: str) -> None:
        """ADR-030: a hosted open-weight API is allowed only on purpose, and only for open weights.

        Each refusal names its own reason, because each one has a different fix.
        """
        details = {"provider": self.name, "host": host, "matched": matched, "model": self.model}
        if not _bool("ALLOW_HOSTED_INFERENCE", False):
            raise ConfigurationError(
                f"provider {self.name!r} points at {host!r}, a hosted API that runs open-weight "
                f"models on its own servers. This is allowed, but not by accident: every prompt, "
                f"retrieved document passage and memory snippet sent to this provider is readable "
                f"by its operator, and the system stops working without internet. Set "
                f"AURA_ALLOW_HOSTED_INFERENCE=true to accept that (ADR-030), or point at a host "
                f"you own.",
                details=details,
            )
        if not is_open_weight_model(self.model):
            raise ConfigurationError(
                f"provider {self.name!r} names model {self.model!r} on {host!r}, which is not a "
                f"recognised open-weight model. Hosted providers are permitted for open-weight "
                f"models only; the same key often reaches closed models too (ADR-030).",
                details={**details, "see": "aura_core/config/external_inference.py"},
            )
        if self.is_local:
            raise ConfigurationError(
                f"provider {self.name!r} points at {host!r} but declares is_local=true. A hosted "
                f"provider is never local; the flag would let the local_first policy prefer it "
                f"and let local-only routing send it data it must not see.",
                details=details,
            )
        if self.model.lower().endswith(":free") and not self.allow_prompt_training:
            # An aggregator's free endpoints are served under a "free model training" data policy:
            # the upstream may train on, or keep, what it is sent. ADR-030 §3 admits that only as
            # an explicit, per-slot consent, never as a side effect of picking a free model.
            raise ConfigurationError(
                f"provider {self.name!r} names {self.model!r}, a free endpoint whose upstream may "
                f"train on the prompts it receives. Set "
                f"AURA_PROVIDER_{self.name.upper()}_ALLOW_PROMPT_TRAINING=true to accept that, or "
                f"use a paid endpoint with a no-training data policy (ADR-030 §3).",
                details=details,
            )
        if self.allow_prompt_training and (
            self.data_classification_ceiling is DataClassification.SENSITIVE
        ):
            raise ConfigurationError(
                f"provider {self.name!r} may train on its prompts and is also allowed SENSITIVE "
                f"content. Documents, memory, tool output and Engineer workspaces must never reach "
                f"a provider that may train on them: lower its MAX_DATA_CLASSIFICATION, or drop "
                f"ALLOW_PROMPT_TRAINING (ADR-030 §3).",
                details=details,
            )
        # Warned on every boot, as the rented-compute opt-in is: whoever runs the system later
        # should see the trade-off without having been the person who accepted it.
        logger.warning(
            "hosted open-weight inference permitted by AURA_ALLOW_HOSTED_INFERENCE; prompts and "
            "retrieved content are sent to this provider",
            extra={**details, "max_data_classification": self.data_classification_ceiling.value},
        )
        if self.allow_prompt_training:
            logger.warning(
                "hosted provider may train on the prompts it receives: "
                "AURA_PROVIDER_<NAME>_ALLOW_PROMPT_TRAINING=true (ADR-030 §3)",
                extra={**details, "max_data_classification": self.data_classification_ceiling.value},
            )
        if self.data_classification_ceiling is DataClassification.SENSITIVE:
            # The default keeps documents, memory, tool output and Engineer workspaces local.
            # Raising it is allowed, and is the one setting that sends all of them out, so it
            # gets its own line rather than hiding in the one above.
            logger.warning(
                "hosted provider may receive SENSITIVE content (documents, memory, tool output, "
                "Engineer workspaces): AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION=sensitive",
                extra=details,
            )

    @property
    def api_key(self) -> str:
        """Resolved at read time from the named environment variable.

        The key is never stored on the settings object, so it cannot be dumped by
        ``settings.as_dict()``, logged in a config echo, or captured in a Sentry breadcrumb.
        """
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""

    @classmethod
    def picker_from_env(cls, name: str, providers: Mapping[str, "ProviderConfig"]) -> "ProviderConfig":
        """One model of ``AURA_PICKER_MODELS``: :meth:`from_env`, starting from the provider its
        ``LIKE`` names. The model id, prices, sizes and names are its own and never copied."""
        if name in providers:
            raise ConfigurationError(f"{name!r} is already in AURA_LLM_PROVIDERS; a picker model needs its own name")
        like = (_env(f"PROVIDER_{name.upper().replace('-', '_')}_LIKE", "") or "").strip()
        parent = providers.get(like)
        if parent is None:
            raise ConfigurationError(
                f"picker model {name!r} must name a provider of AURA_LLM_PROVIDERS in "
                f"AURA_PROVIDER_{name.upper()}_LIKE",
                details={"provider": name, "like": like, "known": sorted(providers)},
            )
        return cls.from_env(name, like=parent)

    @classmethod
    def from_env(cls, name: str, like: "ProviderConfig | None" = None) -> "ProviderConfig":
        p = f"PROVIDER_{name.upper().replace('-', '_')}"

        def base(field_name: str, default: Any) -> Any:
            return getattr(like, field_name) if like is not None else default

        return cls(
            name=name,
            like=like.name if like is not None else "",
            label=(_env(f"{p}_LABEL", "") or "").strip()[:60],
            maker=(_env(f"{p}_MAKER", "") or "").strip()[:60],
            hosted_by=(_env(f"{p}_HOSTED_BY", "") or base("hosted_by", "")).strip()[:60],
            good_for=tuple(v.lower() for v in _list(f"{p}_GOOD_FOR")),
            kind=_env(f"{p}_KIND") or base("kind", "openai_compatible"),
            base_url=_env(f"{p}_BASE_URL") or base("base_url", ""),
            model=_env(f"{p}_MODEL", "") or "",
            api_key_env=_env(f"{p}_API_KEY_ENV") or base("api_key_env", ""),
            is_local=_bool(f"{p}_IS_LOCAL", base("is_local", False)),
            quality_tier=_int(f"{p}_QUALITY_TIER", 2, minimum=1, maximum=3),
            context_window=_int(f"{p}_CONTEXT_WINDOW", 8192, minimum=512),
            max_output_tokens=_int(f"{p}_MAX_OUTPUT_TOKENS", 2048, minimum=16),
            supports_tools=_bool(f"{p}_SUPPORTS_TOOLS", base("supports_tools", True)),
            supports_json_mode=_bool(f"{p}_SUPPORTS_JSON_MODE", base("supports_json_mode", False)),
            supports_streaming=_bool(f"{p}_SUPPORTS_STREAMING", base("supports_streaming", True)),
            cost_per_1k_input_usd=_float(f"{p}_COST_INPUT", 0.0, minimum=0.0),
            cost_per_1k_output_usd=_float(f"{p}_COST_OUTPUT", 0.0, minimum=0.0),
            max_concurrency=_int(f"{p}_MAX_CONCURRENCY", base("max_concurrency", 8), minimum=1),
            timeout_s=_float(f"{p}_TIMEOUT_S", base("timeout_s", 60.0), minimum=1.0),
            health_timeout_s=_float(f"{p}_HEALTH_TIMEOUT_S", base("health_timeout_s", 5.0), minimum=0.5),
            weight=_int(f"{p}_WEIGHT", 1, minimum=1),
            enabled=_bool(f"{p}_ENABLED", True),
            pools=tuple(v.lower() for v in _list(f"{p}_POOLS")),
            speed_tier=_int(f"{p}_SPEED_TIER", 2, minimum=1, maximum=3),
            memory_cost=_float(f"{p}_MEMORY_COST", 0.0, minimum=0.0),
            gpu_cost=_float(f"{p}_GPU_COST", 0.0, minimum=0.0),
            modalities=tuple(v.lower() for v in _list(f"{p}_MODALITIES", ("text",))),
            supports_reasoning=_bool(f"{p}_SUPPORTS_REASONING", False),
            languages=tuple(v.lower() for v in _list(f"{p}_LANGUAGES")),
            model_revision=_env(f"{p}_MODEL_REVISION", "") or "",
            # A picker model runs on its provider's account, so the two share one queue.
            capacity_group=_env(f"{p}_CAPACITY_GROUP")
            or base("capacity_group", "") or base("name", ""),
            workloads=tuple(v.lower() for v in _list(f"{p}_WORKLOADS", base("workloads", ()))),
            max_queue=(
                _int(f"{p}_MAX_QUEUE", -1, minimum=-1)
                if _env(f"{p}_MAX_QUEUE") else base("max_queue", None)
            ),
            queue_timeout_s=(
                _float(f"{p}_QUEUE_TIMEOUT_S", 0.0, minimum=0.0)
                if _env(f"{p}_QUEUE_TIMEOUT_S")
                else base("queue_timeout_s", None)
            ),
            # Hosts publish these per model, so a picker model has its own count of the same size.
            rpm=_int(f"{p}_RPM", base("rpm", 0), minimum=0),
            rpd=_int(f"{p}_RPD", base("rpd", 0), minimum=0),
            tpm=_int(f"{p}_TPM", base("tpm", 0), minimum=0),
            tpd=_int(f"{p}_TPD", base("tpd", 0), minimum=0),
            user_tpd=_int(f"{p}_USER_TPD", base("user_tpd", 0), minimum=0),
            health_path=_env(f"{p}_HEALTH_PATH") or base("health_path", "/models"),
            health_probe=(_env(f"{p}_HEALTH_PROBE") or base("health_probe", "active")).strip().lower(),
            max_data_classification=(
                _env(f"{p}_MAX_DATA_CLASSIFICATION") or base("max_data_classification", "")
            ).lower(),
            tokens_per_second=_float(f"{p}_TOKENS_PER_SECOND", 0.0, minimum=0.0),
            extra_body=_merged_extra_body(
                base("extra_body", ""), (_env(f"{p}_EXTRA_BODY", "") or "").strip()
            ),
            allow_prompt_training=_bool(
                f"{p}_ALLOW_PROMPT_TRAINING", base("allow_prompt_training", False)
            ),
            tokenizer=(_env(f"{p}_TOKENIZER", "") or "").strip(),
            daily_usd=_float(f"{p}_DAILY_USD", 0.0, minimum=0.0),
            max_prompt_tokens=_int(
                f"{p}_MAX_PROMPT_TOKENS", 0, minimum=0, maximum=_MAX_PROMPT_TOKENS_CEILING
            ),
        )


def _merged_extra_body(inherited: str, own: str) -> str:
    """``own`` laid over ``inherited``, both JSON objects as text; ``null`` in ``own`` removes a field.

    Objects merge field by field, so a picker model that only changes one field keeps the rest: a
    provider's instruction not to keep or train on prompts lives here and must not get lost.
    """
    if not inherited or not own:
        return own or inherited
    try:
        merged = _overlay(json.loads(inherited), json.loads(own))
    except (json.JSONDecodeError, TypeError):
        return own  # reported by the provider's own validation
    return json.dumps(merged)


def _overlay(under: Any, over: Any) -> Any:
    if not isinstance(under, dict) or not isinstance(over, dict):
        return over
    out = dict(under)
    for key, value in over.items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = _overlay(out[key], value) if key in out else value
    return out


def _picker_models(
    providers: Mapping[str, ProviderConfig],
) -> tuple[tuple[ProviderConfig, ...], tuple[tuple[str, str], ...]]:
    """``AURA_PICKER_MODELS``, and the ones left out with the reason.

    One that is set up wrong is left out, never raised: an extra model on offer must not be able to
    stop the service that everyone's chats run on.
    """
    models: list[ProviderConfig] = []
    problems: list[tuple[str, str]] = []
    for name in dict.fromkeys(_list("PICKER_MODELS")):
        try:
            model = ProviderConfig.picker_from_env(name, providers)
            if model.max_output_tokens > model.context_window:
                raise ConfigurationError(f"picker model {name!r} has MAX_OUTPUT_TOKENS above its CONTEXT_WINDOW")
            if model.api_key_env and not os.environ.get(model.api_key_env):
                raise ConfigurationError(f"picker model {name!r} references {model.api_key_env}, which is unset")
            models.append(model)
        except (ConfigurationError, ValueError) as exc:
            problem = getattr(exc, "message", None) or str(exc)
            problems.append((name, problem))
            logger.error("picker model left out", extra={"provider": name, "problem": problem})
    return tuple(models), tuple(problems)


@dataclass(frozen=True, slots=True)
class LLMSettings:
    providers: tuple[ProviderConfig, ...] = ()
    default_policy: RoutingPolicy = RoutingPolicy.BALANCED
    embedding_provider: str = "local-embeddings"
    embedding_model: str = "hash-embed-v1"
    #: Hub commit of the embedding weights (audit FSA-110). Part of the embedder's ``model_id``
    #: and so of the index identity: a new revision is a new physical index (ADR-007).
    embedding_model_revision: str = ""
    embedding_dimension: int = 384
    embedding_batch_size: int = 64
    #: Asymmetric embedders want different text in front of queries and documents. E5 models
    #: (``intfloat/multilingual-e5-*``) are trained with ``query: `` / ``passage: `` and lose
    #: several points of recall without them, so those are the default for an E5 model; any
    #: other model gets none unless ``AURA_EMBEDDING_QUERY_PREFIX`` / ``..._DOCUMENT_PREFIX`` say
    #: so (an explicitly empty value means none). The document prefix is part of the index
    #: identity (``SentenceTransformerProvider.model_id``): changing it builds a new index.
    embedding_query_prefix: str = ""
    embedding_document_prefix: str = ""
    request_timeout_s: float = 60.0
    max_fallbacks: int = 2
    circuit_failure_threshold: int = 5
    circuit_open_seconds: float = 30.0
    cache_enabled: bool = True
    cache_ttl_s: int = 3600
    semantic_cache_enabled: bool = True
    semantic_cache_threshold: float = 0.97
    max_generations_per_turn: int = 8
    #: Ceiling on generations other engines make on a turn's behalf (KAN-107): planning and
    #: every replan, reasoning samples and tree-of-thoughts nodes, summaries. Counted apart from
    #: ``max_generations_per_turn`` so neither kind can starve the other. 32 covers the worst
    #: shipped turn with room: the Engineer's plan plus 8 replans (9), a tree-of-thoughts search
    #: at the default breadth/depth with its answer and verification (14), a session summary and
    #: a query expansion. 0 = no cap. AURA_LLM_MAX_ENGINE_GENERATIONS_PER_TURN.
    max_engine_generations_per_turn: int = 32
    #: USD ceiling on every generation in one turn (F30); 0 disables. Checked before each generation.
    #: Non-zero by default (KAN-194): a background task on a paid provider had no ceiling at all.
    max_cost_per_turn_usd: float = 5.0
    #: Token ceiling (prompt plus completion) on every generation in one turn; 0 disables. The
    #: fallback for a provider that reports no cost, which the dollar ceiling can never stop.
    max_tokens_per_turn: int = 2_000_000
    #: Assembled prompt cap (prefill). Independent of the provider context window so a local
    #: 8k model does not ingest 1k+ token RAG prompts that CPU Ollama cannot evaluate in time.
    max_prompt_tokens: int = 400
    #: The prompt cap of a coding turn (ADR-089). Above 0, an Engineer's planner, file writer and answer
    #: all read the session's files and command output, up to this many tokens, and the next message
    #: carries on from them. Each model still gets no more than its own window, its per-minute limit and
    #: what is left of its daily cap allow. ``0`` keeps coding turns on ``max_prompt_tokens``.
    #: AURA_LLM_CODING_MAX_PROMPT_TOKENS.
    coding_max_prompt_tokens: int = 0
    #: Admission defaults (P2.4), per capacity group unless a provider overrides them.
    #: -1 = unbounded queue and 0 = no queue timeout: the pre-P2.4 behaviour, so nothing changes
    #: until an operator opts in (the production compose file does).
    admission_max_queue: int = -1
    admission_queue_timeout_s: float = 0.0
    #: How many processes share each capacity group's declared cap (audit FSA-025): the gateway's
    #: ``AURA_WORKERS``. Each process gets the cap divided by this (floored at one slot), so the
    #: sum over the gateway's workers is the cap the model server was declared to bear. 1 keeps
    #: the per-process behaviour. ``AURA_LLM_ADMISSION_PROCESSES`` sets it; unset, it follows
    #: ``AURA_WORKERS`` (the image's uvicorn worker count), so Railway divides too.
    admission_processes: int = 1
    #: Share each capacity group's slots across every process and replica through the cache
    #: (evaluation R6, ADR-075 exit criterion 1). On: the declared cap is fleet-wide and not divided
    #: by ``admission_processes``, which is then only the fallback share while the cache is down.
    #: Off (the default): the static per-process split above. ``AURA_LLM_ADMISSION_SHARED``.
    admission_shared: bool = False
    #: Concurrent generations one user may hold across all pools (and queue as many more);
    #: 0 disables the quota.
    user_max_concurrent_generations: int = 0
    #: How long a provider is benched after a ``429`` that names no reset (ADR-030 Phase 2).
    #: When the response carries ``Retry-After`` or ``x-ratelimit-reset*``, that wins.
    rate_limit_cooldown_s: float = 30.0
    #: Route interactive turns whose message scores as complex to the ``reasoning`` pool
    #: (aura_core/llm/complexity.py). Off by default, so an existing deployment routes exactly as
    #: before; ADR-033 pairs it with a Claude provider declaring that pool.
    #: AURA_LLM_COMPLEXITY_ROUTING / AURA_LLM_COMPLEXITY_THRESHOLD.
    complexity_routing: bool = False
    complexity_threshold: float = 0.5
    #: Wall-clock budget for all of one interactive turn's generations, fallbacks included
    #: (PP-06, ``llm/deadline.py``). 0 = no budget: each attempt is bounded only by its own
    #: timeout, which is the behaviour before this existed. AURA_LLM_TURN_GENERATION_BUDGET_S.
    turn_generation_budget_s: float = 0.0
    #: The most a stream may run after its first chunk (PP-07). 0 = no total limit; each chunk
    #: is still bounded by the request timeout. AURA_LLM_STREAM_MAX_S.
    stream_max_s: float = 0.0
    #: A person may pin a named model for a chat and, after confirming, send content to it even
    #: though the provider's data ceiling is below the content's classification (chat model picker,
    #: ADR-030 amendment). Content leaves the ceiling the operator set, so this is a consent flag
    #: and is off by default: off, the ceiling is absolute exactly as before. A provider that may
    #: train on prompts is refused either way. AURA_ALLOW_USER_MODEL_OVERRIDE.
    allow_user_model_override: bool = False
    #: Providers that may answer a person's chat when the ordinary ones cannot, in order
    #: (``llm/backups.py``, owner decision 2026-12-24). A hosted one gets plain chats only, never
    #: private content; AURA's own model, wherever it stands in the list, is tried last. The slots
    #: keep their own ``WORKLOADS``/``POOLS``, and a hosted one needs a daily cap (``daily_usd``).
    #: AURA_CHAT_BACKUPS, e.g. ``hosted2,claude1,vps``.
    chat_backups: tuple[str, ...] = ()
    #: What the model picker may offer (``llm/choices.py``, owner decision 2026-12-24). A model that
    #: costs more than either price, in USD per million tokens, is neither listed nor accepted. The
    #: console can change both; these apply until it does. AURA_PICKER_MAX_INPUT_USD_PER_M,
    #: AURA_PICKER_MAX_OUTPUT_USD_PER_M.
    picker_max_input_usd_per_m: float = DEFAULT_PICKER_MAX_INPUT_USD_PER_M
    picker_max_output_usd_per_m: float = DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M
    #: The part of a provider's daily cap that models people picked may use. AURA_PICKER_CAP_SHARE.
    picker_cap_share: float = 0.5
    #: Models of AURA_PICKER_MODELS that could not be set up, and why. The rest of the service runs
    #: without them; the boot log and the console's page name them.
    picker_problems: tuple[tuple[str, str], ...] = ()

    #: Used when nothing is configured, so ``aura_core`` is importable and testable out of the
    #: box. ``validate()`` refuses to let it run in staging/production.
    #: Declares the image modality (ADR-031) because echo is a pure function of its input, images
    #: included: it is what lets the default test suite exercise image turns with no model.
    ECHO_PROVIDER = ProviderConfig(
        # 32K rather than 8K: an orchestrator turn's planner prompt is about 9,000 tokens with the
        # tool catalog of both branches merged (67 tools), and echo must not be the reason a plan
        # is refused with "context_window_too_small". Echo is a test/dev provider only.
        name="echo", kind="echo", model="echo-1", context_window=32768, max_output_tokens=2048,
        modalities=("text", "image"),
    )

    @classmethod
    def from_env(cls) -> "LLMSettings":
        names = _list("LLM_PROVIDERS")
        providers = (
            tuple(ProviderConfig.from_env(n) for n in names) if names else (cls.ECHO_PROVIDER,)
        )
        picker, picker_problems = _picker_models({p.name: p for p in providers})
        policy_raw = (_env("LLM_ROUTING_POLICY", "balanced") or "balanced").lower()
        try:
            policy = RoutingPolicy(policy_raw)
        except ValueError as exc:
            raise ConfigurationError(
                "AURA_LLM_ROUTING_POLICY is not a known policy",
                details={"value": policy_raw, "supported": [p.value for p in RoutingPolicy]},
            ) from exc
        return cls(
            providers=(*providers, *picker),
            picker_problems=picker_problems,
            picker_max_input_usd_per_m=_float(
                "PICKER_MAX_INPUT_USD_PER_M", DEFAULT_PICKER_MAX_INPUT_USD_PER_M, minimum=0.0
            ),
            picker_max_output_usd_per_m=_float(
                "PICKER_MAX_OUTPUT_USD_PER_M", DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M, minimum=0.0
            ),
            picker_cap_share=_float("PICKER_CAP_SHARE", 0.5, minimum=0.0, maximum=1.0),
            default_policy=policy,
            embedding_provider=_env("EMBEDDING_PROVIDER", "local-embeddings") or "local-embeddings",
            embedding_model=_env("EMBEDDING_MODEL", "hash-embed-v1") or "hash-embed-v1",
            embedding_model_revision=_env("EMBEDDING_MODEL_REVISION", "") or "",
            embedding_dimension=_int("EMBEDDING_DIMENSION", 384, minimum=16),
            embedding_batch_size=_int("EMBEDDING_BATCH_SIZE", 64, minimum=1, maximum=1024),
            embedding_query_prefix=_embedding_prefix("QUERY"),
            embedding_document_prefix=_embedding_prefix("DOCUMENT"),
            request_timeout_s=_float("LLM_TIMEOUT_S", 60.0, minimum=1.0),
            max_fallbacks=_int("LLM_MAX_FALLBACKS", 2, minimum=0, maximum=5),
            circuit_failure_threshold=_int("LLM_CIRCUIT_THRESHOLD", 5, minimum=1),
            circuit_open_seconds=_float("LLM_CIRCUIT_OPEN_S", 30.0, minimum=1.0),
            cache_enabled=_bool("LLM_CACHE_ENABLED", True),
            cache_ttl_s=_int("LLM_CACHE_TTL_S", 3600, minimum=1),
            semantic_cache_enabled=_bool("LLM_SEMANTIC_CACHE_ENABLED", True),
            semantic_cache_threshold=_float("LLM_SEMANTIC_CACHE_THRESHOLD", 0.97, minimum=0.5, maximum=1.0),
            max_generations_per_turn=_int("LLM_MAX_GENERATIONS_PER_TURN", 8, minimum=1, maximum=64),
            max_engine_generations_per_turn=_int(
                "LLM_MAX_ENGINE_GENERATIONS_PER_TURN", 32, minimum=0, maximum=512
            ),
            max_cost_per_turn_usd=_float("LLM_MAX_COST_PER_TURN_USD", 5.0, minimum=0.0),
            max_tokens_per_turn=_int("LLM_MAX_TOKENS_PER_TURN", 2_000_000, minimum=0),
            max_prompt_tokens=_int(
                "LLM_MAX_PROMPT_TOKENS", 400, minimum=64, maximum=_MAX_PROMPT_TOKENS_CEILING
            ),
            coding_max_prompt_tokens=_int(
                "LLM_CODING_MAX_PROMPT_TOKENS", 0, minimum=0, maximum=_MAX_PROMPT_TOKENS_CEILING
            ),
            admission_max_queue=_int("LLM_ADMISSION_MAX_QUEUE", -1, minimum=-1),
            admission_queue_timeout_s=_float("LLM_ADMISSION_QUEUE_TIMEOUT_S", 0.0, minimum=0.0),
            # Unset, the gateway's own worker count: Railway runs the image's
            # `--workers ${AURA_WORKERS:-4}` with no compose file to set the division.
            admission_shared=_bool("LLM_ADMISSION_SHARED", False),
            admission_processes=_int(
                "LLM_ADMISSION_PROCESSES", _int("WORKERS", 1, minimum=1), minimum=1, maximum=256
            ),
            user_max_concurrent_generations=_int(
                "LLM_USER_MAX_CONCURRENT_GENERATIONS", 0, minimum=0
            ),
            rate_limit_cooldown_s=_float("LLM_RATE_LIMIT_COOLDOWN_S", 30.0, minimum=1.0),
            complexity_routing=_bool("LLM_COMPLEXITY_ROUTING", False),
            complexity_threshold=_float(
                "LLM_COMPLEXITY_THRESHOLD", 0.5, minimum=0.05, maximum=1.0
            ),
            turn_generation_budget_s=_float("LLM_TURN_GENERATION_BUDGET_S", 0.0, minimum=0.0),
            stream_max_s=_float("LLM_STREAM_MAX_S", 0.0, minimum=0.0),
            allow_user_model_override=_bool("ALLOW_USER_MODEL_OVERRIDE", False),
            chat_backups=_list("CHAT_BACKUPS"),
        )

    @property
    def enabled_providers(self) -> tuple[ProviderConfig, ...]:
        return tuple(p for p in self.providers if p.enabled)


@dataclass(frozen=True, slots=True)
class KnowledgeSettings:
    index_alias: str = "aura_knowledge"
    schema_version: int = 1
    chunk_target_tokens: int = 320
    chunk_overlap_sentences: int = 1
    chunk_max_tokens: int = 512
    retrieval_top_k: int = 2
    retrieval_candidate_k: int = 24
    score_threshold: float = 0.35
    hybrid_enabled: bool = True
    rrf_k: int = 60
    rerank_enabled: bool = True
    #: "heuristic" (default) or "cross_encoder". The cross-encoder scores query/passage pairs
    #: jointly and ranks materially better on vocabulary mismatch, but adds 100-300 ms per
    #: retrieval on CPU -- a real cost on a box also running a 7B generator, which is why the
    #: zero-dependency heuristic remains the default.
    rerank_provider: str = "heuristic"
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    #: Hub commit of the cross-encoder weights (audit FSA-110); empty loads the repo's head.
    rerank_model_revision: str = ""
    mmr_lambda: float = 0.7
    graph_enabled: bool = True
    #: Adds the model-backed extractor after the rule extractor. Off by default: it costs one
    #: generation per ingested document, and its output is only ever a candidate that the graph
    #: pipeline validates like any other (ADR-005, "Knowledge graph").
    graph_llm_extraction: bool = False
    #: The most text one document may hold.
    max_document_bytes: int = 8 * 1024 * 1024
    #: The largest file ``POST /knowledge/documents/upload`` takes (owner decision 2027-01-02). Its
    #: text is bounded apart from it. ``None``: 25 MB, or ``max_document_bytes`` where an operator
    #: set that one, which used to bound both.
    max_file_bytes: int | None = None
    #: Character cap applied when a chunk is *injected into the prompt*. Stored chunks stay at
    #: ``chunk_max_tokens``; this is the citation budget the model actually sees.
    prompt_chunk_max_chars: int = 280

    #: Which of the ten retrieval strategies serves a turn. "simple" is hybrid retrieval with no
    #: extra generations and is the default because it is the only one whose latency is bounded by
    #: retrieval alone -- the expansion and verification strategies each cost at least one local
    #: generation, which on CPU is seconds.
    #:
    #: "adaptive" is the recommended upgrade once an operator has capacity for it: it routes per
    #: query, so simple questions stay on the simple path.
    retrieval_strategy: str = "simple"
    #: Generations a single retrieval may spend. 0 forces every strategy to degrade to plain
    #: retrieval, which is the setting to reach for when the inference host is saturated.
    retrieval_max_generations: int = 2
    #: How many strategies the adaptive router may run in parallel for an ambiguous query.
    retrieval_max_parallel: int = 2
    #: Phase F1. The engine itself is only built when the `tesseract` binary is actually on
    #: PATH -- this flag lets an operator opt out even when it is, e.g. to keep CPU free for the
    #: generator; it can never opt *in* to an engine that was never present.
    ocr_enabled: bool = True
    #: Tesseract languages, ``+``-joined. Arabic and English (decision 16): the image installs
    #: ``tesseract-ocr-ara``; a host without it falls back to the installed subset
    #: (``TesseractOcrEngine._installed_subset``).
    ocr_lang: str = "ara+eng"
    #: Whether chunk text (and a memory's ``subject``) is copied into the vector payload (audit
    #: FSA-018 / CB-22). ``None`` decides by where the vector store runs
    #: (:func:`vector_payload_content_enabled`): on-host stores keep it for speed; an off-host
    #: Qdrant never sees readable content, and retrieval resolves the text from the owner-scoped
    #: document store instead. ``True``/``False`` override the rule.
    vector_payload_content: bool | None = None
    #: SPDX ids the global corpus accepts (owner decision D-001: CC0, CC BY and permissive). A
    #: global source whose licence is not approved against this list is never refreshed.
    allowed_licenses: tuple[str, ...] = DEFAULT_ALLOWED_LICENSES
    #: Where the global (public, licensed) corpus is embedded (ADR-081). ``local`` -- the default
    #: -- embeds it on this host and keeps it in the shared index with users' content, as before.
    #: ``cloud`` writes it to its own Qdrant collection and lets Qdrant Cloud Inference embed it,
    #: so the gateway stops spending CPU on the corpus refresh and stops holding the global BM25
    #: shard in memory. Only public corpus text is ever sent: users' documents, memories and
    #: queries stay on the local embedder (the query vector is still computed here). Opting in
    #: is this setting alone; it is the deployment's explicit agreement to that one exception to
    #: the self-hosting rule, and ``AURA_ALLOW_HOSTED_INFERENCE`` neither implies nor covers it.
    global_corpus_inference: str = "local"
    #: Logical name of the global collection used when ``global_corpus_inference == "cloud"``.
    global_index_name: str = "aura_knowledge_global"
    #: The model Qdrant Cloud Inference embeds the global corpus with. Must be the same model as
    #: the local embedder (validated), because queries keep using the local vector.
    cloud_inference_model: str = "intfloat/multilingual-e5-small"

    @property
    def upload_bytes(self) -> int:
        """The largest file the Library takes."""
        if self.max_file_bytes is not None:
            return self.max_file_bytes
        default = type(self).__dataclass_fields__["max_document_bytes"].default
        return 25 * 1024 * 1024 if self.max_document_bytes == default else self.max_document_bytes

    @classmethod
    def from_env(cls) -> "KnowledgeSettings":
        return cls(
            global_corpus_inference=(_env("GLOBAL_CORPUS_INFERENCE", "local") or "local").strip().lower(),
            global_index_name=_env("KNOWLEDGE_GLOBAL_INDEX_NAME", "aura_knowledge_global")
            or "aura_knowledge_global",
            cloud_inference_model=_env("KNOWLEDGE_CLOUD_INFERENCE_MODEL", "intfloat/multilingual-e5-small")
            or "intfloat/multilingual-e5-small",
            allowed_licenses=_list("KNOWLEDGE_ALLOWED_LICENSES", DEFAULT_ALLOWED_LICENSES),
            vector_payload_content=(
                None if not _env("KNOWLEDGE_VECTOR_PAYLOAD_CONTENT", "")
                else _bool("KNOWLEDGE_VECTOR_PAYLOAD_CONTENT", True)
            ),
            index_alias=_env("KNOWLEDGE_INDEX_ALIAS", "aura_knowledge") or "aura_knowledge",
            schema_version=_int("KNOWLEDGE_SCHEMA_VERSION", 1, minimum=1),
            chunk_target_tokens=_int("KNOWLEDGE_CHUNK_TOKENS", 320, minimum=32, maximum=2048),
            chunk_overlap_sentences=_int("KNOWLEDGE_CHUNK_OVERLAP_SENTENCES", 1, minimum=0, maximum=8),
            chunk_max_tokens=_int("KNOWLEDGE_CHUNK_MAX_TOKENS", 512, minimum=32, maximum=4096),
            retrieval_top_k=_int("KNOWLEDGE_TOP_K", 2, minimum=1, maximum=50),
            retrieval_candidate_k=_int("KNOWLEDGE_CANDIDATE_K", 24, minimum=1, maximum=200),
            score_threshold=_float("KNOWLEDGE_SCORE_THRESHOLD", 0.35, minimum=0.0, maximum=1.0),
            hybrid_enabled=_bool("KNOWLEDGE_HYBRID_ENABLED", True),
            retrieval_strategy=(_env("KNOWLEDGE_RETRIEVAL_STRATEGY", "simple") or "simple").lower(),
            retrieval_max_generations=_int("KNOWLEDGE_RETRIEVAL_MAX_GENERATIONS", 2, minimum=0, maximum=8),
            retrieval_max_parallel=_int("KNOWLEDGE_RETRIEVAL_MAX_PARALLEL", 2, minimum=1, maximum=5),
            rrf_k=_int("KNOWLEDGE_RRF_K", 60, minimum=1),
            rerank_enabled=_bool("KNOWLEDGE_RERANK_ENABLED", True),
            rerank_provider=(_env("KNOWLEDGE_RERANK_PROVIDER", "heuristic") or "heuristic").lower(),
            rerank_model_revision=_env("KNOWLEDGE_RERANK_MODEL_REVISION", "") or "",
            rerank_model=_env("KNOWLEDGE_RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
            or "cross-encoder/ms-marco-MiniLM-L-6-v2",
            mmr_lambda=_float("KNOWLEDGE_MMR_LAMBDA", 0.7, minimum=0.0, maximum=1.0),
            graph_enabled=_bool("KNOWLEDGE_GRAPH_ENABLED", True),
            graph_llm_extraction=_bool("KNOWLEDGE_GRAPH_LLM_EXTRACTION", False),
            max_document_bytes=_int("KNOWLEDGE_MAX_DOC_BYTES", 8 * 1024 * 1024, minimum=1024),
            max_file_bytes=_int("KNOWLEDGE_MAX_FILE_BYTES", 0, minimum=0, maximum=25 * 1024 * 1024) or None,
            prompt_chunk_max_chars=_int("KNOWLEDGE_PROMPT_CHUNK_CHARS", 280, minimum=64, maximum=4000),
            ocr_enabled=_bool("KNOWLEDGE_OCR_ENABLED", True),
            ocr_lang=_env("KNOWLEDGE_OCR_LANG", "ara+eng") or "ara+eng",
        )

    def __post_init__(self) -> None:
        if self.chunk_target_tokens > self.chunk_max_tokens:
            raise ConfigurationError(
                "chunk_target_tokens cannot exceed chunk_max_tokens",
                details={"target": self.chunk_target_tokens, "max": self.chunk_max_tokens},
            )
        if self.retrieval_top_k > self.retrieval_candidate_k:
            raise ConfigurationError(
                "retrieval_top_k cannot exceed retrieval_candidate_k -- reranking would have "
                "nothing to select from",
                details={"top_k": self.retrieval_top_k, "candidate_k": self.retrieval_candidate_k},
            )


@dataclass(frozen=True, slots=True)
class CagSettings:
    """Cache-Augmented Generation prefix (ADR-010).

    Reserves a slice of the 400-token prefill budget for a byte-stable knowledge prefix.
    Does not raise ``max_prompt_tokens``.
    """

    enabled: bool = True
    max_tokens: int = 80
    global_tokens: int = 40
    user_tokens: int = 40
    max_global_docs: int = 2
    max_user_docs: int = 3

    @classmethod
    def from_env(cls) -> "CagSettings":
        return cls(
            enabled=_bool("CAG_ENABLED", True),
            max_tokens=_int("CAG_MAX_TOKENS", 80, minimum=0, maximum=400),
            global_tokens=_int("CAG_GLOBAL_TOKENS", 40, minimum=0, maximum=400),
            user_tokens=_int("CAG_USER_TOKENS", 40, minimum=0, maximum=400),
            max_global_docs=_int("CAG_MAX_GLOBAL_DOCS", 2, minimum=0, maximum=10),
            max_user_docs=_int("CAG_MAX_USER_DOCS", 3, minimum=0, maximum=10),
        )

    def __post_init__(self) -> None:
        if self.global_tokens + self.user_tokens > self.max_tokens and self.max_tokens > 0:
            raise ConfigurationError(
                "cag global_tokens + user_tokens cannot exceed max_tokens",
                details={
                    "global_tokens": self.global_tokens,
                    "user_tokens": self.user_tokens,
                    "max_tokens": self.max_tokens,
                },
            )


@dataclass(frozen=True, slots=True)
class MemorySettings:
    enabled: bool = True
    recall_limit: int = 3
    recall_min_score: float = 0.25
    token_budget: int = 80
    #: Messages kept verbatim in the session after a fold. Must stay below ``prompt_history_messages``.
    episodic_window: int = 4
    #: Fold older messages into the summary once the session holds more than this many. It must not
    #: exceed ``prompt_history_messages``: a message the prompt window no longer shows but no summary
    #: covers yet is invisible to the model (a user asked for a gold price, and eight messages later
    #: the model "had no gold price" -- 2026-12-20). ``from_env`` enforces the ceiling.
    summarise_after_turns: int = 8
    extraction_min_confidence: float = 0.7
    consolidation_enabled: bool = True
    duplicate_threshold: float = 0.94
    max_records_per_user: int = 20_000
    #: Verbatim messages injected into the model. Stored session history is unchanged.
    prompt_history_messages: int = 8
    #: Write a structured session checkpoint (decisions / completed / blockers / next steps) in the
    #: background every N persisted turns of a session (``EpisodicMemory.append``). ``0`` -- the
    #: default -- never does it automatically; ``save_session_checkpoint`` and the checkpoint API
    #: still work on demand. Each one is a model call, so it never runs on the turn's own path.
    auto_checkpoint_every_turns: int = 0
    #: How many finished jobs an Engineer session keeps a short record of (ADR-089): what was asked, the
    #: files changed, the commands run and how they ended. Later messages are shown the newest. ``0`` off.
    work_records: int = 20

    @classmethod
    def from_env(cls) -> "MemorySettings":
        prompt_history = _int("MEMORY_PROMPT_HISTORY_MESSAGES", 8, minimum=0, maximum=64)
        summarise_after = _int("MEMORY_SUMMARISE_AFTER", 8, minimum=2)
        window = _int("MEMORY_EPISODIC_WINDOW", 4, minimum=0, maximum=200)
        if prompt_history > 0:
            # No gap between what the prompt shows and what the summary covers.
            summarise_after = max(2, min(summarise_after, prompt_history))
            window = min(window, max(0, summarise_after - 1))
        return cls(
            enabled=_bool("MEMORY_ENABLED", True),
            recall_limit=_int("MEMORY_RECALL_LIMIT", 3, minimum=1, maximum=100),
            recall_min_score=_float("MEMORY_RECALL_MIN_SCORE", 0.25, minimum=0.0, maximum=1.0),
            token_budget=_int("MEMORY_TOKEN_BUDGET", 80, minimum=0),
            episodic_window=window,
            summarise_after_turns=summarise_after,
            extraction_min_confidence=_float("MEMORY_EXTRACTION_MIN_CONFIDENCE", 0.7, minimum=0.0, maximum=1.0),
            consolidation_enabled=_bool("MEMORY_CONSOLIDATION_ENABLED", True),
            duplicate_threshold=_float("MEMORY_DUPLICATE_THRESHOLD", 0.94, minimum=0.5, maximum=1.0),
            max_records_per_user=_int("MEMORY_MAX_RECORDS_PER_USER", 20_000, minimum=100),
            prompt_history_messages=prompt_history,
            auto_checkpoint_every_turns=_int(
                "MEMORY_AUTO_CHECKPOINT_EVERY_TURNS", 0, minimum=0, maximum=1000
            ),
            work_records=_int("MEMORY_WORK_RECORDS", 20, minimum=0, maximum=100),
        )


@dataclass(frozen=True, slots=True)
class SafetySettings:
    enabled: bool = True
    input_guards_enabled: bool = True
    context_guards_enabled: bool = True
    output_guards_enabled: bool = True
    injection_threshold: float = 0.6
    jailbreak_threshold: float = 0.7
    pii_redact_in_output: bool = True
    pii_redact_in_memory: bool = True
    block_on_secret_leak: bool = True
    max_input_chars: int = 32_000
    groundedness_min: float = 0.4
    #: Redact credential-shaped text (``safety/guards.py::SecretGuard``, redact-only, never block)
    #: from what the model is shown, and from what a session keeps. Three switches because they
    #: change three different things, and all default off -- today's behaviour:
    #:   *context*: retrieved chunks, recalled memories and the loaded session history, in the
    #:   prompt (a key planted in a document does not reach the model);
    #:   *input*: the user's own message (a key they pasted does not reach the model -- which also
    #:   means the model cannot use it, so a user asking the agent to configure that key must
    #:   leave this off);
    #:   *history*: what is written to session history (the stored transcript is redacted).
    redact_secrets_in_context: bool = False
    redact_secrets_in_input: bool = False
    redact_secrets_in_history: bool = False
    #: Questions about AURA itself (``safety/identity.py``): the fixed answers, the facts added for other
    #: wordings, and the check that no sentence credits another company with AURA.
    identity_guard_enabled: bool = True

    @classmethod
    def from_env(cls) -> "SafetySettings":
        return cls(
            enabled=_bool("SAFETY_ENABLED", True),
            input_guards_enabled=_bool("SAFETY_INPUT_GUARDS", True),
            context_guards_enabled=_bool("SAFETY_CONTEXT_GUARDS", True),
            output_guards_enabled=_bool("SAFETY_OUTPUT_GUARDS", True),
            injection_threshold=_float("SAFETY_INJECTION_THRESHOLD", 0.6, minimum=0.0, maximum=1.0),
            jailbreak_threshold=_float("SAFETY_JAILBREAK_THRESHOLD", 0.7, minimum=0.0, maximum=1.0),
            pii_redact_in_output=_bool("SAFETY_PII_REDACT_OUTPUT", True),
            pii_redact_in_memory=_bool("SAFETY_PII_REDACT_MEMORY", True),
            block_on_secret_leak=_bool("SAFETY_BLOCK_ON_SECRET_LEAK", True),
            max_input_chars=_int("SAFETY_MAX_INPUT_CHARS", 32_000, minimum=100),
            groundedness_min=_float("SAFETY_GROUNDEDNESS_MIN", 0.4, minimum=0.0, maximum=1.0),
            redact_secrets_in_context=_bool("SAFETY_REDACT_CONTEXT_SECRETS", False),
            redact_secrets_in_input=_bool("SAFETY_REDACT_INPUT_SECRETS", False),
            redact_secrets_in_history=_bool("SAFETY_REDACT_HISTORY_SECRETS", False),
            identity_guard_enabled=_bool("SAFETY_IDENTITY_GUARD", True),
        )


#: Calendar, money and health have had no screen since Life Hub was hidden (2026-11-17).
DEFAULT_PERSONAL_OS_HIDDEN_KINDS: tuple[str, ...] = ("calendar_event", "finance_record", "health_record")
_PERSONAL_OS_RECORD_KINDS = frozenset({"task", "calendar_event", "finance_record", "health_record"})


def _hidden_record_kinds() -> tuple[str, ...]:
    """``AURA_PERSONAL_OS_HIDDEN_KINDS``: unset keeps the default, ``none`` (or empty) hides
    nothing, and an unknown kind stops start-up rather than silently hiding nothing."""
    raw = _env("PERSONAL_OS_HIDDEN_KINDS")
    if raw is None:
        return DEFAULT_PERSONAL_OS_HIDDEN_KINDS
    kinds = tuple(k.strip().lower() for k in raw.split(",") if k.strip())
    if kinds in ((), ("none",)):
        return ()
    unknown = sorted(set(kinds) - _PERSONAL_OS_RECORD_KINDS)
    if unknown:
        raise ValueError(
            f"AURA_PERSONAL_OS_HIDDEN_KINDS has unknown kinds {unknown}; "
            f"use any of {sorted(_PERSONAL_OS_RECORD_KINDS)} or 'none'"
        )
    return kinds


@dataclass(frozen=True, slots=True)
class ToolSettings:
    enabled: bool = True
    allowlist: tuple[str, ...] = ()
    denylist: tuple[str, ...] = ()
    max_calls_per_turn: int = 6
    default_timeout_s: float = 15.0
    max_parallel: int = 4
    #: Per-user share of ``max_parallel`` (audit problem 8): at most this many of one user's tool
    #: calls run at once in this process; the rest wait, and wait *without* holding a shared slot,
    #: so one user's burst can no longer fill every slot and starve everyone else. ``0`` keeps the
    #: old single shared pool. Unset, staging and production use 2 of the 4 slots (owner decision
    #: R15, 2026-12-10; finding TL-009) and every other environment 0; an explicit
    #: ``AURA_TOOLS_USER_MAX_PARALLEL`` always wins (docs/architecture/061-per-user-tool-concurrency.md).
    #: Must be <= max_parallel.
    user_max_parallel: int = 0
    #: Calls per person per UTC day for a costly tool, ``(("web_search", 50), ("fetch_url", 100))``, from
    #: ``AURA_TOOLS_DAILY_CAPS="web_search=50,fetch_url=100"`` (FR-TL-02, owner decision R15). Empty (the
    #: default) means no cap, so nothing changes until an operator sets one. Counted in the registry for
    #: every caller (interactive, delegated, ``research_topic``), and kept in Postgres when there is one.
    #: The per-plan figures R15 asks for are the owner's to choose and are not set here.
    daily_caps: tuple[tuple[str, int], ...] = ()
    require_confirmation_for_side_effects: bool = True
    #: Directory ``list_files`` / ``read_file`` are confined to (``tools/builtin.py::build_file_tools``).
    #: Empty (the default) registers neither tool: a file tool with no root would be advertised and
    #: then refuse every call. Must be an absolute path that is not ``/``; it is created if missing.
    #: Without ``files_per_user`` it is one directory for every user: any user's turn can list and
    #: read what another user's files sit under it. Staging and production refuse that unless
    #: ``files_shared_acknowledged`` says the directory is meant to be shared (owner decision R14,
    #: 2026-12-10; finding TL-005).
    files_root: str = ""
    #: Give each user their own directory under ``files_root`` (``tools/per_user_workspace.py``)
    #: instead of one directory every user's turn can read. Off by default: turning it on makes
    #: files already sitting in the root invisible to the tools until they are moved into a user's
    #: directory. The production mode (R14).
    files_per_user: bool = False
    #: The operator's explicit statement that a shared ``files_root`` (``files_per_user`` off) is
    #: intended on a staging or production deployment, e.g. a single-user install. Without it such
    #: a deployment refuses to start (R14).
    files_shared_acknowledged: bool = False
    #: Hosts ``fetch_url`` may reach (``build_http_tool``); a host covers its subdomains. ``*`` on
    #: its own means any public https host, and in a turn that has read outside content only the
    #: addresses ``web_search`` returned (ADR-042, amendment 1). Empty (the default) registers no
    #: ``fetch_url``. Private/loopback addresses and the platform's own hosts are refused regardless.
    http_allowed_hosts: tuple[str, ...] = ()
    #: Whether ``get_weather`` (Open-Meteo current conditions, ``build_weather_tool``) is registered.
    #: Off by default so a default install makes no outbound network calls (audit T-06).
    weather_enabled: bool = False
    #: Base URL of an operator-run SearXNG instance (JSON API enabled) that ``web_search`` queries
    #: (``tools/websearch.py``, ADR-042). Empty (the default) registers no ``web_search``. There is
    #: deliberately no hosted-vendor alternative: search is self-hosted like everything else here.
    web_search_url: str = ""
    #: Seconds the search server gets to answer.
    web_search_timeout_s: float = 10.0
    #: Optional SearXNG ``engines`` / ``language`` parameters, passed on verbatim (empty = its defaults).
    web_search_engines: str = ""
    web_search_language: str = ""
    #: Directory ``ocr_image``, ``inspect_spreadsheet``, ``parse_document`` and ``transcribe_audio``
    #: read from is ``files_root`` (the same confinement as ``read_file``); nothing extra to set.
    #: Path to a JSON/YAML file of declarative tool-call rules (``tools/policy_rules.py``, ADR-041):
    #: deny or require confirmation by tool name + argument pattern. Empty (the default) = none.
    #: Validated when the container is built; a bad rule stops start-up with its index.
    policy_file: str = ""
    #: Whether a user may pick the ``autonomous`` review profile (``PUT /api/v3/engineering/policy``)
    #: and have it honoured. Off by default; ``strict`` and ``standard`` need no switch because
    #: neither asks for less than today's behaviour.
    allow_autonomous_profile: bool = False
    #: The review profile a user who never chose one gets: ``standard`` (today's behaviour) or
    #: ``strict`` (an operator who wants every side effect confirmed by default). ``autonomous``
    #: cannot be a default -- it is something a person opts into.
    autonomy_default: str = "standard"
    #: Personal-OS record kinds whose screen the app hides: Copilot is not given the tools that
    #: create them (``tools/personal_os.CREATION_TOOLS_BY_KIND``), so nothing is saved where the
    #: person cannot see it. Listing, updating and deleting stay, and no saved record is touched.
    #: Life Hub (calendar, money, health) was hidden on 2026-11-17; tasks get their screen back
    #: (owner decision F-8, 2026-12-10), so they are not listed. ``AURA_PERSONAL_OS_HIDDEN_KINDS``
    #: is a comma-separated list; ``none`` hides nothing (for when those screens come back).
    personal_os_hidden_kinds: tuple[str, ...] = DEFAULT_PERSONAL_OS_HIDDEN_KINDS

    @classmethod
    def from_env(cls) -> "ToolSettings":
        return cls(
            enabled=_bool("TOOLS_ENABLED", True),
            allowlist=_list("TOOLS_ALLOWLIST"),
            denylist=_list("TOOLS_DENYLIST"),
            max_calls_per_turn=_int("TOOLS_MAX_CALLS_PER_TURN", 6, minimum=0, maximum=50),
            default_timeout_s=_float("TOOLS_DEFAULT_TIMEOUT_S", 15.0, minimum=0.5),
            max_parallel=_int("TOOLS_MAX_PARALLEL", 4, minimum=1, maximum=32),
            user_max_parallel=_int("TOOLS_USER_MAX_PARALLEL", _default_user_max_parallel(),
                                   minimum=0, maximum=32),
            daily_caps=_parse_daily_caps_setting(_env("TOOLS_DAILY_CAPS", "") or ""),
            require_confirmation_for_side_effects=_bool("TOOLS_REQUIRE_CONFIRMATION", True),
            files_root=(_env("TOOLS_FILES_ROOT", "") or "").strip(),
            files_per_user=_bool("TOOLS_FILES_PER_USER", False),
            files_shared_acknowledged=_bool("TOOLS_FILES_SHARED_ACKNOWLEDGED", False),
            http_allowed_hosts=_list("TOOLS_HTTP_ALLOWED_HOSTS"),
            weather_enabled=_bool("TOOLS_WEATHER_ENABLED", False),
            web_search_url=(_env("WEB_SEARCH_URL", "") or "").strip(),
            web_search_timeout_s=_float("WEB_SEARCH_TIMEOUT_S", 10.0, minimum=1.0, maximum=60.0),
            web_search_engines=(_env("WEB_SEARCH_ENGINES", "") or "").strip(),
            web_search_language=(_env("WEB_SEARCH_LANGUAGE", "") or "").strip(),
            policy_file=(_env("TOOL_POLICY_FILE", "") or "").strip(),
            allow_autonomous_profile=_bool("AUTONOMY_ALLOW_AUTONOMOUS", False),
            autonomy_default=(_env("AUTONOMY_DEFAULT", "standard") or "standard").strip().lower(),
            personal_os_hidden_kinds=_hidden_record_kinds(),
        )


@dataclass(frozen=True, slots=True)
class ReasoningSettings:
    default_strategy: str = "direct"
    auto_select: bool = True
    planning_enabled: bool = True
    max_plan_steps: int = 12
    #: The Engineer's total step budget across its replans (``AgentSpec.max_plan_steps``).
    engineer_max_plan_steps: int = 48
    #: The Engineer's per-turn model-call allowance (ADR-066): planning plus one call per file.
    engineer_max_engine_generations: int = 72
    max_replans: int = 2
    self_consistency_samples: int = 3
    tot_breadth: int = 3
    tot_depth: int = 3
    tot_max_nodes: int = 12
    verification_enabled: bool = True
    #: Wall-clock cap on the engineer agent's plan-act-observe-replan loop
    #: (`aura_core/execution/agentic_loop.py`), independent of any single execution
    #: pass's own `deadline_s` -- this bounds the whole multi-iteration turn. At least the
    #: longest host-routed tool (run_command, 605 s) plus the daemon's approval window (330 s,
    #: tools/registry.py HOST_APPROVAL_WINDOW_S), or an approved command is cut off mid-run
    #: (audit FSA-041).
    engineer_loop_deadline_s: float = 960.0
    #: The most tokens one Engineer `generate` step may write for one file (ADR-062), on a provider
    #: that declares it can finish them in time; every other provider gets 700, as the planner does.
    engineer_author_max_tokens: int = 4096
    #: How many `delegate_to_agent` hops a call tree may contain (`aura_core/tools/delegation.py`).
    #: `1` means a delegating persona's own sub-turn cannot itself delegate further -- the default
    #: ceiling, combined with only `orchestrator` holding the tool, caps recursion at exactly one
    #: hop by construction.
    max_delegation_depth: int = 1
    #: Tool-call deadline for a persona whose grant includes `delegate_to_agent`, in place of the
    #: flat 60s every other tool gets (`AIKernel._tool_context`) -- a delegated sub-turn is a full
    #: recursive `kernel.run()`, not a simple API call, and needs room for its own budgets.
    delegation_deadline_s: float = 180.0
    #: Agent-loop intelligence (ADR-039). Stuck detection stops a loop that is already spinning,
    #: so it is on; a threshold of ``0`` disables that one rule. ``identical_calls``: the same
    #: tool + arguments with the same outcome N times; ``same_error``: the same failure in N
    #: consecutive passes; ``no_progress``: N consecutive passes in which no step newly succeeded.
    loop_stuck_detection_enabled: bool = True
    loop_stuck_identical_calls: int = 3
    loop_stuck_same_error: int = 3
    loop_stuck_no_progress: int = 4
    #: Decide retries per failure kind (``execution/recovery.py``) instead of retrying every
    #: failed read-only step. ``backoff_s`` is the first transient delay
    #: (doubling, capped at 8 s).
    loop_recovery_policy_enabled: bool = True
    loop_recovery_backoff_s: float = 0.5
    #: Read test results as a loop input: a failing test run (or a non-zero command exit) makes the
    #: pass "not done" and drives a replan with that reason. A pass whose steps all ran is
    #: complete, as before.
    loop_test_signals_enabled: bool = True
    #: Deterministic plan/outcome/answer critic, applied to the agent loop of a persona that
    #: replans (today: engineer). ``critic_llm_enabled`` adds an advisory model critic on top.
    critic_enabled: bool = True
    critic_llm_enabled: bool = False
    #: Token budget for the engineer persona's run: every generation of the run (planning, file
    #: authoring, the answer; prompt plus completion) plus held tool output (KAN-194; it used to
    #: count planner generations only). ``0`` = unbounded.
    engineer_token_budget: int = 400_000
    #: Fraction of the token budget at which ``context_pressure`` is signalled and older tool
    #: output is compressed, once.
    context_pressure_threshold: float = 0.8
    #: ADR-040. ``delegate_to_agent(background=true)`` plus ``list_agent_tasks`` /
    #: ``get_agent_task`` / ``cancel_agent_task``. Off: none of them is registered and the
    #: ``background`` parameter is not advertised, so delegation is the synchronous one-hop
    #: sub-turn it always was.
    background_delegation_enabled: bool = False
    #: Background tasks one user may have queued or running at once (counted in the shared cache,
    #: so it holds across workers), and the cap on tasks this process runs at once.
    agent_tasks_per_user: int = 3
    agent_tasks_global: int = 16
    #: KAN-193: whether ``agent_tasks_global`` is the whole fleet's cap (atomic leases in the shared
    #: cache) or each process's own. Fleet-wide by default: with 4 workers the per-process reading
    #: lets 64 background sub-turns run outside admission. Set false for the old per-process cap.
    agent_tasks_global_shared: bool = True
    #: How long a finished task's status and result stay readable, and the wall-clock limit on one
    #: background sub-turn.
    agent_task_ttl_s: int = 3600
    agent_task_deadline_s: float = 1080.0
    #: ADR-040. A delegated sub-turn receives a structured, fenced DATA-channel handoff (goal,
    #: decisions, completed, blockers, pending, relevant paths) built from the parent session's
    #: checkpoint, and its result is stored back as a structured outcome. Off: the child sees only
    #: the subtask text, as before.
    structured_handoff_enabled: bool = False
    #: ADR-040. What a ``/chat`` turn that names no ``plan_mode`` (and no ``plan``) does:
    #: ``""`` -- the default -- is today's behaviour, unchanged; ``auto``, ``plan``, ``fast`` or
    #: ``review`` make that mode the deployment default.
    default_plan_mode: str = ""
    #: Whether a question is assessed *before* it is answered for whether it needs external research
    #: (``planning/evidence.py``): freshness, evidence sufficiency, and what the conversation already
    #: holds. One small structured model call per turn that is not obviously self-contained; a strong
    #: web request skips it. Off: web research happens only for keyword requests, as before.
    evidence_assessment_enabled: bool = True
    #: Hard limit on that one call. Past it the turn goes on exactly as if assessment were off.
    evidence_assessment_timeout_s: float = 8.0
    #: A session idle longer than this does not count as evidence for a fact that can change (a price
    #: quoted yesterday is not today's price).
    evidence_conversation_max_age_s: float = 7200.0

    @classmethod
    def from_env(cls) -> "ReasoningSettings":
        return cls(
            default_strategy=(_env("REASONING_DEFAULT_STRATEGY", "direct") or "direct").lower(),
            auto_select=_bool("REASONING_AUTO_SELECT", True),
            planning_enabled=_bool("PLANNING_ENABLED", True),
            max_plan_steps=_int("PLANNING_MAX_STEPS", 12, minimum=1, maximum=64),
            engineer_max_plan_steps=_int("PLANNING_ENGINEER_MAX_STEPS", 48, minimum=1, maximum=64),
            engineer_max_engine_generations=_int("ENGINEER_MAX_ENGINE_GENERATIONS", 72, minimum=0, maximum=512),
            max_replans=_int("PLANNING_MAX_REPLANS", 2, minimum=0, maximum=10),
            self_consistency_samples=_int("REASONING_SELF_CONSISTENCY_SAMPLES", 3, minimum=2, maximum=9),
            tot_breadth=_int("REASONING_TOT_BREADTH", 3, minimum=2, maximum=6),
            tot_depth=_int("REASONING_TOT_DEPTH", 3, minimum=1, maximum=6),
            tot_max_nodes=_int("REASONING_TOT_MAX_NODES", 12, minimum=2, maximum=64),
            verification_enabled=_bool("REASONING_VERIFICATION_ENABLED", True),
            engineer_author_max_tokens=_int("ENGINEER_AUTHOR_MAX_TOKENS", 4096, minimum=700, maximum=16384),
            engineer_loop_deadline_s=_float(
                "REASONING_ENGINEER_LOOP_DEADLINE_S", 960.0, minimum=10.0, maximum=3600.0
            ),
            max_delegation_depth=_int(
                "REASONING_MAX_DELEGATION_DEPTH", 1, minimum=0, maximum=4
            ),
            delegation_deadline_s=_float(
                "REASONING_DELEGATION_DEADLINE_S", 180.0, minimum=10.0, maximum=3600.0
            ),
            loop_stuck_detection_enabled=_bool("LOOP_STUCK_DETECTION_ENABLED", True),
            loop_stuck_identical_calls=_int("LOOP_STUCK_IDENTICAL_CALLS", 3, minimum=0, maximum=50),
            loop_stuck_same_error=_int("LOOP_STUCK_SAME_ERROR", 3, minimum=0, maximum=50),
            loop_stuck_no_progress=_int("LOOP_STUCK_NO_PROGRESS", 4, minimum=0, maximum=50),
            loop_recovery_policy_enabled=_bool("LOOP_RECOVERY_POLICY_ENABLED", True),
            loop_recovery_backoff_s=_float("LOOP_RECOVERY_BACKOFF_S", 0.5, minimum=0.0, maximum=30.0),
            loop_test_signals_enabled=_bool("LOOP_TEST_SIGNALS_ENABLED", True),
            critic_enabled=_bool("CRITIC_ENABLED", True),
            critic_llm_enabled=_bool("CRITIC_LLM_ENABLED", False),
            engineer_token_budget=_int("ENGINEER_TOKEN_BUDGET", 400_000, minimum=0),
            context_pressure_threshold=_float(
                "CONTEXT_PRESSURE_THRESHOLD", 0.8, minimum=0.1, maximum=1.0
            ),
            background_delegation_enabled=_bool("REASONING_BACKGROUND_DELEGATION", False),
            agent_tasks_per_user=_int("REASONING_AGENT_TASKS_PER_USER", 3, minimum=1, maximum=50),
            agent_tasks_global=_int("REASONING_AGENT_TASKS_GLOBAL", 16, minimum=1, maximum=500),
            agent_tasks_global_shared=_bool("REASONING_AGENT_TASKS_GLOBAL_SHARED", True),
            agent_task_ttl_s=_int("REASONING_AGENT_TASK_TTL_S", 3600, minimum=60, maximum=7 * 86400),
            agent_task_deadline_s=_float(
                "REASONING_AGENT_TASK_DEADLINE_S", 1080.0, minimum=10.0, maximum=7200.0
            ),
            structured_handoff_enabled=_bool("REASONING_STRUCTURED_HANDOFF", False),
            default_plan_mode=(_env("REASONING_DEFAULT_PLAN_MODE", "") or "").strip().lower(),
            evidence_assessment_enabled=_bool("REASONING_EVIDENCE_ASSESSMENT", True),
            evidence_assessment_timeout_s=_float(
                "REASONING_EVIDENCE_ASSESSMENT_TIMEOUT_S", 8.0, minimum=1.0, maximum=60.0
            ),
            evidence_conversation_max_age_s=_float(
                "REASONING_EVIDENCE_CONVERSATION_MAX_AGE_S", 7200.0, minimum=60.0, maximum=30 * 86400.0
            ),
        )


@dataclass(frozen=True, slots=True)
class ObservabilitySettings:
    log_level: str = "INFO"
    log_format: str = "json"
    metrics_enabled: bool = True
    metrics_path: str = "/metrics"
    #: ``AURA_PROCESS_HEALTH``: each worker records its memory and the container's, and the next one
    #: reports a worker that died without a clean exit (``observability/process_health.py``). On in
    #: a staging or production environment, off elsewhere (the tests start containers by the dozen).
    process_health: bool = False
    process_health_dir: str = "/tmp/aura-process-health"
    process_health_interval_s: float = 15.0
    process_health_log_every_s: float = 300.0
    tracing_enabled: bool = False
    otlp_endpoint: str = ""
    service_name: str = "aura-core"
    telemetry_persist: bool = True
    trace_content_sampling: float = 0.0  # fraction of turns that persist prompt/output text
    #: Bearer token required to read ``metrics_path``. Empty leaves the path open, which is
    #: correct only where something in front restricts it -- nginx answers `deny all; return 404`
    #: for it on the VPS. On a target where the app is the edge (Railway), set this: a live probe
    #: found /metrics world-readable there, publishing which safety bypasses are on and which
    #: dependencies are down.
    metrics_token: str = ""
    #: Answer a request that sends no ``Authorization`` header with ``401`` and a
    #: ``WWW-Authenticate: Bearer`` challenge instead of the usual ``404``. Off by default: the 404
    #: is deliberate, so an unauthenticated caller learns nothing about the path. Turn it on only for
    #: a scraper that sends credentials after a challenge -- Grafana Cloud's Metrics Endpoint test
    #: sends none up front (live, 2026-11-22), so with 404 it can never pass. A wrong or malformed
    #: credential still gets 404, and the metrics stay unreadable without the token.
    metrics_challenge: bool = False
    #: How often a scrape probes every active provider's health, so provider alerts do not depend
    #: on user traffic or on someone calling readiness. One probe per interval across workers
    #: (shared cache); each costs one health request per provider. ``0`` turns probing off.
    metrics_provider_probe_interval_s: float = 60.0
    #: How often each gateway worker probes every active provider in the background, so
    #: ``/health/ready`` answers from that report instead of calling every provider itself. The
    #: first probe runs at worker startup, which also opens each provider's connection before
    #: traffic arrives. Readiness probes on its own only when the report is older than three
    #: intervals (a stalled refresher). ``0`` restores a live probe on every readiness call.
    #: Measured on Railway (Dec 2026): the live probe took readiness to 2.5-3.0 s after deploys,
    #: past the 3 s synthetic check. Five minutes, not one, because each probe is one health request
    #: per provider per worker against Groq's and Cloudflare's daily limits (owner's choice, Dec 2026).
    readiness_provider_refresh_s: float = 300.0
    #: How long audit events and turn telemetry are kept (audit FSA-016). Both hold personal
    #: data (the audit actor is an email or subject, with a source IP; telemetry names a user's
    #: conversations) and were kept forever. ``0`` keeps rows indefinitely. The daily
    #: ``purge_audit_and_telemetry_task`` applies these; erasure pseudonymises the audit actor
    #: and drops the user's conversations' telemetry regardless of age.
    audit_retention_days: int = 365
    telemetry_retention_days: int = 90
    #: How long an agent run and its steps are kept (DATA-AG-01). Applied by the same nightly
    #: task; ``0`` keeps them. Erasure removes a user's runs at once regardless of age.
    agent_run_retention_days: int = 90
    #: This deployment runs Celery beat and workers (ADR-074). It changes no behaviour here: it is
    #: published as ``aura_background_jobs_expected`` so the background alerts (beat absent, a job
    #: stale) fire only where a plane is supposed to exist. Off until the services are created --
    #: set it in the same change that creates them, or the missing plane stays silent.
    background_jobs_expected: bool = False

    @classmethod
    def from_env(cls) -> "ObservabilitySettings":
        return cls(
            audit_retention_days=_int("AUDIT_RETENTION_DAYS", 365, minimum=0),
            telemetry_retention_days=_int("TELEMETRY_RETENTION_DAYS", 90, minimum=0),
            agent_run_retention_days=_int("AGENT_RUN_RETENTION_DAYS", 90, minimum=0),
            background_jobs_expected=_bool("BACKGROUND_JOBS_EXPECTED", False),
            log_level=(_env("LOG_LEVEL", "INFO") or "INFO").upper(),
            log_format=(_env("LOG_FORMAT", "json") or "json").lower(),
            metrics_enabled=_bool("METRICS_ENABLED", True),
            metrics_path=_env("METRICS_PATH", "/metrics") or "/metrics",
            process_health=_bool("PROCESS_HEALTH", _production_like_environment()),
            process_health_dir=_env("PROCESS_HEALTH_DIR", "/tmp/aura-process-health") or "/tmp/aura-process-health",
            process_health_interval_s=_float("PROCESS_HEALTH_INTERVAL_S", 15.0, minimum=1.0, maximum=600.0),
            process_health_log_every_s=_float("PROCESS_HEALTH_LOG_EVERY_S", 300.0, minimum=15.0, maximum=3600.0),
            tracing_enabled=_bool("TRACING_ENABLED", False),
            otlp_endpoint=_env("OTLP_ENDPOINT", "") or "",
            service_name=_env("SERVICE_NAME", "aura-core") or "aura-core",
            telemetry_persist=_bool("TELEMETRY_PERSIST", True),
            trace_content_sampling=_float("TRACE_CONTENT_SAMPLING", 0.0, minimum=0.0, maximum=1.0),
            metrics_token=(_env("METRICS_TOKEN", "") or "").strip(),
            metrics_challenge=_bool("METRICS_CHALLENGE", False),
            metrics_provider_probe_interval_s=_float("METRICS_PROVIDER_PROBE_INTERVAL_S", 60.0, minimum=0.0),
            readiness_provider_refresh_s=_float(
                "READINESS_PROVIDER_REFRESH_S", 300.0, minimum=0.0, maximum=3600.0
            ),
        )


@dataclass(frozen=True, slots=True)
class SecuritySettings:
    require_auth: bool = True
    allow_mock_auth: bool = False
    allow_mock_attestation: bool = False
    admin_roles: tuple[str, ...] = ("Admin", "SuperAdmin")
    #: Roles granted the "engineer_agent" capability -- the gate on both the `engineer` persona
    #: (aura_core/agents/registry.py) and every tool in tools/coding.py (sandboxed
    #: filesystem/command/git, GitHub read+write). Empty by default: unlike `admin_roles`, there
    #: is no safe default role here, since this persona can run shell commands and push
    #: commits/PRs (risk_ceiling=SYSTEM) -- granting it is a deliberate per-deployment decision,
    #: not a side effect of upgrading, matching how AURA_SANDBOX_ENABLED/AURA_GITHUB_ENABLED
    #: default off for the same reason.
    engineer_agent_roles: tuple[str, ...] = ()
    #: SaaS P1-E: the Engineer agent for customers whose workspace plan includes it, on their own
    #: computer through a paired desktop app (ADR-011, "Customers"). Off by default; startup
    #: refuses it beside anything a customer must never reach (``AuraSettings.validate``).
    engineer_for_customers: bool = False
    #: Roles granted the "project_data" capability -- the gate on every agent and tool compiled
    #: from a deployed Project Blueprint (Track AP7): reading the connected organisation's own
    #: system. Empty by default for the same reason as `engineer_agent_roles`: which staff may
    #: query that system through AURA is a per-deployment decision.
    project_data_roles: tuple[str, ...] = ()
    #: Roles granted the "ops_read" capability -- the gate on the operator read tools
    #: (query_telemetry, check_platform_health, list_workflow_runs), which read the operator's own
    #: logs, metrics and CI with the operator's tokens and so see every tenant's data (TL-001).
    #: Staff only, and deliberately separate from `engineer_agent_roles`: granting a role the
    #: Engineer never grants it the operator's telemetry (owner decisions D-2, F-1, 2026-12-10).
    #: Startup refuses "User" here (``AuraSettings.validate``).
    ops_read_roles: tuple[str, ...] = ("SuperAdmin", "Developer")
    #: Send the response header floor from the application itself. On by default: the nginx
    #: template is not in the path on every deploy target, and a Railway probe found the gateway
    #: serving no HSTS, XCTO, XFO, Referrer-Policy or Permissions-Policy at all. nginx strips the
    #: app's copies with proxy_hide_header so the VPS still sees exactly one of each.
    security_headers_enabled: bool = True
    #: Content-Security-Policy, if the app should send one. Empty by default and left to the
    #: edge: this origin also fronts the operator console and Grafana, whose policies are far
    #: looser than the API's `default-src 'none'`, so one blanket value would either break them
    #: or be meaningless.
    content_security_policy: str = ""
    rate_limit_enabled: bool = True
    rate_limit_per_user_per_minute: int = 60
    rate_limit_per_ip_per_minute: int = 120
    llm_cost_weight: int = 10
    daily_cost_cap_usd: float = 0.0  # 0 disables
    audit_enabled: bool = True
    trusted_proxy_count: int = 1
    model_allowlist: tuple[str, ...] = ()
    #: `Idempotency-Key` (roadmap P1.4): how long a completed key replays its response, and how
    #: long an in-progress claim holds before a retry may assume its holder died and re-run.
    idempotency_ttl_hours: int = 24
    idempotency_lease_s: int = 900

    @classmethod
    def from_env(cls) -> "SecuritySettings":
        return cls(
            require_auth=_bool("REQUIRE_AUTH", True),
            allow_mock_auth=_bool("ALLOW_MOCK_AUTH", False),
            allow_mock_attestation=_bool_aliased("ALLOW_MOCK_ATTESTATION", False),
            admin_roles=_list("ADMIN_ROLES", ("Admin", "SuperAdmin")),
            engineer_agent_roles=_list("ENGINEER_AGENT_ROLES", ()),
            engineer_for_customers=_bool("ENGINEER_FOR_CUSTOMERS", False),
            project_data_roles=_list("PROJECT_DATA_ROLES", ()),
            ops_read_roles=_list("OPS_READ_ROLES", ("SuperAdmin", "Developer")),
            security_headers_enabled=_bool("SECURITY_HEADERS_ENABLED", True),
            content_security_policy=(_env("CONTENT_SECURITY_POLICY", "") or "").strip(),
            rate_limit_enabled=_bool("RATE_LIMIT_ENABLED", True),
            rate_limit_per_user_per_minute=_int("RATE_LIMIT_USER_PER_MIN", 60, minimum=1),
            rate_limit_per_ip_per_minute=_int("RATE_LIMIT_IP_PER_MIN", 120, minimum=1),
            llm_cost_weight=_int("RATE_LIMIT_LLM_COST", 10, minimum=1),
            daily_cost_cap_usd=_float("DAILY_COST_CAP_USD", 0.0, minimum=0.0),
            audit_enabled=_bool("AUDIT_ENABLED", True),
            trusted_proxy_count=_int("TRUSTED_PROXY_COUNT", 1, minimum=0, maximum=5),
            model_allowlist=_list("MODEL_ALLOWLIST"),
            idempotency_ttl_hours=_int("IDEMPOTENCY_TTL_HOURS", 24, minimum=1, maximum=24 * 30),
            idempotency_lease_s=_int("IDEMPOTENCY_LEASE_S", 900, minimum=30, maximum=86_400),
        )


def _vector_store_is_on_host(url: str) -> bool:
    """Whether a vector-store URL points at this deployment's own network: empty (in-memory), a
    loopback or private address, a bare Docker service name, or a ``.internal``/``.local`` name.
    A dotted public hostname (Qdrant Cloud, any SaaS) is off-host."""
    import ipaddress
    from urllib.parse import urlsplit

    if not url:
        return True
    host = (urlsplit(url if "//" in url else f"//{url}").hostname or "").lower()
    if not host or host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if "." not in host:
        return True
    return host.endswith((".internal", ".local", ".localdomain"))


def vector_payload_content_enabled(knowledge: "KnowledgeSettings", infrastructure: "InfrastructureSettings") -> bool:
    """The recorded decision per target (audit FSA-018): readable content travels into vector
    payloads only when the vector store is on-host, unless the operator says otherwise."""
    if knowledge.vector_payload_content is not None:
        return bool(knowledge.vector_payload_content)
    if infrastructure.vector_backend != "qdrant":
        return True
    return _vector_store_is_on_host(infrastructure.qdrant_url)


GLOBAL_CORPUS_INFERENCE_MODES = ("local", "cloud")


def _model_key(model: str) -> str:
    """``intfloat/multilingual-e5-small`` and ``multilingual-e5-small`` name the same weights."""
    return (model or "").strip().lower().rsplit("/", 1)[-1]


def global_corpus_inference_problems(
    knowledge: "KnowledgeSettings", infrastructure: "InfrastructureSettings", llm: "LLMSettings",
) -> list[str]:
    """Why ``AURA_GLOBAL_CORPUS_INFERENCE`` cannot take effect as configured (ADR-081).

    ``cloud`` needs a Qdrant Cloud cluster (Cloud Inference exists nowhere else), and the local
    embedder must be the hosted model with the same dimension: queries are still embedded on
    this host and compared against vectors Qdrant made, so two different models would give
    scores that mean nothing -- a failure that looks like poor relevance, not like an error.
    """
    mode = knowledge.global_corpus_inference
    if mode not in GLOBAL_CORPUS_INFERENCE_MODES:
        return [f"AURA_GLOBAL_CORPUS_INFERENCE must be one of {GLOBAL_CORPUS_INFERENCE_MODES}, not {mode!r}"]
    if mode == "local":
        return []
    problems: list[str] = []
    if infrastructure.vector_backend != "qdrant" or not infrastructure.qdrant_url:
        problems.append("AURA_GLOBAL_CORPUS_INFERENCE=cloud requires AURA_VECTOR_BACKEND=qdrant and AURA_QDRANT_URL")
    elif _vector_store_is_on_host(infrastructure.qdrant_url):
        problems.append(
            "AURA_GLOBAL_CORPUS_INFERENCE=cloud requires a Qdrant Cloud cluster; AURA_QDRANT_URL is on this host"
        )
    if _model_key(llm.embedding_model) != _model_key(knowledge.cloud_inference_model):
        problems.append(
            f"AURA_GLOBAL_CORPUS_INFERENCE=cloud requires AURA_EMBEDDING_MODEL to be "
            f"{knowledge.cloud_inference_model!r} (queries are embedded locally), not {llm.embedding_model!r}"
        )
    if llm.embedding_dimension != CLOUD_INFERENCE_DIMENSIONS.get(_model_key(knowledge.cloud_inference_model)):
        problems.append(
            f"AURA_GLOBAL_CORPUS_INFERENCE=cloud: {knowledge.cloud_inference_model!r} is not a supported "
            f"hosted model with dimension {llm.embedding_dimension}"
        )
    return problems


#: Dense models Qdrant Cloud Inference hosts, by :func:`_model_key`, with their dimension.
CLOUD_INFERENCE_DIMENSIONS: dict[str, int] = {
    "multilingual-e5-small": 384,
    "all-minilm-l6-v2": 384,
    "mxbai-embed-large-v1": 1024,
}


@dataclass(frozen=True, slots=True)
class InfrastructureSettings:
    """Connection strings. Empty means "use the in-memory adapter".

    In-memory adapters are correct for local development and tests, and *refused* in production
    (see :meth:`AuraSettings.validate`) -- an in-memory vector store in production silently
    loses every document on restart.
    """

    database_url: str = ""
    redis_url: str = ""
    #: Redis for auth and rate-limit state (KAN-232): the dedicated ``noeviction`` instance. Empty =
    #: share ``redis_url`` (the cache), which evicts under memory pressure.
    auth_redis_url: str = ""
    qdrant_url: str = ""
    qdrant_api_key_env: str = "AURA_QDRANT_API_KEY"
    vector_backend: str = "memory"  # memory | qdrant
    document_backend: str = "memory"  # memory | postgres
    memory_backend: str = "memory"  # memory | postgres
    cache_backend: str = "memory"  # memory | redis
    #: The gateway's uvicorn worker count (``AURA_WORKERS``; the image's CMD exports the value it
    #: passes to ``--workers``). Only used to refuse an in-memory cache shared by several processes.
    workers: int = 1
    #: Relay desktop host-agent calls between gateway workers over Redis
    #: (``adapters/host_agent_relay.py``). On whenever ``redis_url`` is set; ``False`` is the
    #: kill switch back to single-process behaviour (only the worker holding a daemon's socket
    #: can reach it).
    host_agent_relay: bool = True
    #: The one asyncpg pool every aura_core store in a process shares (``PostgresPool``), and
    #: the legacy SQLAlchemy engine beside it (``infrastructure/db/base.py``). Per *process*:
    #: every uvicorn worker and every Celery prefork child holds its own, so a deployment's
    #: connection budget is ``processes x postgres_connections_per_process`` and must fit under
    #: Postgres's ``max_connections`` with headroom (audit FSA-073;
    #: tests/unit/test_postgres_connection_budget.py computes it for both compose files).
    postgres_pool_min_size: int = 2
    postgres_pool_max_size: int = 10
    #: A statement that runs longer than this is cancelled and its connection returned; without
    #: it a hung query held a pooled connection forever.
    postgres_command_timeout_s: float = 60.0
    #: Idle pooled connections are closed after this long, so a burst does not pin its peak.
    postgres_max_inactive_connection_lifetime_s: float = 300.0
    legacy_db_pool_size: int = 5
    legacy_db_max_overflow: int = 10

    @classmethod
    def from_env(cls) -> "InfrastructureSettings":
        pool_min = _int("POSTGRES_POOL_MIN_SIZE", 2, minimum=0)
        pool_max = _int("POSTGRES_POOL_MAX_SIZE", 10, minimum=1)
        if pool_min > pool_max:
            raise ConfigurationError(
                "AURA_POSTGRES_POOL_MIN_SIZE must not exceed AURA_POSTGRES_POOL_MAX_SIZE",
                details={"min": pool_min, "max": pool_max},
            )
        return cls(
            database_url=_env("DATABASE_URL", "") or "",
            redis_url=_env("REDIS_URL", "") or "",
            auth_redis_url=_env("AUTH_REDIS_URL", "") or "",
            qdrant_url=_env("QDRANT_URL", "") or "",
            qdrant_api_key_env=_env("QDRANT_API_KEY_ENV", "AURA_QDRANT_API_KEY") or "AURA_QDRANT_API_KEY",
            vector_backend=(_env("VECTOR_BACKEND", "memory") or "memory").lower(),
            document_backend=(_env("DOCUMENT_BACKEND", "memory") or "memory").lower(),
            memory_backend=(_env("MEMORY_BACKEND", "memory") or "memory").lower(),
            cache_backend=(_env("CACHE_BACKEND", "memory") or "memory").lower(),
            workers=_int("WORKERS", 1, minimum=1, maximum=256),
            host_agent_relay=_bool("HOST_AGENT_RELAY", True),
            postgres_pool_min_size=pool_min,
            postgres_pool_max_size=pool_max,
            postgres_command_timeout_s=_float("POSTGRES_COMMAND_TIMEOUT_S", 60.0, minimum=1.0),
            postgres_max_inactive_connection_lifetime_s=_float(
                "POSTGRES_MAX_INACTIVE_CONNECTION_LIFETIME_S", 300.0, minimum=0.0
            ),
            legacy_db_pool_size=_int("LEGACY_DB_POOL_SIZE", 5, minimum=0),
            legacy_db_max_overflow=_int("LEGACY_DB_MAX_OVERFLOW", 10, minimum=0),
        )

    @property
    def postgres_connections_per_process(self) -> int:
        """The most Postgres connections one process can hold with every pool full."""
        return self.postgres_pool_max_size + self.legacy_db_pool_size + self.legacy_db_max_overflow

    @property
    def qdrant_api_key(self) -> str:
        return os.environ.get(self.qdrant_api_key_env, "")

    @property
    def host_agent_relay_secret(self) -> str:
        """The key the host-agent relay signs with: the deployment's JWT secret, read at call
        time (it is hydrated from a secret file after settings load, as ``services/jwt_auth``
        notes). Every gateway worker must share it already, or a token one worker minted would
        not verify on another."""
        return os.environ.get("AURA_JWT_SECRET") or os.environ.get("JWT_SECRET") or ""


@dataclass(frozen=True, slots=True)
class LearningSettings:
    """The nightly refresh and the fine-tune recommendation loop (ADR-008)."""

    refresh_enabled: bool = True
    refresh_cron: str = "0 2 * * *"
    refresh_max_documents: int = 5000
    promote_requires_gates: bool = True
    gate_max_recall_drop: float = 0.02
    gate_max_error_rate: float = 0.05
    gate_max_quarantine_rate: float = 0.10
    gate_max_count_delta: float = 0.40
    #: The most a source's updated documents may shrink in total before the whole source is held
    #: back (the content gate, run before anything is written). Catches a source that started
    #: returning a short error page.
    gate_max_shrink: float = 0.40
    index_retention_days: int = 7
    #: Hourly job that turns production telemetry into per-model metric series and checks them for drift
    #: (ADR-052). Off by default; it only measures and never starts an evaluation or a retrain.
    model_monitor_enabled: bool = False
    model_monitor_cron: str = "15 * * * *"
    model_monitor_window_hours: int = 24
    model_monitor_min_turns: int = 20
    finetune_min_examples: int = 500
    #: How many people must have written the examples. Read from ``LEARNING_FINETUNE_MIN_USERS``, named
    #: when the examples were people's rated chats; they no longer are.
    finetune_min_distinct_authors: int = 2
    finetune_auto_launch: bool = False  # never true; see validate()
    #: Where digest-addressed ChatML datasets are written (volume in production).
    dataset_dir: str = "/var/lib/aura/datasets"
    #: Registry model_id used for LoRA artefacts (Ollama tag prefix aura-ft:vN).
    finetune_model_id: str = "aura-ft"
    #: Allow LocalLoraTrainer on CPU — still limited to a small-model allowlist.
    finetune_allow_cpu: bool = False
    #: Hugging Face repo ids (prefix match with a trailing ``*``). LocalLoraTrainer loads
    #: transformers checkpoints, so Ollama tags (``name:tag``) can never match a trainable base;
    #: they used to be listed here. 3B-class bases are deliberately absent: fp32 LoRA on a 3B
    #: model does not fit worker-training's 4G memory limit, and CPU speed makes it moot.
    finetune_cpu_base_allowlist: tuple[str, ...] = (
        "HuggingFaceTB/SmolLM2-135M*",
        "Qwen/Qwen2.5-0.5B*",
        "hf-internal-testing/tiny-random-*",
    )
    #: Soft estimate shown in the recommendation packet (hours on CPU).
    finetune_estimated_cpu_hours: float | None = None
    #: Max substring-coverage drop vs base before canary is blocked.
    finetune_canary_max_coverage_drop: float = 0.05
    #: ADR-040. After an Engineer turn, derive candidate lessons (decisions, corrected errors,
    #: conventions) and store them as ``auto_lesson`` memories in the engineer scope's *pending*
    #: partition. Nothing reaches recall until the owner approves it. Off by default.
    auto_lessons_enabled: bool = False
    #: ADR-047 (row 60). With ``auto_lessons_enabled``, ask a *local* model to write the lessons
    #: (strict JSON, validated) instead of only extracting them by keyword; any failure falls back
    #: to the keyword extractor, and lessons still wait in the owner's review queue. Off by default.
    auto_lessons_model_enabled: bool = False
    #: The environment variable holding OpenAlex's API key (free at openalex.org). OpenAlex has
    #: asked for a key on every call since February 2026; without one an OpenAlex source fails
    #: with a note saying so. Like ``GitHubSettings.token_env``, only the variable's *name* is a
    #: field, so ``as_dict()`` cannot reach the key; :attr:`openalex_api_key` reads it.
    openalex_api_key_env: str = "AURA_LEARNING_OPENALEX_API_KEY"
    #: A web address or mailbox the operators of the APIs AURA reads can reach about its reads.
    #: Goes in the User-Agent where the API asks for one (Wikimedia); empty means AURA's website.
    source_contact: str = ""

    @property
    def openalex_api_key(self) -> str:
        return (os.environ.get(self.openalex_api_key_env, "") or "").strip()

    @classmethod
    def from_env(cls) -> "LearningSettings":
        cpu_hours_raw = _env("LEARNING_FINETUNE_CPU_HOURS", "")
        cpu_hours = float(cpu_hours_raw) if cpu_hours_raw else None
        return cls(
            refresh_enabled=_bool("LEARNING_REFRESH_ENABLED", True),
            refresh_cron=_env("LEARNING_REFRESH_CRON", "0 2 * * *") or "0 2 * * *",
            refresh_max_documents=_int("LEARNING_REFRESH_MAX_DOCS", 5000, minimum=1),
            source_contact=(_env("LEARNING_SOURCE_CONTACT", "") or "").strip(),
            promote_requires_gates=_bool("LEARNING_PROMOTE_REQUIRES_GATES", True),
            gate_max_recall_drop=_float("LEARNING_GATE_RECALL_DROP", 0.02, minimum=0.0, maximum=1.0),
            gate_max_error_rate=_float("LEARNING_GATE_ERROR_RATE", 0.05, minimum=0.0, maximum=1.0),
            gate_max_quarantine_rate=_float("LEARNING_GATE_QUARANTINE_RATE", 0.10, minimum=0.0, maximum=1.0),
            gate_max_count_delta=_float("LEARNING_GATE_COUNT_DELTA", 0.40, minimum=0.0, maximum=10.0),
            gate_max_shrink=_float("LEARNING_GATE_SHRINK", 0.40, minimum=0.0, maximum=1.0),
            index_retention_days=_int("LEARNING_INDEX_RETENTION_DAYS", 7, minimum=0),
            model_monitor_enabled=_bool("MODEL_MONITOR_ENABLED", False),
            model_monitor_cron=_env("MODEL_MONITOR_CRON", "15 * * * *") or "15 * * * *",
            model_monitor_window_hours=_int("MODEL_MONITOR_WINDOW_HOURS", 24, minimum=1, maximum=24 * 14),
            model_monitor_min_turns=_int("MODEL_MONITOR_MIN_TURNS", 20, minimum=1),
            finetune_min_examples=_int("LEARNING_FINETUNE_MIN_EXAMPLES", 500, minimum=1),
            finetune_min_distinct_authors=_int("LEARNING_FINETUNE_MIN_USERS", 2, minimum=1),
            finetune_auto_launch=_bool("LEARNING_FINETUNE_AUTO_LAUNCH", False),
            dataset_dir=_env("LEARNING_DATASET_DIR", "/var/lib/aura/datasets")
            or "/var/lib/aura/datasets",
            finetune_model_id=_env("LEARNING_FINETUNE_MODEL_ID", "aura-ft") or "aura-ft",
            finetune_allow_cpu=_bool("LEARNING_FINETUNE_ALLOW_CPU", False),
            finetune_cpu_base_allowlist=tuple(
                _list("LEARNING_FINETUNE_CPU_BASES")
                or (
                    "HuggingFaceTB/SmolLM2-135M*",
                    "Qwen/Qwen2.5-0.5B*",
                    "hf-internal-testing/tiny-random-*",
                )
            ),
            finetune_estimated_cpu_hours=cpu_hours,
            finetune_canary_max_coverage_drop=_float(
                "LEARNING_FINETUNE_CANARY_MAX_COVERAGE_DROP", 0.05, minimum=0.0, maximum=1.0
            ),
            auto_lessons_enabled=_bool("AUTO_LESSONS_ENABLED", False),
            auto_lessons_model_enabled=_bool("AUTO_LESSONS_MODEL", False),
        )


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """One configured MCP server. ``transport='stdio'`` launches ``command``/``args`` as a
    subprocess and speaks MCP over its stdin/stdout; ``transport='sse'`` connects to ``url``."""

    name: str
    transport: str = "stdio"
    command: str = ""
    args: tuple[str, ...] = ()
    url: str = ""
    #: Seconds the connect + ``initialize`` handshake may take. A server that starts but never
    #: answers is abandoned after this, so it cannot hold up startup discovery or other servers.
    connect_timeout_s: float = 30.0
    #: Seconds one ``list_tools`` / ``call_tool`` may take. On expiry the call fails and the
    #: connection is dropped (its state is unknown), so queued calls fail too and the next call
    #: reconnects instead of waiting behind a hung one.
    call_timeout_s: float = 120.0

    def __post_init__(self) -> None:
        if not self.name:
            raise ConfigurationError("an MCP server entry must declare a name")
        for label, value in (
            ("connect_timeout_s", self.connect_timeout_s),
            ("call_timeout_s", self.call_timeout_s),
        ):
            if not (0 < value < float("inf")):
                raise ConfigurationError(
                    f"MCP server {self.name!r} {label} must be a positive number of seconds",
                    details={"value": value},
                )
        if self.transport not in {"stdio", "sse"}:
            raise ConfigurationError(
                f"MCP server {self.name!r} has unknown transport {self.transport!r}",
                details={"supported": ["stdio", "sse"]},
            )
        if self.transport == "stdio" and not self.command:
            raise ConfigurationError(f"MCP server {self.name!r} (stdio) must declare a command")
        if self.transport == "sse" and not self.url:
            raise ConfigurationError(f"MCP server {self.name!r} (sse) must declare a url")


_MCP_NAME_OK = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_")


def _sanitize_mcp_server_name(value: str) -> str:
    lowered = value.strip().lower()
    return "".join(c if c in _MCP_NAME_OK else "_" for c in lowered) or "tool"


def _check_mcp_server_collisions(servers: Sequence[McpServerConfig]) -> None:
    seen: dict[str, str] = {}
    for server in servers:
        key = _sanitize_mcp_server_name(server.name)
        prior = seen.get(key)
        if prior is not None:
            raise ConfigurationError(
                f"MCP server {server.name!r} collides with {prior!r} (both sanitise to {key!r})",
                details={"server": server.name, "collides_with": prior, "sanitised": key},
            )
        seen[key] = server.name


def _parse_mcp_servers(raw: str) -> tuple[McpServerConfig, ...]:
    if not raw.strip():
        return ()
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigurationError(
            "AURA_MCP_SERVERS_JSON must be valid JSON", details={"value": raw}
        ) from exc
    if not isinstance(items, list):
        raise ConfigurationError("AURA_MCP_SERVERS_JSON must be a JSON array of server objects")
    servers = []
    for item in items:
        if not isinstance(item, Mapping):
            raise ConfigurationError("each AURA_MCP_SERVERS_JSON entry must be a JSON object")
        timeouts: dict[str, float] = {}
        for key in ("connect_timeout_s", "call_timeout_s"):
            if key in item:
                try:
                    timeouts[key] = float(item[key])
                except (TypeError, ValueError) as exc:
                    raise ConfigurationError(
                        f"MCP server {item.get('name', '')!r} {key} must be a number of seconds",
                        details={"value": item[key]},
                    ) from exc
        servers.append(
            McpServerConfig(
                name=str(item.get("name", "")),
                transport=str(item.get("transport", "stdio")),
                command=str(item.get("command", "")),
                args=tuple(str(a) for a in item.get("args", [])),
                url=str(item.get("url", "")),
                **timeouts,
            )
        )
    _check_mcp_server_collisions(servers)
    return tuple(servers)


def _parse_probe_seeds(raw: str) -> Mapping[str, str]:
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigurationError("AURA_ADAPTATION_GATE_PROBE_SEEDS must be valid JSON") from exc
    if not isinstance(parsed, Mapping) or not all(
        isinstance(k, str) and isinstance(v, str) and 0 < len(v) <= 200 for k, v in parsed.items()
    ):
        raise ConfigurationError(
            'AURA_ADAPTATION_GATE_PROBE_SEEDS must be a JSON object of short strings, e.g. {"q": "heptane"}'
        )
    return dict(parsed)


@dataclass(frozen=True, slots=True)
class AdaptationSettings:
    """Track AP: the Adaptive Intelligence Layer (``docs/roadmaps/AURA_ADAPTIVE_PLATFORM_ROADMAP.md``).

    Off by default. With it off the container builds no connector registry and every
    ``/api/v3/admin/connectors`` route answers 503 -- the routes stay mounted so the route-auth
    suite keeps covering them. Turning it on also needs ``AURA_SECRETS_ENCRYPTION_KEY`` before any
    credentialed connector can be registered: the vault never falls back to plaintext.
    """

    enabled: bool = False
    #: The evaluation gate (AP8): ``enforce`` (a version that fails a gating suite stays
    #: ``proposed``) or ``advisory`` (it runs and is recorded on the version and its approval
    #: request, but does not block). AP7's ungated bypass is gone: every evaluation runs the gate.
    gate_mode: str = "enforce"
    #: The share of a gating suite's cases that must actually run (the rest had no reachable
    #: replica or no value to call with) for the suite to count.
    gate_min_coverage: float = 0.8
    #: Values for required parameters a generated tool cannot get from a SQL replica (an HTTP
    #: tool's ``q``): ``{"q": "heptane"}``. The gate calls such a tool with the seed, then reuses
    #: identifiers found in what it returned (``document_id`` ...) to call the tools that need
    #: one. Operator-chosen search terms, not record ids, so they survive a re-ingest.
    gate_probe_seeds: Mapping[str, str] = field(default_factory=dict)
    #: Seconds the previous version's generated tools stay registered after a swap, so a turn
    #: that resolved them just before the swap can still finish.
    tool_grace_s: float = 300.0
    #: How often each gateway worker reconciles with the store's active blueprint pointer.
    sync_s: float = 15.0
    #: The optional labeling model (AP4, ADR-026). Off: twins keep humanised identifiers.
    labeler_enabled: bool = False
    labeler_batch_size: int = 8
    labeler_timeout_s: float = 180.0
    #: Directory under which ``files`` connectors may read CSV/JSON exports (AP10). Each connector's
    #: endpoint is a sub-directory of it; empty disables the ``files`` kind entirely, so no path on
    #: this host is readable through a connector unless an operator chose this root.
    files_root: str = ""
    #: Directory under which ``git`` connectors may read repository checkouts (AP10), on the same
    #: terms: each connector's endpoint is a sub-directory; empty disables the ``git`` kind.
    git_root: str = ""
    #: Seconds between scheduled drift checks (tier 4): a snapshot, compared with the twin the live
    #: blueprint was compiled from. 0 turns the schedule off; a check can still be started by hand.
    drift_interval_s: float = 0.0
    #: A running background job whose heartbeat is older than this reads back as interrupted.
    job_stale_s: float = 300.0
    #: The company the unscoped admin routes (``/api/v3/admin/connectors`` ...) act on. Empty: the
    #: only company there is, else the legacy project ``p0`` (ADR-019 amended).
    default_company: str = ""

    @classmethod
    def from_env(cls) -> "AdaptationSettings":
        return cls(
            enabled=_bool("ADAPTATION_ENABLED", False),
            gate_mode=_choice("ADAPTATION_GATE_MODE", "enforce", ("enforce", "advisory")),
            gate_min_coverage=_float("ADAPTATION_GATE_MIN_COVERAGE", 0.8, minimum=0.0, maximum=1.0),
            gate_probe_seeds=_parse_probe_seeds(_env("ADAPTATION_GATE_PROBE_SEEDS", "") or ""),
            tool_grace_s=max(0.0, _float("ADAPTATION_TOOL_GRACE_S", 300.0)),
            sync_s=max(1.0, _float("ADAPTATION_SYNC_S", 15.0)),
            labeler_enabled=_bool("ADAPTATION_LABELER_ENABLED", False),
            labeler_batch_size=max(1, min(64, _int("ADAPTATION_LABELER_BATCH_SIZE", 8))),
            labeler_timeout_s=max(5.0, _float("ADAPTATION_LABELER_TIMEOUT_S", 180.0)),
            files_root=(_env("ADAPTATION_FILES_ROOT", "") or "").strip(),
            git_root=(_env("ADAPTATION_GIT_ROOT", "") or "").strip(),
            drift_interval_s=_drift_interval(_float("ADAPTATION_DRIFT_INTERVAL_S", 0.0)),
            job_stale_s=max(60.0, _float("ADAPTATION_JOB_STALE_S", 300.0)),
            default_company=(_env("ADAPTATION_DEFAULT_COMPANY", "") or "").strip().lower(),
        )


@dataclass(frozen=True, slots=True)
class CompanyAskSettings:
    """Questions asked from a company's own apps (ADR-097). They need a service key issued for that
    company, so with no such key nothing here is reachable."""

    #: Questions one person may ask in a day, and everyone in the company together.
    person_daily: int = 20
    company_daily: int = 100
    #: Longest one answer may take before the question is given up and not counted.
    answer_timeout_s: float = 90.0
    #: The zone the day starts in, and what "today" means in a question.
    timezone: str = "Africa/Cairo"
    #: The first day of "this week".
    week_start: str = "saturday"

    def __post_init__(self) -> None:
        if self.week_start not in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
            raise ConfigurationError("AURA_COMPANY_ASK_WEEK_START is not a day of the week",
                                     details={"value": self.week_start})
        try:
            ZoneInfo(self.timezone)
        except (ValueError, OSError, KeyError) as exc:  # ZoneInfoNotFoundError is a KeyError
            raise ConfigurationError("AURA_COMPANY_ASK_TIMEZONE is not a known time zone",
                                     details={"value": self.timezone}) from exc

    @classmethod
    def from_env(cls) -> "CompanyAskSettings":
        return cls(
            person_daily=_int("COMPANY_ASK_PERSON_DAILY", 20, minimum=0, maximum=10_000),
            company_daily=_int("COMPANY_ASK_COMPANY_DAILY", 100, minimum=0, maximum=100_000),
            answer_timeout_s=_float("COMPANY_ASK_TIMEOUT_S", 90.0, minimum=10.0, maximum=300.0),
            timezone=(_env("COMPANY_ASK_TIMEZONE", "") or "").strip() or "Africa/Cairo",
            week_start=(_env("COMPANY_ASK_WEEK_START", "") or "").strip().lower() or "saturday",
        )


def _drift_interval(value: float) -> float:
    """0 (off), or at least 15 minutes: each check reads every connector's catalog."""
    if value <= 0:
        return 0.0
    return max(900.0, value)


@dataclass(frozen=True, slots=True)
class McpSettings:
    """Model Context Protocol client configuration.

    Every discovered tool is bridged into the tool registry at ``CONFIDENTIAL`` sensitivity,
    ``side_effecting=True`` (so it always requires confirmation) and gated behind the
    ``engineer_agent`` capability, *unless* its fully qualified name (``mcp_{server}_{tool}``)
    appears in ``safe_tools`` -- see ``tools/coding.py::build_mcp_bridge_tools``. An MCP server an
    operator has not reviewed is therefore inert by default, not merely opt-in.
    """

    enabled: bool = False
    servers: tuple[McpServerConfig, ...] = ()
    safe_tools: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_mcp_server_collisions(self.servers)

    @classmethod
    def from_env(cls) -> "McpSettings":
        return cls(
            enabled=_bool("MCP_ENABLED", False),
            servers=_parse_mcp_servers(_env("MCP_SERVERS_JSON", "") or ""),
            safe_tools=_list("MCP_SAFE_TOOLS"),
        )


@dataclass(frozen=True, slots=True)
class OpenToolsSettings:
    """Which of the ``tools/open`` code-analysis tool groups the registry exposes (ADR-036).

    ``analysis_enabled`` -- pure analysis over text the caller supplies (AST, complexity, security
    patterns, licences, SQL linting, ...). No I/O, no capability: on by default.

    ``exec_enabled`` -- ``generate_and_run_tests`` and ``analyze_test_quality`` run project code
    (pytest, coverage, mutation) inside the configured ``SandboxRunner`` (server-side Docker or
    cloud sandbox, or the caller's paired desktop -- never in the gateway process). They need the
    ``engineer_agent`` capability, a confirmation on every call, and a reachable sandbox or paired
    desktop -- off by default (GAP-066).

    ``desktop_ops_enabled`` -- ``docker_build``/``docker_compose``/``profile_python``, which run on
    the user's own paired desktop through ``aura_hostd``. Registered whenever a host-agent
    registry exists; a user without a paired desktop gets a clear refusal, not a gateway-side run.
    """

    analysis_enabled: bool = True
    exec_enabled: bool = False
    desktop_ops_enabled: bool = True
    #: ADR-044: the fourteen pure tools of ``tools/open_pure.py`` (same risk profile as ``analysis_enabled``).
    pure_enabled: bool = True

    @classmethod
    def from_env(cls) -> "OpenToolsSettings":
        return cls(
            analysis_enabled=_bool("ANALYSIS_TOOLS_ENABLED", True),
            exec_enabled=_bool("OPEN_EXEC_TOOLS_ENABLED", False),
            desktop_ops_enabled=_bool("DESKTOP_OPS_TOOLS_ENABLED", True),
            pure_enabled=_bool("OPEN_PURE_TOOLS_ENABLED", True),
        )


@dataclass(frozen=True, slots=True)
class GeneratedDocumentsSettings:
    """Limits on one person's library of documents the agent wrote (ADR-074, section 4).

    The defaults are the figures the owner approved on 2026-12-10: 10 MB per document, 100
    documents and 200 MB in total per person. The figures are the plaintext size of the PDFs.
    Over any of them a create is refused with ``generated_document_quota`` and nothing is stored.
    """

    max_document_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES
    max_documents: int = DEFAULT_MAX_DOCUMENTS
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES

    @classmethod
    def from_env(cls) -> "GeneratedDocumentsSettings":
        return cls(
            max_document_bytes=_int("GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES", DEFAULT_MAX_DOCUMENT_BYTES,
                                    minimum=1_000, maximum=100_000_000),
            max_documents=_int("GENERATED_DOCUMENTS_MAX_DOCUMENTS", DEFAULT_MAX_DOCUMENTS,
                               minimum=1, maximum=10_000),
            max_total_bytes=_int("GENERATED_DOCUMENTS_MAX_TOTAL_BYTES", DEFAULT_MAX_TOTAL_BYTES,
                                 minimum=1_000, maximum=10_000_000_000),
        )

    def limits(self) -> DocumentLimits:
        return DocumentLimits(
            max_document_bytes=self.max_document_bytes, max_documents=self.max_documents,
            max_total_bytes=self.max_total_bytes,
        )


@dataclass(frozen=True, slots=True)
class PdfSettings:
    """The ``create_pdf`` tool (ADR-074): what one render may cost.

    ``enabled`` is a kill switch; with it off the tool is never registered. The three figures bound a
    render so no input, however hostile, holds a worker: the Markdown length is checked before any
    work is done, the page count while pages are added, and the time at every block.
    """

    enabled: bool = True
    max_content_chars: int = 200_000
    max_pages: int = 100
    render_timeout_s: float = 45.0

    @classmethod
    def from_env(cls) -> "PdfSettings":
        return cls(
            enabled=_bool("PDF_TOOL_ENABLED", True),
            max_content_chars=_int("PDF_MAX_CONTENT_CHARS", 200_000, minimum=1_000, maximum=2_000_000),
            max_pages=_int("PDF_MAX_PAGES", 100, minimum=1, maximum=500),
            render_timeout_s=_float("PDF_RENDER_TIMEOUT_S", 45.0, minimum=5.0, maximum=120.0),
        )


@dataclass(frozen=True, slots=True)
class ExtractionSettings:
    """The ``extract_structured`` tool (ADR-038): typed fields from user-supplied text, through
    Cloudflare's ``clairic``.

    ``enabled`` is ``AURA_ALLOW_EXTRACTION_INFERENCE`` and it is the only switch. Text leaves our
    infrastructure when it is on, so it is a consent flag as much as a feature flag: neither
    ``AURA_ALLOW_HOSTED_INFERENCE`` nor ``AURA_ALLOW_CLAUDE_INFERENCE`` implies it. Off by default,
    and off means the adapter is never built and the tool is never registered.

    There is no endpoint setting and no model setting. The host and the model are fixed in
    ``config/external_inference.py``, so no configuration value can redirect the credential.

    ``api_key_env`` names the variable holding the Cloudflare token. The secret is a property, never
    a dataclass field, so :meth:`AuraSettings.as_dict` cannot reach it (the same rule as
    :class:`ProviderConfig` and :class:`GitHubSettings`).

    ``daily_call_cap`` is per *process*: the count is not shared between gateway workers, so the
    effective cap is this times the worker count. It exists so one busy day of extraction cannot
    spend the Workers AI allowance the ``hosted3`` chat slot also draws on.
    """

    enabled: bool = False
    account_id: str = ""
    api_key_env: str = ""
    min_confidence: float = 0.5
    max_chars: int = 20_000
    timeout_s: float = 30.0
    daily_call_cap: int = 100

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""

    @classmethod
    def from_env(cls) -> "ExtractionSettings":
        return cls(
            enabled=_bool("ALLOW_EXTRACTION_INFERENCE", False),
            account_id=(_env("EXTRACT_CLOUDFLARE_ACCOUNT_ID", "") or "").strip(),
            api_key_env=(_env("EXTRACT_API_KEY_ENV", "") or "").strip(),
            min_confidence=_float("EXTRACT_MIN_CONFIDENCE", 0.5, minimum=0.0, maximum=1.0),
            max_chars=_int("EXTRACT_MAX_CHARS", 20_000, minimum=100, maximum=100_000),
            timeout_s=_float("EXTRACT_TIMEOUT_S", 30.0, minimum=1.0, maximum=300.0),
            daily_call_cap=_int("EXTRACT_DAILY_CALL_CAP", 100, minimum=1, maximum=100_000),
        )

    def problems(self) -> list[str]:
        """What stops this from running, as ``validate()`` messages.

        The threshold is checked whether or not the tool is on, and with a comparison that a NaN
        fails (``_float`` lets ``nan`` through its own range check). Everything else is checked only
        when the tool is on, so a deployment that never enables it is never blocked by it.
        """
        found: list[str] = []
        if not 0.0 <= self.min_confidence <= 1.0:
            found.append("extraction.min_confidence (AURA_EXTRACT_MIN_CONFIDENCE) must be between 0 and 1")
        if not self.enabled:
            return found
        if not is_cloudflare_account_id(self.account_id):
            found.append(
                "AURA_ALLOW_EXTRACTION_INFERENCE needs AURA_EXTRACT_CLOUDFLARE_ACCOUNT_ID: the "
                "32-character hexadecimal Cloudflare account id"
            )
        if not self.api_key_env:
            found.append(
                "AURA_ALLOW_EXTRACTION_INFERENCE needs AURA_EXTRACT_API_KEY_ENV: the name of the "
                "variable that holds the Cloudflare token (the token itself is never configured here)"
            )
        elif not self.api_key.strip():
            found.append(f"{self.api_key_env}, named by AURA_EXTRACT_API_KEY_ENV, is unset or empty")
        return found


@dataclass(frozen=True, slots=True)
class GeneratedMediaSettings:
    """Files, charts, images and videos a chat turn makes (ADR-084).

    ``files_enabled`` turns on ``make_file`` and ``make_chart`` (built-in renderers, no outside
    service). ``render_mode`` is ``inline`` (render in the process that runs the turn, one at a time)
    or ``queue`` (send each render to the Celery queue ``render``, served by the ``aura-render``
    worker; only once that service exists). ``sandbox_enabled`` turns on ``make_files_with_code`` and
    ``make_video``, which also need a working sandbox and a plan that includes them.

    Images are :class:`ImageGenerationSettings`, a separate consent flag, because the prompt leaves
    our infrastructure.
    """

    files_enabled: bool = True
    render_mode: str = "inline"
    render_timeout_s: float = 60.0
    sandbox_enabled: bool = False
    #: The longest a made video may run, and the most files one code run may hand back.
    max_video_seconds: int = 30
    max_code_files: int = 8
    sandbox_timeout_s: float = 300.0
    #: How many expired files the purge task deletes per run.
    purge_batch: int = 500

    @classmethod
    def from_env(cls) -> "GeneratedMediaSettings":
        mode = (_env("GENERATED_MEDIA_RENDER_MODE", "inline") or "inline").strip().lower()
        return cls(
            files_enabled=_bool("GENERATED_MEDIA_FILES_ENABLED", True),
            render_mode=mode,
            render_timeout_s=_float("GENERATED_MEDIA_RENDER_TIMEOUT_S", 60.0, minimum=5.0, maximum=600.0),
            sandbox_enabled=_bool("GENERATED_MEDIA_SANDBOX_ENABLED", False),
            max_video_seconds=_int("GENERATED_MEDIA_MAX_VIDEO_SECONDS", 30, minimum=1, maximum=120),
            max_code_files=_int("GENERATED_MEDIA_MAX_CODE_FILES", 8, minimum=1, maximum=32),
            sandbox_timeout_s=_float("GENERATED_MEDIA_SANDBOX_TIMEOUT_S", 300.0, minimum=10.0, maximum=900.0),
            purge_batch=_int("GENERATED_MEDIA_PURGE_BATCH", 500, minimum=1, maximum=10_000),
        )

    def problems(self) -> list[str]:
        if self.render_mode not in {"inline", "queue"}:
            return ["AURA_GENERATED_MEDIA_RENDER_MODE must be inline or queue"]
        return []


@dataclass(frozen=True, slots=True)
class ImageGenerationSettings:
    """The ``create_image`` tool (ADR-084): FLUX.1 schnell on Cloudflare Workers AI, with Llama Guard
    checking each prompt first.

    ``enabled`` is ``AURA_ALLOW_IMAGE_INFERENCE``, the only switch: the prompt leaves our
    infrastructure when it is on, so it is a consent flag. Off by default; off means the adapter is
    never built and the tool is never registered. The host and both models are fixed in
    ``config/external_inference.py``; there is no endpoint or model setting. ``api_key_env`` names the
    variable that holds the token; the secret is never a field (same rule as
    :class:`ExtractionSettings`). ``daily_image_cap`` is per process, a ceiling on spend whatever the
    plans allow.
    """

    enabled: bool = False
    account_id: str = ""
    api_key_env: str = ""
    timeout_s: float = 60.0
    daily_image_cap: int = 2000
    steps: int = 4

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""

    @classmethod
    def from_env(cls) -> "ImageGenerationSettings":
        return cls(
            enabled=_bool("ALLOW_IMAGE_INFERENCE", False),
            account_id=(_env("IMAGE_CLOUDFLARE_ACCOUNT_ID", "") or "").strip(),
            api_key_env=(_env("IMAGE_API_KEY_ENV", "") or "").strip(),
            timeout_s=_float("IMAGE_TIMEOUT_S", 60.0, minimum=5.0, maximum=300.0),
            daily_image_cap=_int("IMAGE_DAILY_CAP", 2000, minimum=1, maximum=1_000_000),
            steps=_int("IMAGE_STEPS", 4, minimum=1, maximum=8),
        )

    def problems(self) -> list[str]:
        if not self.enabled:
            return []
        found: list[str] = []
        if not is_cloudflare_account_id(self.account_id):
            found.append(
                "AURA_ALLOW_IMAGE_INFERENCE needs AURA_IMAGE_CLOUDFLARE_ACCOUNT_ID: the 32-character "
                "hexadecimal Cloudflare account id"
            )
        if not self.api_key_env:
            found.append(
                "AURA_ALLOW_IMAGE_INFERENCE needs AURA_IMAGE_API_KEY_ENV: the name of the variable that "
                "holds the Cloudflare token (the token itself is never configured here)"
            )
        elif not self.api_key.strip():
            found.append(f"{self.api_key_env}, named by AURA_IMAGE_API_KEY_ENV, is unset or empty")
        return found


@dataclass(frozen=True, slots=True)
class AdvisorySettings:
    """The local copy of public vulnerability advisories (OSV) that ``scan_code_security`` reads.

    The scan itself never touches the network. This switch lets a *scheduled job* download advisories
    for the listed ecosystems into the database, from one fixed host (``storage.googleapis.com``;
    ``domain/advisories.FEED_HOST``, not configurable). Off by default: an operator who wants the
    dependency scan to know about CVEs turns it on, and the job's worker needs outbound HTTPS to that
    host.

    ``max_age_days`` -- a copy older than this is reported as stale in every scan, so an expired
    download is never mistaken for a clean result.
    """

    sync_enabled: bool = False
    ecosystems: tuple[str, ...] = ("pypi", "npm")
    sync_cron: str = "30 3 * * *"
    include_malware: bool = False
    max_age_days: int = 3
    archive_max_mb: int = 400

    @classmethod
    def from_env(cls) -> "AdvisorySettings":
        ecosystems = tuple(e.lower() for e in _list("OSV_ECOSYSTEMS", ("pypi", "npm")))
        unknown = [e for e in ecosystems if e not in ("pypi", "npm")]
        if unknown:
            raise ConfigurationError(
                "AURA_OSV_ECOSYSTEMS accepts only pypi and npm", details={"value": unknown})
        return cls(
            sync_enabled=_bool("OSV_SYNC_ENABLED", False),
            ecosystems=ecosystems or ("pypi", "npm"),
            sync_cron=_env("OSV_SYNC_CRON", "30 3 * * *") or "30 3 * * *",
            include_malware=_bool("OSV_INCLUDE_MALWARE", False),
            max_age_days=_int("OSV_MAX_AGE_DAYS", 3, minimum=1, maximum=365),
            archive_max_mb=_int("OSV_ARCHIVE_MAX_MB", 400, minimum=10, maximum=4096),
        )


@dataclass(frozen=True, slots=True)
class PushSettings:
    """Push notifications to a person's phone (ADR-060). Off by default.

    Devices can always register; nothing is *sent* until push is on and the server has a Firebase
    service account: a file named by ``fcm_credentials_file``, or the JSON in one of
    ``CREDENTIALS_ENVS``. The second is the variable sign-in already uses, so a deployment that can
    sign people in needs only the switch. The key itself is never a field here: it is read from the
    environment when it is needed (``credentials_info``). ``include_detail`` adds the held
    action's one-line headline to the notification, which then shows on a lock screen: off by
    default, so the default message is generic.

    ``task_reminders`` (``AURA_TASK_REMINDERS_ENABLED``) is the switch for the look for due task
    reminders (ADR-091). It is on by default and costs one small indexed read every 30 seconds.
    """

    enabled: bool = False
    fcm_credentials_file: str = ""
    include_detail: bool = False
    task_reminders: bool = True

    #: Where the service-account JSON may be, the push-only name first.
    CREDENTIALS_ENVS: ClassVar[tuple[str, ...]] = ("AURA_PUSH_FCM_CREDENTIALS_JSON", "FIREBASE_CREDENTIALS_JSON")

    @property
    def credentials_env(self) -> str:
        """The variable that holds the service-account JSON, or empty when none is set."""
        return next((name for name in self.CREDENTIALS_ENVS if (os.environ.get(name) or "").strip()), "")

    @property
    def credentials_info(self) -> dict | None:
        """The service account from the environment, or ``None`` when it is unset or not one. Never
        logged or shown."""
        try:
            info = json.loads(os.environ.get(self.credentials_env, "") if self.credentials_env else "")
        except ValueError:
            return None
        if not isinstance(info, dict) or info.get("type") != "service_account":
            return None
        return info if all(info.get(k) for k in ("project_id", "client_email", "private_key")) else None

    @classmethod
    def from_env(cls) -> "PushSettings":
        return cls(
            enabled=_bool("PUSH_ENABLED", False),
            fcm_credentials_file=_env("PUSH_FCM_CREDENTIALS_FILE", "") or "",
            include_detail=_bool("PUSH_INCLUDE_DETAIL", False),
            task_reminders=_bool("TASK_REMINDERS_ENABLED", True),
        )


@dataclass(frozen=True, slots=True)
class SkillSettings:
    """Prompt-to-skill matching (ADR-076).

    ``match`` is how a turn picks a skill: ``model`` (a short model call over a word-match
    shortlist, the default), ``words`` (word overlap only, no call) or ``off``. ``sources`` are the
    GitHub folders searched when nothing matches, as ``owner/repo`` or ``owner/repo/path``; empty
    (the default) means no online search. What is found there waits for the person's approval and is
    stored as text only.
    """

    match: str = "model"
    match_timeout_s: float = 6.0
    sources: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "SkillSettings":
        d = cls()
        return cls(
            match=_choice("SKILL_MATCH", d.match, ("model", "words", "off")),
            match_timeout_s=_float("SKILL_MATCH_TIMEOUT_S", d.match_timeout_s, minimum=0.5, maximum=60.0),
            sources=_list("SKILL_SOURCES"),
        )


@dataclass(frozen=True, slots=True)
class AgentRoutingSettings:
    """Automatic agent routing and team turns (ADR-079), for a turn that asks for ``agent="auto"``.

    ``mode`` is how the lead is chosen: ``model`` (one short model call that may also name up to
    ``max_agents - 1`` helpers, the default), ``words`` (a keyword score, lead only, no call) or
    ``off`` (the orchestrator answers every ``"auto"`` turn). ``helper_deadline_s`` bounds each
    helper turn; one that runs past it is left out and the lead answers without it.
    """

    mode: str = "model"
    timeout_s: float = 6.0
    max_agents: int = 3
    helper_deadline_s: float = 120.0

    @classmethod
    def from_env(cls) -> "AgentRoutingSettings":
        d = cls()
        return cls(
            mode=_choice("AGENT_ROUTING", d.mode, ("model", "words", "off")),
            timeout_s=_float("AGENT_ROUTING_TIMEOUT_S", d.timeout_s, minimum=0.5, maximum=60.0),
            max_agents=_int("AGENT_ROUTING_MAX_AGENTS", d.max_agents, minimum=1, maximum=3),
            helper_deadline_s=_float(
                "AGENT_ROUTING_HELPER_DEADLINE_S", d.helper_deadline_s, minimum=5.0, maximum=600.0
            ),
        )


@dataclass(frozen=True, slots=True)
class CloudSessionSettings:
    """Cloud sessions (ADR-072): a server-side record bound to one GitHub repository. Off by default.

    Off, every ``/api/v3/cloud/*`` route answers 404 as if it did not exist. Turning it on here only
    exposes the record routes; who may use them (Engineer entitlement, consent, GitHub) is a separate
    per-request gate that ships with the customer-access work package.
    """

    enabled: bool = False

    @classmethod
    def from_env(cls) -> "CloudSessionSettings":
        return cls(enabled=_bool("CLOUD_SESSIONS_ENABLED", False))


@dataclass(frozen=True, slots=True)
class CloudCloneSettings:
    """Clone and push limits for cloud sessions (ADR-072 WP-10). They apply only to a turn bound to a
    cloud session, so they change nothing while ``AURA_CLOUD_SESSIONS_ENABLED`` is off. Sizes in MiB."""

    max_repo_mb: int = 500
    max_files: int = 200_000
    max_clone_s: float = 600.0
    depth: int = 50
    max_push_mb: int = 100

    @classmethod
    def from_env(cls) -> "CloudCloneSettings":
        d = cls()
        return cls(
            max_repo_mb=_int("CLOUD_CLONE_MAX_REPO_MB", d.max_repo_mb, minimum=1),
            max_files=_int("CLOUD_CLONE_MAX_FILES", d.max_files, minimum=1),
            max_clone_s=float(_int("CLOUD_CLONE_MAX_SECONDS", int(d.max_clone_s), minimum=1)),
            depth=_int("CLOUD_CLONE_DEPTH", d.depth, minimum=1),
            max_push_mb=_int("CLOUD_CLONE_MAX_PUSH_MB", d.max_push_mb, minimum=1),
        )


@dataclass(frozen=True, slots=True)
class CloudRetentionSettings:
    """The 30-day purge of cloud sessions (ADR-072 decision 4, WP-07).

    **A purge that deletes data ships doing nothing destructive.** It deletes only when
    ``enabled`` is true *and* ``dry_run`` is false; with either left at its default the job only
    reports what it would delete. Both must be changed on purpose, after reading a dry run's
    output. This switches the scheduled job only: deleting a session yourself and account erasure
    always remove the session's records, whatever these say.
    """

    enabled: bool = False
    dry_run: bool = True
    retention_days: int = 30
    #: Sessions handled per pass; a backlog drains over several passes (``more`` says so).
    batch_limit: int = 200

    @property
    def deletes(self) -> bool:
        return self.enabled and not self.dry_run

    @classmethod
    def from_env(cls) -> "CloudRetentionSettings":
        return cls(
            enabled=_bool("CLOUD_RETENTION_ENABLED", False),
            dry_run=_bool("CLOUD_RETENTION_DRY_RUN", True),
            retention_days=_int("CLOUD_RETENTION_DAYS", 30, minimum=1, maximum=365),
            batch_limit=_int("CLOUD_RETENTION_BATCH_LIMIT", 200, minimum=1, maximum=5000),
        )


#: Roles that may be named in AURA_OPS_READ_ROLES: the people who run AURA (owner decision D-2).
#: Mirrors ``services.rbac`` from Developer up, which aura_core may not import.
OPS_READ_STAFF_ROLES = frozenset({"Developer", "Admin", "SuperAdmin"})


@dataclass(frozen=True, slots=True)
class OpsSettings:
    """What the operations tools (ADR-049) may reach. Everything is empty by default, and an empty
    setting means the tool that needs it is not registered.

    ``platform_origins`` -- the platform's own https origins ``check_platform_health`` may probe
    (``/health/live|version|ready`` only; the tool takes no URL).
    ``loki_url`` / ``prometheus_url`` / ``tempo_url`` -- the operator's telemetry HTTP APIs, read by
    ``query_telemetry``; ``telemetry_token_env`` names the environment variable holding a bearer
    token for them (the token itself is never a setting).
    ``deploy_workflows`` -- workflow files ``deploy_release`` / ``rollback_release`` may dispatch
    (``file.yml`` or ``file.yml:sha_input``), only on ``deploy_refs`` and only in the deployment's
    default GitHub repository.
    """

    platform_origins: tuple[str, ...] = ()
    loki_url: str = ""
    prometheus_url: str = ""
    tempo_url: str = ""
    telemetry_token_env: str = ""
    deploy_workflows: tuple[str, ...] = ()
    deploy_refs: tuple[str, ...] = ("main",)
    #: Railway (``source=railway``): the service whose deployments and logs are read, and the name of the
    #: environment variable holding a read token.
    railway_project_id: str = ""
    railway_service_id: str = ""
    railway_environment_id: str = ""
    railway_token_env: str = ""

    @property
    def reads_operator_telemetry(self) -> bool:
        """Whether ``query_telemetry`` is registered: any telemetry endpoint, or Railway's ids.

        It reads the operator's own stack with the operator's token, so what it returns is every
        tenant's logs and metrics -- exactly what a customer's Engineer must not be handed."""
        return bool(
            self.loki_url or self.prometheus_url or self.tempo_url
            or any((self.railway_project_id, self.railway_service_id, self.railway_environment_id))
        )

    @classmethod
    def from_env(cls) -> "OpsSettings":
        # One literal variable name per field, so the control center can list each setting's variable.
        settings = cls(
            platform_origins=_list("OPS_PLATFORM_ORIGINS", ()),
            loki_url=_env("OPS_LOKI_URL", "") or "",
            prometheus_url=_env("OPS_PROMETHEUS_URL", "") or "",
            tempo_url=_env("OPS_TEMPO_URL", "") or "",
            telemetry_token_env=_env("OPS_TELEMETRY_TOKEN_ENV", "") or "",
            deploy_workflows=_list("OPS_DEPLOY_WORKFLOWS", ()),
            deploy_refs=_list("OPS_DEPLOY_REFS", ("main",)),
            railway_project_id=_env("OPS_RAILWAY_PROJECT_ID", "") or "",
            railway_service_id=_env("OPS_RAILWAY_SERVICE_ID", "") or "",
            railway_environment_id=_env("OPS_RAILWAY_ENVIRONMENT_ID", "") or "",
            railway_token_env=_env("OPS_RAILWAY_TOKEN_ENV", "") or "",
        )
        settings._validate()
        return settings

    def _validate(self) -> None:
        import re
        from urllib.parse import urlsplit

        for origin in self.platform_origins:
            parts = urlsplit(origin)
            if (parts.scheme != "https" or not parts.hostname or parts.path.strip("/") or parts.username
                    or parts.query or parts.fragment):
                raise ConfigurationError("AURA_OPS_PLATFORM_ORIGINS entries must be bare https origins",
                                         details={"value": origin})
        for key, value in (("LOKI", self.loki_url), ("PROMETHEUS", self.prometheus_url), ("TEMPO", self.tempo_url)):
            if value and urlsplit(value).scheme not in ("http", "https"):
                raise ConfigurationError(f"AURA_OPS_{key}_URL must be an http(s) URL", details={"value": value})
        for entry in self.deploy_workflows:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.ya?ml(:[A-Za-z_][A-Za-z0-9_-]{0,40})?", entry):
                raise ConfigurationError("AURA_OPS_DEPLOY_WORKFLOWS entries are 'file.yml' or 'file.yml:input'",
                                         details={"value": entry})
        ids = (self.railway_project_id, self.railway_service_id, self.railway_environment_id)
        if any(ids) and not all(re.fullmatch(r"[0-9a-fA-F-]{36}", v) for v in ids):
            raise ConfigurationError(
                "AURA_OPS_RAILWAY_PROJECT_ID / _SERVICE_ID / _ENVIRONMENT_ID must all be set, as UUIDs")


@dataclass(frozen=True, slots=True)
class GitHubSettings:
    """GitHub access for the engineer agent's read/write tools -- two independent paths.

    ``token_env`` (the original path) names the environment variable holding one
    deployment-wide PAT rather than storing the token itself, matching
    :class:`ProviderConfig.api_key_env` -- the secret is a property, never a dataclass field, so
    it cannot be reached by :meth:`AuraSettings.as_dict`'s introspection. Every user of the
    deployment shares this one token.

    ``oauth_*`` (per-user GitHub App OAuth, ``api/v2/github_integration.py``) lets each user
    connect their own GitHub account instead, so tool calls run against exactly the repos *that
    user* granted during installation. ``oauth_client_secret_env`` follows the same
    name-the-env-var-not-the-value pattern as ``token_env``. The two paths are not mutually
    exclusive to configure, but :func:`Container._build_github_client_resolver` prefers
    ``oauth_enabled`` when both are set, since a per-user grant is strictly narrower than a
    shared deployment-wide one.

    ``allowed_repos`` is defence in depth for *either* path: even a repo-scoped credential should
    only ever be used against the repos an operator explicitly named, not merely whatever the
    model's arguments claim.
    """

    enabled: bool = False
    token_env: str = "AURA_GITHUB_TOKEN"
    default_owner: str = ""
    default_repo: str = ""
    allowed_repos: tuple[str, ...] = ()

    oauth_enabled: bool = False
    oauth_client_id: str = ""
    oauth_client_secret_env: str = "AURA_GITHUB_OAUTH_CLIENT_SECRET"
    #: Where GitHub redirects after a user authorizes the app, e.g.
    #: ``https://api.example.com/api/v3/integrations/github/callback``. Must exactly match the
    #: callback URL configured on the GitHub App itself.
    oauth_callback_url: str = ""

    @classmethod
    def from_env(cls) -> "GitHubSettings":
        return cls(
            enabled=_bool("GITHUB_ENABLED", False),
            token_env=_env("GITHUB_TOKEN_ENV", "AURA_GITHUB_TOKEN") or "AURA_GITHUB_TOKEN",
            default_owner=_env("GITHUB_DEFAULT_OWNER", "") or "",
            default_repo=_env("GITHUB_DEFAULT_REPO", "") or "",
            allowed_repos=_list("GITHUB_ALLOWED_REPOS"),
            oauth_enabled=_bool("GITHUB_OAUTH_ENABLED", False),
            oauth_client_id=_env("GITHUB_OAUTH_CLIENT_ID", "") or "",
            oauth_client_secret_env=(
                _env("GITHUB_OAUTH_CLIENT_SECRET_ENV", "AURA_GITHUB_OAUTH_CLIENT_SECRET")
                or "AURA_GITHUB_OAUTH_CLIENT_SECRET"
            ),
            oauth_callback_url=_env("GITHUB_OAUTH_CALLBACK_URL", "") or "",
        )

    @property
    def token(self) -> str:
        return os.environ.get(self.token_env, "")

    @property
    def oauth_client_secret(self) -> str:
        return os.environ.get(self.oauth_client_secret_env, "")


def broker_url_problem(url: str) -> str | None:
    """Why ``url`` must not be used for the sandbox broker, or ``None``.

    Every request carries the broker's secret and the user's code, so plain HTTP is accepted only
    for an address that cannot leave a private network: Railway's private DNS, this machine, or a
    single-label service name.
    """
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return "is not a valid URL"
    if parts.scheme not in ("http", "https") or not host:
        return "must be an http(s) URL"
    if parts.username or parts.password:
        return "must not carry credentials"
    private = (
        host in ("localhost", "127.0.0.1", "::1")
        or host.endswith(".railway.internal")
        or re.fullmatch(r"[a-z][a-z0-9_-]*", host) is not None
    )
    if parts.scheme == "http" and not private:
        return "may use plain http only for a private address (*.railway.internal or localhost)"
    return None


@dataclass(frozen=True, slots=True)
class SandboxSettings:
    """Server-side sandbox for the engineer agent's ``run_command``/``write_file`` tools: Docker
    by default, or cloud sandboxes (``provider="railway"``).

    ``enabled`` alone is not enough to get a runner: ``Container._build_sandbox_runner`` also
    probes that the ``docker`` package is importable and a daemon is actually reachable, the same
    opt-in-setting-plus-runtime-probe pattern as ``_build_ocr_engine``/``_build_stt_engine``.

    ``host_root`` is the one setting a Dockerised deployment cannot skip, and the reason is not
    obvious: the gateway asks the *host's* Docker daemon to bind-mount a sandbox workspace, and
    the daemon resolves that source path on the **host**, not inside the gateway container. A
    path that exists only in the gateway's own filesystem (what ``tempfile.mkdtemp`` returns)
    therefore names a *different, empty* directory once the daemon creates it, and files written
    through ``write_file`` become invisible to ``run_command``. Setting this to a path that is
    bind-mounted into the gateway at the **same absolute path** (see
    ``deploy/docker-compose.prod.yml``'s ``gateway`` volumes) is what makes the two agree. Left
    empty -- the local/test case, where the runner and the daemon share a filesystem -- scratch
    directories fall back to ``tempfile.mkdtemp``.

    The workspace knobs below bound what persistent workspaces (see
    ``aura_core/ports/coding.py``'s ``WorkspaceStore``) may consume on a single-VPS deployment.
    ``max_running`` is the one that bounds *memory*: a stopped workspace costs nothing but disk,
    so peak RAM is ``max_running * memory_limit`` regardless of how many workspaces exist. On a
    16 GB host sharing the box with the inference tier, ``max_running=1``/``max_workspaces=2``
    is the safe setting; the defaults here assume the documented 24 GB target host.
    """

    enabled: bool = False
    image: str = "aura-sandbox:latest"
    network: str = "sandbox_egress"
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    timeout_s: float = 120.0
    allowed_egress_hosts: tuple[str, ...] = ()
    host_root: str = ""
    workspace_ttl_hours: float = 72.0
    hot_idle_s: float = 900.0
    max_workspaces: int = 4
    max_running: int = 2
    workspace_disk_quota_mb: int = 2048
    min_free_memory_mb: int = 1024
    in_container_git: bool = False
    proxy_url: str = ""
    #: ``docker`` (a daemon beside the gateway) or ``railway`` (cloud sandboxes reached through
    #: the private broker, ``aura_sandbox_broker/``).
    provider: str = "docker"
    broker_url: str = ""
    #: ADR-072: whether a paying customer (Engineer by plan, not by role) may use the server-side
    #: sandbox at all. Off until staff verification passes; only the owner turns it on. Staff are
    #: never affected by it.
    customers_enabled: bool = False
    #: Account ids (``users.auth_subject``, shown on the console's People page) let past the switch
    #: above while it is off, so the owner can try cloud sessions on the website, where every sign-in
    #: is a customer's. It waives that one refusal and nothing else: each account stays a customer and
    #: needs a plan with cloud sessions, its own GitHub, the notice, hours and room. Empty = nobody.
    test_accounts: tuple[str, ...] = ()
    #: Cloud sandbox limits (ADR-072 decision 6; the Railway plan's adopted defaults). Settings,
    #: not constants: changing any is a variable, not a release. They bind the ``railway``
    #: provider only; the Docker runner keeps ``max_workspaces`` / ``max_running`` above.
    #: Monthly sandbox hours per seat, boot to destroy; a Team pools its seats' hours.
    monthly_hours_per_seat: float = 20.0
    #: The platform's hours a month, all people together (staff count; they have no allowance).
    platform_monthly_hours: float = 200.0
    #: Sandboxes running at once, platform-wide.
    platform_max_running: int = 20
    #: Per person: workspaces kept (the oldest of *their own* is removed past it) and running.
    max_workspaces_per_user: int = 2
    max_running_per_user: int = 1

    @property
    def broker_token(self) -> str:
        """The broker's shared secret. Read from the environment, never held on the object."""
        return os.environ.get("AURA_SANDBOX_BROKER_TOKEN", "")

    def broker_problems(self) -> list[str]:
        """Why cloud sandboxes cannot be switched on with this configuration."""
        if not (self.enabled and self.provider == "railway"):
            return []
        problems: list[str] = []
        problem = broker_url_problem(self.broker_url)
        if problem:
            problems.append(f"AURA_SANDBOX_BROKER_URL {problem}")
        if len(self.broker_token) < 32:
            problems.append("AURA_SANDBOX_BROKER_TOKEN must be set to the broker's shared secret "
                            "(at least 32 characters)")
        return problems

    def test_account_problems(self) -> list[str]:
        """Entries that can never be an account id. Said at startup, because an email address here
        would match nobody and look like the list does not work. The entries are never repeated."""
        bad = sum(1 for entry in self.test_accounts if not _ACCOUNT_ID.fullmatch(entry))
        if not bad:
            return []
        return [f"AURA_SANDBOX_TEST_ACCOUNTS has {bad} entries that are not account ids: list the ids "
                "shown on the console's People page, separated by commas, never emails or patterns"]

    def __post_init__(self) -> None:
        if self.provider not in ("docker", "railway"):
            raise ConfigurationError(
                "AURA_SANDBOX_PROVIDER must be 'docker' or 'railway'",
                details={"provider": self.provider},
            )
        # A ceiling on running workspaces above the ceiling on workspaces that may exist is not a
        # harmless contradiction: it reads as "2 may run" while only 1 can ever be provisioned,
        # which hides a mis-set variable until someone wonders why the second one never starts.
        if self.max_running > self.max_workspaces:
            raise ConfigurationError(
                "AURA_SANDBOX_MAX_RUNNING must be <= AURA_SANDBOX_MAX_WORKSPACES",
                details={"max_running": self.max_running, "max_workspaces": self.max_workspaces},
            )
        if self.max_running_per_user > self.max_workspaces_per_user:
            raise ConfigurationError(
                "AURA_SANDBOX_MAX_RUNNING_PER_USER must be <= AURA_SANDBOX_MAX_WORKSPACES_PER_USER",
                details={"max_running_per_user": self.max_running_per_user,
                         "max_workspaces_per_user": self.max_workspaces_per_user},
            )

    @classmethod
    def from_env(cls) -> "SandboxSettings":
        return cls(
            enabled=_bool("SANDBOX_ENABLED", False),
            image=_env("SANDBOX_IMAGE", "aura-sandbox:latest") or "aura-sandbox:latest",
            network=_env("SANDBOX_NETWORK", "sandbox_egress") or "sandbox_egress",
            memory_limit=_env("SANDBOX_MEMORY_LIMIT", "512m") or "512m",
            cpu_limit=_float("SANDBOX_CPU_LIMIT", 1.0, minimum=0.1, maximum=8.0),
            timeout_s=_float("SANDBOX_TIMEOUT_S", 120.0, minimum=1.0, maximum=1800.0),
            allowed_egress_hosts=_host_list("SANDBOX_ALLOWED_EGRESS_HOSTS"),
            host_root=_env("SANDBOX_HOST_ROOT", "") or "",
            workspace_ttl_hours=_float(
                "SANDBOX_WORKSPACE_TTL_HOURS", 72.0, minimum=0.25, maximum=8760.0
            ),
            hot_idle_s=_float("SANDBOX_HOT_IDLE_S", 900.0, minimum=30.0, maximum=86400.0),
            max_workspaces=_int("SANDBOX_MAX_WORKSPACES", 4, minimum=1, maximum=64),
            max_running=_int("SANDBOX_MAX_RUNNING", 2, minimum=1, maximum=64),
            workspace_disk_quota_mb=_int(
                "SANDBOX_WORKSPACE_DISK_QUOTA_MB", 2048, minimum=16, maximum=1_048_576
            ),
            min_free_memory_mb=_int("SANDBOX_MIN_FREE_MEMORY_MB", 1024, minimum=0, maximum=1_048_576),
            in_container_git=_bool("SANDBOX_IN_CONTAINER_GIT", False),
            proxy_url=_env("SANDBOX_PROXY_URL", "") or "",
            provider=(_env("SANDBOX_PROVIDER", "docker") or "docker").strip().lower(),
            broker_url=(_env("SANDBOX_BROKER_URL", "") or "").strip(),
            customers_enabled=_bool("SANDBOX_CUSTOMERS_ENABLED", False),
            test_accounts=_list("SANDBOX_TEST_ACCOUNTS"),
            monthly_hours_per_seat=_float("SANDBOX_MONTHLY_HOURS_PER_SEAT", 20.0, minimum=0.0, maximum=744.0),
            platform_monthly_hours=_float("SANDBOX_PLATFORM_MONTHLY_HOURS", 200.0, minimum=0.0, maximum=1_000_000.0),
            platform_max_running=_int("SANDBOX_PLATFORM_MAX_RUNNING", 20, minimum=1, maximum=1000),
            max_workspaces_per_user=_int("SANDBOX_MAX_WORKSPACES_PER_USER", 2, minimum=1, maximum=64),
            max_running_per_user=_int("SANDBOX_MAX_RUNNING_PER_USER", 1, minimum=1, maximum=64),
        )


@dataclass(frozen=True, slots=True)
class AgentTaskSettings:
    """The agent task gateway and its queue (ADR-043): ``POST /api/v3/agents/tasks``.

    A task is one ``/chat`` turn that runs server-side, so a dropped connection loses nothing.
    Everything here is *per process*: the queue lives in the gateway worker that accepted the
    task, so with N uvicorn workers the effective ceilings are N times these. The record of a
    task (status, result) is in the shared cache and is readable from any worker.

    ``enabled=False`` is a kill switch: the routes answer 503 and no queue is started. Nothing
    here changes ``/chat`` or ``/chat/stream``.
    """

    enabled: bool = True
    #: Whether due agent schedules run (KAN-284, ADR-087). Off until the guardrails (auto-pause,
    #: approval hold, stop-all) are in: ``AURA_AGENT_SCHEDULES_ENABLED``.
    schedules_enabled: bool = False
    schedules_tick_s: float = 30.0
    #: Tasks executing at once in this process.
    max_concurrent: int = 2
    #: Of those, how many may belong to one user (fairness: one person cannot hold every slot).
    max_concurrent_per_user: int = 1
    #: Waiting tasks this process will hold; past it a new task is refused with 429.
    max_queued: int = 200
    max_queued_per_user: int = 20
    #: How far ahead ``run_at`` may be. The task runs with the capabilities the owner had when
    #: they submitted it, so this also bounds how stale that grant can get.
    max_schedule_ahead_s: int = 86_400
    #: Hard ceiling on one task's execution; it then fails with ``timeout``. It must stay above the
    #: Engineer loop's own deadline (``REASONING_ENGINEER_LOOP_DEADLINE_S``, 960 s) with room to
    #: spare, or this cut-off lands first and the loop never reaches its own orderly stop; 1200 is
    #: that deadline plus 240 s. ``AuraSettings.validate`` warns when a deployment sets it lower.
    task_timeout_s: float = 1200.0
    #: How long a task's record (status and result) is kept after its last update.
    record_ttl_s: int = 7 * 86_400
    #: How long a project task's downloadable ZIP is kept (ADR-063).
    artifact_ttl_s: int = 7 * 86_400
    #: A project attachment upload (ADR-064): its size limit and how long it waits to be attached.
    attachment_max_bytes: int = 25_000_000
    #: The most one person may hold in attachments that have not yet expired (KAN-234), whatever the
    #: per-file limit: four 25 MB files at the default. A plan with less storage lowers it for that
    #: person; it is never raised above it.
    attachment_user_quota_bytes: int = 100_000_000
    attachment_ttl_s: int = 86_400
    #: How long a background task's held push/commit/PR waits for approval (ADR-065).
    approval_ttl_s: int = 86_400
    #: How often the owning process refreshes a live task's heartbeat, and how long a silent one
    #: is believed. A queued/running task whose heartbeat is older reads as ``failed``
    #: (``interrupted``): its process died.
    heartbeat_s: float = 10.0
    stale_after_s: float = 90.0
    #: A waiting task gains one priority level per this many seconds, so ``low`` cannot starve.
    aging_s: float = 120.0
    #: How long a ``client_request_id`` / ``Idempotency-Key`` is remembered (ADR-043).
    idempotency_ttl_s: int = 86_400
    #: How many times a restart may put one waiting task back in a queue before it is reported
    #: ``failed`` instead (KAN-191): a task that keeps being lost should not loop for ever.
    max_recoveries: int = 3
    #: How many of the newest tasks the recovery scan looks at (the cache has no scan, so it reads
    #: an index of the most recently created ones).
    recover_window: int = 1000
    #: How many runs one task may have, the first included (KAN-192). Past it a failure is final
    #: (``dead_letter``) and ``/retry`` answers 409 ``task_not_retryable``. 0 turns the cap off.
    max_attempts: int = 5
    #: Opt-in (KAN-192): how many times the queue itself runs a task again after a *transient*
    #: failure (a saturated or down provider, a rate limit, a restart) with nothing changed
    #: outside AURA, waiting ``auto_retry_base_s`` doubled each time, capped at
    #: ``auto_retry_max_s``, with jitter. 0 (the default) leaves every retry to a person.
    auto_retry_attempts: int = 0
    auto_retry_base_s: float = 30.0
    auto_retry_max_s: float = 600.0
    #: A cancel asks a running task to stop at the next step first (KAN-199): the step in flight
    #: finishes and nothing further starts. Only if the task is still running this many seconds
    #: later is it cancelled hard, which can land inside a tool. 0 cancels hard at once.
    cancel_grace_s: float = 3.0
    #: Opt-in (KAN-195): make ``max_concurrent`` and ``max_queued`` the whole fleet's limits instead
    #: of each worker's. Off by default because it changes capacity: with 4 workers at the default
    #: ``max_concurrent`` of 2 the fleet runs up to 8 tasks today and would run 2, so raise the
    #: values when turning it on. The per-user limits are always shared.
    shared_limits: bool = False

    def __post_init__(self) -> None:
        if self.max_concurrent_per_user > self.max_concurrent:
            raise ConfigurationError(
                "AURA_AGENT_TASKS_MAX_CONCURRENT_PER_USER must be <= AURA_AGENT_TASKS_MAX_CONCURRENT",
                details={"per_user": self.max_concurrent_per_user, "global": self.max_concurrent},
            )
        if self.stale_after_s <= self.heartbeat_s:
            raise ConfigurationError(
                "AURA_AGENT_TASKS_STALE_AFTER_S must be greater than AURA_AGENT_TASKS_HEARTBEAT_S"
            )

    @classmethod
    def from_env(cls) -> "AgentTaskSettings":
        return cls(
            enabled=_bool("AGENT_TASKS_ENABLED", True),
            schedules_enabled=_bool("AGENT_SCHEDULES_ENABLED", False),
            schedules_tick_s=float(_int("AGENT_SCHEDULES_TICK_S", 30, minimum=5, maximum=240)),
            max_concurrent=_int("AGENT_TASKS_MAX_CONCURRENT", 2, minimum=1, maximum=64),
            max_concurrent_per_user=_int("AGENT_TASKS_MAX_CONCURRENT_PER_USER", 1, minimum=1, maximum=64),
            max_queued=_int("AGENT_TASKS_MAX_QUEUED", 200, minimum=1, maximum=10_000),
            max_queued_per_user=_int("AGENT_TASKS_MAX_QUEUED_PER_USER", 20, minimum=1, maximum=1000),
            max_schedule_ahead_s=_int(
                "AGENT_TASKS_MAX_SCHEDULE_AHEAD_S", 86_400, minimum=60, maximum=30 * 86_400
            ),
            task_timeout_s=_float("AGENT_TASKS_TIMEOUT_S", 1200.0, minimum=5.0, maximum=86_400.0),
            record_ttl_s=_int("AGENT_TASKS_RECORD_TTL_S", 7 * 86_400, minimum=3600, maximum=90 * 86_400),
            artifact_ttl_s=_int("AGENT_TASKS_ARTIFACT_TTL_S", 7 * 86_400, minimum=3600, maximum=30 * 86_400),
            attachment_max_bytes=_int("AGENT_TASKS_ATTACHMENT_MAX_BYTES", 25_000_000, minimum=1, maximum=100_000_000),
            attachment_user_quota_bytes=_int(
                "AGENT_TASKS_ATTACHMENT_USER_QUOTA_BYTES", 100_000_000, minimum=1, maximum=10_000_000_000),
            attachment_ttl_s=_int("AGENT_TASKS_ATTACHMENT_TTL_S", 86_400, minimum=600, maximum=7 * 86_400),
            approval_ttl_s=_int("AGENT_TASKS_APPROVAL_TTL_S", 86_400, minimum=3600, maximum=7 * 86_400),
            heartbeat_s=_float("AGENT_TASKS_HEARTBEAT_S", 10.0, minimum=0.2, maximum=300.0),
            stale_after_s=_float("AGENT_TASKS_STALE_AFTER_S", 90.0, minimum=1.0, maximum=3600.0),
            aging_s=_float("AGENT_TASKS_AGING_S", 120.0, minimum=1.0, maximum=86_400.0),
            idempotency_ttl_s=_int(
                "AGENT_TASKS_IDEMPOTENCY_TTL_S", 86_400, minimum=60, maximum=30 * 86_400
            ),
            max_recoveries=_int("AGENT_TASKS_MAX_RECOVERIES", 3, minimum=0, maximum=20),
            recover_window=_int("AGENT_TASKS_RECOVER_WINDOW", 1000, minimum=10, maximum=10_000),
            max_attempts=_int("AGENT_TASKS_MAX_ATTEMPTS", 5, minimum=0, maximum=100),
            auto_retry_attempts=_int("AGENT_TASKS_AUTO_RETRIES", 0, minimum=0, maximum=10),
            auto_retry_base_s=_float("AGENT_TASKS_AUTO_RETRY_BASE_S", 30.0, minimum=1.0, maximum=3600.0),
            shared_limits=_bool("AGENT_TASKS_SHARED_LIMITS", False),
            cancel_grace_s=_float("AGENT_TASKS_CANCEL_GRACE_S", 3.0, minimum=0.0, maximum=120.0),
            auto_retry_max_s=_float("AGENT_TASKS_AUTO_RETRY_MAX_S", 600.0, minimum=1.0, maximum=86_400.0),
        )


@dataclass(frozen=True, slots=True)
class UsageSettings:
    """Per-turn usage records and agent-run search (ADR-043). All of it lives in the cache port
    (Redis in production), bounded and TTL'd; none of it is a new table.

    ``runs_store_preview`` is the one privacy-relevant switch and is **off** by default: with it
    on, each agent run also keeps a 200-character, secret-redacted preview of its goal (in the
    cache, never in the run store) so ``GET /agents/runs/search?q=`` can match on goal text.
    With it off a run stores only a digest of its goal, exactly as before.
    """

    ledger_enabled: bool = True
    ledger_ttl_days: int = 35
    #: Most recent turns kept readable per user; older ones fall out of the summary window.
    ledger_max_per_user: int = 5000
    runs_store_preview: bool = False
    runs_preview_ttl_s: int = 30 * 86_400
    #: How many of a user's most recent runs a search/timeline looks through.
    runs_search_scan: int = 300

    @classmethod
    def from_env(cls) -> "UsageSettings":
        return cls(
            ledger_enabled=_bool("USAGE_LEDGER_ENABLED", True),
            ledger_ttl_days=_int("USAGE_LEDGER_TTL_DAYS", 35, minimum=1, maximum=400),
            ledger_max_per_user=_int("USAGE_LEDGER_MAX_PER_USER", 5000, minimum=100, maximum=50_000),
            runs_store_preview=_bool("AGENT_RUNS_STORE_PREVIEW", False),
            runs_preview_ttl_s=_int(
                "AGENT_RUNS_PREVIEW_TTL_S", 30 * 86_400, minimum=3600, maximum=400 * 86_400
            ),
            runs_search_scan=_int("AGENT_RUNS_SEARCH_SCAN", 300, minimum=20, maximum=1000),
        )


#: The voice-activity detectors ``AURA_VOICE_LIVE_VAD`` may name.
LIVE_VAD_KINDS = frozenset({"energy", "silero"})


@dataclass(frozen=True, slots=True)
class VoiceSettings:
    """Self-hosted speech recognition and synthesis (Phase F2) -- both engines are only ever
    built when their binary/package is actually present (see
    `Container._build_stt_engine`/`_build_tts_engine`); these flags let an operator opt out of
    an engine that is present, never opt into one that is not.

    TTS rate/gap/pitch apply only to the espeak-ng last-resort fallback (stock is 175 wpm,
    no word gap). Primary speech is Piper: ``en_US-lessac-medium`` / ``ar_JO-kareem-medium``
    with ``piper_length_scale`` (slightly slower than Piper's stock 1.0). Missing a language's
    ONNX falls through to espeak ``en-us`` / ``ar``.

    Phase H live-voice fields gate the WebSocket session. ``live_enabled`` alone is not enough
    -- both STT and TTS engines must also exist or the session factory returns ``None``.
    """

    stt_enabled: bool = True
    #: faster-whisper size. ``small`` is multilingual: Egyptian Arabic and English, measured on
    #: FLEURS (docs/reports/STT_WER_ARABIC_ENGLISH_2026-11-17.md): English WER 6.5% (``tiny.en``
    #: was 12.0%), Egyptian Arabic 25.0%, at ~0.3 real-time factor on 4 CPU cores (``tiny.en``
    #: ~0.1). An ``.en`` model keeps live voice English-only (``LiveVoiceConfig.english_only_stt``).
    stt_model: str = "small"
    #: Hub commit of the Whisper weights (audit FSA-110); empty loads the repo's head.
    stt_model_revision: str = ""
    #: Load Whisper at container startup instead of on the first transcription of every fresh
    #: container. ``None`` means "in production-like environments only", which keeps a local or
    #: test container from ever pulling weights.
    stt_warm_on_startup: bool | None = None
    #: ``POST /voice/task`` may refine its deterministic extraction with a model through the router
    #: (ADR-043). Off, the endpoint is deterministic only. The transcript is personal data, so the
    #: router sends it only to a provider cleared for it (a local model by default).
    task_refine_enabled: bool = True
    tts_enabled: bool = True
    tts_voice: str = "en-us"
    tts_rate_wpm: int = 142
    tts_word_gap: int = 6
    tts_pitch: int = 45
    tts_amplitude: int = 88
    tts_ar_voice: str = "ar"
    tts_ar_rate_wpm: int = 130
    piper_en_model: str = "/opt/piper/voices/en_US-lessac-medium.onnx"
    piper_ar_model: str = "/opt/piper/voices/ar_JO-kareem-medium.onnx"
    piper_length_scale: float = 1.08
    piper_noise_scale: float = 0.72
    piper_noise_w: float = 0.9
    piper_sentence_silence: float = 0.45
    piper_tashkeel_model: str = "/opt/piper/libtashkeel_model.ort"
    # Phase H live duplex
    live_enabled: bool = False
    live_max_sessions: int = 8
    live_sample_rate: int = 16_000
    live_frame_ms: int = 20
    live_silence_hangover_ms: int = 600
    live_min_speech_ms: int = 240
    live_barge_in_ms: int = 280
    live_max_utterance_ms: int = 15_000
    live_max_output_tokens: int = 400
    live_playback_sample_rate: int = 22_050
    #: Which voice-activity detector a live session uses (GAP-020). ``energy`` is the RMS +
    #: zero-crossing detector in ``voice/vad.py``; ``silero`` is the Silero ONNX model that
    #: faster-whisper ships, run frame by frame (``adapters/silero_vad.py``). It ignores noise
    #: an energy threshold mistakes for speech. It needs a 16 kHz capture rate and falls back to
    #: ``energy`` with a warning when it cannot load, so a session is never refused over it.
    #: AURA_VOICE_LIVE_VAD.
    live_vad: str = "energy"
    #: Silero speech probability above which a frame counts as speech, and the higher bar used
    #: while AURA is thinking or speaking, so its own playback leaking into the mic does not
    #: barge in. AURA_VOICE_LIVE_VAD_THRESHOLD / AURA_VOICE_LIVE_VAD_BARGE_IN_THRESHOLD.
    live_vad_threshold: float = 0.5
    live_vad_barge_in_threshold: float = 0.7

    def __post_init__(self) -> None:
        if self.live_vad not in LIVE_VAD_KINDS:
            raise ConfigurationError(
                "AURA_VOICE_LIVE_VAD is not a known voice-activity detector",
                details={"value": self.live_vad, "supported": sorted(LIVE_VAD_KINDS)},
            )
        if self.live_vad_barge_in_threshold < self.live_vad_threshold:
            raise ConfigurationError(
                "AURA_VOICE_LIVE_VAD_BARGE_IN_THRESHOLD cannot be below "
                "AURA_VOICE_LIVE_VAD_THRESHOLD -- barge-in would trigger more easily than a "
                "new utterance",
                details={
                    "threshold": self.live_vad_threshold,
                    "barge_in_threshold": self.live_vad_barge_in_threshold,
                },
            )

    @classmethod
    def from_env(cls) -> "VoiceSettings":
        return cls(
            stt_enabled=_bool("VOICE_STT_ENABLED", True),
            stt_model=_env("VOICE_STT_MODEL", "small") or "small",
            stt_model_revision=_env("VOICE_STT_MODEL_REVISION", "") or "",
            stt_warm_on_startup=(
                None if not _env("VOICE_STT_WARM_ON_STARTUP", "") else _bool("VOICE_STT_WARM_ON_STARTUP", True)
            ),
            task_refine_enabled=_bool("VOICE_TASK_REFINE", True),
            tts_enabled=_bool("VOICE_TTS_ENABLED", True),
            tts_voice=_env("VOICE_TTS_VOICE", "en-us") or "en-us",
            tts_rate_wpm=_int("VOICE_TTS_RATE_WPM", 142, minimum=80, maximum=250),
            tts_word_gap=_int("VOICE_TTS_WORD_GAP", 6, minimum=0, maximum=20),
            tts_pitch=_int("VOICE_TTS_PITCH", 45, minimum=0, maximum=99),
            tts_amplitude=_int("VOICE_TTS_AMPLITUDE", 88, minimum=20, maximum=200),
            tts_ar_voice=_env("VOICE_TTS_AR_VOICE", "ar") or "ar",
            tts_ar_rate_wpm=_int("VOICE_TTS_AR_RATE_WPM", 130, minimum=80, maximum=250),
            piper_en_model=_env(
                "VOICE_PIPER_EN_MODEL",
                "/opt/piper/voices/en_US-lessac-medium.onnx",
            )
            or "/opt/piper/voices/en_US-lessac-medium.onnx",
            piper_ar_model=_env(
                "VOICE_PIPER_AR_MODEL",
                "/opt/piper/voices/ar_JO-kareem-medium.onnx",
            )
            or "/opt/piper/voices/ar_JO-kareem-medium.onnx",
            piper_length_scale=_float(
                "VOICE_PIPER_LENGTH_SCALE", 1.08, minimum=0.5, maximum=2.0,
            ),
            # Bounds, not preferences: past roughly 1.0 noise_w slurs and past 0.8 noise_scale
            # artefacts, so an operator tuning by ear cannot reach a voice that is worse than
            # the stock one in a new way.
            piper_noise_scale=_float(
                "VOICE_PIPER_NOISE_SCALE", 0.72, minimum=0.0, maximum=1.0,
            ),
            piper_noise_w=_float("VOICE_PIPER_NOISE_W", 0.9, minimum=0.0, maximum=1.5),
            piper_sentence_silence=_float(
                "VOICE_PIPER_SENTENCE_SILENCE", 0.45, minimum=0.0, maximum=2.0,
            ),
            piper_tashkeel_model=_env(
                "VOICE_PIPER_TASHKEEL_MODEL", "/opt/piper/libtashkeel_model.ort",
            )
            or "/opt/piper/libtashkeel_model.ort",
            live_enabled=_bool("VOICE_LIVE_ENABLED", False),
            live_max_sessions=_int("VOICE_LIVE_MAX_SESSIONS", 8, minimum=1, maximum=64),
            live_sample_rate=_int("VOICE_LIVE_SAMPLE_RATE", 16_000, minimum=8_000, maximum=48_000),
            live_frame_ms=_int("VOICE_LIVE_FRAME_MS", 20, minimum=10, maximum=60),
            live_silence_hangover_ms=_int(
                "VOICE_LIVE_SILENCE_HANGOVER_MS", 600, minimum=100, maximum=3_000,
            ),
            live_min_speech_ms=_int("VOICE_LIVE_MIN_SPEECH_MS", 240, minimum=60, maximum=2_000),
            live_barge_in_ms=_int("VOICE_LIVE_BARGE_IN_MS", 280, minimum=80, maximum=2_000),
            live_max_utterance_ms=_int(
                "VOICE_LIVE_MAX_UTTERANCE_MS", 15_000, minimum=1_000, maximum=60_000,
            ),
            live_max_output_tokens=_int(
                "VOICE_LIVE_MAX_OUTPUT_TOKENS", 400, minimum=64, maximum=2_048,
            ),
            live_playback_sample_rate=_int(
                "VOICE_LIVE_PLAYBACK_SAMPLE_RATE", 22_050, minimum=8_000, maximum=48_000,
            ),
            live_vad=(_env("VOICE_LIVE_VAD", "energy") or "energy").strip().lower(),
            live_vad_threshold=_float(
                "VOICE_LIVE_VAD_THRESHOLD", 0.5, minimum=0.05, maximum=0.95,
            ),
            live_vad_barge_in_threshold=_float(
                "VOICE_LIVE_VAD_BARGE_IN_THRESHOLD", 0.7, minimum=0.05, maximum=0.99,
            ),
        )


@dataclass(frozen=True, slots=True)
class VisionSettings:
    """Image understanding (ADR-031). Off unless an operator turns it on.

    ``enabled`` is necessary, not sufficient: an image turn also needs a provider declaring
    ``AURA_PROVIDER_<NAME>_MODALITIES=text,image`` (or the OCR fallback), or it fails with a 503
    ``dependency_unavailable`` rather than answering as if the image had been seen.

    The byte limits are checked twice, in order: ``max_request_image_bytes`` against the decoded
    total before any image is opened, then ``max_image_bytes`` per image. With the defaults, four
    images in base64 stay under nginx's 20 MB body cap (``deploy/nginx/templates``). Raising
    them past that needs nginx raised too, in both compose stacks.

    ``perception_max_tokens`` bounds the description the vision model writes per turn. At the
    CPU stack's 5-10 tok/s, 400 tokens finish inside ``perception_timeout_s``; see
    ``PlanningEngine.plan()`` for why that sizing matters.
    """

    enabled: bool = False
    max_images: int = 4
    max_image_bytes: int = 10 * 1024 * 1024
    max_request_image_bytes: int = 12 * 1024 * 1024
    max_pixels: int = 50_000_000
    max_edge_px: int = 1536
    perception_max_tokens: int = 400
    perception_timeout_s: float = 120.0
    ocr_fallback: bool = True

    @classmethod
    def from_env(cls) -> "VisionSettings":
        return cls(
            enabled=_bool("VISION_ENABLED", False),
            max_images=_int("VISION_MAX_IMAGES", 4, minimum=1, maximum=8),
            max_image_bytes=_int(
                "VISION_MAX_IMAGE_BYTES", 10 * 1024 * 1024, minimum=64 * 1024, maximum=20 * 1024 * 1024,
            ),
            max_request_image_bytes=_int(
                "VISION_MAX_REQUEST_IMAGE_BYTES", 12 * 1024 * 1024,
                minimum=64 * 1024, maximum=14 * 1024 * 1024,
            ),
            max_pixels=_int("VISION_MAX_PIXELS", 50_000_000, minimum=1_000_000, maximum=200_000_000),
            max_edge_px=_int("VISION_MAX_EDGE_PX", 1536, minimum=256, maximum=4096),
            perception_max_tokens=_int(
                "VISION_PERCEPTION_MAX_TOKENS", 400, minimum=64, maximum=2048,
            ),
            perception_timeout_s=_float(
                "VISION_PERCEPTION_TIMEOUT_S", 120.0, minimum=5.0, maximum=600.0,
            ),
            ocr_fallback=_bool("VISION_OCR_FALLBACK", True),
        )


@dataclass(frozen=True, slots=True)
class FileReaderSettings:
    """The file reader service (ADR-096): a private server that opens the files people add, with the
    programs older Office files, archives, pictures, recordings and film need. Off until ``url`` is
    set; until then, and whenever it cannot be reached, this server reads what it can itself.

    ``recording_s`` is how much of each recording is listened to, and ``free_daily_s`` and
    ``paid_daily_s`` how much each person may have listened to in a UTC day (owner decision
    2027-01-02). ``inline_wait_s`` is how long an upload waits for the answer before it says that the
    file is still being read.
    """

    url: str = ""
    recording_s: int = 1800
    free_daily_s: int = 1800
    paid_daily_s: int = 10_800
    inline_wait_s: float = 12.0

    @property
    def secret(self) -> str:
        """Read when it is used, never kept here (the same rule as the sandbox broker's)."""
        return os.environ.get("AURA_FILE_READER_SECRET", "")

    def problems(self) -> list[str]:
        """Why the service cannot be used with this configuration; empty when it is off."""
        if not self.url:
            return []
        out = []
        problem = broker_url_problem(self.url)
        if problem:
            out.append(f"AURA_FILE_READER_URL {problem}")
        if len(self.secret) < 32:
            out.append("AURA_FILE_READER_SECRET must be set to the service's shared secret (at least 32 characters)")
        return out

    @classmethod
    def from_env(cls) -> "FileReaderSettings":
        return cls(
            url=(_env("FILE_READER_URL", "") or "").strip(),
            recording_s=_int("FILE_READER_RECORDING_S", 1800, minimum=60, maximum=4 * 3600),
            free_daily_s=_int("FILE_READER_FREE_DAILY_S", 1800, minimum=0, maximum=86_400),
            paid_daily_s=_int("FILE_READER_PAID_DAILY_S", 10_800, minimum=0, maximum=86_400),
            inline_wait_s=_float("FILE_READER_INLINE_WAIT_S", 12.0, minimum=0.0, maximum=25.0),
        )


@dataclass(frozen=True, slots=True)
class ChatFilesSettings:
    """Files attached to one chat and kept in its context (ADR-082). Off unless an operator turns
    it on; while off, ``GET /capabilities`` says so and the app keeps today's Knowledge upload.

    ``prompt_tokens`` is the room every turn of a chat with files sets aside for them, added to
    ``AURA_LLM_MAX_PROMPT_TOKENS`` for that turn and still bounded by the provider's window.
    ``max_files_free`` applies on the Free plan (plan id ``free``), ``max_files`` everywhere else.
    The text each file yields counts against the plan's storage, as a Knowledge document does.
    """

    enabled: bool = False
    max_file_bytes: int = 25 * 1024 * 1024
    max_files: int = 10
    max_files_free: int = 3
    prompt_tokens: int = 6000
    keep_image_descriptions: bool = True

    @classmethod
    def from_env(cls) -> "ChatFilesSettings":
        return cls(
            enabled=_bool("CHAT_FILES_ENABLED", False),
            max_file_bytes=_int(
                "CHAT_FILES_MAX_FILE_BYTES", 25 * 1024 * 1024, minimum=64 * 1024, maximum=25 * 1024 * 1024,
            ),
            max_files=_int("CHAT_FILES_MAX_FILES", 10, minimum=1, maximum=50),
            max_files_free=_int("CHAT_FILES_MAX_FILES_FREE", 3, minimum=1, maximum=50),
            prompt_tokens=_int("CHAT_FILES_PROMPT_TOKENS", 6000, minimum=500, maximum=200_000),
            keep_image_descriptions=_bool("CHAT_FILES_KEEP_IMAGE_DESCRIPTIONS", True),
        )


@dataclass(frozen=True, slots=True)
class TenancySettings:
    """Workspaces (SaaS phase 1, ADR-034).

    ``default_team_seats`` caps a team's members plus open invites until plan entitlements exist
    (SaaS P1 plan C replaces it with the workspace's plan).
    """

    default_team_seats: int = 5
    #: ``AURA_PLAN_CATALOGUE``: JSON replacing the built-in placeholder plans
    #: (``aura_core/domain/plans.py``, SaaS P1-C). Empty keeps the defaults.
    plan_catalogue_json: str = ""
    #: ``AURA_LIMITS_DAY_TZ``: the IANA time zone a plan's daily (and hourly) limits refill in.
    #: ``UTC`` by default, the same day the web tools' caps use; an unknown name falls back to UTC.
    limits_day_tz: str = "UTC"
    #: ``AURA_CLIENT_MIN_BUILD_ANDROID``: the lowest installed Android app build served when the console's
    #: App versions page has no figure for Android (the console's figure wins). 0: no minimum.
    client_min_build_android: int = 0
    #: ``AURA_CLIENT_MIN_BUILD_WINDOWS``: the same for the Windows desktop app. 0: no minimum.
    client_min_build_windows: int = 0
    #: ``AURA_CLIENT_MIN_BUILD_LINUX``: the same for the Linux desktop app. 0: no minimum.
    client_min_build_linux: int = 0
    #: ``AURA_CLIENT_MIN_BUILD_MACOS``: the same for the macOS app. 0: no minimum.
    client_min_build_macos: int = 0
    #: ``AURA_CLIENT_MIN_BUILD_IOS``: the same for the iOS app. 0: no minimum.
    client_min_build_ios: int = 0

    @property
    def client_min_builds(self) -> dict[str, int]:
        """``{platform: minimum}`` for every platform with an ``AURA_CLIENT_MIN_BUILD_*`` above 0."""
        out = {platform: getattr(self, f"client_min_build_{platform}") for platform in CLIENT_PLATFORMS}
        return {platform: value for platform, value in out.items() if value > 0}

    @classmethod
    def from_env(cls) -> "TenancySettings":
        return cls(
            default_team_seats=_int("TEAM_DEFAULT_SEATS", 5, minimum=2, maximum=1000),
            plan_catalogue_json=(_env("PLAN_CATALOGUE", "") or "").strip(),
            limits_day_tz=(_env("LIMITS_DAY_TZ", "UTC") or "UTC").strip(),
            client_min_build_android=_int("CLIENT_MIN_BUILD_ANDROID", 0, minimum=0, maximum=MAX_BUILD),
            client_min_build_windows=_int("CLIENT_MIN_BUILD_WINDOWS", 0, minimum=0, maximum=MAX_BUILD),
            client_min_build_linux=_int("CLIENT_MIN_BUILD_LINUX", 0, minimum=0, maximum=MAX_BUILD),
            client_min_build_macos=_int("CLIENT_MIN_BUILD_MACOS", 0, minimum=0, maximum=MAX_BUILD),
            client_min_build_ios=_int("CLIENT_MIN_BUILD_IOS", 0, minimum=0, maximum=MAX_BUILD),
        )


FAWRY_SANDBOX_URL = "https://atfawry.fawrystaging.com/ECommerceWeb/Fawry/"
#: Who collects AURA's own payments (``AURA_PAYMENT_PROVIDER``).
PAYMENT_PROVIDERS = ("fawry", "paymob")
PAYMOB_BASE_URL = "https://accept.paymob.com/"
PAYMOB_CHECKOUT_URL = "https://accept.paymob.com/unifiedcheckout/"


@dataclass(frozen=True, slots=True)
class BillingSettings:
    """Subscriptions paid through Fawry (SaaS P1-D1). Off until the owner turns it on; every
    billing route answers 503 until then.

    The secure key is **not a field**: it is read from the environment variable named by
    ``fawry_secure_key_env`` through a property, like provider API keys, so ``as_dict`` (served on
    ``/admin/status``) can never walk into it."""

    enabled: bool = False
    #: ``AURA_PAYMENT_PROVIDER``: ``fawry`` (default) or ``paymob``. One at a time; the other's
    #: notification route answers 404.
    payment_provider: str = "fawry"
    fawry_base_url: str = FAWRY_SANDBOX_URL
    #: ``AURA_FAWRY_ALLOW_SANDBOX``: production refuses Fawry's sandbox -- the default when
    #: ``AURA_FAWRY_BASE_URL`` is unset -- unless this says it is meant (SEC-001, F-03).
    fawry_allow_sandbox: bool = False
    fawry_merchant_code: str = ""
    fawry_secure_key_env: str = "AURA_FAWRY_SECURE_KEY"
    #: Paymob (Accept, Egypt). The public key is not a secret (it is in every checkout link); the
    #: secret key, API key and HMAC secret are read from the environment through properties, never
    #: fields, so ``as_dict`` cannot walk into them.
    paymob_public_key: str = ""
    paymob_secret_key_env: str = "AURA_PAYMOB_SECRET_KEY"
    paymob_api_key_env: str = "AURA_PAYMOB_API_KEY"
    paymob_hmac_secret_env: str = "AURA_PAYMOB_HMAC_SECRET"
    #: ``AURA_PAYMOB_INTEGRATION_IDS``: the integrations the hosted checkout offers (card, wallet),
    #: comma-separated. Test integrations with test keys, live with live.
    paymob_integration_ids: tuple[int, ...] = ()
    #: ``AURA_PAYMOB_MOTO_INTEGRATION_ID``: charges a saved card for a renewal. Unset: no card is
    #: kept, and every renewal is a checkout link.
    paymob_moto_integration_id: int | None = None
    paymob_base_url: str = PAYMOB_BASE_URL
    paymob_checkout_url: str = PAYMOB_CHECKOUT_URL
    #: Sent with each payment so Paymob calls it back (otherwise the integration's own callback
    #: URL in Paymob's dashboard is used); and where the payer's browser returns afterwards.
    paymob_notification_url: str = ""
    paymob_redirection_url: str = ""
    #: ``AURA_PAYMOB_ALLOW_TEST``: production refuses Paymob test keys unless this says it is meant.
    paymob_allow_test: bool = False
    #: ``AURA_PLAN_PRICES``: JSON plan -> piastres per month (per seat for team).
    prices_json: str = ""
    renewal_lead_days: int = 3
    grace_days: int = 7
    reference_expiry_hours: int = 72
    #: In-app subscriptions (SaaS P1-D2). Each store is off until its fields are set.
    apple_bundle_id: str = ""
    #: ``Production`` (also when empty) or ``Sandbox``. Sandbox purchases are free: testing only.
    apple_environment: str = ""
    google_package_name: str = ""
    #: The audience the Pub/Sub push subscription puts in its OIDC token (the notify URL).
    google_push_audience: str = ""
    google_push_service_account: str = ""
    #: Env var holding the Play service-account JSON. Read through a property, never a field.
    google_play_credentials_env: str = "AURA_GOOGLE_PLAY_CREDENTIALS_JSON"
    #: ``AURA_STORE_PRODUCTS``: ``{"apple": {productId: plan}, "google": {productId: plan}}``.
    store_products_json: str = ""

    @property
    def google_play_credentials(self) -> dict | None:
        raw = (os.environ.get(self.google_play_credentials_env, "") or "").strip()
        if not raw:
            return None
        try:
            value = json.loads(raw)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    @property
    def apple_configured(self) -> bool:
        return bool(self.apple_bundle_id)

    @property
    def google_configured(self) -> bool:
        return bool(self.google_package_name and self.google_push_audience and self.google_push_service_account
                    and self.google_play_credentials)

    @property
    def fawry_secure_key(self) -> str:
        return (os.environ.get(self.fawry_secure_key_env, "") or "").strip()

    @property
    def fawry_configured(self) -> bool:
        return bool(self.fawry_merchant_code and self.fawry_secure_key)

    @property
    def paymob_secret_key(self) -> str:
        return (os.environ.get(self.paymob_secret_key_env, "") or "").strip()

    @property
    def paymob_api_key(self) -> str:
        return (os.environ.get(self.paymob_api_key_env, "") or "").strip()

    @property
    def paymob_hmac_secret(self) -> str:
        return (os.environ.get(self.paymob_hmac_secret_env, "") or "").strip()

    @property
    def paymob_configured(self) -> bool:
        return bool(self.paymob_public_key and self.paymob_secret_key and self.paymob_api_key
                    and self.paymob_hmac_secret and self.paymob_integration_ids)

    @property
    def paymob_test_mode(self) -> bool:
        """Paymob's test keys carry ``_test_`` (``egy_sk_test_...``, ``egy_pk_test_...``)."""
        return "_test_" in self.paymob_secret_key.lower() or "_test_" in self.paymob_public_key.lower()

    @property
    def provider_configured(self) -> bool:
        """Whether the chosen payment provider has its credentials."""
        return self.paymob_configured if self.payment_provider == "paymob" else self.fawry_configured

    @classmethod
    def from_env(cls) -> "BillingSettings":
        return cls(
            enabled=_bool("BILLING_ENABLED", False),
            payment_provider=_choice("PAYMENT_PROVIDER", "fawry", PAYMENT_PROVIDERS),
            paymob_public_key=(_env("PAYMOB_PUBLIC_KEY", "") or "").strip(),
            paymob_integration_ids=_int_list("PAYMOB_INTEGRATION_IDS"),
            paymob_moto_integration_id=(_int_list("PAYMOB_MOTO_INTEGRATION_ID") or (None,))[0],
            paymob_base_url=(_env("PAYMOB_BASE_URL", "") or "").strip() or PAYMOB_BASE_URL,
            paymob_checkout_url=(_env("PAYMOB_CHECKOUT_URL", "") or "").strip() or PAYMOB_CHECKOUT_URL,
            paymob_notification_url=(_env("PAYMOB_NOTIFICATION_URL", "") or "").strip(),
            paymob_redirection_url=(_env("PAYMOB_REDIRECTION_URL", "") or "").strip(),
            paymob_allow_test=_bool("PAYMOB_ALLOW_TEST", False),
            fawry_base_url=(_env("FAWRY_BASE_URL", "") or "").strip() or FAWRY_SANDBOX_URL,
            fawry_allow_sandbox=_bool("FAWRY_ALLOW_SANDBOX", False),
            fawry_merchant_code=(_env("FAWRY_MERCHANT_CODE", "") or "").strip(),
            prices_json=(_env("PLAN_PRICES", "") or "").strip(),
            renewal_lead_days=_int("BILLING_RENEWAL_LEAD_DAYS", 3, minimum=1, maximum=14),
            grace_days=_int("BILLING_GRACE_DAYS", 7, minimum=0, maximum=60),
            reference_expiry_hours=_int("FAWRY_REFERENCE_EXPIRY_HOURS", 72, minimum=1, maximum=720),
            apple_bundle_id=(_env("APPLE_BUNDLE_ID", "") or "").strip(),
            apple_environment=(_env("APPLE_ENVIRONMENT", "") or "").strip(),
            google_package_name=(_env("GOOGLE_PACKAGE_NAME", "") or "").strip(),
            google_push_audience=(_env("GOOGLE_PUSH_AUDIENCE", "") or "").strip(),
            google_push_service_account=(_env("GOOGLE_PUSH_SERVICE_ACCOUNT", "") or "").strip(),
            store_products_json=(_env("STORE_PRODUCTS", "") or "").strip(),
        )


#: The Google OAuth client the operator console signs in with. Not a secret: it is in every
#: page the console serves. ``config.py`` (the legacy app) carries the same default.
DEFAULT_CONSOLE_GOOGLE_CLIENT_ID = (
    "87789110323-5picq501c0834g6g0amjqqpk628jaoh2.apps.googleusercontent.com"
)


@dataclass(frozen=True, slots=True)
class ControlSettings:
    """The console's Super-Admin control center (docs/plans/console-control-center-plan.md).

    Every write there needs a step-up: a Google sign-in the person completed within
    ``step_up_max_age_s``, checked against ``google_client_ids``. The grant it buys lasts
    ``step_up_ttl_s``. ``writes_per_hour`` caps changes per Super Admin, counted from the change
    journal so every gateway worker sees the same count. ``rollback_watch_s`` is how long a
    change's deployment may stay unhealthy before it is rolled back.
    """

    google_client_ids: tuple[str, ...] = (DEFAULT_CONSOLE_GOOGLE_CLIENT_ID,)
    step_up_max_age_s: int = 300
    step_up_ttl_s: int = 300
    writes_per_hour: int = 30
    rollback_watch_s: int = 300
    #: The gateway's public URL (``https://aura-api.aureon-ai.tech``), for the scrape job and uptime
    #: checks the Monitoring tab tells you to create. Empty: the URL the request came in on.
    public_api_url: str = ""
    #: How long a GPU Space change may take to come back RUNNING before it is undone. Longer
    #: than ``rollback_watch_s``: a Space rebuilds its image and reloads its model.
    space_watch_s: int = 1200
    #: Run the rollback watcher in this gateway (staging/production only). Turn off only to stop
    #: automatic rollbacks while someone repairs a deployment by hand.
    reconciler_enabled: bool = True

    @classmethod
    def from_env(cls) -> "ControlSettings":
        ids = _list("CONTROL_GOOGLE_CLIENT_IDS") or tuple(
            filter(None, ((os.environ.get("GOOGLE_CLIENT_ID") or "").strip(),))
        )
        return cls(
            google_client_ids=ids or (DEFAULT_CONSOLE_GOOGLE_CLIENT_ID,),
            step_up_max_age_s=_int("CONTROL_STEP_UP_MAX_AGE_S", 300, minimum=30, maximum=900),
            step_up_ttl_s=_int("CONTROL_STEP_UP_TTL_S", 300, minimum=30, maximum=900),
            writes_per_hour=_int("CONTROL_WRITES_PER_HOUR", 30, minimum=1, maximum=500),
            rollback_watch_s=_int("CONTROL_ROLLBACK_WATCH_S", 300, minimum=60, maximum=3600),
            space_watch_s=_int("CONTROL_SPACE_WATCH_S", 1200, minimum=300, maximum=7200),
            public_api_url=(_env("CONTROL_PUBLIC_API_URL", "") or "").rstrip("/"),
            reconciler_enabled=_bool("CONTROL_RECONCILER", True),
        )


@dataclass(frozen=True, slots=True)
class EmailSettings:
    """Customer email over SMTP (SaaS P1-F1): invites, receipts, renewal and past-due notices.
    Off until configured; any transactional provider's SMTP endpoint works. The password is read
    from the env var named by ``smtp_password_env`` through a property, never a field."""

    enabled: bool = False
    #: e.g. ``AURA <billing@aureon-ai.tech>``; the domain needs SPF/DKIM for the provider.
    from_address: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password_env: str = "AURA_SMTP_PASSWORD"
    smtp_starttls: bool = True
    #: Where the customer app is served, for links in email (``/invite?token=...``).
    app_base_url: str = ""

    @property
    def smtp_password(self) -> str:
        return (os.environ.get(self.smtp_password_env, "") or "").strip()

    @classmethod
    def from_env(cls) -> "EmailSettings":
        return cls(
            enabled=_bool("EMAIL_ENABLED", False),
            from_address=(_env("EMAIL_FROM", "") or "").strip(),
            smtp_host=(_env("SMTP_HOST", "") or "").strip(),
            smtp_port=_int("SMTP_PORT", 587, minimum=1, maximum=65535),
            smtp_username=(_env("SMTP_USERNAME", "") or "").strip(),
            smtp_starttls=_bool("SMTP_STARTTLS", True),
            app_base_url=(_env("APP_BASE_URL", "") or "").strip(),
        )


@dataclass(frozen=True, slots=True)
class ReleaseSettings:
    """Which build this process actually is (BLOCK-03).

    Every field is injected at image build time and is immutable thereafter -- the point is to
    make "what revision is live?" answerable from a request rather than inferred from artefacts
    like a stale config key. A production audit dated the deployed build by noticing `/health`
    still advertised a settings field that had been deleted weeks earlier; that guesswork is
    what this replaces.

    Empty strings, not `None`, when nothing was injected: a build that forgot to pass the args
    must still boot (a local `docker build` or a `pip install` checkout has no SHA to give), and
    `validate()` is what refuses the unknown build in production instead. `/health/version` then
    reports `"revision": "unknown"` rather than a plausible-looking lie.

    Nothing secret belongs here. This is served unauthenticated so a deploy's own smoke test can
    assert the SHA it just shipped is the SHA now answering -- see the deploy workflow.
    """

    #: Full 40-character git commit SHA of the source the artefact was built from.
    git_sha: str = ""
    #: The ref that built it, e.g. "refs/heads/main". Informational.
    git_ref: str = ""
    #: RFC3339 build timestamp, as produced by the builder, not this process's clock.
    build_time: str = ""
    #: Opaque per-deployment id (CI run id). Distinguishes two deploys of one SHA.
    deployment_id: str = ""
    #: The HTTP surface this build serves. Bumped only by a breaking API change.
    api_version: str = "v3"
    #: Application version, kept in step with build_app's FastAPI `version`.
    app_version: str = "3.0.0"
    #: Contract version the Control Plane requires of an Inference Plane it talks to.
    inference_contract: str = "openai-compatible/v1"
    #: This process's replica (ADR-075). Deliberately left out of ``to_public_dict``.
    replica_id: str = ""

    #: Commit-SHA variables set by a PaaS build, tried in order when no build arg was passed.
    #: These are read from the bare environment, not through the AURA_ prefix, because the
    #: platform sets them and does not know about ours. Railway's git integration is the case
    #: that matters here: it builds the Dockerfile directly, never passes --build-arg, and
    #: exporting RAILWAY_GIT_COMMIT_SHA is the only identity it offers.
    PLATFORM_SHA_VARS: ClassVar[tuple[str, ...]] = (
        "RAILWAY_GIT_COMMIT_SHA",
        "RENDER_GIT_COMMIT",
        "HEROKU_SLUG_COMMIT",
        "FLY_MACHINE_VERSION",
        "VERCEL_GIT_COMMIT_SHA",
        "SOURCE_VERSION",
        "GITHUB_SHA",
    )
    PLATFORM_REF_VARS: ClassVar[tuple[str, ...]] = (
        "RAILWAY_GIT_BRANCH",
        "RENDER_GIT_BRANCH",
        "VERCEL_GIT_COMMIT_REF",
        "GITHUB_REF",
    )
    #: Which replica of the service this process belongs to (ADR-075), for the single-replica lease.
    #: Read bare like the SHA variables above; the host name is the last resort, so it is never empty.
    PLATFORM_REPLICA_VARS: ClassVar[tuple[str, ...]] = (
        "RAILWAY_REPLICA_ID",
        "FLY_MACHINE_ID",
        "HOSTNAME",
    )
    PLATFORM_DEPLOY_VARS: ClassVar[tuple[str, ...]] = (
        "RAILWAY_DEPLOYMENT_ID",
        "RENDER_SERVICE_ID",
        "HEROKU_RELEASE_VERSION",
        "FLY_ALLOC_ID",
        "GITHUB_RUN_ID",
    )

    @staticmethod
    def _first_set(names: tuple[str, ...]) -> str:
        import os

        for name in names:
            value = (os.environ.get(name) or "").strip()
            if value:
                return value
        return ""

    @staticmethod
    def _host_name() -> str:
        import platform

        return platform.node() or "unknown"

    @classmethod
    def from_env(cls) -> "ReleaseSettings":
        return cls(
            # An explicit build arg wins; a platform variable is the fallback, so a deploy path
            # nobody wired still reports a real revision instead of "unknown".
            git_sha=(_env("GIT_SHA", "") or "").strip() or cls._first_set(cls.PLATFORM_SHA_VARS),
            git_ref=(_env("GIT_REF", "") or "").strip() or cls._first_set(cls.PLATFORM_REF_VARS),
            build_time=(_env("BUILD_TIME", "") or "").strip(),
            deployment_id=(
                (_env("DEPLOYMENT_ID", "") or "").strip()
                or cls._first_set(cls.PLATFORM_DEPLOY_VARS)
            ),
            api_version=_env("API_VERSION", "v3") or "v3",
            app_version=_env("APP_VERSION", "3.0.0") or "3.0.0",
            inference_contract=(
                _env("INFERENCE_CONTRACT", "openai-compatible/v1") or "openai-compatible/v1"
            ),
            replica_id=(
                (_env("REPLICA_ID", "") or "").strip()
                or cls._first_set(cls.PLATFORM_REPLICA_VARS)
                or cls._host_name()
            ),
        )

    @property
    def identified(self) -> bool:
        """True when this build can name its own source commit."""
        return bool(self.git_sha)

    @property
    def revision(self) -> str:
        """Short, human-facing revision, or the honest admission that there isn't one."""
        return self.git_sha[:12] if self.git_sha else "unknown"

    def to_public_dict(self) -> dict[str, str | bool]:
        """The payload `/health/version` serves. Deliberately contains no secret."""
        return {
            "app_version": self.app_version,
            "api_version": self.api_version,
            "revision": self.revision,
            "git_sha": self.git_sha,
            "git_ref": self.git_ref,
            "build_time": self.build_time,
            "deployment_id": self.deployment_id,
            "inference_contract": self.inference_contract,
            "identified": self.identified,
        }


# --------------------------------------------------------------------------------------
# Root
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ServerRunTurnSettings:
    """Server-run turns (ADR-072 decision 1): ``POST /chat/stream`` with ``detach=true`` hands the turn
    to a runner that survives the sender's disconnect; a device follows it by sequence number.

    **Off by default.** With ``enabled=False`` the stream behaves exactly as before and a request
    with ``detach=true`` is refused (400 ``server_run_disabled``).
    """

    enabled: bool = False
    #: How long a run's frames and record stay readable after its last activity.
    log_ttl_s: int = 172_800
    #: Frames kept per run; older ones are dropped and a follower is told (``gap``).
    max_frames: int = 5000
    #: Hard ceiling on one run; it then fails with ``run_timeout``.
    max_run_s: int = 1800
    #: How often the running process refreshes the run's heartbeat, and how long a silent run is
    #: believed. A ``running`` run whose heartbeat is older reads as ``interrupted`` (its worker died).
    heartbeat_s: int = 10
    stale_after_s: int = 60
    #: Longest a ``/chat/runs/{id}/events`` long-poll waits for a new frame.
    follow_max_wait_s: int = 25

    def __post_init__(self) -> None:
        if self.stale_after_s < 3 * self.heartbeat_s:
            raise ConfigurationError(
                "AURA_SERVER_RUN_TURNS_STALE_AFTER_S must be at least 3 x AURA_SERVER_RUN_TURNS_HEARTBEAT_S",
                details={"stale_after_s": self.stale_after_s, "heartbeat_s": self.heartbeat_s},
            )

    @classmethod
    def from_env(cls) -> "ServerRunTurnSettings":
        return cls(
            enabled=_bool("SERVER_RUN_TURNS_ENABLED", False),
            log_ttl_s=_int("SERVER_RUN_TURNS_LOG_TTL_S", 172_800, minimum=60, maximum=30 * 86_400),
            max_frames=_int("SERVER_RUN_TURNS_MAX_FRAMES", 5000, minimum=10, maximum=100_000),
            max_run_s=_int("SERVER_RUN_TURNS_MAX_RUN_S", 1800, minimum=10, maximum=86_400),
            heartbeat_s=_int("SERVER_RUN_TURNS_HEARTBEAT_S", 10, minimum=1, maximum=300),
            stale_after_s=_int("SERVER_RUN_TURNS_STALE_AFTER_S", 60, minimum=3, maximum=3600),
            follow_max_wait_s=_int("SERVER_RUN_TURNS_FOLLOW_MAX_WAIT_S", 25, minimum=1, maximum=60),
        )


@dataclass(frozen=True, slots=True)
class ApprovalHoldSettings:
    """Approval hold and restore for Engineer sessions (ADR-072 decision 3, WP-06).

    **Off by default.** With ``enabled=False`` a held call waits one hour (a background task's
    day, as before) and a cloud workspace is saved by the plain turn-end save. With it on, an
    Engineer turn that pauses for approval waits ``engineer_ttl_s`` (24 h), its cloud workspace is
    saved and the sandbox released, and Approve restores it before the approved call runs.
    Copilot (every other persona) is unchanged.
    """

    enabled: bool = False
    #: How long an Engineer hold stays valid.
    engineer_ttl_s: int = 86_400
    #: Tries at saving and releasing the workspace when the turn that paused ends, and the pause
    #: between them. A failed save never destroys anything: the sandbox is left running.
    release_attempts: int = 3
    release_retry_s: float = 5.0
    #: How long a finished hold's record is kept after it expires, so Approve can say "expired"
    #: and not "unknown".
    grace_s: int = 7 * 86_400

    @classmethod
    def from_env(cls) -> "ApprovalHoldSettings":
        return cls(
            enabled=_bool("APPROVAL_HOLD_ENABLED", False),
            engineer_ttl_s=_int("APPROVAL_HOLD_ENGINEER_TTL_S", 86_400, minimum=3600, maximum=7 * 86_400),
            release_attempts=_int("APPROVAL_HOLD_RELEASE_ATTEMPTS", 3, minimum=1, maximum=10),
            release_retry_s=float(_int("APPROVAL_HOLD_RELEASE_RETRY_S", 5, minimum=0, maximum=600)),
            grace_s=_int("APPROVAL_HOLD_GRACE_S", 7 * 86_400, minimum=0, maximum=90 * 86_400),
        )


@dataclass(frozen=True, slots=True)
class ParallelAgentsSettings:
    """Several agents on one coding task at the same time (ADR-090).

    **Off by default.** With ``enabled=False`` nobody's task is divided, except that the accounts in
    ``test_accounts`` may try it first. The lists name configured providers (``AURA_LLM_PROVIDERS``),
    first choice first, for each rating the main agent can give a part; the main agent rates, this
    table chooses. With no name that exists here, no task is divided.
    """

    enabled: bool = False
    #: Account ids, as the console's People page shows them.
    test_accounts: tuple[str, ...] = ()
    simple: tuple[str, ...] = ()
    reading: tuple[str, ...] = ()
    medium: tuple[str, ...] = ()
    hard: tuple[str, ...] = ()
    #: What one divided task may cost before it stops and asks the person. Every other limit (the
    #: person's own, each provider's day) still applies.
    task_limit_usd: float = 1.0

    def on_for(self, user_id: str) -> bool:
        return self.enabled or user_id in self.test_accounts

    @property
    def configured(self) -> bool:
        """Whether anybody's task may be divided on this deployment."""
        return self.enabled or bool(self.test_accounts)

    @property
    def provider_names(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.simple, *self.reading, *self.medium, *self.hard)))

    def problems(self) -> list[str]:
        found: list[str] = []
        bad = sum(1 for entry in self.test_accounts if not _ACCOUNT_ID.fullmatch(entry))
        if bad:
            found.append(f"AURA_PARALLEL_AGENTS_TEST_ACCOUNTS has {bad} entries that are not account ids: "
                         "list the ids shown on the console's People page, separated by commas")
        if self.configured and not self.provider_names:
            found.append("AURA_PARALLEL_AGENTS_* is on but names no provider for any part: set "
                         "AURA_PARALLEL_AGENTS_MEDIUM at least")
        return found

    @classmethod
    def from_env(cls) -> "ParallelAgentsSettings":
        return cls(
            enabled=_bool("PARALLEL_AGENTS_ENABLED", False),
            test_accounts=_list("PARALLEL_AGENTS_TEST_ACCOUNTS"),
            simple=_list("PARALLEL_AGENTS_SIMPLE"),
            reading=_list("PARALLEL_AGENTS_READING"),
            medium=_list("PARALLEL_AGENTS_MEDIUM"),
            hard=_list("PARALLEL_AGENTS_HARD"),
            task_limit_usd=_float("PARALLEL_AGENTS_TASK_LIMIT_USD", 1.0, minimum=0.05, maximum=20.0),
        )


@dataclass(frozen=True, slots=True)
class CareSettings:
    """System care: AURA looks at its own logs, failed requests, checks and health (ADR-093).

    **Off by default.** ``enabled`` is set on the gateway and on the runner (``care_service.py``), which is a
    service of its own. The other three are the runner's alone: without one of them it goes on without that source,
    and the console says which it reads.
    """

    enabled: bool = False
    #: A Railway project token. It can also change the project, because Railway has no read-only one; the runner
    #: sends queries only. Set it on the runner and nowhere else.
    railway_token: str = field(default="", repr=False)
    #: ``owner/name`` of the public repository, for the checks on main and the map. No key is used.
    github_repo: str = ""
    #: AURA's own public address, for the health look, such as ``https://api.example.com``.
    gateway_url: str = ""

    def problems(self) -> list[str]:
        found: list[str] = []
        if self.github_repo and not re.fullmatch(r"[\w.\-]+/[\w.\-]+", self.github_repo):
            found.append("AURA_CARE_GITHUB_REPO must be owner/name")
        if self.gateway_url and not self.gateway_url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            found.append("AURA_CARE_GATEWAY_URL must start with https://")
        return found

    @classmethod
    def from_env(cls) -> "CareSettings":
        return cls(
            enabled=_bool("CARE_ENABLED", False),
            railway_token=(_env("CARE_RAILWAY_TOKEN", "") or "").strip(),
            github_repo=(_env("CARE_GITHUB_REPO", "") or "").strip(),
            gateway_url=(_env("CARE_GATEWAY_URL", "") or "").strip().rstrip("/"),
        )


@dataclass(frozen=True, slots=True)
class AuraSettings:
    environment: Environment = Environment.LOCAL
    debug: bool = False
    llm: LLMSettings = field(default_factory=LLMSettings)
    knowledge: KnowledgeSettings = field(default_factory=KnowledgeSettings)
    cag: CagSettings = field(default_factory=CagSettings)
    memory: MemorySettings = field(default_factory=MemorySettings)
    safety: SafetySettings = field(default_factory=SafetySettings)
    tools: ToolSettings = field(default_factory=ToolSettings)
    reasoning: ReasoningSettings = field(default_factory=ReasoningSettings)
    observability: ObservabilitySettings = field(default_factory=ObservabilitySettings)
    security: SecuritySettings = field(default_factory=SecuritySettings)
    infrastructure: InfrastructureSettings = field(default_factory=InfrastructureSettings)
    learning: LearningSettings = field(default_factory=LearningSettings)
    voice: VoiceSettings = field(default_factory=VoiceSettings)
    vision: VisionSettings = field(default_factory=VisionSettings)
    chat_files: ChatFilesSettings = field(default_factory=ChatFilesSettings)
    file_reader: FileReaderSettings = field(default_factory=FileReaderSettings)
    mcp: McpSettings = field(default_factory=McpSettings)
    open_tools: OpenToolsSettings = field(default_factory=OpenToolsSettings)
    generated_documents: GeneratedDocumentsSettings = field(default_factory=GeneratedDocumentsSettings)
    pdf: PdfSettings = field(default_factory=PdfSettings)
    advisories: AdvisorySettings = field(default_factory=AdvisorySettings)
    push: PushSettings = field(default_factory=PushSettings)
    cloud_sessions: CloudSessionSettings = field(default_factory=CloudSessionSettings)
    skills: SkillSettings = field(default_factory=SkillSettings)
    agent_routing: AgentRoutingSettings = field(default_factory=AgentRoutingSettings)
    cloud_clone: CloudCloneSettings = field(default_factory=CloudCloneSettings)
    cloud_retention: CloudRetentionSettings = field(default_factory=CloudRetentionSettings)
    ops: OpsSettings = field(default_factory=OpsSettings)
    adaptation: AdaptationSettings = field(default_factory=AdaptationSettings)
    github: GitHubSettings = field(default_factory=GitHubSettings)
    sandbox: SandboxSettings = field(default_factory=SandboxSettings)
    agent_tasks: AgentTaskSettings = field(default_factory=AgentTaskSettings)
    usage: UsageSettings = field(default_factory=UsageSettings)
    release: ReleaseSettings = field(default_factory=ReleaseSettings)
    tenancy: TenancySettings = field(default_factory=TenancySettings)
    billing: BillingSettings = field(default_factory=BillingSettings)
    email: EmailSettings = field(default_factory=EmailSettings)
    control: ControlSettings = field(default_factory=ControlSettings)
    extraction: ExtractionSettings = field(default_factory=ExtractionSettings)
    generated_media: GeneratedMediaSettings = field(default_factory=GeneratedMediaSettings)
    image_generation: ImageGenerationSettings = field(default_factory=ImageGenerationSettings)
    server_run_turns: ServerRunTurnSettings = field(default_factory=ServerRunTurnSettings)
    company_ask: CompanyAskSettings = field(default_factory=CompanyAskSettings)
    approval_hold: ApprovalHoldSettings = field(default_factory=ApprovalHoldSettings)
    parallel_agents: ParallelAgentsSettings = field(default_factory=ParallelAgentsSettings)
    care: CareSettings = field(default_factory=CareSettings)

    @classmethod
    def from_env(cls) -> "AuraSettings":
        raw_env = (_env("ENVIRONMENT", "local") or "local").lower()
        try:
            environment = Environment(raw_env)
        except ValueError as exc:
            raise ConfigurationError(
                "AURA_ENVIRONMENT is not a known environment",
                details={"value": raw_env, "supported": [e.value for e in Environment]},
            ) from exc
        return cls(
            environment=environment,
            # Unprefixed DEBUG_MODE is the legacy v1 flag (config.Settings).
            # Honour it here so production boot fails closed even when only
            # that name is set — AURA_DEBUG alone used to leave the v1 mock
            # user path open.
            debug=_bool("DEBUG", False) or _bool_aliased("DEBUG_MODE", False),
            llm=LLMSettings.from_env(),
            knowledge=KnowledgeSettings.from_env(),
            cag=CagSettings.from_env(),
            memory=MemorySettings.from_env(),
            safety=SafetySettings.from_env(),
            tools=ToolSettings.from_env(),
            reasoning=ReasoningSettings.from_env(),
            observability=ObservabilitySettings.from_env(),
            security=SecuritySettings.from_env(),
            infrastructure=InfrastructureSettings.from_env(),
            learning=LearningSettings.from_env(),
            voice=VoiceSettings.from_env(),
            vision=VisionSettings.from_env(),
            chat_files=ChatFilesSettings.from_env(),
            file_reader=FileReaderSettings.from_env(),
            mcp=McpSettings.from_env(),
            open_tools=OpenToolsSettings.from_env(),
            generated_documents=GeneratedDocumentsSettings.from_env(),
            pdf=PdfSettings.from_env(),
            advisories=AdvisorySettings.from_env(),
            push=PushSettings.from_env(),
            cloud_sessions=CloudSessionSettings.from_env(),
            skills=SkillSettings.from_env(),
            agent_routing=AgentRoutingSettings.from_env(),
            cloud_clone=CloudCloneSettings.from_env(),
            cloud_retention=CloudRetentionSettings.from_env(),
            ops=OpsSettings.from_env(),
            adaptation=AdaptationSettings.from_env(),
            github=GitHubSettings.from_env(),
            sandbox=SandboxSettings.from_env(),
            agent_tasks=AgentTaskSettings.from_env(),
            usage=UsageSettings.from_env(),
            release=ReleaseSettings.from_env(),
            tenancy=TenancySettings.from_env(),
            billing=BillingSettings.from_env(),
            email=EmailSettings.from_env(),
            control=ControlSettings.from_env(),
            extraction=ExtractionSettings.from_env(),
            generated_media=GeneratedMediaSettings.from_env(),
            image_generation=ImageGenerationSettings.from_env(),
            server_run_turns=ServerRunTurnSettings.from_env(),
            company_ask=CompanyAskSettings.from_env(),
            approval_hold=ApprovalHoldSettings.from_env(),
            parallel_agents=ParallelAgentsSettings.from_env(),
            care=CareSettings.from_env(),
        )

    # -- validation --------------------------------------------------------------------

    def validate(self) -> None:
        """Fail fast on unsafe or incoherent configuration.

        Called once at startup. Every check here corresponds to a real finding in
        ``docs/analysis/06-security-report.md``; a running process should never be in a state
        where one of these is violated.
        """
        problems: list[str] = []

        if self.reasoning.default_plan_mode not in ("", "auto", "plan", "fast", "review"):
            problems.append("AURA_REASONING_DEFAULT_PLAN_MODE must be empty, auto, plan, fast or review")

        # TL-001 / SEC-TL-02: the ops read tools see the operator's logs, metrics and CI, which hold
        # every tenant's data. They are for staff only, so the list may name staff roles and nothing
        # else (User and Premium are customers; Moderator is not an operator role either), and a
        # configured source with nobody able to use it is a mistake worth stopping at boot.
        outside_staff = [r for r in self.security.ops_read_roles if r not in OPS_READ_STAFF_ROLES]
        if outside_staff:
            problems.append(
                f"AURA_OPS_READ_ROLES cannot contain {', '.join(sorted(outside_staff))}: query_telemetry, "
                "check_platform_health and list_workflow_runs read the operator's own telemetry, which "
                f"holds every tenant's data; they are for staff roles only ({', '.join(sorted(OPS_READ_STAFF_ROLES))})")
        ops = self.ops
        if not self.security.ops_read_roles and (
            ops.reads_operator_telemetry or ops.platform_origins or ops.deploy_workflows
        ):
            problems.append(
                "AURA_OPS_READ_ROLES is empty but an AURA_OPS_* source is configured: the operator tools "
                "would be registered and no role could use them. Name a staff role or unset the source")

        if self.security.engineer_for_customers:
            # SaaS P1-E: a customer's Engineer runs on their own computer only. Each of these
            # would hand customers something that belongs to the operator or is not built for them.
            # ADR-072 decision 2: the server sandbox is no longer refused here. Whether a given
            # customer may use it is decided on every request (``tools/cloud_gate.py``): their
            # plan, ``AURA_SANDBOX_CUSTOMERS_ENABLED`` (default off), their own GitHub, consent,
            # allowance and capacity. Everything below stays a startup refusal.
            if self.sandbox.enabled and self.sandbox.customers_enabled and not self.github.oauth_enabled:
                problems.append("AURA_SANDBOX_CUSTOMERS_ENABLED needs AURA_GITHUB_OAUTH_ENABLED: a "
                                "customer's cloud session uses their own GitHub, never a shared token")
            if self.sandbox.enabled and self.sandbox.test_accounts and not self.github.oauth_enabled:
                problems.append("AURA_SANDBOX_TEST_ACCOUNTS needs AURA_GITHUB_OAUTH_ENABLED: a test "
                                "account's cloud session uses its own GitHub, never a shared token")
            if self.github.enabled and not self.github.oauth_enabled:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_GITHUB_OAUTH_ENABLED (or GitHub off): "
                                "AURA_GITHUB_ENABLED alone shares the operator's token with every customer")
            if self.mcp.enabled:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_MCP_ENABLED=false: MCP servers are "
                                "the operator's and would be reachable by every customer's Engineer")
            if "User" in self.security.engineer_agent_roles:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS cannot be combined with User in "
                                "AURA_ENGINEER_AGENT_ROLES: that grant would skip every plan check")
            if not self.tools.require_confirmation_for_side_effects:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_TOOLS_REQUIRE_CONFIRMATION=true: "
                                "per-call confirmation stays mandatory for customers (ADR-006)")
            # Tools that exist only because the operator configured something. A customer's plan
            # grants `engineer_agent`, which is all the Engineer persona's grant asks for, so each of
            # these would be offered to every paying customer (audit AG-006).
            if self.ops.reads_operator_telemetry:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_OPS_LOKI_URL, AURA_OPS_PROMETHEUS_URL, "
                                "AURA_OPS_TEMPO_URL and AURA_OPS_RAILWAY_* unset: query_telemetry reads the "
                                "operator's logs and metrics with the operator's token, and those hold every "
                                "other customer's data")
            if self.open_tools.exec_enabled:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_OPEN_EXEC_TOOLS_ENABLED=false: "
                                "generate_and_run_tests runs code in a child of the gateway process, as the "
                                "gateway's user, with its environment and secrets in reach")
            if self.tools.files_root:
                problems.append("AURA_ENGINEER_FOR_CUSTOMERS needs AURA_TOOLS_FILES_ROOT unset: list_files, "
                                "read_file and the workspace readers would show every customer the one "
                                "operator directory")

        if self.email.enabled and not (self.email.smtp_host and self.email.from_address and self.email.app_base_url):
            problems.append("AURA_EMAIL_ENABLED needs AURA_SMTP_HOST, AURA_EMAIL_FROM and AURA_APP_BASE_URL")

        if self.tools.user_max_parallel > self.tools.max_parallel:
            problems.append(
                "AURA_TOOLS_USER_MAX_PARALLEL must be <= AURA_TOOLS_MAX_PARALLEL "
                f"({self.tools.user_max_parallel} > {self.tools.max_parallel})")
        if self.generated_documents.max_document_bytes > self.generated_documents.max_total_bytes:
            problems.append(
                "AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES must be <= AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES "
                f"({self.generated_documents.max_document_bytes} > {self.generated_documents.max_total_bytes})")
        root = self.tools.files_root
        if root and (not root.startswith("/") or root.rstrip("/") == "" or ".." in root.split("/")):
            problems.append("AURA_TOOLS_FILES_ROOT must be an absolute path that is not '/' and has no '..'")
        if self.tools.files_per_user and not root:
            problems.append("AURA_TOOLS_FILES_PER_USER needs AURA_TOOLS_FILES_ROOT")
        if (self.reasoning.background_delegation_enabled
                and self.reasoning.agent_task_deadline_s < self.reasoning.engineer_loop_deadline_s + 60):
            # NFR-003 / G-18. Unlike the queue's check below this one refuses: the background manager
            # cuts a task off at this deadline, the Engineer is a delegation target, and a child cut
            # off first is lost work rather than a loop that stopped itself. The flag is off by default,
            # so no existing deployment meets this.
            problems.append(
                "AURA_REASONING_AGENT_TASK_DEADLINE_S must be at least AURA_REASONING_ENGINEER_LOOP_DEADLINE_S "
                f"plus 60 s when background delegation is on ({int(self.reasoning.agent_task_deadline_s)} < "
                f"{int(self.reasoning.engineer_loop_deadline_s) + 60})")
        if (self.agent_tasks.enabled
                and self.agent_tasks.task_timeout_s < self.reasoning.engineer_loop_deadline_s + 60):
            # A warning, not a refusal: a deployment may choose short tasks on purpose.
            logger.warning(
                "AURA_AGENT_TASKS_TIMEOUT_S (%ss) is below the Engineer loop deadline "
                "(AURA_REASONING_ENGINEER_LOOP_DEADLINE_S, %ss) plus 60 s: a long Engineer task is "
                "cut off by the queue before the loop can stop on its own",
                int(self.agent_tasks.task_timeout_s), int(self.reasoning.engineer_loop_deadline_s),
            )
        if self.tools.web_search_url:
            from ..domain.network import validate_search_url

            try:
                validate_search_url(self.tools.web_search_url)
            except ValueError as exc:
                problems.append(str(exc))
        if self.tools.policy_file and not self.tools.policy_file.startswith("/"):
            problems.append("AURA_TOOL_POLICY_FILE must be an absolute path")
        if self.tools.autonomy_default not in ("strict", "standard"):
            problems.append("AURA_AUTONOMY_DEFAULT must be 'strict' or 'standard'")
        for host in self.sandbox.allowed_egress_hosts:
            problem = egress_host_problem(host)
            if problem:
                problems.append(f"AURA_SANDBOX_ALLOWED_EGRESS_HOSTS entry {host!r}: {problem}")
        if len(self.sandbox.allowed_egress_hosts) > 100:
            problems.append("AURA_SANDBOX_ALLOWED_EGRESS_HOSTS lists more than 100 hosts")
        problems.extend(self.sandbox.broker_problems())
        problems.extend(self.sandbox.test_account_problems())
        problems.extend(self.parallel_agents.problems())
        problems.extend(self.care.problems())
        for host in self.tools.http_allowed_hosts:
            if host.strip() == "*":
                continue  # any public host (ADR-042, amendment 1); the only wildcard there is
            if "://" in host or "/" in host or "*" in host or ":" in host:
                problems.append(
                    f"AURA_TOOLS_HTTP_ALLOWED_HOSTS entry {host!r} must be a bare host name "
                    "(no scheme, path, port or wildcard), or `*` on its own for any public host"
                )

        if self.billing.apple_environment not in ("", "Production", "Sandbox"):
            problems.append("billing.apple_environment must be Production, Sandbox or empty")
        if self.billing.google_package_name and not self.billing.google_configured:
            # SaaS P1-D2: half a Play configuration would 503 every RTDN push, and Pub/Sub would
            # retry them for a week before dropping them.
            problems.append("billing.google_package_name needs AURA_GOOGLE_PUSH_AUDIENCE, "
                            "AURA_GOOGLE_PUSH_SERVICE_ACCOUNT and the Play credentials JSON")

        if self.infrastructure.cache_backend == "memory" and self.infrastructure.workers > 1:
            # AG-031: the cache port carries run cancellation, idempotency keys, approval state and
            # rate-limit counters. In memory each worker has its own copy, so with several of them a
            # cancel reaches one process and the rest keep going, a retried key is accepted again,
            # and every limit is multiplied. Wrong in any environment, not only production-like ones.
            problems.append(
                f"infrastructure.cache_backend is 'memory' but AURA_WORKERS={self.infrastructure.workers}: "
                "each worker would keep its own cancellation, idempotency and rate-limit state "
                "(set AURA_CACHE_BACKEND=redis and AURA_REDIS_URL, or run one worker)"
            )

        if self.environment.is_production_like:
            # R14 / TL-005: a shared files root lets every user's turn read every other user's files.
            if (self.tools.files_root and not self.tools.files_per_user
                    and not self.tools.files_shared_acknowledged):
                problems.append(
                    "AURA_TOOLS_FILES_ROOT is one directory shared by every user: set "
                    "AURA_TOOLS_FILES_PER_USER=true (each user gets their own directory), or set "
                    "AURA_TOOLS_FILES_SHARED_ACKNOWLEDGED=true if sharing it is intended")
            # UX-032 / R8: the headline of a held action would show on a lock screen.
            if self.push.include_detail:
                problems.append(
                    "AURA_PUSH_INCLUDE_DETAIL must be false in staging/production: a push shows on a lock "
                    "screen, so its text stays generic")
            # SEC-05: a single debug flag currently turns every endpoint into an
            # unauthenticated one operating as a fixed mock user.
            if self.debug:
                problems.append("debug must be false in staging/production")
            if not self.security.require_auth:
                problems.append("security.require_auth must be true in staging/production")
            if self.security.allow_mock_auth:
                problems.append("security.allow_mock_auth must be false in staging/production")
            if self.security.allow_mock_attestation:
                problems.append(
                    "security.allow_mock_attestation must be false in staging/production"
                )
            if not self.safety.enabled:
                problems.append("safety.enabled must be true in staging/production")
            paymob = self.billing.payment_provider == "paymob"
            if self.billing.enabled and paymob and not self.billing.paymob_configured:
                problems.append("billing.enabled with AURA_PAYMENT_PROVIDER=paymob needs AURA_PAYMOB_PUBLIC_KEY, "
                                "AURA_PAYMOB_SECRET_KEY, AURA_PAYMOB_API_KEY, AURA_PAYMOB_HMAC_SECRET and "
                                "AURA_PAYMOB_INTEGRATION_IDS")
            if (self.environment is Environment.PRODUCTION and self.billing.enabled and paymob
                    and self.billing.paymob_test_mode and not self.billing.paymob_allow_test):
                # As Fawry's sandbox below: test keys grant plans for test cards nobody pays for.
                problems.append("billing in production uses Paymob test keys; set live keys, or "
                                "AURA_PAYMOB_ALLOW_TEST=true if that is intended")
            if self.billing.enabled and not paymob and not self.billing.fawry_configured:
                # SaaS P1-D1: billing on with no merchant credentials would answer every checkout
                # with the in-memory fake provider -- payments nobody can actually make.
                problems.append("billing.enabled needs AURA_FAWRY_MERCHANT_CODE and AURA_FAWRY_SECURE_KEY")
            if (self.environment is Environment.PRODUCTION and self.billing.enabled and not paymob
                    and "fawrystaging" in self.billing.fawry_base_url.lower() and not self.billing.fawry_allow_sandbox):
                # SEC-001 (F-03): an unset AURA_FAWRY_BASE_URL falls back to Fawry's sandbox, where
                # live credentials fail every checkout and sandbox ones grant plans for fake money.
                # Staging is meant to use the sandbox, so only production refuses it.
                problems.append("billing in production points at Fawry's sandbox; set AURA_FAWRY_BASE_URL to "
                                "Fawry's live address, or AURA_FAWRY_ALLOW_SANDBOX=true if that is intended")
            if not self.security.rate_limit_enabled:
                problems.append("security.rate_limit_enabled must be true in staging/production")
            if not self.security.audit_enabled:
                problems.append("security.audit_enabled must be true in staging/production")
            # The hash embedder (llm/embeddings.py::HashEmbeddingProvider) is not semantic: two
            # paraphrases with no shared character n-grams score near zero, so retrieval and
            # memory recall "work" while returning the wrong chunks. Its own docstring has
            # always said this check exists; until audit FSA-031 nothing enforced it. It is the
            # default so the no-model test suite runs, which is exactly why production must
            # name a real embedder explicitly (AURA_EMBEDDING_PROVIDER=sentence-transformers,
            # or a configured OpenAI-compatible provider name).
            if self.llm.embedding_provider == "local-embeddings" or (
                self.llm.embedding_model == "hash-embed-v1"
            ):
                problems.append(
                    "llm.embedding_provider 'local-embeddings' / model 'hash-embed-v1' is the "
                    "non-semantic hash embedder and must not run in staging/production: set "
                    "AURA_EMBEDDING_PROVIDER (sentence-transformers or a configured provider) "
                    "and AURA_EMBEDDING_MODEL"
                )
            # BLOCK-03: a production process that cannot name its own source commit makes every
            # later question harder -- "is the fix deployed?", "what is this incident running?",
            # "did the rollback take?".
            #
            # This was briefly a boot failure, and that was wrong. It took down a working
            # deployment: Railway builds this Dockerfile through its own git integration and
            # never passes the build args, so AURA_GIT_SHA was empty, validate() raised, and the
            # container crash-looped until Railway gave up and served 502 to every request.
            #
            # The severity does not justify it. Every other check in this block prevents a
            # security or data-loss outcome that is *worse* than not serving -- mock auth,
            # plaintext secrets, an in-memory system of record. An unidentified build is a
            # diagnosability problem, and serving users from a build you cannot name beats
            # serving nobody. A feature whose whole purpose is to make incidents easier to
            # diagnose must never be able to cause one.
            if not self.release.identified:
                logger.warning(
                    "release identity is not injected: this process cannot report which commit "
                    "it was built from, so /health/version will read 'unknown' and a deploy "
                    "cannot be verified. Pass --build-arg GIT_SHA=$(git rev-parse HEAD), or set "
                    "AURA_GIT_SHA. On Railway/Render/Heroku/Fly the platform's own commit "
                    "variable is picked up automatically -- see ReleaseSettings.from_env.",
                    extra={"environment": str(self.environment)},
                )
            # Agent tasks keep their record, stored request, delivered ZIP and attachments in the
            # cache. With the in-memory cache a restart (every deploy) erases all of them, and a
            # retry then answers "the task's request is no longer stored". A warning, not a
            # refusal: whether a given deployment has Redis is the operator's to confirm, and
            # /health/ready reports it (`task_store.durable`).
            if self.agent_tasks.enabled and self.infrastructure.cache_backend == "memory":
                logger.warning(
                    "AURA_CACHE_BACKEND is 'memory' while agent tasks are enabled: task records, "
                    "their stored requests, ZIP deliveries and attachments are lost on every "
                    "restart, so a task interrupted by a deploy cannot be retried. Set "
                    "AURA_CACHE_BACKEND=redis and AURA_REDIS_URL.",
                    extra={"environment": str(self.environment)},
                )
            # In-memory stores lose all data on restart -- never acceptable as a system of record.
            for label, backend in (
                ("vector_backend", self.infrastructure.vector_backend),
                ("document_backend", self.infrastructure.document_backend),
                ("memory_backend", self.infrastructure.memory_backend),
            ):
                if backend == "memory":
                    problems.append(
                        f"infrastructure.{label} must not be 'memory' in staging/production "
                        "(data would be lost on every restart)"
                    )
            # KAN-77: the cache port carries run cancellation, idempotency keys, approval
            # state, rate-limit counters and sandbox/agent-task records. In memory it is private
            # to one process, so with several workers (or a restart) those silently diverge.
            if self.infrastructure.cache_backend == "memory":
                problems.append(
                    "infrastructure.cache_backend must not be 'memory' in staging/production "
                    "(rate limits, idempotency and cancellation state would be per-process "
                    "and lost on every restart): set AURA_CACHE_BACKEND=redis and AURA_REDIS_URL"
                )
            # P1.2/P5.1: server-side encryption at rest is fail-closed here. Without a key the
            # stores would silently write memories and personal-OS records in plaintext -- the
            # exact state this control exists to prevent -- so a missing key refuses to start
            # rather than degrading. (Dev/test run without one; see container.build_field_cipher.)
            if not data_encryption_keys():
                problems.append(
                    f"{DATA_ENCRYPTION_KEYS_ENV} must be set in staging/production -- memory "
                    "content and personal-OS record fields are encrypted at rest with it "
                    "(deploy/scripts/bootstrap-secrets.sh generates one)"
                )
            if self.observability.trace_content_sampling > 0.0:
                problems.append(
                    "observability.trace_content_sampling must be 0 in staging/production "
                    "unless explicitly reviewed -- it persists prompt and output text"
                )

        for position, key in enumerate(data_encryption_keys()):
            if not _is_fernet_key(key):
                problems.append(
                    f"{DATA_ENCRYPTION_KEYS_ENV} entry {position} is not a valid Fernet key "
                    "(32 url-safe base64-encoded bytes)"
                )
        if len(set(data_encryption_keys())) != len(data_encryption_keys()):
            problems.append(f"{DATA_ENCRYPTION_KEYS_ENV} lists the same key more than once")

        # ADR-008: this must never be enabled. The setting exists so its absence is explicit and
        # testable rather than merely undocumented.
        if self.learning.finetune_auto_launch:
            problems.append(
                "learning.finetune_auto_launch is not permitted: promoting a fine-tune requires "
                "a recorded human approval (see docs/architecture/008-human-in-the-loop-learning.md)"
            )

        enabled = self.llm.enabled_providers
        if not enabled:
            problems.append("at least one LLM provider must be configured and enabled")
        names = [p.name for p in self.llm.providers]
        if len(names) != len(set(names)):
            problems.append("LLM provider names must be unique")
        if self.environment.is_production_like and any(p.kind == "echo" for p in enabled):
            problems.append("the 'echo' test provider must not be enabled in staging/production")

        for provider in enabled:
            # api_key_env stays supported: a self-hosted vLLM or LocalAI instance can require a
            # bearer token, and that token still must not live in settings. What is no longer
            # possible is a provider whose *purpose* is a third-party key.
            if provider.api_key_env and not os.environ.get(provider.api_key_env):
                problems.append(
                    f"provider {provider.name!r} references {provider.api_key_env} which is unset"
                )

        # Note on what is deliberately *not* checked here: there is no "every provider must be
        # local" gate. `is_local` is a routing hint consumed by the local_first policy and by
        # per-request require_local -- it defaults to false, so gating boot on it would reject
        # every correctly configured deployment that had not set an extra flag, and a control that
        # breaks the correct configuration is a control that gets switched off. Self-hosting is
        # enforced where it can be enforced without false positives: the vendor adapters are gone,
        # the SDKs fail the architecture tests, and ProviderConfig refuses a hosted base_url.

        if self.infrastructure.vector_backend == "qdrant" and not self.infrastructure.qdrant_url:
            problems.append("vector_backend='qdrant' requires AURA_QDRANT_URL")
        problems.extend(global_corpus_inference_problems(self.knowledge, self.infrastructure, self.llm))
        if self.infrastructure.cache_backend == "redis" and not self.infrastructure.redis_url:
            problems.append("cache_backend='redis' requires AURA_REDIS_URL")
        if (
            self.infrastructure.document_backend == "postgres"
            or self.infrastructure.memory_backend == "postgres"
        ) and not self.infrastructure.database_url:
            problems.append("postgres backends require AURA_DATABASE_URL")

        if self.observability.tracing_enabled and not self.observability.otlp_endpoint:
            problems.append("tracing_enabled requires AURA_OTLP_ENDPOINT")

        problems.extend(self.extraction.problems())
        problems.extend(self.generated_media.problems())
        # Not ``image_generation.problems()``: a picture switch turned on before its Cloudflare id
        # and token are set must not stop the whole service from starting (it did, 2026-12-20).
        # The container leaves pictures off and the console's Generated media page says why.

        if problems:
            raise ConfigurationError(
                f"invalid configuration for environment={self.environment}",
                details={"problems": problems},
            )

    # -- introspection -----------------------------------------------------------------

    def as_dict(self, *, redact: bool = True) -> dict[str, Any]:
        """Serialisable view for the admin config endpoint and startup logs.

        Secrets are never present: ``ProviderConfig`` stores only the *name* of the environment
        variable holding a key, and ``api_key`` is a property that is not a dataclass field, so
        it cannot be reached by this walk even accidentally. With ``redact=True`` (the default),
        URL userinfo is stripped so a DSN password cannot appear in ``/admin/status``.
        Pass ``redact=False`` when a local diff needs the raw URLs.
        """

        def encode(value: Any) -> Any:
            if is_dataclass(value) and not isinstance(value, type):
                return {f.name: encode(getattr(value, f.name)) for f in fields(value)}
            if isinstance(value, Enum):
                return value.value
            if isinstance(value, tuple):
                return [encode(v) for v in value]
            if isinstance(value, Mapping):
                return {k: encode(v) for k, v in value.items()}
            if redact and isinstance(value, str):
                return _redact_url_userinfo(value)
            return value

        payload = encode(self)
        if redact:
            for provider in payload.get("llm", {}).get("providers", []):
                provider["api_key_configured"] = bool(os.environ.get(provider.get("api_key_env", "")))
            # ``metrics_token`` is the one settings field that holds a secret *value* rather than
            # the name of an environment variable. It is the bearer for ``/metrics``, and this
            # dict is what ``/admin/status`` returns to every Admin, so report only whether one
            # is set -- the same shape the SuperAdmin monitoring view uses (``metrics_token_set``).
            observability = payload.get("observability")
            if isinstance(observability, dict):
                observability["metrics_token_set"] = bool(observability.get("metrics_token"))
                observability["metrics_token"] = ""
        return payload


_cached: AuraSettings | None = None


def load_settings(*, refresh: bool = False, validate: bool = True) -> AuraSettings:
    """Load (and cache) settings from the environment.

    Cached because reading ~90 environment variables per request would be wasteful, and because
    configuration must not change under a running process -- a mid-flight settings change is a
    class of bug that is very hard to reason about. Tests pass ``refresh=True``.
    """
    global _cached
    if _cached is None or refresh:
        settings = AuraSettings.from_env()
        if validate:
            settings.validate()
        _cached = settings
    return _cached
