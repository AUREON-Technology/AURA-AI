"""Composition root: builds the whole object graph from settings.

The one place in the system where concrete adapters meet ports (ADR-001). Everything above this
file receives its collaborators; nothing above this file constructs one.

Why that matters concretely: the legacy code resolves every dependency by importing a
module-level singleton that opens a network connection at import time (``services/rag.py:287``
and five more, TD-01). Consequences -- the process cannot start without Qdrant reachable, tests
must monkey-patch globals, and two configurations cannot coexist. Here, construction is explicit
and lazy, so a unit test builds a fully-working kernel with in-memory adapters in one call and
production swaps them by configuration.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any

from .adapters.memory_stores import (
    InMemoryCloudSandboxStore,
    InMemoryDocumentStore,
    InMemoryEngineerRunStore,
    InMemoryWorkspaceStore,
    InMemoryGitHubIdentityPort,
    InMemoryGoalsPort,
    InMemoryGraphStore,
    InMemoryInsightSink,
    InMemoryMemoryStore,
    InMemoryPersonalOsStore,
    InMemoryVectorStore,
)
from .adapters.runtime import (
    DurableEventBus,
    InMemoryAuditSink,
    InMemoryEventBus,
    InMemoryEventOutbox,
    InMemoryTelemetrySink,
    SystemClock,
)
from .cag import CagEngine
from .care.service import CareAlerts, CareService
from .config.settings import (
    vector_payload_content_enabled,
    DATA_ENCRYPTION_KEYS_ENV,
    AuraSettings,
    data_encryption_keys,
    load_settings,
)
from .context.engine import ContextEngine
from .context.tokenizer import get_tokenizer, tokenizer_for
from .domain.delivery import PLACE_KEY, SERVER_PLACES
from .domain.errors import ConfigurationError
from .domain.identifiers import SessionId
from .domain.tools import WORKSPACE_OUTPUT_TAG
from .execution.agentic_loop import AgenticExecutor
from .execution.authoring import FileAuthor
from .tasks.artifacts import TaskArtifactStore
from .tasks.attachments import TaskAttachmentStore
from .tasks.file_reading import FileReading, ListeningAllowance
from .tasks.library_reads import LibraryReads
from .execution.critic import Critic, LLMCritic
from .execution.recovery import RecoveryPolicy
from .execution.stuck import StuckConfig
from .execution.confirmations import PendingConfirmationStore
from .execution.engine import ExecutionEngine
from .history import RunSearchIndex, UsageLedger
from .knowledge.chunking import ChunkingConfig
from .knowledge.content_policy import ALLOWED_KEY, LibraryPolicy
from .knowledge.engine import KnowledgeEngine
from .knowledge.extraction import RuleEntityExtractor
from .knowledge.index_manager import IndexManager, PromotionGate
from .knowledge.refresh_gate import RefreshContentGate
from .knowledge.reranking import build_reranker
from .kernel.kernel import AIKernel, KernelDependencies
from .kernel.turn_scope import current_turn_lookups
from .llm.backups import ChatBackups
from .llm.choices import ModelChoices
from .llm.commit_message import CommitMessageWriter
from .llm.cache import InMemoryCache, LLMCache, semantic_tier_useful
from .llm.embeddings import HashEmbeddingProvider
from .llm.quota import QuotaTracker
from .llm.registry import (
    admission_limits_from_settings,
    build_providers,
    quota_limits_from_settings,
)
from .llm.router import ProviderRouter
from .llm.spend import DailySpend
from .agents import build_default_agent_registry
from .memory.engine import MemoryEngine
from .memory.checkpoint import build_session_checkpointer
from .memory.session import EpisodicMemory, build_session_summariser
from .observability.logging import configure_logging, get_logger
from .observability.metrics import get_metrics
from .rag import StrategyFacade, build_strategies
from .tasks import AgentTaskQueue, AgentTaskStore, KernelTaskRunner
from .observability.tracing import Tracer, install_tracer
from .planning.engine import PlanningEngine
from .ports.runtime import Closeable
from .prompts import PIN_SYNC_INTERVAL_S, build_default_registry
from .reasoning.engine import ReasoningEngine
from .safety.pipeline import SafetyPipeline
from .execution.cancellation import RunCancellation
from .execution.runtime_presence import RuntimePresence
from .security.owner_ref import owner_ref_maker
from .tools.builtin import default_tools
from .tools.policy import ToolPolicy
from .tools.registry import ToolRegistry
from .triggers import DEFAULT_TRIGGER_SPECS, DURABLE_EVENT_TYPES, TriggerContext, TriggerEngine

__all__ = ["Container", "build_container", "build_field_cipher", "SHUTDOWN_CLOSE_TIMEOUT_S"]

logger = get_logger("container")

#: Ceiling on any one close in ``Container.shutdown()``. The closes run concurrently, so this is
#: also the bound on the whole shutdown, and it has to end inside the margin F-25 left between
#: uvicorn's drain and the orchestrator's SIGKILL (``LIFESPAN_MARGIN_S`` in
#: tests/unit/test_deploy_robustness.py, 15 s). A close that takes longer is abandoned and
#: logged; the process is exiting either way, and the OS reclaims the socket.
SHUTDOWN_CLOSE_TIMEOUT_S = 5.0
#: How long ``Container.shutdown()`` lets streamed turns finish what they do after ``done``
#: (session append, telemetry; KAN-110) before closing the connections that work needs. Plus
#: the close ceiling above, still inside the 15 s margin.
POST_TURN_DRAIN_S = 5.0


class Container:
    """Owns the object graph and its lifecycle.

    Components are built eagerly in the constructor (so configuration errors surface at startup,
    not on the first request) but every *connection* is lazy (so building the graph needs no
    reachable infrastructure).
    """

    def __init__(self, settings: AuraSettings) -> None:
        self.settings = settings
        obs = settings.observability

        configure_logging(level=obs.log_level, fmt=obs.log_format, service=obs.service_name)
        self.metrics = get_metrics(enabled=obs.metrics_enabled)
        # ADR-072 WP-11: stable log events and bounded metrics for cloud sessions. Inert until a
        # cloud code path calls it, so it changes nothing while the cloud flags are off.
        from .observability.cloud import CloudTelemetry

        self.cloud_telemetry = CloudTelemetry(self.metrics)
        # Installed, not fetched: get_tracer() keeps whichever tracer was created first, so a
        # module that touched it before this point would leave tracing off whatever the setting.
        self.tracer = Tracer(service_name=obs.service_name, enabled=obs.tracing_enabled)
        if obs.tracing_enabled and obs.otlp_endpoint:
            if not self.tracer.configure_exporter(obs.otlp_endpoint):
                logger.warning("tracing is enabled but the OTLP exporter could not be configured")
        install_tracer(self.tracer)

        # Publish which security bypasses are active, so `aura_insecure_mode != 0` is a one-line
        # alert rule. SEC-05 was invisible partly because nothing reported it.
        self.metrics.set_insecure_modes(
            {
                "debug": settings.debug,
                "mock_auth": settings.security.allow_mock_auth,
                "mock_attestation": settings.security.allow_mock_attestation,
                "safety_disabled": not settings.safety.enabled,
                "rate_limit_disabled": not settings.security.rate_limit_enabled,
            }
        )

        self.clock = SystemClock()

        # Memoised by _postgres_pool(); declared before anything below asks for it.
        self._pg_pool: Any = None
        # Memoised by _field_cipher(); only built when a Postgres store that encrypts asks.
        self._cipher: Any = None
        # Set by shutdown(), cleared by startup(): a second shutdown is a no-op.
        self._shut_down = False

        # Extra readiness probes contributed by the layer above (see register_readiness_check).
        self._readiness_checks: dict[str, Any] = {}

        # Phase E1/E2: a durable outbox for event types a live handler failure must not lose, and
        # the trigger engine -- the first real subscriber the event bus has ever had (every other
        # engine below only ever publishes to it). Wiring order matters: the trigger engine has to
        # exist before `self.events` does, since the durable bus wraps the same inner bus the
        # trigger engine subscribes to.
        self.event_outbox = self._build_event_outbox()
        self.audit = self._build_audit_sink()  # before the trigger context: a drain replays into it
        self.insight_sink = self._build_insight_sink()
        self.triggers = TriggerEngine(DEFAULT_TRIGGER_SPECS)
        events_inner = InMemoryEventBus(metrics=self.metrics)
        self.trigger_context = TriggerContext(
            insight_sink=self.insight_sink, audit=self.audit, live_events=events_inner,
        )
        events_inner.subscribe_all(
            lambda event: self.triggers.handle(event, context=self.trigger_context)
        )
        self.events = DurableEventBus(
            inner=events_inner, outbox=self.event_outbox, durable_event_types=DURABLE_EVENT_TYPES,
        )

        self.cache_backend = self._build_cache()
        #: Where rate-limit counters and per-user profiles live (KAN-232). The cache evicts under
        #: memory pressure (``allkeys-lru``), which resets a limit and forgets a ``strict`` profile; with
        #: ``AURA_AUTH_REDIS_URL`` set they go to the dedicated ``noeviction`` instance instead.
        self.state_backend = self._build_state_backend()
        self.embedder = self._build_embedder()
        self.vectors = self._build_vector_store()
        self.documents = self._build_document_store()
        self.memory_store = self._build_memory_store()
        # ADR-032: per-user data keys, then the agent's personal-OS store on the synced tables
        # (encrypted with those keys). The old server-only table stays reachable for the data
        # move script and for erasure until it is dropped.
        self.user_data_keys = self._build_user_data_keys()
        self.legacy_personal_os_store = self._build_legacy_personal_os_store()
        self.personal_os_store = self._build_personal_os_store()
        self.engineer_runs = self._build_engineer_run_store()
        # Module readiness D-03 (WP1): who agreed to the Engineer sending code to Anthropic.
        self.engineer_consent = self._build_engineer_consent_store()
        self.custom_agents = self._build_custom_agent_store()
        self.chat_files = self._build_chat_file_store()
        # ADR-076: the skills a person approved and the ones found online waiting for approval.
        self.skills_store = self._build_skills_store()
        # Durable, content-free record of held tool calls and how each was decided
        # (``domain/approvals.py``); the pending turn itself stays in the cache.
        self.approval_ledger = self._build_approval_ledger()
        # A person's standing defaults for how their chats are answered (``domain/model_settings.py``).
        self.model_settings = self._build_model_settings_store()
        # A person's in-app notification inbox and which kinds they switched off
        # (``domain/notifications.py``). ``self.inbox.notify`` is what producers call; it never raises.
        self.notification_store, self.notification_settings = self._build_notification_stores()
        from .notifications.inbox import Inbox

        self.inbox = Inbox(self.notification_store, self.notification_settings, self.clock)
        self.remote_control = self._build_remote_control_store()
        # ADR-072 cloud session records; the routes answer 404 while ``settings.cloud_sessions.enabled`` is off.
        self.cloud_sessions = self._build_cloud_session_store()
        # One store for the kernel (holds and approvals) and the approvals routes (rejection), both
        # over the shared cache, so any worker can act on a hold another worker made.
        self.tool_confirmations = PendingConfirmationStore(
            self.cache_backend, ledger=self.approval_ledger, clock=lambda: self.clock.now(), inbox=self.inbox,
            session_resolver=self._push_session_kind,
        )
        # Cancel-by-id for live agent runs: a request is a cache key every worker polls for the
        # runs it is executing (``execution/cancellation.py``).
        self.run_cancellation = RunCancellation(self.cache_backend)
        # Which paired computer is connected, visible to every worker (best-effort; see the module).
        self.runtime_presence = RuntimePresence(self.cache_backend)
        # GAP-024: the same store, under the name of the port it now fully implements
        # (`AgentRunStore` extends `EngineerRunStore`) -- one adapter, one pool, both ledgers.
        self.agent_runs = self.engineer_runs
        self.workspaces = self._build_workspace_store()
        self.goals = self._build_goals_port()
        self.github_identities = self._build_github_identity_port()
        self.graph = self._build_graph_store()
        self.feedback = self._build_feedback_store()
        self.telemetry_sink = self._build_telemetry_sink()
        # Keyed one-way owner reference for per-turn telemetry (usage reads, erasure). The key
        # derives from the JWT secret read at call time; none means turns stay unowned.
        self.owner_ref = owner_ref_maker(lambda: self.settings.infrastructure.host_agent_relay_secret)
        self.sources = self._build_source_registry()
        self.idempotency = self._build_idempotency_store()
        self.service_keys = self._build_service_keys()
        self.tenancy = self._build_tenancy()
        self.plans = self._build_plans()
        # 2026-12-21: the lowest installed app build served per platform (426 below it).
        self.client_updates = self._build_client_updates()
        self.tenancy.seat_limit = self.plans.seat_limit
        self.tenancy.plan_of = self.plans.plan_id
        self.sharing = self._build_sharing()
        self.account_export_reader = self._build_account_export_reader()
        self.generated_documents = self._build_generated_documents()
        # FR-TL-02: per-person daily tool counts (None when no cap is configured -- nothing to count).
        self.tool_usage = self._build_tool_usage()
        # WP-TL-03 / ADR-077: a person's standing tool approvals per agent. Built always; nothing consults it
        # to decide a call until ADR-077 is Accepted (SEC-TL-07).
        self.tool_preapprovals = self._build_tool_preapprovals()
        self.agent_schedules = self._build_agent_schedules()
        # ADR-085: saved allow/ask/deny rules and the default permission mode, and the decider the tool
        # registry asks on every interactive call.
        self.permission_rules = self._build_permission_rules()
        from .tools.permissions import PermissionDecider

        self.permissions = PermissionDecider(self.permission_rules, clock=self.clock.now)
        self.email, self.notifier = self._build_email()
        self.tenancy.notifier = self.notifier
        self.billing = self._build_billing()
        # F41: an owner transfer forgets the old owner's saved card before ownership moves.
        self.tenancy.owner_changing = self.billing.forget_card
        # D-BILL-3: deleting a team with a live store subscription warns first and emails the contact.
        self.tenancy.store_subscription = self.billing.live_store_subscription
        self.tenancy.deleting = self.billing.workspace_deleting
        self.store_billing = self._build_store_billing()

        self.providers = build_providers(
            settings.llm, model_allowlist=settings.security.model_allowlist
        )
        shared_admission = self._build_shared_admission()
        # What each paid provider may cost per day over all its work, counted across every
        # process on the same cache (AURA_PROVIDER_<NAME>_DAILY_USD).
        spend = DailySpend(
            {p.name: p.daily_usd for p in settings.llm.enabled_providers},
            wall=lambda: self.clock.now().timestamp(),
            store=self.cache_backend,
            processes=settings.llm.admission_processes,
            metrics=self.metrics,
            # A model offered in the picker is billed to the provider it is set up like.
            accounts={p.name: p.like for p in settings.llm.enabled_providers if p.pick_only},
            picks_share=settings.llm.picker_cap_share,
        )
        self.router = ProviderRouter(
            self.providers,
            default_policy=settings.llm.default_policy,
            default_timeout_s=settings.llm.request_timeout_s,
            stream_max_s=settings.llm.stream_max_s,
            allow_classification_override=settings.llm.allow_user_model_override,
            max_fallbacks=settings.llm.max_fallbacks,
            circuit_failure_threshold=settings.llm.circuit_failure_threshold,
            circuit_open_seconds=settings.llm.circuit_open_seconds,
            clock=self.clock.monotonic,
            metrics=self.metrics,
            event_bus=self.events,
            # Admission control (P2.4): per-capacity-group caps/queues from provider config.
            group_limits=admission_limits_from_settings(settings.llm, shared=shared_admission is not None),
            user_max_concurrent=settings.llm.user_max_concurrent_generations,
            # R6 / ADR-075: fleet-wide slots when AURA_LLM_ADMISSION_SHARED is on and the cache is
            # shared; the divided per-process share is then only the fallback during a cache outage.
            admission_shared=shared_admission,
            admission_fallback_divisor=settings.llm.admission_processes,
            # Quotas (ADR-030 Phase 2): declared per-provider budgets and 429 cooldowns. Daily
            # counters persist through the shared cache so a restart does not forget them.
            quota=QuotaTracker(
                quota_limits_from_settings(settings.llm),
                wall=lambda: self.clock.now().timestamp(),
                default_cooldown_s=settings.llm.rate_limit_cooldown_s,
                store=self.cache_backend,
                metrics=self.metrics,
            ),
            # ADR-030 Phase 4: every generation a third-party provider serves is audited.
            audit=self.audit,
            # Chat backups (2026-12-24): who answers a chat when the main provider cannot. Off
            # unless AURA_CHAT_BACKUPS names them; the paid ones also need a daily cap.
            backups=ChatBackups(
                settings.llm.chat_backups,
                spend=spend,
                timeouts={p.name: p.timeout_s for p in settings.llm.enabled_providers},
            ),
            spend=spend,
            # Which models a person may pick by name: the console's price line and hidden list.
            choices=ModelChoices(
                max_input_usd_per_m=settings.llm.picker_max_input_usd_per_m,
                max_output_usd_per_m=settings.llm.picker_max_output_usd_per_m,
                store=self._build_model_choice_store(), audit=self.audit, clock=self.clock,
            ),
        )

        self.llm_cache = LLMCache(
            self.cache_backend,
            embedder=self.embedder,
            enabled=settings.llm.cache_enabled,
            # PP-08: off when the embedder is not semantic (the hash embedder), where it can never
            # hit but costs an embedding and a cache read on every single-turn miss.
            semantic_enabled=(
                settings.llm.semantic_cache_enabled and semantic_tier_useful(self.embedder)
            ),
            similarity_threshold=settings.llm.semantic_cache_threshold,
            ttl_s=settings.llm.cache_ttl_s,
            metrics=self.metrics,
        )

        # INT-004: pins live in a store every gateway worker reads, not in this worker's memory.
        self.advisory_store = self._build_advisory_store()
        self.push_notifier = self._build_push_notifier()
        self.task_reminders = self._build_task_reminders()
        #: System care (ADR-093): the console's side. What looks is a process of its own (care_service.py).
        self.care_store = self._build_care_store()
        self.care = CareService(self.care_store, self.clock, enabled=settings.care.enabled)
        self.care_alerts = CareAlerts(self.care_store, self.push_notifier, self.clock) if settings.care.enabled else None
        #: Alerts being sent, held so none is collected mid-flight.
        self._alert_tasks: set[asyncio.Task] = set()
        self.prompt_pins = self._build_prompt_pins()
        self.prompts = build_default_registry(pins=self.prompt_pins)
        self._prompt_pin_sync_task: asyncio.Task[None] | None = None
        self.agents = build_default_agent_registry(
            engineer_token_budget=settings.reasoning.engineer_token_budget,
            engineer_max_plan_steps=settings.reasoning.engineer_max_plan_steps,
        )
        if settings.adaptation.enabled:
            # Track AP7: the same registry interface, over a snapshot a blueprint deploy can swap
            # atomically. Wrapped here, before the kernel and the delegation tools capture it.
            from .adaptation.runtime import ActiveBlueprint

            self.agents = ActiveBlueprint(self.agents)
        self.blueprint_store = None
        self.blueprint_deployment = None
        #: Companies (ADR-019 amended): the registry, one runtime per company, and the stores they share.
        self.companies = None
        self.runtimes = None
        self.company_store = None
        self.twin_store = None
        self.ops_store = None
        #: Adaptation upgrade (tiers 2 and 4): background jobs and the drift watch.
        self.adaptation_jobs = None
        self.drift_watch = None
        self.project_knowledge = None
        self._blueprint_sync_task = None
        self._stt_warm_task = None
        self._process_health = None

        self.safety = SafetyPipeline.from_settings(
            settings.safety, metrics=self.metrics, event_bus=self.events, audit=self.audit
        )
        self.context = ContextEngine(
            tokenizer=self._primary_tokenizer(),
            metrics=self.metrics,
            history_turns=settings.memory.prompt_history_messages,
            max_prompt_tokens=settings.llm.max_prompt_tokens,
            knowledge_chunk_max_chars=settings.knowledge.prompt_chunk_max_chars,
            max_knowledge_items=settings.knowledge.retrieval_top_k,
        )

        # Audit FSA-018: readable content in vector payloads only when the vector store is on-host.
        self.vector_payload_content = vector_payload_content_enabled(settings.knowledge, settings.infrastructure)
        self.index_manager = IndexManager(
            vectors=self.vectors,
            documents=self.documents,
            embedder=self.embedder,
            alias=settings.knowledge.index_alias,
            schema_version=settings.knowledge.schema_version,
            payload_content=self.vector_payload_content,
            gate=PromotionGate(
                max_recall_drop=settings.learning.gate_max_recall_drop,
                max_error_rate=settings.learning.gate_max_error_rate,
                max_count_delta=settings.learning.gate_max_count_delta,
            ),
            metrics=self.metrics,
            event_bus=self.events,
            batch_size=settings.llm.embedding_batch_size,
        )

        self.global_corpus = self._build_global_corpus()
        self.knowledge = KnowledgeEngine(
            global_corpus=self.global_corpus,
            library_policy=LibraryPolicy(documents=self.documents, allowed=self._allowed_articles),
            documents=self.documents,
            vectors=self.vectors,
            embedder=self.embedder,
            index_manager=self.index_manager,
            safety=self.safety if settings.safety.context_guards_enabled else None,
            graph=self.graph if settings.knowledge.graph_enabled else None,
            extractor=self._build_entity_extractor() if settings.knowledge.graph_enabled else None,
            chunking=ChunkingConfig(
                target_tokens=settings.knowledge.chunk_target_tokens,
                max_tokens=settings.knowledge.chunk_max_tokens,
                overlap_sentences=settings.knowledge.chunk_overlap_sentences,
            ),
            top_k=settings.knowledge.retrieval_top_k,
            candidate_k=settings.knowledge.retrieval_candidate_k,
            score_threshold=settings.knowledge.score_threshold,
            hybrid_enabled=settings.knowledge.hybrid_enabled,
            rerank_enabled=settings.knowledge.rerank_enabled,
            reranker=build_reranker(
                settings.knowledge.rerank_provider,
                model=settings.knowledge.rerank_model,
                metrics=self.metrics,
                revision=settings.knowledge.rerank_model_revision,
            ),
            rrf_k=settings.knowledge.rrf_k,
            mmr_lambda=settings.knowledge.mmr_lambda,
            max_document_bytes=settings.knowledge.max_document_bytes,
            metrics=self.metrics,
            event_bus=self.events,
        )
        # F10: deleting a team erases its ``workspace:<id>`` corpus before the row goes.
        self.tenancy.erase_knowledge = self.knowledge.erase_owner
        cag_settings = settings.cag
        self.cag = (
            CagEngine(
                documents=self.documents,
                cache=self.cache_backend,
                llm_cache=self.llm_cache,
                tokenizer=self._primary_tokenizer(),
                enabled=cag_settings.enabled,
                max_tokens=cag_settings.max_tokens,
                global_tokens=cag_settings.global_tokens,
                user_tokens=cag_settings.user_tokens,
                max_global_docs=cag_settings.max_global_docs,
                max_user_docs=cag_settings.max_user_docs,
                metrics=self.metrics,
            )
            if cag_settings.enabled
            else None
        )
        # Phase F1: `OcrEngine` is applied at the extraction step, before `ingest()` -- see
        # `api/v3.py`'s `/knowledge/documents/upload` -- so it lives here as its own attribute
        # rather than as a `KnowledgeEngine` constructor argument.
        self.ocr_engine = self._build_ocr_engine()
        # The developer tools in `tools/open/` read PDFs through one shared reader; handing it the same
        # engine means a scanned page is recognised there too instead of being reported as unread.
        # `None` (OCR disabled or tesseract missing) leaves them on the "name the unread pages" path.
        from .tools.open._input import configure_ocr_engine

        configure_ocr_engine(self.ocr_engine)
        # Phase F2: neither speech port feeds an engine constructor either -- both are reached
        # directly from `api/v3.py`'s `/voice/*` routes.
        self.stt_engine = self._build_stt_engine()
        self.tts_engine = self._build_tts_engine()
        # ADR-031: image understanding. The normalizer is what `/chat` runs every attached image
        # through; the engine is what the kernel asks to describe them. Both `None` with vision
        # off, so a text-only deployment builds nothing new.
        self.image_normalizer = self._build_image_normalizer()
        self.vision = self._build_vision_engine()
        # Phase I: pure text NLP (normalize / shallow intent). Always on; no binary gate.
        from .nlp import NlpEngine

        self.nlp = NlpEngine()
        # Phase H live-voice info is built after `self.kernel` exists (see below).
        self.live_voice = None
        self.live_vad_name: str | None = None

        learning = settings.learning
        from .learning.knowledge_refresh import KnowledgeRefreshPipeline
        from .domain.knowledge import SourceType
        from .learning.sources import CompositeFetcher

        # One fetcher per source type (AP10). The web types go over the HTTPS policy; the default
        # keeps any other type a source was registered with fetched exactly as before. Track AP
        # adds the `connector` type below, once its connector registry exists.
        # Every web, feed and API source gets a proper reader by default (owner decisions
        # 2026-12-14): its official API when its host has one (Europe PMC, arXiv, PubMed,
        # Wikipedia, OpenAlex, GitHub), else the site reader (feed, sitemap or same-site links).
        from .learning.source_router import DefaultSourceFetcher

        http_fetcher = DefaultSourceFetcher.standard(
            openalex_api_key=learning.openalex_api_key, contact=learning.source_contact,
        )
        self.source_fetcher = CompositeFetcher(
            {SourceType.WEB: http_fetcher, SourceType.RSS: http_fetcher, SourceType.API: http_fetcher},
            default=http_fetcher,
        )
        self.refresh_pipeline = KnowledgeRefreshPipeline(
            registry=self.sources,
            fetcher=self.source_fetcher,
            knowledge=self.knowledge,
            index_manager=self.index_manager,
            metrics=self.metrics,
            event_bus=self.events,
            max_documents=learning.refresh_max_documents,
            promote_requires_gates=learning.promote_requires_gates,
            index_retention_days=learning.index_retention_days,
            content_gate=RefreshContentGate(
                max_quarantine_rate=learning.gate_max_quarantine_rate,
                max_shrink=learning.gate_max_shrink,
            ),
            allowed_licenses=settings.knowledge.allowed_licenses,
            state_cache=self.cache_backend,
        )

        self.memory = (
            MemoryEngine(
                store=self.memory_store,
                vectors=self.vectors,
                embedder=self.embedder,
                index_alias="aura_memory",
                schema_version=settings.knowledge.schema_version,
                metrics=self.metrics,
                event_bus=self.events,
                max_records_per_owner=settings.memory.max_records_per_user,
                duplicate_threshold=settings.memory.duplicate_threshold,
                clock=self.clock,
                payload_content=self.vector_payload_content,
            )
            if settings.memory.enabled
            else None
        )

        self.episodic = EpisodicMemory(
            self.cache_backend,
            window=settings.memory.episodic_window,
            summarise_after=settings.memory.summarise_after_turns,
            summariser=build_session_summariser(self.router, self.prompts),
            checkpointer=build_session_checkpointer(self.router),
            # Off (0) unless AURA_MEMORY_AUTO_CHECKPOINT_EVERY_TURNS: each one is a model call.
            auto_checkpoint_every=settings.memory.auto_checkpoint_every_turns,
            work_records=settings.memory.work_records,
            metrics=self.metrics,
        )

        # The ten retrieval strategies, and a facade presenting the selected one with the
        # KnowledgeEngine.retrieve signature. The facade is what keeps this out of the kernel's hot
        # path: the kernel still calls `.retrieve(query, owner_id=...)` and does not know strategies
        # exist. With the default `simple` the call reaches KnowledgeEngine.retrieve exactly as
        # before, so selecting a strategy is opt-in rather than a change of behaviour on upgrade.
        self.strategies = build_strategies(
            knowledge=self.knowledge,
            router=self.router,
            memory=self.memory,
            graph=self.graph if settings.knowledge.graph_enabled else None,
            metrics=self.metrics,
            max_parallel=settings.knowledge.retrieval_max_parallel,
        )
        selected = settings.knowledge.retrieval_strategy
        if selected not in self.strategies:
            raise ConfigurationError(
                f"unknown retrieval strategy {selected!r}",
                details={"supported": sorted(self.strategies)},
            )
        self.retrieval = StrategyFacade(
            self.strategies[selected],
            max_generations=settings.knowledge.retrieval_max_generations,
        )

        from .adapters.host_agent import HostAgentRegistry

        self.host_agent_registry = HostAgentRegistry(relay=self._build_host_agent_relay())
        # ADR-072 WP-05: cloud consent, the sandbox-hours records and the allowance that reads
        # them. Built whatever the provider, because the customer gate asks them before a runner
        # exists; they cost nothing until asked.
        self.cloud_consent = self._build_cloud_consent_store()
        self.sandbox_usage = self._build_sandbox_usage_store()
        self.cloud_allowance = self._build_cloud_allowance()
        self.sandbox_runner = self._build_sandbox_runner()
        self.cloud_gate = self._build_cloud_gate()
        # After the runner, never before: the manager needs it, and a None runner is the signal
        # that this deployment has no workspaces at all.
        self.workspace_manager = self._build_workspace_manager()
        if self.workspace_manager is not None and self.cloud_sessions is not None:
            from .tools.saved_changes import SavedChangesKeeper

            self.workspace_manager.before_sleep = SavedChangesKeeper(
                self.cloud_sessions, self.clock.now, keep_for=timedelta(hours=settings.sandbox.workspace_ttl_hours),
            ).keep
        self.cloud_janitor = self._build_cloud_janitor()
        self.cloud_orphans = self._build_cloud_orphan_monitor()
        self.approval_holds = self._build_approval_holds()
        self._save_cloud_workspaces_when_turns_end()
        self.host_git = self._build_host_git()
        self.github_client = self._build_github_client()
        self._github_clients_by_user: dict[str, Any] = {}
        #: (github_user_id, access_token) each cached client was built from.
        self._github_client_fingerprints: dict[str, tuple[int, str]] = {}
        self.github_client_resolver = self._build_github_client_resolver()
        self.cloud_clone = self._build_cloud_clone()
        self.mcp_client = self._build_mcp_client()
        # Filled by startup() once MCP tools are discovered; empty when MCP is off.
        self.mcp_tool_collisions: tuple[dict[str, str], ...] = ()
        # ADR-038: None unless AURA_ALLOW_EXTRACTION_INFERENCE is on. Before the tools, which
        # register ``extract_structured`` only when there is an extractor to call.
        self.structured_extractor = self._build_structured_extractor()
        # ADR-063: a project task's downloadable ZIP, in the shared cache. Built before the tools,
        # which file into it (`package_workspace`), and read by the task routes.
        self.task_artifacts = TaskArtifactStore(
            self.cache_backend, ttl_s=settings.agent_tasks.artifact_ttl_s,
        )
        # One reader for the files people add to a chat, the Library or a project (ADR-095).
        self.file_reading = self._build_file_reading()
        self.library_reads = LibraryReads(self.cache_backend)
        # ADR-064: files a person attached to a project, waiting to be attached to a task.
        self.task_attachments = TaskAttachmentStore(
            self.cache_backend, ttl_s=settings.agent_tasks.attachment_ttl_s,
        )
        self.tools = self._build_tools()
        self.planner = (
            PlanningEngine(
                router=self.router,
                prompts=self.prompts,
                max_steps=settings.reasoning.max_plan_steps,
                max_replans=settings.reasoning.max_replans,
                enabled=settings.reasoning.planning_enabled,
                metrics=self.metrics,
                # Same deadline as the kernel's own chat completions (kernel.py's
                # _completion_timeout_s reads this same setting) -- left at the
                # CompletionRequest default of 60s, a cold prefill on a CPU-only provider
                # silently downgrades every plan-worthy turn to a tool-less direct answer.
                request_timeout_s=settings.llm.request_timeout_s,
            )
            if settings.reasoning.planning_enabled
            else None
        )
        # ADR-062: the Engineer's generate steps write one file each. Nothing to call until a
        # step asks; without planning there are no steps to ask.
        self.file_author = (
            FileAuthor(
                self.router, self.prompts,
                max_tokens=700,
                preferred_max_tokens=settings.reasoning.engineer_author_max_tokens,
                timeout_s=settings.llm.request_timeout_s,
            )
            if settings.reasoning.planning_enabled
            else None
        )
        self.reasoner = ReasoningEngine(
            router=self.router,
            prompts=self.prompts,
            auto_select=settings.reasoning.auto_select,
            self_consistency_samples=settings.reasoning.self_consistency_samples,
            tot_breadth=settings.reasoning.tot_breadth,
            tot_depth=settings.reasoning.tot_depth,
            tot_max_nodes=settings.reasoning.tot_max_nodes,
            verification_enabled=settings.reasoning.verification_enabled,
            metrics=self.metrics,
        )
        # ADR-039: failure-kind-aware retries, only when the operator turns them on; the engine
        # otherwise keeps its original "retry any failed read-only step" rule.
        self.executor = ExecutionEngine(
            tools=self.tools,
            max_parallel=settings.tools.max_parallel,
            metrics=self.metrics,
            event_bus=self.events,
            recovery=(
                RecoveryPolicy(backoff_base_s=settings.reasoning.loop_recovery_backoff_s)
                if settings.reasoning.loop_recovery_policy_enabled else None
            ),
            clock=self.clock.monotonic,
        )
        # The engineer agent's bounded plan-execute-observe-replan loop (execution/agentic_loop.py)
        # -- `None` when planning itself is disabled, since there is nothing to loop.
        reasoning = settings.reasoning
        self.agentic_executor = (
            AgenticExecutor(
                planner=self.planner, executor=self.executor, metrics=self.metrics,
                clock=self.clock, runs=self.agent_runs,
                cancellation=self.run_cancellation, inbox=self.inbox,
                # ADR-039. Each piece is settings-driven; the loop only applies them to a
                # persona that replans (today: engineer), so single-pass personas are untouched.
                stuck=StuckConfig(
                    enabled=reasoning.loop_stuck_detection_enabled,
                    identical_calls=reasoning.loop_stuck_identical_calls,
                    same_error=reasoning.loop_stuck_same_error,
                    no_progress=reasoning.loop_stuck_no_progress,
                ),
                recovery=(
                    RecoveryPolicy(backoff_base_s=reasoning.loop_recovery_backoff_s)
                    if reasoning.loop_recovery_policy_enabled else None
                ),
                critic=Critic(
                    enabled=reasoning.critic_enabled,
                    llm=(
                        LLMCritic(router=self.router, timeout_s=min(30.0, settings.llm.request_timeout_s))
                        if reasoning.critic_enabled and reasoning.critic_llm_enabled else None
                    ),
                ),
                test_signals=reasoning.loop_test_signals_enabled,
                pressure_threshold=reasoning.context_pressure_threshold,
            )
            if self.planner is not None
            else None
        )

        from .learning.approval import ApprovalService, InMemoryApprovalStore
        from .learning.curation import DatasetCurator
        from .learning.datasets import FileDatasetStore, InMemoryDatasetStore
        from .learning.finetune import (
            FineTuneJobEngine,
            FineTuneService,
            InMemoryJobStore,
            ScriptedTrainer,
        )
        from .mlops.experiments import ExperimentTracker, InMemoryExperimentStore
        from .mlops.model_registry import InMemoryModelStore, ModelRegistry

        use_postgres = settings.infrastructure.document_backend == "postgres"
        if use_postgres:
            from .adapters.postgres_approvals import PostgresApprovalStore
            from .adapters.postgres_experiments import PostgresExperimentStore
            from .adapters.postgres_jobs import PostgresJobStore
            from .adapters.postgres_models import PostgresModelStore

            approval_store = PostgresApprovalStore(
                settings.infrastructure.database_url, pool=self._postgres_pool()
            )
            model_store = PostgresModelStore(
                settings.infrastructure.database_url, pool=self._postgres_pool()
            )
            experiment_store = PostgresExperimentStore(
                settings.infrastructure.database_url, pool=self._postgres_pool()
            )
            job_store = PostgresJobStore(
                settings.infrastructure.database_url, pool=self._postgres_pool()
            )
            self.datasets = FileDatasetStore(settings.learning.dataset_dir)
        else:
            approval_store = InMemoryApprovalStore()
            model_store = InMemoryModelStore()
            experiment_store = InMemoryExperimentStore()
            job_store = InMemoryJobStore()
            self.datasets = InMemoryDatasetStore()

        self.approvals = ApprovalService(
            store=approval_store, audit=self.audit, event_bus=self.events
        )
        self.models = ModelRegistry(
            store=model_store,
            approvals=self.approvals,
            audit=self.audit,
            event_bus=self.events,
            metrics=self.metrics,
        )
        self.experiments = ExperimentTracker(store=experiment_store, metrics=self.metrics)

        base_model = self._primary_model() or ""
        # Deliberately not given the feedback store: people's chats are never training data.
        self.finetune = FineTuneService(
            datasets=self.datasets,
            approvals=self.approvals,
            curator=DatasetCurator(
                min_examples=settings.learning.finetune_min_examples,
                min_distinct_authors=settings.learning.finetune_min_distinct_authors,
            ),
            base_model=base_model,
            estimated_train_hours_cpu=settings.learning.finetune_estimated_cpu_hours,
        )
        trainer = self._build_finetune_trainer()
        self.finetune_jobs = FineTuneJobEngine(
            approvals=self.approvals,
            datasets=self.datasets,
            models=self.models,
            trainer=trainer,
            jobs=job_store,
            experiments=self.experiments,
            model_id=settings.learning.finetune_model_id,
            allow_cpu=settings.learning.finetune_allow_cpu,
        )

        # The console's Super-Admin control center (ADR-037). Always built: its routes are
        # SuperAdmin-only, and a platform is reachable only after its token is entered.
        self._build_control(use_postgres=use_postgres)

        # Track AP (ADR-018/021). None unless AURA_ADAPTATION_ENABLED; the admin routes answer 503.
        self.connectors = self._build_adaptation(use_postgres=use_postgres)
        self.discovery = None
        self.twins = None
        self.capability_planner = None
        self.blueprint_compiler = None
        if self.connectors is not None:
            from .domain.companies import LEGACY_PROJECT_ID
            from .knowledge.documents import extract_document
            from .learning.sources import ConnectorSourceFetcher

            # Nightly refresh through an active connector: documents only, project-owned, untrusted.
            self.source_fetcher.register(SourceType.CONNECTOR, ConnectorSourceFetcher(
                open_connector=self.connectors.open_active, extract=extract_document,
            ))
            self._build_adaptation_stores(use_postgres=use_postgres)
            self._build_companies(use_postgres=use_postgres)
            # The legacy project is built eagerly and stays where it always was, so everything that
            # reads ``container.twins``, ``blueprint_deployment`` ... keeps working unchanged. Every
            # other company is built on first use (``self.runtimes``).
            legacy = self._build_project_runtime(LEGACY_PROJECT_ID)
            self.discovery, self.twins, self.capability_planner = legacy.discovery, legacy.twins, legacy.planner
            self.blueprint_compiler, self.blueprint_deployment = legacy.compiler, legacy.deployment
            self.drift_watch, self.adaptation_jobs, self.project_knowledge = legacy.drift, legacy.jobs, legacy.knowledge
            self.runtimes.adopt(legacy)
            self.register_readiness_check("blueprint", self.runtimes.readiness)

        # ADR-040 (row 60): lesson extraction after Engineer turns. None unless
        # AURA_AUTO_LESSONS_ENABLED (and memory on): the kernel then does nothing extra.
        self.lesson_sink = self._build_lesson_sink()

        from .tools.autonomy import AutonomyStore

        # ADR-041: the user's review profile, in the cache port (see tools/autonomy.py for why).
        self.autonomy = AutonomyStore(self.state_backend, default=settings.tools.autonomy_default)
        #: ``async (uid: str) -> list[dict]`` revoking the paired desktop devices ``uid`` owns,
        #: attached by ``aura_service`` because the device registry lives outside aura_core
        #: (ADR-002). ``None`` where it is not attached; ``stop-all`` then reports it unavailable.
        self.device_revoker = None
        # ``(uid, device_id, link_id) -> None``: which remote-control link a desktop sign-in belongs
        # to. Attached by ``aura_service`` like the revoker; ``None`` records nothing.
        self.device_link_noter = None
        #: ``async () -> {"auth": {...}, "cache": {...}}``: the eviction policy and count of the auth
        #: and cache Redis instances, attached by ``aura_service`` (the clients are in the legacy
        #: ``infrastructure`` package, ADR-002). ``None`` where not attached. KAN-232.
        self.redis_eviction_probe = None
        # ADR-043: per-turn usage and the opt-in run-goal preview, both in the cache port (Redis
        # in production) -- no table. The kernel writes them; the usage and run-search routes read.
        usage = settings.usage
        self.usage_ledger = UsageLedger(
            self.cache_backend, enabled=usage.ledger_enabled, ttl_days=usage.ledger_ttl_days,
            max_per_user=usage.ledger_max_per_user, clock=self.clock,
        )
        self.run_index = RunSearchIndex(
            self.cache_backend, self.agent_runs, store_preview=usage.runs_store_preview,
            preview_ttl_s=usage.runs_preview_ttl_s, scan=usage.runs_search_scan,
            reconcile=self._reconcile_agent_run,
        )

        # ADR-076: which skill fits each turn. Built after the router, which the matcher calls.
        self.skills = self._build_skill_service()

        self.kernel = AIKernel(
            KernelDependencies(
                router=self.router,
                prompts=self.prompts,
                context=self.context,
                agents=self.agents,
                safety=self.safety if settings.safety.enabled else None,
                memory=self.memory,
                knowledge=self.knowledge,
                cag=self.cag,
                goals=self.goals,
                tools=self.tools if settings.tools.enabled else None,
                planner=self.planner,
                reasoner=self.reasoner,
                executor=self.executor,
                agentic_executor=self.agentic_executor,
                file_author=self.file_author,
                push_notifier=self.push_notifier,
                engineer_runs=self.engineer_runs,
                engineer_consent=self.engineer_consent,
                episodic=self.episodic,
                cache=self.llm_cache,
                session_marks=self.cache_backend,
                metrics=self.metrics,
                event_bus=self.events,
                telemetry_sink=self.telemetry_sink,
                owner_ref=self.owner_ref,
                clock=self.clock,
                settings=settings,
                models=self.models,
                host_agent_registry=self.host_agent_registry,
                sandbox_runner=self.sandbox_runner,
                # F-04: pending tool confirmations live in the shared cache (Redis in
                # production), so any replica can resume the exact turn the user approved.
                tool_confirmations=self.tool_confirmations,
                custom_agents=self.custom_agents,
                approval_holds=self.approval_holds,
                permission_rules=self.permission_rules,
                vision=self.vision,
                chat_files=self.chat_files,
                lesson_sink=self.lesson_sink,
                autonomy=self.autonomy,
                usage_ledger=self.usage_ledger,
                run_index=self.run_index,
                audit=self.audit,
                skills=self.skills,
                agent_router=self._build_agent_router(),
                evidence_assessor=self._build_evidence_assessor(),
            )
        )
        # ADR-059: with a cache every worker shares (Redis), stop / pause / redirect reach a turn another
        # worker runs. An in-memory cache is one process's, so it is left unwired and the routes say so.
        if getattr(self.cache_backend, "shared_across_processes", False):
            self.kernel.active_turns.shared = self.cache_backend
        #: Questions from a company's own apps (ADR-097). ``None`` without the adaptation layer.
        self.company_ask = None
        if self.companies is not None:
            from .adaptation.company_ask import CompanyAskService
            from .kernel.kernel import TurnRequest
            from .text.timezone import resolve_timezone

            self.company_ask = CompanyAskService(
                companies=self.companies, runtimes=self.runtimes, agents=self.agents, tools=self.tools,
                kernel=self.kernel, turn=TurnRequest, cache=self.cache_backend, clock=self.clock,
                settings=self.settings.company_ask, zone=resolve_timezone(self.settings.company_ask.timezone),
                audit=self.audit, cipher=self._field_cipher(),
            )
        # ADR-072 WP-02: server-run turns. Built only when enabled; ``None`` is the off state, and the
        # chat stream then never consults it. Same ActiveTurns / cache as everything above, so
        # stop-all and cross-worker stop apply to a detached turn exactly as to an attached one.
        self.turn_run_log = None
        self.turn_runner = None
        if self.settings.server_run_turns.enabled:
            from .adapters.cache_turn_run_log import CacheTurnRunLog
            from .kernel.turn_runner import TurnRunner

            srt = self.settings.server_run_turns
            self.turn_run_log = CacheTurnRunLog(
                self.cache_backend, clock=self.clock.now, cipher=self._field_cipher(),
                max_frames=srt.max_frames, log_ttl_s=srt.log_ttl_s,
            )
            session_status = None
            if self.settings.cloud_sessions.enabled:  # audit S3: a finished turn moves the session off "running"
                from .tools.cloud_session_turns import CloudSessionTurnStatus

                session_status = CloudSessionTurnStatus(self.cloud_sessions, self.clock.now, runs=self.turn_run_log)
            self.turn_runner = TurnRunner(
                lambda turn: self.kernel.stream(turn), self.turn_run_log, self.kernel.active_turns, self.run_cancellation, srt,
                clock=self.clock.now, telemetry=self.cloud_telemetry,
                session_status=self._announced(session_status),
            )
        # ADR-072 WP-07: retention, deletion-with-records and erasure of cloud sessions.
        self.cloud_retention = self._build_cloud_retention()
        # ADR-043: user agent tasks. The queue runs each task through `self.kernel` -- the same
        # path as /chat -- so it can only exist once the kernel does. `None` is the kill switch
        # (AURA_AGENT_TASKS_ENABLED=false): the routes then answer 503.
        self.agent_task_store = AgentTaskStore(
            self.cache_backend, record_ttl_s=settings.agent_tasks.record_ttl_s,
            idempotency_ttl_s=settings.agent_tasks.idempotency_ttl_s,
            live_window=settings.agent_tasks.recover_window,
        )
        self.task_queue = (
            AgentTaskQueue(
                store=self.agent_task_store,
                runner=KernelTaskRunner(
                    self.kernel, custom_agents=self.custom_agents,
                    plans=lambda: getattr(self, "plans", None),
                    # D-4 / AG-102: a queued, scheduled or resumed task never reads a team its
                    # owner has left.
                    membership=self.tenancy.is_member),
                settings=settings.agent_tasks, clock=self.clock, metrics=self.metrics,
                on_finished=self._notify_task_update,
                reservations=_TaskReservations(self),
                revoke_holds=self._revoke_task_holds,
            )
            if settings.agent_tasks.enabled else None
        )
        if self.task_queue is not None:
            queue = self.task_queue

            async def _member_removed(workspace_id: str, user_id: str) -> None:
                # D-4 / AG-123: removal, leaving and team deletion cancel the person's pending
                # tasks that read the team, so nothing is left waiting to run or be approved.
                cancelled = await queue.cancel_team_tasks(user_id, workspace_id)
                if not cancelled:
                    return
                # FR-AG-04: the person is told, in one generic notification (ids and a count, never
                # a task's content). The timestamp keeps a second removal after a re-join from being
                # swallowed as a duplicate of the first.
                from .domain.notifications import NotificationKind

                await self.inbox.notify(
                    user_id, NotificationKind.MEMBERSHIP_ENDED,
                    {"workspace_id": workspace_id, "tasks_cancelled": cancelled},
                    dedupe_key=f"membership_ended:{workspace_id}:{int(self.clock.now().timestamp())}",
                )

            self.tenancy.member_removed = _member_removed

        # After kernel exists, same reason as live_voice below: `delegate_to_agent`
        # (tools/delegation.py) recurses into `self.kernel.run()`, so it cannot be built inside
        # `_build_tools()` (which runs before the kernel does) -- the resolver defers the lookup
        # of `self.kernel` to call time, once it is guaranteed to exist.
        from .agents.handoff import HandoffStore
        from .agents.tasks import AgentTaskManager
        from .tools.delegation import build_delegation_tools

        # ADR-040, both off by default. Status and results of a background task, and handoff
        # records, live in the shared cache (Redis in production); the running task itself is an
        # asyncio task in this process (agents/tasks.py).
        reasoning = settings.reasoning
        self.agent_tasks = (
            AgentTaskManager(
                self.cache_backend,
                per_user=reasoning.agent_tasks_per_user,
                global_cap=reasoning.agent_tasks_global,
                global_shared=reasoning.agent_tasks_global_shared,
                ttl_s=reasoning.agent_task_ttl_s,
                deadline_s=reasoning.agent_task_deadline_s,
                metrics=self.metrics,
            )
            if reasoning.background_delegation_enabled else None
        )
        self.handoffs = (
            HandoffStore(self.cache_backend) if reasoning.structured_handoff_enabled else None
        )

        async def _parent_checkpoint(owner: Any, session_id: str) -> Any:
            return await self.episodic.fresh_checkpoint(SessionId(session_id), owner)

        self.tools.register_all(
            build_delegation_tools(
                agents=self.agents,
                kernel=lambda: self.kernel,
                max_depth=settings.reasoning.max_delegation_depth,
                deadline_s=settings.reasoning.delegation_deadline_s,
                tasks=self.agent_tasks,
                handoffs=self.handoffs,
                checkpoint_provider=_parent_checkpoint,
                structured_handoff=reasoning.structured_handoff_enabled,
            )
        )

        # ADR-046: `research_topic` composes other tools (search_knowledge, web_search, fetch_url) through
        # this same registry, as the caller, so it is registered once the registry is complete.
        if settings.open_tools.analysis_enabled:
            from .tools.research import build_research_tools

            self.tools.register_all(build_research_tools(lambda: self.tools))

        # Phase H: after kernel exists so the live session can stream through it.
        self.live_voice = self._build_live_voice()

        logger.info(
            "container built",
            extra={
                "environment": str(settings.environment),
                "providers": [p.name for p in self.providers],
                "embedder": self.embedder.model_id,
                "tools": len(self.tools),
                "prompts": len(self.prompts),
                "agents": len(self.agents),
            },
        )

    # -- component builders ------------------------------------------------------------

    def _primary_model(self) -> str | None:
        enabled = self.settings.llm.enabled_providers
        return enabled[0].model if enabled else None

    def _primary_tokenizer(self) -> Any:
        """The primary provider's tokenizer (KAN-103/104): the context engine budgets with the
        same counter the router and the quota use for that provider, so all three agree."""
        primary = self._primary_model()
        for provider in getattr(self, "providers", ()):
            caps = provider.capabilities
            if primary is not None and caps.model_id == primary:
                return tokenizer_for(caps.tokenizer, model_id=caps.model_id)
        return get_tokenizer(model=primary)

    def _ollama_provider(self) -> Any:
        from .llm.providers.ollama import OllamaProvider

        for provider in self.providers:
            if isinstance(provider, OllamaProvider):
                return provider
        return None

    def _build_finetune_trainer(self) -> Any:
        """Pick the Loop B trainer from ``AURA_FINETUNE_TRAINER``.

        ``scripted`` (default, and the only value the gateway services use): trains nothing and
        says so — every job ends ``NOT_TRAINED`` with no model version registered.
        ``local``: ``LocalLoraTrainer``, real PEFT LoRA on a transformers base model. It needs
        ``requirements-train.txt`` (peft), which only the ``worker-training`` image installs;
        anywhere else its jobs fail loudly with a ConfigurationError naming that file.

        Anything else is a configuration error rather than a silent fall back to ``scripted``:
        a typo here would otherwise read as "training is configured" while nothing trains.
        """
        import os

        kind = (os.environ.get("AURA_FINETUNE_TRAINER") or "scripted").strip().lower()
        if kind == "local":
            from .adapters.local_lora_trainer import LocalLoraTrainer

            # torch/transformers/peft are imported by the trainer on first use, not here: the
            # container is constructed during settings validation and in every test, and neither
            # may pull them in.
            return LocalLoraTrainer(
                allow_cpu=self.settings.learning.finetune_allow_cpu,
                cpu_base_allowlist=self.settings.learning.finetune_cpu_base_allowlist,
                work_dir=Path(os.environ.get("AURA_FINETUNE_WORK_DIR") or "/tmp/aura-finetune"),
            )
        if kind != "scripted":
            raise ConfigurationError(
                f"AURA_FINETUNE_TRAINER={kind!r} is not a trainer; use 'scripted' or 'local'"
            )
        from .learning.finetune import ScriptedTrainer

        return ScriptedTrainer()

    def _build_state_backend(self) -> Any:
        url = self.settings.infrastructure.auth_redis_url
        if url and self.settings.infrastructure.cache_backend == "redis":
            from .adapters.redis_cache import RedisCache

            return RedisCache(url, metrics=self.metrics)
        return self.cache_backend

    def _build_cache(self) -> Any:
        backend = self.settings.infrastructure.cache_backend
        if backend == "redis":
            from .adapters.redis_cache import RedisCache

            return RedisCache(self.settings.infrastructure.redis_url, metrics=self.metrics)
        if backend != "memory":
            raise ConfigurationError(
                f"unknown cache backend {backend!r}", details={"supported": ["memory", "redis"]}
            )
        return InMemoryCache(max_entries=4096, default_ttl_s=self.settings.llm.cache_ttl_s)

    def _build_embedder(self) -> Any:
        name = self.settings.llm.embedding_provider
        model = self.settings.llm.embedding_model
        dimension = self.settings.llm.embedding_dimension

        if name == "local-embeddings":
            return HashEmbeddingProvider(dimension=dimension, model_id=model)
        if name == "sentence-transformers":
            from .llm.embeddings import SentenceTransformerProvider

            return SentenceTransformerProvider(
                model=model, dimension=dimension,
                max_batch_size=self.settings.llm.embedding_batch_size,
                revision=self.settings.llm.embedding_model_revision,
                query_prefix=self.settings.llm.embedding_query_prefix,
                document_prefix=self.settings.llm.embedding_document_prefix,
            )
        # Anything else is treated as the name of a configured provider whose base_url serves an
        # OpenAI-compatible /v1/embeddings endpoint.
        from .llm.embeddings import OpenAICompatibleEmbeddingProvider

        for provider in self.settings.llm.providers:
            if provider.name == name:
                return OpenAICompatibleEmbeddingProvider(
                    name=name, base_url=provider.base_url, model=model,
                    dimension=dimension, api_key=provider.api_key,
                    max_batch_size=self.settings.llm.embedding_batch_size,
                )
        raise ConfigurationError(
            f"embedding provider {name!r} is not configured",
            details={"known": [p.name for p in self.settings.llm.providers]},
        )

    async def _allowed_articles(self) -> list[str]:
        """The held articles a Super Admin let back into search (``knowledge/content_policy.py``)."""
        listing = getattr(self.sources, "list_all", None)
        sources = await (listing() if listing else self.sources.list_enabled())
        return [
            str(document_id) for source in sources if source.owner_id is None
            for document_id in (source.metadata or {}).get(ALLOWED_KEY) or ()
        ]

    def _build_global_corpus(self) -> Any:
        """The global corpus on Qdrant Cloud Inference, or ``None`` in the default local mode
        (ADR-081). Validation (``AuraSettings.validate``) has already refused a ``cloud`` setting
        without a Qdrant Cloud cluster or with a different local embedding model; this re-checks
        so a container built without validation cannot half-enable it."""
        knowledge = self.settings.knowledge
        if knowledge.global_corpus_inference != "cloud":
            return None
        from .config.settings import global_corpus_inference_problems

        problems = global_corpus_inference_problems(
            knowledge, self.settings.infrastructure, self.settings.llm
        )
        if problems:
            raise ConfigurationError(problems[0], details={"setting": "AURA_GLOBAL_CORPUS_INFERENCE"})
        from .adapters.qdrant_global import QdrantGlobalCorpus
        from .knowledge.global_corpus import GlobalCorpus, global_identity

        return GlobalCorpus(
            store=QdrantGlobalCorpus(
                url=self.settings.infrastructure.qdrant_url,
                api_key=self.settings.infrastructure.qdrant_api_key,
                model=knowledge.cloud_inference_model,
            ),
            embedder=self.embedder,
            identity=global_identity(
                logical_name=knowledge.global_index_name,
                schema_version=knowledge.schema_version,
                model=knowledge.cloud_inference_model,
                dimension=self.settings.llm.embedding_dimension,
            ),
            payload_for=self.index_manager.payload_for,
            model=knowledge.cloud_inference_model,
            batch_size=self.settings.llm.embedding_batch_size,
            metrics=self.metrics,
        )

    def _build_vector_store(self) -> Any:
        backend = self.settings.infrastructure.vector_backend
        if backend == "qdrant":
            from .adapters.qdrant_store import QdrantVectorStore

            return QdrantVectorStore(
                url=self.settings.infrastructure.qdrant_url,
                api_key=self.settings.infrastructure.qdrant_api_key,
            )
        if backend != "memory":
            raise ConfigurationError(
                f"unknown vector backend {backend!r}", details={"supported": ["memory", "qdrant"]}
            )
        return InMemoryVectorStore()

    def _build_adaptation_stores(self, *, use_postgres: bool) -> None:
        """The stores every company shares. Each row is keyed by ``project_id``, so one set serves
        all of them; what is per company is the services above (``_build_project_runtime``)."""
        if use_postgres:
            from .adapters.postgres_adaptation import (
                PostgresAdaptationOpsStore,
                PostgresBlueprintStore,
                PostgresTwinStore,
            )

            url = self.settings.infrastructure.database_url
            self.twin_store = PostgresTwinStore(url, pool=self._postgres_pool())
            self.blueprint_store = PostgresBlueprintStore(url, pool=self._postgres_pool())
            self.ops_store = PostgresAdaptationOpsStore(url, pool=self._postgres_pool())
        else:
            from .adapters.memory_adaptation import (
                InMemoryAdaptationOpsStore,
                InMemoryBlueprintStore,
                InMemoryTwinStore,
            )

            self.twin_store = InMemoryTwinStore()
            self.blueprint_store = InMemoryBlueprintStore()
            self.ops_store = InMemoryAdaptationOpsStore()

    def _build_companies(self, *, use_postgres: bool) -> None:
        """The company registry and the manager that builds a runtime per company (ADR-019 amended)."""
        from .adaptation.companies import CompanyRegistry
        from .adaptation.runtimes import ProjectRuntimes

        if use_postgres:
            from .adapters.postgres_companies import PostgresCompanyStore

            self.company_store = PostgresCompanyStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        else:
            from .adapters.memory_companies import InMemoryCompanyStore

            self.company_store = InMemoryCompanyStore()
        self.companies = CompanyRegistry(store=self.company_store, clock=self.clock, audit=self.audit,
                                         teams=self.tenancy.store)
        # ADR-094: deleting a team switches its connected system off first.
        self.tenancy.releasing = self.companies.team_deleting
        self.runtimes = ProjectRuntimes(
            build=self._build_project_runtime, companies=self.companies,
            default_company=lambda: self.settings.adaptation.default_company,
        )

    def _build_project_runtime(self, project_id: str) -> Any:
        """Everything one company needs (ADR-019 amended), over the shared stores and a view of the
        connector registry that can only see this company's connectors.

        The twin, planner, compiler, project knowledge, gate, tool materializer, deployment, drift
        watch and job runner of AP4-AP10 and the adaptation upgrade, exactly as they were built for
        the one project before companies existed -- one instance per company, because each holds its
        company's live blueprint, registered tools and agents.
        """
        from .adaptation.compiler import CompilerService
        from .adaptation.deployment import BlueprintDeployment
        from .adaptation.discovery import DiscoveryService
        from .adaptation.drift import DriftWatch
        from .adaptation.gate import BlueprintGate
        from .adaptation.jobs import AdaptationJobs
        from .adaptation.knowledge import ProjectKnowledge
        from .adaptation.labeling import LabelingPass, RouterLabelingModel
        from .adaptation.planner import CapabilityRegistry, PlanningService
        from .adaptation.runtime import BlueprintToolMaterializer
        from .adaptation.runtimes import ProjectRuntime
        from .adaptation.twin import TwinService
        from .domain.adaptation_ops import JobKind
        from .domain.discovery import DiscoveryBudget
        from .domain.gate import GateMode
        from .knowledge.documents import extract_document

        adaptation = self.settings.adaptation
        connectors = self.connectors.scoped(project_id)
        discovery = DiscoveryService(registry=connectors, clock=self.clock, audit=self.audit, metrics=self.metrics)

        # The labeling model is opt-in (``AURA_ADAPTATION_LABELER_ENABLED``) and goes through the
        # same self-hosted router as every other completion; without it, twins carry humanised
        # identifiers -- the complete degraded mode ADR-026 requires.
        model = None
        if adaptation.labeler_enabled:
            model = RouterLabelingModel(self.router, timeout_s=max(1.0, adaptation.labeler_timeout_s - 10.0))
        twins = TwinService(
            project_id=project_id, registry=connectors, discovery=discovery, store=self.twin_store,
            labeling=LabelingPass(model, batch_size=adaptation.labeler_batch_size,
                                  timeout_s=adaptation.labeler_timeout_s, metrics=self.metrics),
            clock=self.clock, audit=self.audit, metrics=self.metrics,
        )
        planner = PlanningService(registry=CapabilityRegistry.from_directory(), twins=twins, metrics=self.metrics)
        compiler = CompilerService(
            twins=twins, planner=planner, connectors=connectors, store=self.blueprint_store,
            clock=self.clock, audit=self.audit, metrics=self.metrics,
        )

        # AP10: the project's documents, ingested under the project's own owner on deploy and
        # searched by the blueprint's native `project_knowledge` tool.
        knowledge = ProjectKnowledge(
            project_id=project_id, knowledge=self.knowledge, documents=self.documents,
            extract=extract_document, open_connector=connectors.open_active,
        )
        late: dict[str, Any] = {}  # the drift watch is built after the deployment it watches
        materializer = BlueprintToolMaterializer(
            tools=self.tools, open_connector=connectors.open_active,
            grace_s=adaptation.tool_grace_s, metrics=self.metrics, knowledge=knowledge,
            paused=lambda name: late.get("drift") is not None and late["drift"].is_paused(name),
            project_id=project_id,
        )
        # The gate's candidate runs in a throwaway registry under the *serving* policy (same
        # allow/deny lists), so what it refuses is what a live turn would refuse. No metrics,
        # events or audit sink: simulated calls are not user activity.
        tool_settings = self.settings.tools
        gate = BlueprintGate(
            open_connector=connectors.open_active,
            new_registry=lambda: ToolRegistry(
                policy=ToolPolicy.from_settings(tool_settings), allowlist=tool_settings.allowlist,
                denylist=tool_settings.denylist, default_timeout_s=tool_settings.default_timeout_s,
            ),
            clock=self.clock, mode=GateMode(adaptation.gate_mode),
            min_coverage=adaptation.gate_min_coverage, probe_seeds=adaptation.gate_probe_seeds,
            metrics=self.metrics,
        )
        deployment = BlueprintDeployment(
            project_id=project_id, store=self.blueprint_store, approvals=self.approvals,
            agents=self.agents, materializer=materializer, clock=self.clock,
            gate=gate, twins=twins, audit=self.audit, metrics=self.metrics, knowledge=knowledge,
        )
        drift = DriftWatch(
            project_id=project_id, twins=twins, blueprints=self.blueprint_store, store=self.ops_store,
            compiler=compiler, clock=self.clock, audit=self.audit, metrics=self.metrics,
        )
        late["drift"] = drift

        async def snapshot(params: Any, by: str, progress: Any) -> dict[str, Any]:
            budget_fields = {k: v for k, v in params.items() if k != "connector_ids"}
            result = await twins.snapshot(by=by, budget=DiscoveryBudget(**budget_fields),
                                          connector_ids=params.get("connector_ids"), progress=progress)
            return {"version": result.version.version, "created": result.created, "diff": result.diff.summary()}

        async def evaluate(params: Any, by: str, progress: Any) -> dict[str, Any]:
            await progress(step="evaluate", version=params["version"])
            record = await deployment.evaluate(int(params["version"]), by=by)
            return {"summary": record.summary(),
                    "evaluation": record.evaluation.summary() if record.evaluation is not None else None}

        async def drift_check(params: Any, by: str, progress: Any) -> dict[str, Any]:
            return await drift.check(by=by, progress=progress)

        jobs = AdaptationJobs(
            project_id=project_id, store=self.ops_store, clock=self.clock, audit=self.audit,
            stale_after_s=adaptation.job_stale_s,
            handlers={JobKind.SNAPSHOT: snapshot, JobKind.EVALUATE: evaluate, JobKind.DRIFT_CHECK: drift_check},
        )
        return ProjectRuntime(
            project_id=project_id, connectors=connectors, discovery=discovery, twins=twins, planner=planner,
            compiler=compiler, knowledge=knowledge, deployment=deployment, drift=drift, jobs=jobs,
        )

    def _build_control(self, *, use_postgres: bool) -> None:
        """The control center (ADR-037): store, vault, step-up and the platform verifiers.

        Platform tokens are sealed by the same vault as connector credentials, under
        ``AURA_SECRETS_ENCRYPTION_KEY``; with no key the page still opens and says so, and no
        token can be saved. Outside production-like environments the step-up and platform
        checks are the in-process adapters, so tests and a local gateway never call Google or a
        platform: register a re-sign-in token on ``control_reverifier`` to exercise them.
        """
        from .adapters.control_store import InMemoryControlStore, PostgresControlStore
        from .adapters.credential_vault import (
            SECRETS_KEYS_ENV,
            EncryptedCredentialVault,
            InMemoryCiphertextStore,
        )
        from .adapters.field_crypto import FieldCipher
        from .config.settings import secrets_encryption_keys
        from .control.service import ControlService, StepUpService
        from .control.wiring import cloudflare_api_root

        settings = self.settings
        url = settings.infrastructure.database_url
        if use_postgres:
            from .adapters.postgres_adaptation import PostgresCiphertextStore

            store: Any = PostgresControlStore(url, pool=self._postgres_pool())
            ciphertexts: Any = PostgresCiphertextStore(url, pool=self._postgres_pool())
        else:
            store = InMemoryControlStore()
            ciphertexts = InMemoryCiphertextStore()
        try:
            cipher = FieldCipher(secrets_encryption_keys(), setting=SECRETS_KEYS_ENV)
        except ConfigurationError as exc:
            # Built on every boot, unlike Track AP's vault (behind AURA_ADAPTATION_ENABLED): a
            # malformed key must cost the control center, not the gateway. The page then shows
            # the "set the vault key" warning and nothing can be connected.
            logger.error(
                "control center vault disabled: the secrets key is not usable",
                extra={"setting": SECRETS_KEYS_ENV, "error": str(exc)},
            )
            cipher = FieldCipher.disabled()
        vault = EncryptedCredentialVault(cipher=cipher, store=ciphertexts)
        control = settings.control
        if settings.environment.is_production_like:
            from .adapters.identity_reverify import GoogleReverifier
            from .adapters.platform_verify import HttpPlatformVerifier

            reverifier: Any = GoogleReverifier(client_ids=control.google_client_ids)
            verifier: Any = HttpPlatformVerifier(
                default_qdrant_url=settings.infrastructure.qdrant_url,
                cloudflare_api_root=cloudflare_api_root(settings.llm.providers),
            )
        else:
            from .adapters.identity_reverify import StaticReverifier
            from .adapters.platform_verify import StaticPlatformVerifier

            reverifier = StaticReverifier()
            verifier = StaticPlatformVerifier()
        self.control_store = store
        self.control_vault = vault
        self.control_reverifier = reverifier
        self.control_verifier = verifier
        self.step_up = StepUpService(
            store=store, reverifier=reverifier,
            max_age_s=control.step_up_max_age_s, ttl_s=control.step_up_ttl_s,
        )
        self.control = ControlService(
            store=store, vault=vault, verifier=verifier, writes_per_hour=control.writes_per_hour,
        )

        import os

        # Stage 2: Railway, reached with the project token stored above. Read from the vault on
        # every call, so connecting or replacing the token takes effect without a restart.
        from .control.railway import RailwayService
        from .control.service import Reconciler
        from .domain.control import Platform

        if settings.environment.is_production_like:
            from .adapters.railway_platform import RailwayPlatform
            from .adapters.settings_probe import SubprocessSettingsValidator

            async def railway_token() -> str:
                return (await self.control.token(Platform.RAILWAY)).reveal()

            railway_api: Any = RailwayPlatform(token_source=railway_token)
            validator: Any = SubprocessSettingsValidator()
        else:
            from .adapters.railway_platform import InMemoryRailway
            from .adapters.settings_probe import StaticSettingsValidator

            railway_api = InMemoryRailway()
            validator = StaticSettingsValidator()
        # Stage 3: the inference Space, reached with the stored HF token; the Space itself is the
        # one named when that token was connected.
        from .control.space import SpaceService

        if settings.environment.is_production_like:
            from .adapters.hf_space import HfSpaceHost

            async def hf_token() -> str:
                return (await self.control.token(Platform.HF_SPACE)).reveal()

            space_api: Any = HfSpaceHost(token_source=hf_token)
        else:
            from .adapters.hf_space import InMemorySpace

            space_api = InMemorySpace()
        self.space_api = space_api
        self.space = SpaceService(
            control=self.control, api=space_api, store=store, watch_s=control.space_watch_s,
        )
        self.railway_api = railway_api
        self.settings_validator = validator
        # Railway sets RAILWAY_SERVICE_ID in every service's container: the gateway's own id is
        # the service whose variables the AURA settings tab (and every key, stage 4) edits.
        self.railway = RailwayService(
            control=self.control, api=railway_api, validator=validator,
            self_service_id=(os.environ.get("RAILWAY_SERVICE_ID") or "").strip(),
        )

        # Stage 4: provider keys. A key is a gateway variable; the Cloudflare management token
        # (stored above) creates and revokes Workers AI keys at the API root derived from the
        # configured Workers AI provider.
        from .control.keys import KeysService
        from .control.wiring import key_slots

        if settings.environment.is_production_like:
            from .adapters.cloudflare_account import HttpCloudflareAccount
            from .adapters.cloudflare_tokens import HttpCloudflareTokens

            async def cloudflare_token() -> str:
                return (await self.control.token(Platform.CLOUDFLARE)).reveal()

            cloudflare_api: Any = HttpCloudflareTokens(
                token_source=cloudflare_token, api_root=cloudflare_api_root(settings.llm.providers),
            )
            cloudflare_account: Any = HttpCloudflareAccount(
                token_source=cloudflare_token, api_root=cloudflare_api_root(settings.llm.providers),
            )
        else:
            from .adapters.cloudflare_account import InMemoryCloudflareAccount
            from .adapters.cloudflare_tokens import InMemoryCloudflareTokens

            cloudflare_api = InMemoryCloudflareTokens()
            cloudflare_account = InMemoryCloudflareAccount()
        self.cloudflare_tokens = cloudflare_api
        self.cloudflare_account = cloudflare_account

        # Stage 5: Qdrant Cloud (the cluster named when its key was connected, or the gateway's
        # own) and Grafana Cloud (the stack named with its token).
        from .control.monitoring import MonitoringService
        from .control.vector import VectorService
        from .adapters.alert_rules import load_alert_groups

        qdrant_default = settings.infrastructure.qdrant_url
        if settings.environment.is_production_like:
            from .adapters.grafana_cloud import HttpGrafanaCloud
            from .adapters.qdrant_admin import HttpQdrantAdmin

            async def qdrant_key() -> str:
                return (await self.control.token(Platform.QDRANT)).reveal()

            async def qdrant_url() -> str:
                credential = await store.get_credential(Platform.QDRANT)
                return (credential.target if credential and credential.target else qdrant_default) or ""

            async def grafana_token() -> str:
                return (await self.control.token(Platform.GRAFANA)).reveal()

            async def grafana_stack_url() -> str:
                credential = await store.get_credential(Platform.GRAFANA)
                return credential.target if credential else ""

            vector_api: Any = HttpQdrantAdmin(token_source=qdrant_key, url_source=qdrant_url)
            grafana_api: Any = HttpGrafanaCloud(token_source=grafana_token, stack_source=grafana_stack_url)
        else:
            from .adapters.grafana_cloud import InMemoryGrafana
            from .adapters.qdrant_admin import InMemoryQdrant

            vector_api = InMemoryQdrant()
            grafana_api = InMemoryGrafana()
        self.vector_api = vector_api
        self.grafana_api = grafana_api
        self.vector = VectorService(control=self.control, api=vector_api, store=store, default_url=qdrant_default)
        self.monitoring = MonitoringService(
            control=self.control, store=store, api=grafana_api, rules=load_alert_groups,
            metrics_token_set=lambda: bool((os.environ.get("AURA_METRICS_TOKEN") or "").strip()),
        )
        self.keys = KeysService(
            control=self.control, store=store, railway=self.railway, space=self.space,
            space_api=space_api, cloudflare=cloudflare_api, slots=key_slots(settings.llm.providers),
            provider_health=lambda: self.router.stats(),
        )
        # Stage 6: the Cloudflare tab's engine (providers, model catalog). A removed provider's
        # token is revoked by the reconciler, and only once the change has stayed healthy.
        from .control.cloudflare import REVOKE_ACTION, CloudflareControl

        self.cloudflare_control = CloudflareControl(
            control=self.control, store=store, railway=self.railway, tokens=cloudflare_api,
            account=cloudflare_account, api_root=cloudflare_api_root(settings.llm.providers),
            provider_health=lambda: self.router.stats(),
        )
        self.control_reconciler = Reconciler(
            store=store, vault=vault,
            platforms={Platform.RAILWAY: railway_api, Platform.HF_SPACE: space_api},
            watch_s=control.rollback_watch_s,
            success_hooks={REVOKE_ACTION: self.cloudflare_control.revoke_after_success},
        )
        self._reconciler_task: Any = None

    def _build_adaptation(self, *, use_postgres: bool) -> Any:
        """The connector registry, its vault and its stores -- or ``None`` when Track AP is off.

        The vault uses the third-party-credentials key (``AURA_SECRETS_ENCRYPTION_KEY``), not the
        data key: losing it costs "re-enter every connector password", not every user's memories,
        so the two rotate independently (``adapters/field_crypto.py``). With no key configured the
        registry still builds -- connectors that need no credential work, and a credentialed
        registration is refused by the vault rather than stored in the clear.
        """
        if not self.settings.adaptation.enabled:
            return None
        from .adaptation.connectors import ConnectorRegistry
        from .adapters.connectors.files import FilesConnectorFactory
        from .adapters.connectors.git import GitConnectorFactory
        from .adapters.connectors.mssql import SqlServerConnectorFactory
        from .adapters.connectors.mysql import MySqlConnectorFactory
        from .adapters.connectors.openapi import OpenApiConnectorFactory
        from .adapters.connectors.postgres import PostgresConnectorFactory
        from .adapters.credential_vault import (
            SECRETS_KEYS_ENV,
            EncryptedCredentialVault,
            InMemoryCiphertextStore,
        )
        from .adapters.field_crypto import FieldCipher
        from .config.settings import secrets_encryption_keys
        from .domain.connectors import ConnectorKind

        url = self.settings.infrastructure.database_url
        if use_postgres:
            from .adapters.postgres_adaptation import PostgresCiphertextStore, PostgresConnectorStore

            store: Any = PostgresConnectorStore(url, pool=self._postgres_pool())
            ciphertexts: Any = PostgresCiphertextStore(url, pool=self._postgres_pool())
        else:
            from .adapters.memory_adaptation import InMemoryConnectorStore

            store = InMemoryConnectorStore()
            ciphertexts = InMemoryCiphertextStore()
        vault = EncryptedCredentialVault(
            cipher=FieldCipher(secrets_encryption_keys(), setting=SECRETS_KEYS_ENV), store=ciphertexts
        )
        factories: dict[Any, Any] = {
            ConnectorKind.POSTGRES: PostgresConnectorFactory(forbidden_targets=(url,)),
            ConnectorKind.OPENAPI: OpenApiConnectorFactory(),
            # Discovery only (AP10): their tables compile to no tool until each dialect has reads.
            ConnectorKind.MYSQL: MySqlConnectorFactory(),
            ConnectorKind.SQL_SERVER: SqlServerConnectorFactory(),
        }
        if self.settings.adaptation.files_root:
            # Offered only with an operator-chosen root: no root, no readable path on this host.
            factories[ConnectorKind.FILES] = FilesConnectorFactory(root=self.settings.adaptation.files_root)
        if self.settings.adaptation.git_root:
            # Read-only checkouts under an operator-chosen root (AP10): discovery only, never run.
            factories[ConnectorKind.GIT] = GitConnectorFactory(root=self.settings.adaptation.git_root)
        return ConnectorRegistry(
            store=store,
            vault=vault,
            approvals=self.approvals,
            factories=factories,
            clock=self.clock,
            audit=self.audit,
            metrics=self.metrics,
        )

    def _postgres_pool(self) -> Any:
        """One connection pool shared by every Postgres-backed store.

        Built on first request and memoised. Two stores against the same database with separate
        pools would double the connection count for no benefit -- the prod compose configures
        Postgres for a modest `max_connections`, and each gateway worker holding two pools is how a
        four-worker deployment exhausts it.
        """
        if self._pg_pool is None:
            from .adapters.postgres_store import PostgresPool

            infra = self.settings.infrastructure
            self._pg_pool = PostgresPool(
                infra.database_url,
                min_size=infra.postgres_pool_min_size,
                max_size=infra.postgres_pool_max_size,
                command_timeout_s=infra.postgres_command_timeout_s,
                max_inactive_connection_lifetime_s=infra.postgres_max_inactive_connection_lifetime_s,
            )
        return self._pg_pool

    def _field_cipher(self) -> Any:
        """The data-at-rest cipher shared by every store that encrypts a column. Memoised."""
        if self._cipher is None:
            self._cipher = build_field_cipher(self.settings, metrics=self.metrics)
        return self._cipher

    def _build_document_store(self) -> Any:
        backend = self.settings.infrastructure.document_backend
        if backend == "postgres":
            from .adapters.postgres_store import PostgresDocumentStore

            return PostgresDocumentStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown document backend {backend!r}")
        return InMemoryDocumentStore()

    def _build_memory_store(self) -> Any:
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_store import PostgresMemoryStore

            return PostgresMemoryStore(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(),
                cipher=self._field_cipher(),
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        return InMemoryMemoryStore()

    def _build_user_data_keys(self) -> Any:
        """The `UserDataKeyStore` (ADR-032): per-user data keys wrapped by the field cipher's
        keys (`AURA_DATA_ENCRYPTION_KEYS`), so they rotate with it."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_user_data_keys import PostgresUserDataKeyStore

            return PostgresUserDataKeyStore(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(),
                cipher=self._field_cipher(),
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.user_data_keys import InMemoryUserDataKeyStore

        return InMemoryUserDataKeyStore()

    def _build_legacy_personal_os_store(self) -> Any:
        """`aura_personal_os_records`, the agent's store before ADR-032. Read by
        `scripts/move_personal_os_records.py` and cleared by erasure; nothing else writes it.
        None in memory mode, where there is no old data to move."""
        if self.settings.infrastructure.memory_backend == "postgres":
            from .adapters.postgres_personal_os import PostgresPersonalOsStore

            return PostgresPersonalOsStore(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(),
                cipher=self._field_cipher(),
            )
        return None

    def _build_personal_os_store(self) -> Any:
        """The agent's personal-OS store (ADR-032): the app's synced tables in production, so
        the agent and the app share one store; in memory otherwise."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_synced_personal_os import PostgresSyncedPersonalOsStore

            return PostgresSyncedPersonalOsStore(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(),
                keys=self.user_data_keys,
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        return InMemoryPersonalOsStore()

    def _build_engineer_run_store(self) -> Any:
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_engineer_runs import PostgresEngineerRunStore

            return PostgresEngineerRunStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        return InMemoryEngineerRunStore()

    def _build_engineer_consent_store(self) -> Any:
        """Consent to the Engineer's Anthropic notice (D-03). Postgres with the other per-user
        stores, so an answer reaches every gateway worker and survives a restart."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_engineer_consent import PostgresEngineerConsentStore

            return PostgresEngineerConsentStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.engineer_consent import InMemoryEngineerConsentStore

        return InMemoryEngineerConsentStore()

    def _build_notification_stores(self) -> tuple[Any, Any]:
        """The notification inbox and its settings. Postgres with the other per-user stores, so a
        notification written on one gateway worker is listed from any other."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_notifications import PostgresNotificationSettingsStore, PostgresNotificationStore

            url, pool = self.settings.infrastructure.database_url, self._postgres_pool()
            return PostgresNotificationStore(url, pool=pool), PostgresNotificationSettingsStore(url, pool=pool)
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.notifications import InMemoryNotificationSettingsStore, InMemoryNotificationStore

        return InMemoryNotificationStore(), InMemoryNotificationSettingsStore()

    def _build_remote_control_store(self) -> Any:
        """Phone <-> desktop IDE links, and what the IDE publishes for the phone. Postgres with the
        other per-user stores, so a link made on one gateway worker is served by any other."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_remote_control import PostgresRemoteControlStore

            return PostgresRemoteControlStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.remote_control import InMemoryRemoteControlStore

        return InMemoryRemoteControlStore()

    def _build_cloud_session_store(self) -> Any:
        """Cloud session records (ADR-072). Postgres with the other per-user stores; the payload is
        sealed with the shared field cipher (``AURA_DATA_ENCRYPTION_KEYS``, required in production)."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_cloud_sessions import PostgresCloudSessionStore

            return PostgresCloudSessionStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool(), cipher=self._field_cipher()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.cloud_sessions import InMemoryCloudSessionStore

        return InMemoryCloudSessionStore()

    def _build_model_settings_store(self) -> Any:
        """A person's standing model preferences. Postgres with the other per-user stores, so a
        preference set on one gateway worker applies to the next chat on any other."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_model_settings import PostgresModelSettingsStore

            return PostgresModelSettingsStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.model_settings import InMemoryModelSettingsStore

        return InMemoryModelSettingsStore()

    def _build_approval_ledger(self) -> Any:
        """The record of held tool calls (``domain/approvals.py``). Postgres with the other per-user
        stores, so a call held on one worker is listed and refused from any other."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_tool_approvals import PostgresApprovalLedger

            return PostgresApprovalLedger(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.approvals import InMemoryApprovalLedger

        return InMemoryApprovalLedger()

    def _build_custom_agent_store(self) -> Any:
        """A person's own agents (``domain/custom_agents.py``). Postgres with the other per-user
        stores, so an agent made on one request is there for the next, on any gateway worker."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_custom_agents import PostgresCustomAgentStore

            return PostgresCustomAgentStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.custom_agents import InMemoryCustomAgentStore

        return InMemoryCustomAgentStore()

    def _build_chat_file_store(self) -> Any:
        """Files attached to one chat (ADR-082). Postgres with the other per-user stores, so a
        file attached on one request is there for every later turn, on any gateway worker."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_chat_files import PostgresChatFileStore

            return PostgresChatFileStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.chat_files import InMemoryChatFileStore

        return InMemoryChatFileStore()

    def _build_skills_store(self) -> Any:
        """Approved skills and pending proposals (ADR-076), with the other per-user stores."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_skills import PostgresSkillStore

            return PostgresSkillStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        from .adapters.skills import InMemorySkillStore

        return InMemorySkillStore()

    async def _reconcile_agent_run(self, run: Any) -> Any:
        from .api.agent_runs import reconciled

        return await reconciled(self, run)

    def _build_skill_service(self) -> Any:
        """The per-turn skill decision (ADR-076). ``AURA_SKILL_MATCH=off`` leaves it unwired, and no
        turn gains a skill step. The online search exists only when ``AURA_SKILL_SOURCES`` lists
        sources; each entry is checked here, so a typo fails at start-up, not on a turn."""
        cfg = self.settings.skills
        if cfg.match == "off":
            return None
        from pathlib import Path as _Path

        from .skills import SkillMatcher, SkillService, load_library

        source = None
        if cfg.sources:
            from .adapters.github_skill_source import GitHubSkillSource, parse_skill_sources

            try:
                parsed = parse_skill_sources(cfg.sources)
            except ValueError as exc:
                raise ConfigurationError(f"AURA_SKILL_SOURCES: {exc}") from exc
            # Public sources, read without a token: the index is cached for an hour.
            source = GitHubSkillSource(parsed)

        files_root = self.settings.tools.files_root or None
        project_root_for = None
        if files_root:
            root = _Path(files_root)
            if self.settings.tools.files_per_user:
                from .tools.per_user_workspace import user_directory_name

                def project_root_for(user_id: str) -> Any:
                    return root / user_directory_name(user_id)
            else:
                def project_root_for(user_id: str) -> Any:
                    return root

        # The echo provider is a test stand-in that answers from a script or by repeating its input:
        # asking it which skill fits decides nothing, and in a scripted run (the evaluation gate,
        # the test suite) the question would take a turn written for the planner. With no other
        # provider enabled there is no model to ask, so the word match decides.
        mode = cfg.match
        if mode == "model" and all(p.kind == "echo" for p in self.settings.llm.enabled_providers):
            mode = "words"
        return SkillService(
            library=load_library(), store=self.skills_store,
            matcher=SkillMatcher(self.router, mode=mode, timeout_s=cfg.match_timeout_s),
            source=source, project_root_for=project_root_for, clock=self.clock.now,
        )

    def _build_agent_router(self) -> Any:
        """Automatic agent routing (ADR-079). ``AURA_AGENT_ROUTING=off`` leaves it unwired, and an
        ``"auto"`` turn runs as the orchestrator, alone. As for skills, a deployment whose only
        provider is the echo stand-in has no model to ask, so the word score decides."""
        cfg = self.settings.agent_routing
        if cfg.mode == "off":
            return None
        from .agents.routing import AgentRouter

        mode = cfg.mode
        if mode == "model" and all(p.kind == "echo" for p in self.settings.llm.enabled_providers):
            mode = "words"
        return AgentRouter(
            self.router, mode=mode, timeout_s=cfg.timeout_s, max_agents=cfg.max_agents,
            helper_deadline_s=cfg.helper_deadline_s,
        )

    def _build_evidence_assessor(self) -> Any:
        """The pre-answer evidence assessment (``planning/evidence.py``). Unwired when switched off,
        and -- as for routing and skills -- for a deployment whose only provider is the echo
        stand-in, which has no model to ask and whose scripted turns an extra call would consume."""
        cfg = self.settings.reasoning
        if not cfg.evidence_assessment_enabled or not cfg.planning_enabled:
            return None
        if all(p.kind == "echo" for p in self.settings.llm.enabled_providers):
            return None
        from .planning.evidence import EvidenceAssessor

        router = self.router

        def schema_hint(schema: Any) -> Any:
            # A schema on a request is a routing requirement (`no_json_mode` excludes a provider), so
            # it is sent only when some provider can honour it; the answer is validated either way.
            for name in router.provider_names:
                caps = getattr(router.get(name), "capabilities", None)
                if caps is not None and caps.supports_json_mode:
                    return schema
            return None

        return EvidenceAssessor(
            router=router, prompts=self.prompts, timeout_s=cfg.evidence_assessment_timeout_s,
            stale_after_s=cfg.evidence_conversation_max_age_s, schema_hint=schema_hint,
            metrics=self.metrics,
        )

    def _build_cloud_clone(self) -> Any:
        """The async clone service for cloud sessions (ADR-072 WP-10). ``None`` unless cloud sessions are
        on *and* this deployment has a workspace manager and host-side git (a clone needs both)."""
        if not self.settings.cloud_sessions.enabled or self.workspace_manager is None or self.host_git is None:
            return None
        from .domain.cloud_clone import CloneLimits
        from .tools.cloud_clone import CloneService
        from .tools.coding import _transfer_runner

        c = self.settings.cloud_clone

        async def size_probe(user_id: Any, repo: str) -> int | None:
            client = await self.github_client_resolver(user_id) if self.github_client_resolver else None
            probe = getattr(client, "repo_size_bytes", None)
            return await probe(repo) if probe is not None else None

        return CloneService(
            store=self.cloud_sessions, clock=self.clock, host_git=self.host_git, runner=self.sandbox_runner,
            limits=CloneLimits(max_repo_bytes=c.max_repo_mb * 1024 * 1024, max_files=c.max_files,
                               max_clone_s=c.max_clone_s, depth=c.depth, max_push_bytes=c.max_push_mb * 1024 * 1024),
            open_workspace=self.workspace_manager.open, token_resolver=self._github_token_resolver,
            size_probe=size_probe, transfer_for=_transfer_runner, audit=self.audit,
        )

    async def _audit_cloud_git(self, user_id: Any, action: str, outcome: str, resource: str, detail: dict) -> None:
        """Audit a refused (or allowed) cloud-session push (ADR-072 WP-10). Never carries a token."""
        from .ports.runtime import AuditEvent

        try:
            await self.audit.record(AuditEvent(
                action=action, actor=str(getattr(user_id, "value", user_id)), outcome=outcome,
                resource=resource, at=self.clock.now(), detail=detail,
            ))
        except Exception:  # auditing must not decide whether a push is refused
            pass

    async def _github_token_resolver(self, user_id: Any) -> str | None:
        """The caller's forge token, for host-side git only.

        A separate channel from `github_client_resolver` on purpose: the token is a credential,
        and reaching into a client's private attribute to find it would both couple the tool
        layer to one adapter and silently yield nothing for any other implementation of the port.
        """
        client = await self.github_client_resolver(user_id) if self.github_client_resolver else None
        if client is None:
            return None
        return getattr(client, "token", None) or getattr(client, "_token", None)

    def _build_host_git(self) -> Any:
        """Real `git`, run by *this* process: against a Docker workspace directory, or for a
        cloud workspace in folders of its own (`adapters/host_git.py`).

        Host-side so a private clone's token never enters the sandbox: the workspace gets a
        complete checkout -- history, branches, tags -- and no credential in any file a
        model-chosen command could read. `None` without a server-side runner, since there would
        be no workspace to run it for.

        `AURA_SANDBOX_IN_CONTAINER_GIT` is the opt-out for operators who would rather have git
        inside the *Docker* container and accept that a command can then read the credential; it
        is off by default and deliberately not the recommended path. It does not apply to cloud
        sandboxes, where the token never enters.
        """
        if self.server_sandbox_runner is None or (
            getattr(self, "docker_sandbox_runner", None) is not None
            and self.settings.sandbox.in_container_git
        ):
            return None
        from .adapters.host_git import HostGitService

        return HostGitService(timeout_s=self.settings.sandbox.timeout_s)

    def _build_workspace_manager(self) -> Any:
        """`None` unless a runner that actually implements the durable half exists.

        Capability-probed rather than merely non-None, because `sandbox_runner` is now always a
        `CompositeSandboxRunner`: it routes a task to the caller's desktop or to the server-side
        sandbox, and can pause or reap neither. Building a manager on it would produce a
        workspace that appears to persist and is never reclaimed -- worse than not offering the
        feature. The server-side runners (Docker, cloud) are the ones that can, so the manager is
        built against one of those directly.
        """
        runner = self.server_sandbox_runner
        if runner is None or not hasattr(runner, "open_workspace"):
            return None
        from .tools.workspaces import WorkspaceManager

        sandbox = self.settings.sandbox
        cloud = runner is getattr(self, "cloud_sandbox_runner", None)
        return WorkspaceManager(
            runner=runner,
            store=self.workspaces,
            host_root="" if cloud else sandbox.host_root,
            # A cloud sandbox uses none of this host's memory, so there is none to check before
            # starting one (its own size is what the runner reports in `workspace_stats`).
            memory_limit="0" if cloud else sandbox.memory_limit,
            max_workspaces=sandbox.max_workspaces,
            max_running=sandbox.max_running,
            ttl_hours=sandbox.workspace_ttl_hours,
            hot_idle_s=sandbox.hot_idle_s,
            disk_quota_mb=sandbox.workspace_disk_quota_mb,
            min_free_memory_mb=0 if cloud else sandbox.min_free_memory_mb,
            clock=self.clock,
            metrics=self.metrics,
            provider="railway" if cloud else "docker",
            limits=self.cloud_allowance if cloud else None,
            max_workspaces_per_user=sandbox.max_workspaces_per_user,
            max_running_per_user=sandbox.max_running_per_user,
        )

    def _build_workspace_store(self) -> Any:
        """Same backend switch as `_build_engineer_run_store`, deliberately: a deployment that
        keeps engineer-run history in Postgres and workspaces in memory would forget every
        workspace on restart while still claiming, in its own history, to have created them."""
        backend = self.settings.infrastructure.memory_backend
        if backend == "postgres":
            from .adapters.postgres_workspaces import PostgresWorkspaceStore

            return PostgresWorkspaceStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        if backend != "memory":
            raise ConfigurationError(f"unknown memory backend {backend!r}")
        return InMemoryWorkspaceStore()

    def _build_ocr_engine(self) -> Any:
        """`None` unless both the operator opted in (`ocr_enabled`) and the `tesseract` binary is
        actually on PATH -- `ports/documents.py`'s "sensible default is nothing" stays true
        wherever the binary genuinely is not there, e.g. this platform's own CI image."""
        if not self.settings.knowledge.ocr_enabled:
            return None
        from .adapters.tesseract_ocr import TesseractOcrEngine, tesseract_available

        if not tesseract_available():
            return None
        return TesseractOcrEngine(lang=self.settings.knowledge.ocr_lang)

    def _build_image_normalizer(self) -> Any:
        """`None` unless vision is on and Pillow is importable (it is a declared dependency, so
        the second condition only fails on a broken install, and then loudly at startup)."""
        vision = self.settings.vision
        if not vision.enabled:
            return None
        from .adapters.pillow_images import PillowImageNormalizer

        return PillowImageNormalizer(
            max_bytes=vision.max_image_bytes,
            max_pixels=vision.max_pixels,
            max_edge_px=vision.max_edge_px,
        )

    def _build_vision_engine(self) -> Any:
        """The kernel's image perception step (ADR-031), or `None` with vision off. Built even
        when no provider declares the image modality: the engine then falls back to OCR or
        reports `dependency_unavailable`, which is the honest answer, rather than vanishing."""
        if not self.settings.vision.enabled:
            return None
        from .vision.engine import VisionEngine

        return VisionEngine(
            router=self.router,
            settings=self.settings.vision,
            ocr=self.ocr_engine,
            metrics=self.metrics,
        )

    def _build_stt_engine(self) -> Any:
        """`None` unless both opted in (`voice.stt_enabled`) and the `faster-whisper` package is
        actually importable -- the model itself loads lazily on first real call, so this check
        costs nothing at container-build time."""
        if not self.settings.voice.stt_enabled:
            return None
        from .adapters.whisper_stt import FasterWhisperEngine, faster_whisper_available

        if not faster_whisper_available():
            return None
        return FasterWhisperEngine(
            model_size=self.settings.voice.stt_model,
            revision=self.settings.voice.stt_model_revision,
        )

    def _build_tts_engine(self) -> Any:
        """`None` unless opted in (`voice.tts_enabled`) and espeak-ng is on PATH.

        Piper is primary for both languages when the binary and that language's ONNX sit
        on disk. espeak-ng is last-resort only (English `en-us`, Arabic `-v ar`).
        """
        if not self.settings.voice.tts_enabled:
            return None
        from .adapters.espeak_tts import EspeakTtsEngine, espeak_available
        from .adapters.language_aware_tts import LanguageAwareTtsEngine
        from .adapters.piper_tts import PiperTtsEngine, piper_available

        if not espeak_available():
            return None
        voice = self.settings.voice
        english = EspeakTtsEngine(
            voice=voice.tts_voice,
            rate_wpm=voice.tts_rate_wpm,
            word_gap=voice.tts_word_gap,
            pitch=voice.tts_pitch,
            amplitude=voice.tts_amplitude,
        )
        arabic_fallback = EspeakTtsEngine(
            voice=voice.tts_ar_voice,
            rate_wpm=voice.tts_ar_rate_wpm,
            word_gap=voice.tts_word_gap,
            pitch=voice.tts_pitch,
            amplitude=voice.tts_amplitude,
        )
        prosody = {
            "length_scale": voice.piper_length_scale,
            "noise_scale": voice.piper_noise_scale,
            "noise_w": voice.piper_noise_w,
            "sentence_silence": voice.piper_sentence_silence,
        }
        piper_en = (
            PiperTtsEngine(model_path=voice.piper_en_model, **prosody)
            if piper_available(voice.piper_en_model)
            else None
        )
        piper_ar = (
            PiperTtsEngine(
                model_path=voice.piper_ar_model,
                tashkeel_model=voice.piper_tashkeel_model,
                **prosody,
            )
            if piper_available(voice.piper_ar_model)
            else None
        )
        return LanguageAwareTtsEngine(
            english=english,
            arabic_fallback=arabic_fallback,
            piper_en=piper_en,
            piper_ar=piper_ar,
            english_voice=voice.tts_voice,
            english_rate_wpm=voice.tts_rate_wpm,
            arabic_voice=voice.tts_ar_voice,
            arabic_rate_wpm=voice.tts_ar_rate_wpm,
        )

    def _build_live_voice(self) -> Any | None:
        """Return a factory callable ``() -> LiveVoiceSession kwargs dict`` or ``None``.

        Live voice is refused unless ``live_enabled`` and both speech engines exist — matching
        the HTTP routes' refusal to silently degrade.
        """
        voice = self.settings.voice
        if not voice.live_enabled:
            return None
        if self.stt_engine is None or self.tts_engine is None:
            return None

        from .voice import LiveVoiceConfig

        cfg = LiveVoiceConfig(
            sample_rate=voice.live_sample_rate,
            frame_ms=voice.live_frame_ms,
            silence_hangover_ms=voice.live_silence_hangover_ms,
            min_speech_ms=voice.live_min_speech_ms,
            barge_in_ms=voice.live_barge_in_ms,
            max_utterance_ms=voice.live_max_utterance_ms,
            max_output_tokens=voice.live_max_output_tokens,
            playback_sample_rate_hint=voice.live_playback_sample_rate,
            english_only_stt=voice.stt_model.endswith(".en"),
        )
        return {
            "enabled": True,
            "config": cfg,
            "vad_factory": self._live_vad_factory(cfg.sample_rate),
            "stt": self.stt_engine,
            "tts": self.tts_engine,
            "nlp": self.nlp,
            "max_sessions": voice.live_max_sessions,
            "kernel": self.kernel,
            "cache": self.cache_backend,
            "safety_guards_enabled": self.settings.safety.output_guards_enabled,
        }

    def _live_vad_factory(self, sample_rate: int) -> Any:
        """A ``() -> VoiceActivityDetector | None`` that gives each live session its own
        detector, per ``AURA_VOICE_LIVE_VAD``. ``None`` from it means the energy default.

        Silero is tried once, here: if it cannot serve (wrong capture rate, model missing or
        failing to load) the factory logs why and hands out the energy detector for the life of
        the process instead of retrying on every connection.
        """
        voice = self.settings.voice
        if voice.live_vad != "silero":
            self.live_vad_name = "energy"
            return lambda: None
        from .adapters.silero_vad import build_silero_vad

        def build() -> Any:
            return build_silero_vad(
                sample_rate=sample_rate,
                threshold=voice.live_vad_threshold,
                barge_in_threshold=voice.live_vad_barge_in_threshold,
            )

        if build() is None:
            self.live_vad_name = "energy"
            return lambda: None
        self.live_vad_name = "silero"
        return build

    def _build_goals_port(self) -> Any:
        """The `GoalsPort` (Phase D2): reads the legacy `goals` table's plaintext columns.

        Gated on `document_backend` like `_build_graph_store` -- both are optional read paths
        against the same Postgres database, not a backend of their own.
        """
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_goals import PostgresGoalsPort

            return PostgresGoalsPort(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryGoalsPort()

    def _build_github_identity_port(self) -> Any:
        """The `GitHubIdentityPort`: per-user OAuth-connected GitHub identities, distinct from
        the single admin `AURA_GITHUB_TOKEN` `_build_github_client` wires. Gated on
        `document_backend` like `_build_goals_port` -- both are Postgres-only paths against the
        same database, not a backend of their own."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_github_identity import PostgresGitHubIdentityPort

            return PostgresGitHubIdentityPort(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryGitHubIdentityPort()

    def _build_event_outbox(self) -> Any:
        """The `EventOutbox` (Phase E1): a new, aura_core-owned table -- gated the same way as
        the audit sink, since both need a real Postgres to survive a restart."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_outbox import PostgresEventOutbox

            return PostgresEventOutbox(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryEventOutbox()

    def _build_service_keys(self) -> Any:
        """Service keys for non-human callers (AR-4). Postgres-backed with the other stores, so a
        revocation reaches every gateway worker on its next request; in-memory otherwise."""
        from .security.service_keys import ServiceKeyService

        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_service_keys import PostgresServiceKeyStore

            store: Any = PostgresServiceKeyStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        else:
            from .adapters.service_keys import InMemoryServiceKeyStore

            store = InMemoryServiceKeyStore()
        return ServiceKeyService(store=store, clock=self.clock, audit=self.audit)

    def _build_tenancy(self) -> Any:
        """Workspaces and team membership (SaaS P1, ADR-034). Postgres-backed with the other
        stores, so removing a member reaches every gateway worker on its next request."""
        from .tenancy import TenancyService

        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_tenancy import PostgresTenancyStore

            store: Any = PostgresTenancyStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        else:
            from .adapters.tenancy import InMemoryTenancyStore

            store = InMemoryTenancyStore()
        return TenancyService(store=store, clock=self.clock, audit=self.audit, settings=self.settings.tenancy)

    def _build_plans(self) -> Any:
        """Plans, entitlements and usage metering (SaaS P1-C). Postgres-backed with the other
        stores, so every gateway worker shares one count; in-memory otherwise."""
        from .domain.plans import load_catalogue
        from .plans import PlanService

        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_plans import (
                PostgresEntitlementStore,
                PostgresPlanLimitStore,
                PostgresPlanToolCapStore,
                PostgresTokenLimitStore,
                PostgresUsageMeter,
            )

            url = self.settings.infrastructure.database_url
            entitlements: Any = PostgresEntitlementStore(url, pool=self._postgres_pool())
            meter: Any = PostgresUsageMeter(url, pool=self._postgres_pool())
            token_limits: Any = PostgresTokenLimitStore(url, pool=self._postgres_pool())
            tool_caps: Any = PostgresPlanToolCapStore(url, pool=self._postgres_pool())
            plan_limits: Any = PostgresPlanLimitStore(url, pool=self._postgres_pool())
        else:
            from .adapters.plans import (
                InMemoryEntitlementStore,
                InMemoryPlanLimitStore,
                InMemoryPlanToolCapStore,
                InMemoryTokenLimitStore,
                InMemoryUsageMeter,
            )

            entitlements, meter = InMemoryEntitlementStore(), InMemoryUsageMeter()
            token_limits = InMemoryTokenLimitStore()
            tool_caps = InMemoryPlanToolCapStore()
            plan_limits = InMemoryPlanLimitStore()
        return PlanService(
            entitlements=entitlements, meter=meter, tenancy=self.tenancy, clock=self.clock,
            audit=self.audit, catalogue=load_catalogue(self.settings.tenancy.plan_catalogue_json),
            token_limits=token_limits, tool_caps=tool_caps, plan_limits=plan_limits,
            day_tz=self.settings.tenancy.limits_day_tz,
        )

    def _build_model_choice_store(self) -> Any:
        """What the console set for the model picker: Postgres with the other stores, so every
        gateway worker follows the same line."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_model_choices import PostgresModelChoiceStore

            return PostgresModelChoiceStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.model_choices import InMemoryModelChoiceStore

        return InMemoryModelChoiceStore()

    def _build_client_updates(self) -> Any:
        """The minimum app build per platform: the console's figures (Postgres with the other stores,
        so every gateway worker reads the same), else ``AURA_CLIENT_MIN_BUILD_<PLATFORM>``."""
        from .client_updates import ClientUpdatePolicyService

        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_client_updates import PostgresClientMinBuildStore

            store: Any = PostgresClientMinBuildStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        else:
            from .adapters.client_updates import InMemoryClientMinBuildStore

            store = InMemoryClientMinBuildStore()
        return ClientUpdatePolicyService(
            store=store, clock=self.clock, audit=self.audit,
            env_defaults=self.settings.tenancy.client_min_builds,
        )

    def _build_billing(self) -> Any:
        """Subscriptions and Fawry payments (SaaS P1-D1). Fawry only when merchant credentials are
        set; otherwise the in-memory fake (local runs and tests -- production refuses to start
        with billing enabled and no credentials, ``AuraSettings.validate``)."""
        from .billing import BillingService
        from .domain.billing import load_prices

        billing = self.settings.billing
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_billing import (
                PostgresBillingContactStore,
                PostgresBillingLocks,
                PostgresPaymentStore,
                PostgresSubscriptionStore,
            )

            url = self.settings.infrastructure.database_url
            # The card on file is sealed at rest with the shared field cipher (SEC-002, 0053).
            subscriptions: Any = PostgresSubscriptionStore(url, pool=self._postgres_pool(), cipher=self._field_cipher())
            payments: Any = PostgresPaymentStore(url, pool=self._postgres_pool())
            # Advisory locks: one settle per workspace and one cycle at a time across every
            # gateway worker and the cron process (review D1#2/#6).
            locks: Any = PostgresBillingLocks(url, pool=self._postgres_pool())
            contacts: Any = PostgresBillingContactStore(url, pool=self._postgres_pool())
            from .adapters.postgres_pricing import PostgresPricingStore

            pricing_store: Any = PostgresPricingStore(url, pool=self._postgres_pool())
        else:
            from .adapters.billing import (
                InMemoryBillingContactStore,
                InMemoryBillingLocks,
                InMemoryPaymentStore,
                InMemorySubscriptionStore,
            )
            from .adapters.pricing import InMemoryPricingStore

            subscriptions, payments, locks = InMemorySubscriptionStore(), InMemoryPaymentStore(), InMemoryBillingLocks()
            # Mirrors 0027's ON DELETE CASCADE: a deleted workspace has no billing contact.
            contacts = InMemoryBillingContactStore(workspace_exists=self.tenancy.store.get_workspace)
            pricing_store = InMemoryPricingStore()
        if billing.payment_provider == "paymob" and billing.paymob_configured:
            from .adapters.paymob import PaymobPaymentProvider

            provider: Any = PaymobPaymentProvider(
                secret_key=billing.paymob_secret_key, public_key=billing.paymob_public_key,
                api_key=billing.paymob_api_key, hmac_secret=billing.paymob_hmac_secret,
                integration_ids=billing.paymob_integration_ids,
                moto_integration_id=billing.paymob_moto_integration_id,
                base_url=billing.paymob_base_url, checkout_url=billing.paymob_checkout_url,
                notification_url=billing.paymob_notification_url,
                redirection_url=billing.paymob_redirection_url, clock=self.clock,
            )
        elif billing.payment_provider != "paymob" and billing.fawry_configured:
            from .adapters.fawry import FawryPaymentProvider

            provider = FawryPaymentProvider(billing.fawry_base_url, billing.fawry_merchant_code, billing.fawry_secure_key)
        else:
            from .adapters.billing import FakePaymentProvider
            from .config.settings import Environment
            from .domain.errors import ConfigurationError

            if billing.enabled and self.settings.environment is not Environment.LOCAL:
                # The fake settles anything signed with its own key: never a payment path outside a
                # developer's machine (review D1, minor).
                raise ConfigurationError("billing is enabled with no payment provider credentials outside a local run")
            provider = FakePaymentProvider()
        from .billing.pricing import PricingService

        prices = load_prices(billing.prices_json)
        # Editable prices, VAT and discounts (WP-17). AURA_PLAN_PRICES is the net fallback.
        pricing = PricingService(store=pricing_store, clock=self.clock, audit=self.audit, fallback_prices=prices)
        return BillingService(
            subscriptions=subscriptions, payments=payments, provider=provider, plans=self.plans,
            tenancy=self.tenancy, clock=self.clock, audit=self.audit, settings=billing,
            prices=prices, locks=locks, contacts=contacts, notifier=self.notifier,
            heartbeat=self.cache_backend, inbox=self.inbox, pricing=pricing,
        )

    def _build_account_export_reader(self) -> Any:
        """The reader ``GET /me/export`` uses for the synced tables (KAN-229)."""
        if self.settings.infrastructure.memory_backend == "postgres":
            from .adapters.postgres_account_export import PostgresSyncedAccountReader

            return PostgresSyncedAccountReader(
                self.settings.infrastructure.database_url, pool=self._postgres_pool(),
                keys=self.user_data_keys,
            )
        from .adapters.account_export_memory import InMemorySyncedAccountReader

        return InMemorySyncedAccountReader()

    def _build_sharing(self) -> Any:
        """Chats shared with a team (SaaS P1-F1)."""
        from .sharing import SharingService

        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_sharing import PostgresSharedConversationStore

            store: Any = PostgresSharedConversationStore(self.settings.infrastructure.database_url,
                                                         pool=self._postgres_pool())
        else:
            from .adapters.sharing import InMemorySharedConversationStore

            store = InMemorySharedConversationStore()
        return SharingService(store=store, tenancy=self.tenancy, clock=self.clock, audit=self.audit)

    def _build_permission_rules(self) -> Any:
        """Postgres where the deployment has one (migration 0066), else in memory."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_permission_rules import PostgresPermissionRuleStore

            return PostgresPermissionRuleStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.permission_rules import InMemoryPermissionRuleStore

        return InMemoryPermissionRuleStore()

    def _build_agent_schedules(self) -> Any:
        """Postgres where the deployment has one (migration 0070), else in memory."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_agent_schedules import PostgresAgentScheduleStore

            return PostgresAgentScheduleStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.agent_schedules import InMemoryAgentScheduleStore

        return InMemoryAgentScheduleStore()

    def _build_tool_preapprovals(self) -> Any:
        """Postgres where the deployment has one (migration 0060), else in memory."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_tool_preapprovals import PostgresToolPreapprovalStore

            return PostgresToolPreapprovalStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.tool_preapprovals import InMemoryToolPreapprovalStore

        return InMemoryToolPreapprovalStore()

    def _plan_capped_tools(self) -> frozenset[str]:
        """Tools a plan may cap: the console's fixed set plus any tool a catalogue entry names. The set is
        fixed (not read from the store) so every worker asks the plan about the same tools, and a cap set on
        one worker holds on all of them."""
        from .domain.plans import PLAN_CAPPABLE_TOOLS

        named = {name for plan in self.plans.catalogue.values() for name, calls in plan.tool_daily_calls if calls >= 1}
        return frozenset(PLAN_CAPPABLE_TOOLS) | named

    async def _plan_daily_cap(self, context: Any, tool: str) -> int | None:
        """The daily cap the caller's plan sets for ``tool``. A team-scoped run (``knowledge_owner`` is
        ``workspace:<id>``) uses that team's plan; anything else uses the person's personal workspace.
        Counter *keying* by team workspace for unattended team-agent runs waits on WP-AG-10."""
        owner = getattr(getattr(context, "knowledge_owner", None), "value", None)
        if isinstance(owner, str) and owner.startswith("workspace:"):
            workspace_id = owner.split(":", 1)[1]
        else:
            workspace_id = (await self.tenancy.ensure_personal(str(context.user_id.value))).id
        plan, _seats = await self.plans.entitlement(workspace_id)
        return await self.plans.effective_tool_cap(plan, tool)

    def _build_tool_usage(self) -> Any:
        """The counter behind ``AURA_TOOLS_DAILY_CAPS`` (FR-TL-02): Postgres where the deployment has
        one, so the count is shared by every worker and survives a restart (a cache entry could be
        evicted and hand back a spent allowance), else in memory."""
        # Always built: a SuperAdmin can give a plan a cap in the console at any time, and the counter has to
        # exist the moment they do. Nothing connects until a capped call is first counted.
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_tool_usage import PostgresToolUsageCounter

            return PostgresToolUsageCounter(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.tool_usage import InMemoryToolUsageCounter

        return InMemoryToolUsageCounter()

    def _build_generated_documents(self) -> Any:
        """The durable library of documents the agent wrote (ADR-074). Sealed at rest with the
        shared field cipher; nothing connects until a document is first stored or read."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_generated_documents import PostgresGeneratedDocumentStore

            return PostgresGeneratedDocumentStore(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(), cipher=self._field_cipher())
        from .adapters.generated_documents import InMemoryGeneratedDocumentStore

        return InMemoryGeneratedDocumentStore(clock=self.clock)

    def _build_email(self) -> tuple[Any, Any]:
        """Customer email (SaaS P1-F1). With email off, a sender that only logs, and no
        notifier at all -- nothing tries to send."""
        email = self.settings.email
        if not email.enabled:
            from .adapters.email import LogEmailSender

            return LogEmailSender(), None
        from .adapters.email import SmtpEmailSender
        from .notifications import Notifier

        sender = SmtpEmailSender(email.smtp_host, email.smtp_port, email.smtp_username, email.smtp_password,
                                 email.from_address, starttls=email.smtp_starttls)
        return sender, Notifier(sender=sender, settings=email, audit=self.audit, clock=self.clock, metrics=self.metrics)

    def _build_store_billing(self) -> Any:
        """App Store and Google Play subscriptions (SaaS P1-D2). Shares D1's subscription store,
        locks and audit; each store is wired only when its settings are complete."""
        from .billing import StoreBillingService
        from .domain.billing import load_store_products

        billing = self.settings.billing
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_billing import PostgresStoreBindingStore, PostgresStoreEventLog

            url = self.settings.infrastructure.database_url
            bindings: Any = PostgresStoreBindingStore(url, pool=self._postgres_pool())
            events: Any = PostgresStoreEventLog(url, pool=self._postgres_pool())
        else:
            from .adapters.billing import InMemoryStoreBindingStore, InMemoryStoreEventLog

            bindings, events = InMemoryStoreBindingStore(), InMemoryStoreEventLog()
        apple = google_push = google_play = None
        if billing.apple_configured:
            from .adapters.apple_store import AppleNotificationVerifier

            # Production unless Sandbox is asked for: Sandbox purchases are free (D2 review #5).
            apple = AppleNotificationVerifier(billing.apple_bundle_id, environment=billing.apple_environment or "Production")
        if billing.google_configured:
            from .adapters.google_play import GooglePlayClient, GooglePushVerifier

            google_push = GooglePushVerifier(billing.google_push_audience, billing.google_push_service_account)
            google_play = GooglePlayClient(billing.google_package_name, billing.google_play_credentials)
        return StoreBillingService(
            bindings=bindings, events=events, subscriptions=self.billing.subscriptions, plans=self.plans,
            tenancy=self.tenancy, clock=self.clock, audit=self.audit, locks=self.billing.locks,
            settings=billing, products=load_store_products(billing.store_products_json, self.plans.catalogue),
            apple=apple, google_push=google_push, google_play=google_play,
        )

    def _build_advisory_store(self) -> Any:
        """The local OSV advisory copy (``domain/advisories.py``): read by the dependency scan, written
        by the scheduled sync. Postgres-backed like the other shared stores, so a worker's download is
        what every gateway process reads."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_advisories import PostgresAdvisoryStore

            return PostgresAdvisoryStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        from .adapters.advisories_memory import InMemoryAdvisoryStore

        return InMemoryAdvisoryStore()

    def _build_task_reminders(self) -> Any:
        """The look for due task reminders (ADR-091), or ``None``: it reads the synced ``tasks`` table, which
        only a Postgres deployment has. The gateway starts it (``api/v3.py``)."""
        if not self.settings.push.task_reminders or self.settings.infrastructure.memory_backend != "postgres":
            return None
        from .adapters.postgres_task_reminders import PostgresTaskReminderStore
        from .notifications.task_reminders import TaskReminders

        store = PostgresTaskReminderStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        return TaskReminders(store, self.inbox, self.push_notifier, self.clock)

    def _build_care_store(self) -> Any:
        """Postgres where the deployment has one (migration 0074), else in memory."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_care_store import PostgresCareStore

            return PostgresCareStore(self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.care_store import InMemoryCareStore

        return InMemoryCareStore()

    def _build_push_notifier(self) -> Any:
        """Push notifications (ADR-060). Tokens are stored whenever the app registers one; a sender
        exists only when push is enabled *and* the server has a Firebase service account: a file, or
        the JSON sign-in already uses (``PushSettings.credentials_info``)."""
        push = self.settings.push
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_push import PostgresPushDeviceStore

            store: Any = PostgresPushDeviceStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        else:
            from .adapters.push_memory import InMemoryPushDeviceStore

            store = InMemoryPushDeviceStore()
        sender: Any = None
        if push.enabled and (push.fcm_credentials_file or push.credentials_info):
            from .adapters.fcm_push import FcmPushSender

            sender = FcmPushSender(push.fcm_credentials_file, credentials=lambda: push.credentials_info)
        elif push.enabled:
            # Names only, never the value. Without this line a phone that registers looks fine and
            # nothing ever arrives.
            logger.warning(
                "push alerts are on but cannot be sent: %s",
                f"{push.credentials_env} is not a Firebase service account" if push.credentials_env
                else "no Firebase service account is configured")
        from .push import PushNotifier

        return PushNotifier(
            store, sender, include_detail=push.include_detail,
            settings=self.notification_settings, wall_clock=lambda: self.clock.now(),
            session_resolver=self._push_session_kind, language_cache=self.cache_backend,
            metrics=self.metrics,
        )

    def _announced(self, session_status: Any) -> Any:
        """The cloud sessions' turn hooks, with the end of a session told to its owner."""
        if session_status is None:
            return None
        from .tools.cloud_session_alerts import AnnouncedTurnStatus

        return AnnouncedTurnStatus(session_status, self.cloud_sessions, self._announce_cloud_session_end)

    async def _announce_cloud_session_end(self, owner_id: str, session_id: str, status: str) -> None:
        """Tell the person a cloud session's turn finished or failed, in the inbox and on their phone.
        A cloud turn runs on after the app is closed, so nothing else would (ADR-072). Ids only."""
        from .domain.notifications import NotificationKind

        kind = NotificationKind.SESSION_FINISHED if status == "done" else NotificationKind.SESSION_FAILED
        await self.inbox.notify(
            owner_id, kind, {"session_id": session_id, "session_kind": "cloud"},
            # Every turn's end is its own note; the time keeps the second one from reading as a repeat.
            dedupe_key=f"session:{session_id}:{status}:{int(self.clock.now().timestamp())}",
        )
        # Not awaited: the turn's own clean-up is waiting, and the push service may be slow.
        sending = asyncio.ensure_future(self.push_notifier.notify_session_event(
            owner_id, kind=kind, session_id=session_id, session_kind="cloud"))
        self._alert_tasks.add(sending)
        sending.add_done_callback(self._alert_tasks.discard)

    async def _push_session_kind(self, user_id: str, session_id: str) -> tuple[str, str]:
        """Which kind of session holds a call, for the approval push's route (UX-002): a cloud session
        (``cloud``), a phone-linked IDE session (``ide`` with its link id) or neither (``local``)."""
        cloud = getattr(self, "cloud_sessions", None)
        if cloud is not None and await cloud.get(user_id, session_id) is not None:
            return "cloud", ""
        remote = getattr(self, "remote_control", None)
        found = await remote.get_session(user_id, session_id) if remote is not None else None
        if found is not None:
            return "ide", found.link_id
        return "local", ""

    def _build_prompt_pins(self) -> Any:
        """Prompt-version pins (INT-004). Postgres-backed with the other stores, so a pin reaches
        every gateway worker within ``PIN_SYNC_INTERVAL_S`` and survives a restart."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_prompt_pins import PostgresPromptPinStore

            return PostgresPromptPinStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        from .adapters.prompt_pins import InMemoryPromptPinStore

        return InMemoryPromptPinStore()

    def _build_idempotency_store(self) -> Any:
        """`Idempotency-Key` bookkeeping (roadmap P1.4). Gated like the outbox: replay only means
        something if it survives a restart and is shared by every gateway worker, which only the
        Postgres table gives. In-memory is correct for tests and a single-process local run."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_idempotency import PostgresIdempotencyStore

            return PostgresIdempotencyStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        from .adapters.idempotency import InMemoryIdempotencyStore

        return InMemoryIdempotencyStore()

    def _build_insight_sink(self) -> Any:
        """The `InsightSink` (Phase E2): writes into the legacy `insights` table, the same
        read-a-legacy-table-via-raw-SQL pattern `_build_goals_port` uses to read `goals`."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_insights import PostgresInsightSink

            return PostgresInsightSink(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryInsightSink()

    def _build_entity_extractor(self) -> Any:
        """Rules always; the model extractor only when explicitly enabled."""
        if not self.settings.knowledge.graph_llm_extraction:
            return RuleEntityExtractor()
        from .knowledge.extraction import CompositeExtractor, LLMEntityExtractor

        return CompositeExtractor(
            [RuleEntityExtractor(), LLMEntityExtractor(router=self.router, prompts=self.prompts)]
        )

    def _build_graph_store(self) -> Any:
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_graph import PostgresGraphStore

            return PostgresGraphStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryGraphStore()

    def _build_feedback_store(self) -> Any:
        infra = self.settings.infrastructure
        if infra.document_backend == "postgres" or infra.memory_backend == "postgres":
            from .adapters.postgres_feedback import PostgresFeedbackStore

            return PostgresFeedbackStore(infra.database_url, pool=self._postgres_pool())
        from .learning.feedback import InMemoryFeedbackStore

        return InMemoryFeedbackStore()

    def _build_audit_sink(self) -> Any:
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_audit import PostgresAuditSink

            return PostgresAuditSink(
                self.settings.infrastructure.database_url,
                pool=self._postgres_pool(),
                clock=self.clock,
            )
        return InMemoryAuditSink(clock=self.clock)

    def _build_telemetry_sink(self) -> Any:
        """Phase G1: `KernelDependencies.telemetry_sink` was wired nowhere before this -- every
        turn built a `TurnTelemetry` record and nothing kept it. Without a real history, "a live
        dashboard fed by real evaluation runs and TurnTelemetry" had nothing to read from."""
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_telemetry import PostgresTelemetrySink

            return PostgresTelemetrySink(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryTelemetrySink()

    def _build_source_registry(self) -> Any:
        if self.settings.infrastructure.document_backend == "postgres":
            from .adapters.postgres_sources import PostgresSourceRegistry

            return PostgresSourceRegistry(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        from .learning.sources import InMemorySourceRegistry

        return InMemorySourceRegistry()

    def _build_host_agent_relay(self) -> Any:
        """The cross-worker relay for desktop host-agent sessions, or ``None``.

        A daemon's socket lives in one gateway worker; without the relay, only that worker can
        reach it, so with ``--workers 4`` most Engineer turns found no desktop (ADR-011,
        "Deployment constraint"). Built whenever Redis is configured and a signing secret exists.
        Nothing connects here -- the relay subscribes on first use.
        """
        infra = self.settings.infrastructure
        reason = ""
        if not infra.host_agent_relay:
            reason = "disabled by AURA_HOST_AGENT_RELAY"
        elif not infra.redis_url:
            reason = "no AURA_REDIS_URL"
        elif not infra.host_agent_relay_secret:
            reason = "no JWT secret to sign relay messages with"
        if reason:
            if self.settings.environment.is_production_like:
                logger.warning(
                    "host-agent relay off: a paired desktop is reachable only from the gateway "
                    "worker holding its socket, so run one worker (AURA_WORKERS=1)",
                    extra={"reason": reason},
                )
            return None

        from .adapters.host_agent_relay import HostAgentRelay
        from .adapters.redis_relay_bus import RedisRelayBus

        return HostAgentRelay(RedisRelayBus(infra.redis_url), infra.host_agent_relay_secret)

    async def _host_routed(self, context) -> bool:
        """Whether this caller's sandbox calls go to their paired desktop: the same predicate
        ``CompositeSandboxRunner.create_task`` routes on (a live ``aura_hostd`` session).

        Reuses the turn's own answer only when it was *yes* (KAN-109): a desktop seen this turn
        means no relay round trip per tool call. A *no* is re-asked live. ``True`` here can only
        make policy stricter (a tainted or remote-device turn is held for confirmation), so a
        stale yes costs at most a confirmation; a stale no would let a desktop that connected
        mid-turn take a side effect under the sandbox's looser rule, so it is never reused.
        """
        if (context.metadata or {}).get(PLACE_KEY) in SERVER_PLACES:
            return False  # The turn was sent elsewhere: its tools never reach the computer.
        lookups = current_turn_lookups()
        key = context.user_id.value if context.user_id is not None else None
        if lookups is not None and key is not None and lookups.desktop.get(key):
            return True
        routed = await self.host_agent_registry.resolve(context.user_id) is not None
        if routed and lookups is not None and key is not None:
            lookups.desktop[key] = True
        return routed

    async def _guard_tool_result(self, text: str, tool: str, context) -> Any:
        """Tool output through the safety pipeline's TOOL_RESULT stage (inventory row 34).

        Credentials are redacted and injection-looking output is withheld. ``SafetyPipeline`` is a
        pass-through when ``AURA_SAFETY_ENABLED`` is off, so this needs no flag of its own. The text of
        the session's own workspace loses only the lines that look like instructions.
        """
        if WORKSPACE_OUTPUT_TAG in self.tools.tags(tool):
            return await self.safety.guard_workspace_result(text, tool=tool, user_id=context.user_id)
        return await self.safety.guard_tool_result(text, tool=tool, user_id=context.user_id)

    def _open_exec_registrable(self) -> bool:
        """Whether ADR-036 group B (`generate_and_run_tests`, `analyze_test_quality`) may register.

        The tools execute model-authored Python, which must only ever run inside a sandbox (KAN-201).
        With the operator flag on but no server-side sandbox (Docker or cloud) there is nowhere
        safe to run it, so the tools are not registered at all rather than registered and hidden
        per turn. A paired desktop alone does not count: it is a per-user, per-turn fact, and an
        unregistered tool cannot be turned on later.
        """
        if not self.settings.open_tools.exec_enabled:
            return False
        if self.server_sandbox_runner is None:
            logger.warning(
                "AURA_OPEN_EXEC_TOOLS_ENABLED is on but no server-side sandbox is configured; "
                "generate_and_run_tests and analyze_test_quality are not registered"
            )
            return False
        return True

    def _build_tools(self) -> ToolRegistry:
        registry = ToolRegistry(
            policy=ToolPolicy.from_settings(self.settings.tools),
            allowlist=self.settings.tools.allowlist,
            denylist=self.settings.tools.denylist,
            max_parallel=self.settings.tools.max_parallel,
            user_max_parallel=self.settings.tools.user_max_parallel,
            default_timeout_s=self.settings.tools.default_timeout_s,
            metrics=self.metrics,
            event_bus=self.events,
            audit=self.audit,
            record_sink=self.events.publish,
            host_routed=self._host_routed,
            result_guard=self._guard_tool_result,
            usage=self.tool_usage,
            daily_caps=dict(self.settings.tools.daily_caps),
            clock=self.clock.now,
            preapprovals=self.tool_preapprovals,  # ADR-077: asked only on an unattended, tainted call
            permissions=self.permissions,  # ADR-085: the person's mode and saved rules, interactive calls only
            plan_daily_cap=self._plan_daily_cap,
            plan_capped_tools=self._plan_capped_tools(),
        )
        github_default_repo = ""
        if self.settings.github.default_owner and self.settings.github.default_repo:
            github_default_repo = (
                f"{self.settings.github.default_owner}/{self.settings.github.default_repo}"
            )
        # One ledger for every build of the tool set below, so a file read through a per-user
        # ``read_file`` still gives the Engineer's ``write_file`` its staleness baseline.
        from .tools.open_workspace import FileReadLedger

        files_ledger = FileReadLedger()
        tool_kwargs: dict[str, Any] = dict(
            knowledge_engine=self.knowledge, memory_engine=self.memory,
            personal_os_store=self.personal_os_store,
            sandbox_runner=self.sandbox_runner,
            task_artifacts=self.task_artifacts,
            github_client_resolver=self.github_client_resolver,
            github_default_repo=github_default_repo,
            workspace_manager=self.workspace_manager,
            host_git=self.host_git,
            github_token_resolver=self._github_token_resolver,
            host_agent_registry=self.host_agent_registry,
            server_sandbox_gate=self._gate_server_sandbox,
            git_audit=self._audit_cloud_git,
            git_push_limit_bytes=self.settings.cloud_clone.max_push_mb * 1024 * 1024,
            # Both default to empty (and weather_enabled to False), which registers nothing
            # (list_files/read_file/fetch_url/get_weather were implemented but could never be
            # switched on: audit T-06). An operator opts in with AURA_TOOLS_FILES_ROOT /
            # AURA_TOOLS_HTTP_ALLOWED_HOSTS / AURA_TOOLS_WEATHER_ENABLED; personas still need a grant.
            allowed_http_hosts=self.settings.tools.http_allowed_hosts,
            enable_weather=self.settings.tools.weather_enabled,
            web_search_url=self.settings.tools.web_search_url,
            web_search_timeout_s=self.settings.tools.web_search_timeout_s,
            web_search_engines=self.settings.tools.web_search_engines,
            web_search_language=self.settings.tools.web_search_language,
            ocr_engine=self.ocr_engine,
            vision_engine=self.vision,
            image_normalizer=self.image_normalizer,
            stt_engine=self.stt_engine,
            enable_analysis_tools=self.settings.open_tools.analysis_enabled,
            advisory_store=self.advisory_store,
            advisory_max_age_days=self.settings.advisories.max_age_days,
            ops=self.settings.ops,
            graph_store=self.graph if self.settings.knowledge.graph_enabled else None,
            enable_open_exec_tools=self._open_exec_registrable(),
            enable_desktop_ops_tools=self.settings.open_tools.desktop_ops_enabled,
            # How a helper (ADR-090) and a turn in a folder on the person's computer read files; the
            # kernel offers them to nobody else.
            enable_part_reading_tools=True,
            commit_message_writer=CommitMessageWriter(self.router),
            enable_open_pure_tools=self.settings.open_tools.pure_enabled,  # ADR-044
            episodic_memory=self.episodic,
            # ADR-045 project_status: the owner-scoped run stores (None when not configured).
            engineer_runs=self.engineer_runs,
            agent_runs=self.agent_runs,
            read_ledger=files_ledger,
            # Calendar, money and health have no screen in the app: Copilot gets no tool that
            # creates them (it can still list, change or delete what is already saved).
            hidden_record_kinds=self.settings.tools.personal_os_hidden_kinds,
        )
        files_root = self.settings.tools.files_root or None
        built_tools = default_tools(workspace=files_root, **tool_kwargs)
        if files_root and self.settings.tools.files_per_user:
            # Each user gets a directory of their own under the root, not one shared by everyone.
            from pathlib import Path as _Path

            from .tools.per_user_workspace import PerUserWorkspace, workspace_tool_names

            def build_for(workspace: Any) -> Any:
                return default_tools(workspace=workspace, **tool_kwargs)

            names = workspace_tool_names(build_for, _Path(files_root))
            built_tools = PerUserWorkspace(_Path(files_root), build_for, names).partition(built_tools)
        registry.register_all(built_tools)
        # ADR-046 (open partial tools): the model-metric history lives in the Cache port, so these two
        # tools need the container's cache and cannot be built by `default_tools`.
        if self.settings.open_tools.analysis_enabled:
            from .tools.drift import build_drift_tools

            registry.register_all(build_drift_tools(self.cache_backend))
        if self.settings.pdf.enabled:
            # ADR-074. Built here, not in ``default_tools``: it needs the document store and the
            # clock, which no other tool builder takes. The renderer imports fpdf2 on first use.
            from .adapters.pdf_renderer import FpdfDocumentRenderer
            from .domain.documents import RenderLimits
            from .tools.documents import build_document_tools

            pdf = self.settings.pdf
            registry.register_all(
                build_document_tools(
                    store=self.generated_documents,
                    renderer=FpdfDocumentRenderer(),
                    clock=self.clock,
                    limits=self.settings.generated_documents.limits(),
                    max_content_chars=pdf.max_content_chars,
                    render_limits=RenderLimits(max_pages=pdf.max_pages, timeout_s=pdf.render_timeout_s),
                    on_made=self._record_generated_file,
                )
            )
        media_tools = self._build_generated_media_tools()
        if media_tools:
            registry.register_all(media_tools)
        if self.structured_extractor is not None:
            # ADR-038. Built here, not in ``default_tools``: it needs the audit sink and the clock,
            # and like every other opt-in resource it exists only when its adapter does.
            from .tools.extract import build_extract_tools

            extraction = self.settings.extraction
            registry.register_all(
                build_extract_tools(
                    extractor=self.structured_extractor,
                    audit=self.audit,
                    clock=self.clock,
                    min_confidence=extraction.min_confidence,
                    max_chars=extraction.max_chars,
                    timeout_s=extraction.timeout_s,
                    daily_call_cap=extraction.daily_call_cap,
                )
            )
        return registry

    def _build_lesson_sink(self) -> Any:
        """``async (LessonTurn) -> None`` queueing an Engineer turn's lessons for review, or ``None``.

        Candidates are screened with the same context guards retrieved chunks pass (an injection
        in a "lesson" is dropped, not stored), checked for secrets and duplicates, and written to
        the engineer scope's *pending* partition (``learning/jobs.py``). Nothing here promotes them.
        """
        if not self.settings.learning.auto_lessons_enabled or self.memory is None:
            return None
        from .learning.jobs import run_engineer_lesson_extraction

        safety = self.safety if self.settings.safety.enabled else None
        # ADR-047 (row 60): optional, default off. Local-only by construction (see the module).
        model_extractor = None
        if self.settings.learning.auto_lessons_model_enabled:
            from .learning.model_lessons import build_model_lesson_extractor

            model_extractor = build_model_lesson_extractor(self.router)

        async def screen(text: str) -> bool:
            if safety is None:
                return True
            _accepted, quarantined, _tainted = await safety.guard_context_items([("lesson", text)])
            return not quarantined

        async def sink(turn: Any) -> None:
            checkpoint = None
            if turn.session_id:
                # The saved one, never a fresh model call: this runs after every Engineer turn.
                checkpoint = await self.episodic.latest_checkpoint(SessionId(turn.session_id), turn.user_id)
            report = await run_engineer_lesson_extraction(
                self.memory, turn, checkpoint=checkpoint, enabled=True, screen=screen,
                model_extractor=model_extractor,
            )
            logger.info("engineer lessons", extra={"report": report})

        return sink


    def _build_structured_extractor(self) -> Any:
        """Cloudflare's ``clairic`` behind the extraction port, or ``None`` when it is off (ADR-038).

        Off is the default and means no adapter and no tool. On, the adapter is built here and
        connects lazily like every other: nothing touches the network until the first call. A bad
        account id or an empty credential raises ``ConfigurationError`` from the adapter itself,
        the same refusal ``AuraSettings.validate`` gives at startup, repeated for callers that
        loaded settings with ``validate=False``.
        """
        extraction = self.settings.extraction
        if not extraction.enabled:
            return None
        from .adapters.cloudflare_clairic import ClairicExtractor

        return ClairicExtractor(
            account_id=extraction.account_id,
            api_key=extraction.api_key,
            clock=self.clock,
            timeout_s=extraction.timeout_s,
        )

    @staticmethod
    def _record_generated_file(ref: dict) -> None:
        """ADR-084: hand a made file's ``FileRef`` to the running turn for its cards."""
        from .kernel.turn_scope import record_generated_file

        record_generated_file(ref)

    def _build_file_renderer(self) -> Any:
        """The renderer behind ``make_file``/``make_chart``: in this process (``inline``, one render at a
        time) or on the ``render`` Celery queue (``queue``, once the ``aura-render`` service exists)."""
        media = self.settings.generated_media
        if media.render_mode == "queue":
            from .adapters.queued_renderer import QueuedFileRenderer

            return QueuedFileRenderer(
                broker_url=self.settings.infrastructure.redis_url, timeout_s=media.render_timeout_s)
        return self.inline_file_renderer()

    def inline_file_renderer(self) -> Any:
        from .adapters.media_renderers import BuiltinFileRenderer
        from .adapters.pdf_renderer import FpdfDocumentRenderer
        from .domain.documents import RenderLimits

        pdf = self.settings.pdf
        return BuiltinFileRenderer(
            pdf=FpdfDocumentRenderer(),
            pdf_limits=RenderLimits(max_pages=pdf.max_pages, timeout_s=pdf.render_timeout_s),
            max_markdown_chars=pdf.max_content_chars,
        )

    def _build_image_generator(self) -> Any:
        """ADR-084: ``None`` unless ``AURA_ALLOW_IMAGE_INFERENCE`` is on. The Cloudflare account and token
        come from the Railway variables when both are set, else from the Cloudflare account connected
        in the console (read from its vault on each call). With neither, a picture attempt says so."""
        images = self.settings.image_generation
        self.image_credential_source = None
        if not images.enabled:
            return None
        options = {"clock": self.clock, "timeout_s": images.timeout_s, "steps": images.steps,
                   "daily_cap": images.daily_image_cap}
        if not images.problems():
            from .adapters.cloudflare_images import CloudflareImageGenerator

            self.image_credential_source = "variables"
            return CloudflareImageGenerator(account_id=images.account_id, api_key=images.api_key, **options)
        # The console (built after the tools) is looked up on each call, not here.
        from .adapters.cloudflare_images import ConsoleCredentialImageGenerator

        self.image_credential_source = "console"
        return ConsoleCredentialImageGenerator(credentials=self._console_cloudflare_credentials, **options)

    async def _console_cloudflare_credentials(self) -> tuple[str, str]:
        """``(account id, token)`` of the Cloudflare account connected in the console. The token is
        revealed only here, for the request about to be made, and never logged."""
        from .domain.control import Platform
        from .domain.errors import ToolExecutionError

        store = getattr(self, "control_store", None)
        credential = await store.get_credential(Platform.CLOUDFLARE) if store is not None else None
        if credential is None or not credential.target:
            raise ToolExecutionError(
                "pictures need a Cloudflare account: connect Cloudflare in the console's Settings",
                tool="create_image", retryable=False,
            )
        token = await self.control.token(Platform.CLOUDFLARE)
        return credential.target, token.reveal()

    async def images_ready(self) -> tuple[bool, str | None]:
        """Whether a picture can be made right now, and why not (for the app and the console)."""
        if getattr(self, "image_generator", None) is None:
            status = self.generated_media_status()["images"]
            return False, status["reason"]
        if self.image_credential_source != "console":
            return True, None
        from .domain.control import Platform

        try:
            store = getattr(self, "control_store", None)
            credential = await store.get_credential(Platform.CLOUDFLARE) if store is not None else None
        except Exception:  # noqa: BLE001 -- a store hiccup reads as not ready, never as an error page
            return False, "the console's Cloudflare connection could not be read"
        if credential is None or not credential.target:
            return False, "connect Cloudflare (account id and token) in the console's Settings"
        return True, None

    def _build_sandbox_media(self) -> Any:
        """ADR-084: code-made files and videos, only with ``AURA_GENERATED_MEDIA_SANDBOX_ENABLED`` and a
        server-side sandbox. Each run passes the cloud gate (consent, hours, capacity) first."""
        media = self.settings.generated_media
        runner = self.server_sandbox_runner
        if not media.sandbox_enabled or runner is None:
            return None
        from .adapters.sandbox_media import ServerSandboxMediaRunner
        from .domain.identifiers import UserId
        from .ports.cloud_gate import CloudSubject

        async def admit(user_id: str) -> None:
            # The person's real Engineer entitlement (review of #590, 2026-12-21), so the cloud
            # gate's plan check applies here as on every other server-sandbox run. The tool has
            # already checked that the plan includes code-made files.
            plans = getattr(self, "plans", None)
            entitled = True if plans is None else await plans.engineer_entitled(user_id)
            await self.cloud_gate.require_for_server_sandbox(
                CloudSubject(UserId(user_id), by_role=False, plan_engineer=entitled))

        return ServerSandboxMediaRunner(
            runner=runner, admit=admit, enabled=True, max_files=media.max_code_files,
            max_file_bytes=self.settings.generated_documents.max_document_bytes,
        )

    def _build_generated_media_tools(self) -> list:
        """ADR-084: ``make_file`` and ``make_chart`` (unless turned off), ``create_image`` when the image
        service is on, the sandbox tools when the sandbox is."""
        from .tools.generated_media import GeneratedAllowance, build_generated_media_tools

        media = self.settings.generated_media
        if self.plans is not None:
            from .plans.generated_allowance import PlanGeneratedAllowance

            allowance: Any = PlanGeneratedAllowance(self.plans)
        else:
            allowance = GeneratedAllowance()
        self.image_generator = self._build_image_generator()
        self.sandbox_media = self._build_sandbox_media()
        return build_generated_media_tools(
            store=self.generated_documents,
            clock=self.clock,
            limits=self.settings.generated_documents.limits(),
            renderer=self._build_file_renderer() if media.files_enabled else None,
            images=self.image_generator,
            sandbox=self.sandbox_media,
            allowance=allowance,
            on_made=self._record_generated_file,
            max_video_seconds=media.max_video_seconds,
            sandbox_timeout_s=media.sandbox_timeout_s,
        )

    def generated_media_status(self) -> dict:
        """What chats can make here and why not, for ``/capabilities`` and the console (ADR-084)."""
        media = self.settings.generated_media
        images = self.settings.image_generation

        def switch(on: bool, reason: str | None) -> dict:
            return {"on": on, "reason": None if on else reason}

        sandbox_reason = None
        if not media.sandbox_enabled:
            sandbox_reason = "AURA_GENERATED_MEDIA_SANDBOX_ENABLED is off"
        elif self.server_sandbox_runner is None:
            sandbox_reason = "the cloud sandbox is not turned on (AURA_SANDBOX_ENABLED and the broker settings)"
        image_reason = None
        if not images.enabled:
            image_reason = "AURA_ALLOW_IMAGE_INFERENCE is off; it needs the Cloudflare account id and token"
        elif images.problems():
            image_reason = "connect Cloudflare (account id and token) in the console's Settings"
        sandbox_on = getattr(self, "sandbox_media", None) is not None
        return {
            "files": switch(media.files_enabled, "AURA_GENERATED_MEDIA_FILES_ENABLED is off"),
            "images": switch(getattr(self, "image_generator", None) is not None, image_reason),
            "code_files": switch(sandbox_on, sandbox_reason),
            "videos": switch(sandbox_on, sandbox_reason),
            "ai_video": "not_built",
            "render_mode": media.render_mode,
            # Where pictures take their Cloudflare account from: "variables", "console" or None.
            "image_credentials": getattr(self, "image_credential_source", None),
        }

    def _build_sandbox_runner(self) -> Any:
        """Always a `CompositeSandboxRunner` (`adapters/host_agent.py`) wrapping the desktop
        host-agent bridge plus, optionally, the server-side Docker sandbox as a fallback.

        Unconditional (unlike the old Docker-only version this replaces) because
        `write_file`/`edit_file`/`run_command`/`git_*` register whenever `sandbox_runner is not
        None` (`tools/builtin.py::default_tools`), and a user who has paired their own desktop
        app must get those tools regardless of whether this deployment has opted into
        `sandbox.enabled` at all. `create_task` raises a clear, actionable error at call time if
        neither path is actually usable for the caller -- registered-but-unusable is a better
        failure than invisible.
        """
        from .adapters.host_agent import CompositeSandboxRunner, HostAgentSandboxRunner

        # Kept as its own attribute as well as the composite's fallback: durable workspaces are
        # a server-side feature and need the runner that implements them. The composite routes
        # per-task between a user's desktop and this, and cannot pause or reap anything. At most
        # one of the two server-side runners exists (`AURA_SANDBOX_PROVIDER`).
        self.docker_sandbox_runner = self._build_docker_sandbox_runner()
        self.cloud_sandbox_runner = self._build_cloud_sandbox_runner()
        return CompositeSandboxRunner(
            host_runner=HostAgentSandboxRunner(self.host_agent_registry),
            fallback=self.server_sandbox_runner,
        )

    async def _gate_server_sandbox(self, context: Any) -> None:
        """ADR-072 backstop for the engineer tools' server-side path: a turn whose Engineer comes
        from the plan (``admit_turn`` stamps ``ENGINEER_VIA_PLAN``) needs the whole cloud rule;
        staff (no marker) pass exactly as before. Raises ``CloudRefusedError``."""
        from .ports.cloud_gate import CloudSubject
        from .tools.cloud_gate import ENGINEER_VIA_PLAN

        if ENGINEER_VIA_PLAN not in context.capabilities:
            if "engineer_agent" in context.capabilities:
                # Engineer by role (staff): tell the limits, which otherwise treat them as a
                # customer with no plan (WP-05 fails closed on an unknown role).
                self.cloud_allowance.vouch(context.user_id, staff=True)
            return
        await self.cloud_gate.require_for_server_sandbox(
            CloudSubject(context.user_id, by_role=False, plan_engineer=True)
        )

    def _build_cloud_gate(self) -> Any:
        """The per-request eligibility rule for the server-side sandbox (ADR-072, WP-04).

        Consent, hours and capacity come from WP-05's ``CloudAllowance``, the object the workspace
        manager asks too. The GitHub check reads the person's *own* OAuth identity and exists only when
        per-person OAuth is on, so a shared token can never make a customer "connected".
        """
        from .adapters.cloud_gate_defaults import CloudAllowanceLookups, GithubIdentityConnection
        from .tools.cloud_gate import CloudGate

        limits = CloudAllowanceLookups(self.cloud_allowance)

        github = None
        if self.settings.github.oauth_enabled:
            github = GithubIdentityConnection(self.github_identities, self.clock)
        return CloudGate(
            sandbox_available=lambda: self.server_sandbox_runner is not None,
            customers_enabled=self.settings.sandbox.customers_enabled,
            test_accounts=self.settings.sandbox.test_accounts,
            github=github,
            plan=limits, consent=limits, allowance=limits, capacity=limits,
            observe=limits.vouch,
            on_refusal=lambda decision, subject: self.cloud_telemetry.refusal(
                decision.code or "", source="gate", owner_id=subject.user_id.value),
        )

    @property
    def server_sandbox_runner(self) -> Any:
        """The sandbox this deployment runs for users without a desktop: Docker, the cloud, or
        ``None``."""
        return (
            getattr(self, "docker_sandbox_runner", None)
            or getattr(self, "cloud_sandbox_runner", None)
        )

    def _build_cloud_sandbox_runner(self) -> Any:
        """`None` unless opted in (`sandbox.enabled`, `AURA_SANDBOX_PROVIDER=railway`) and the
        broker is configured. Nothing is contacted here: the first tool call is what reaches the
        broker."""
        sandbox = self.settings.sandbox
        if not sandbox.enabled or sandbox.provider != "railway":
            return None
        if sandbox.broker_problems():
            # `validate()` refuses to start on this; a caller that skipped it gets no sandbox
            # rather than one that would send the secret somewhere it should not go.
            logger.warning(
                "cloud sandboxes are enabled but the broker is not configured; the server-side "
                "sandbox is off",
                extra={"problems": sandbox.broker_problems()},
            )
            return None
        from .adapters.metered_cloud_sandboxes import MeteredCloudSandboxStore
        from .adapters.railway_sandbox import RailwaySandboxRunner

        # Hours are counted boot to destroy by wrapping the records, so every worker and both
        # stores meter the same way.
        self.cloud_sandbox_records = MeteredCloudSandboxStore(
            self._build_cloud_sandbox_store(), self.sandbox_usage, clock=self.clock,
            scope_of=self._sandbox_scope_id,
        )
        return RailwaySandboxRunner(
            broker_url=sandbox.broker_url,
            token=sandbox.broker_token,
            store=self.cloud_sandbox_records,
            clock=self.clock,
            telemetry=self.cloud_telemetry,
        )

    def _build_file_reading(self) -> FileReading:
        """The one reader, with the file reader service behind it when that is set up (ADR-096)."""
        cfg, service = self.settings.file_reader, None
        if cfg.problems():
            # A wrong address must not stop the chats: files are read here, as without the service.
            logger.error("the file reader service is not used", extra={"problems": cfg.problems()})
        elif cfg.url:
            from .adapters.file_reader_http import HttpFileReader

            service = HttpFileReader(url=cfg.url, secret=cfg.secret)
        return FileReading(
            ocr=lambda: self.ocr_engine, service=service, inline_wait_s=cfg.inline_wait_s,
            allowance=ListeningAllowance(self.cache_backend, per_file_s=cfg.recording_s),
        )

    def _build_cloud_consent_store(self) -> Any:
        """Agreement to the cloud notice. Postgres with the other per-user stores."""
        if self.settings.infrastructure.memory_backend == "postgres":
            from .adapters.postgres_cloud_limits import PostgresCloudConsentStore

            return PostgresCloudConsentStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.memory_cloud_limits import InMemoryCloudConsentStore

        return InMemoryCloudConsentStore()

    def _build_sandbox_usage_store(self) -> Any:
        """Sandbox lifetimes, boot to destroy. A deployment that kept sandboxes in Postgres and
        their hours in memory would forget them at the next restart, so the backends match."""
        if self.settings.infrastructure.memory_backend == "postgres":
            from .adapters.postgres_cloud_limits import PostgresSandboxUsageStore

            return PostgresSandboxUsageStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool())
        from .adapters.memory_cloud_limits import InMemorySandboxUsageStore

        return InMemorySandboxUsageStore()

    async def _sandbox_scope(self, user_id: str) -> Any:
        """Whose allowance ``user_id``'s sandbox time counts against: the first workspace of
        theirs whose plan includes cloud sessions, with its seats; ``None`` when there is none (a
        Free plan has the Engineer but no cloud hours). With no plans service every person is their
        own scope of one seat."""
        from .ports.cloud_limits import SandboxScope

        plans = getattr(self, "plans", None)
        if plans is None:
            return SandboxScope(scope_id=f"user:{user_id}", seats=1, engineer=True)
        for workspace, _membership in await plans.cloud_workspaces(user_id):
            _plan, seats = await plans.entitlement(workspace.id)
            return SandboxScope(scope_id=workspace.id, seats=max(int(seats or 1), 1), engineer=True)
        return None

    async def _sandbox_scope_id(self, owner: str) -> str | None:
        scope = await self._sandbox_scope(owner)
        return scope.scope_id if scope is not None else None

    def _build_cloud_allowance(self) -> Any:
        """The one object the customer gate and the workspace manager ask: consent on record,
        hours left, capacity available."""
        from .tools.cloud_limits import CloudAllowance, CloudLimits

        sandbox = self.settings.sandbox
        return CloudAllowance(
            consent=self.cloud_consent, usage=self.sandbox_usage, clock=self.clock,
            scope_resolver=self._sandbox_scope, telemetry=self.cloud_telemetry,
            limits=CloudLimits(
                hours_per_seat=sandbox.monthly_hours_per_seat,
                platform_hours=sandbox.platform_monthly_hours,
                platform_max_running=sandbox.platform_max_running,
                max_running_per_user=sandbox.max_running_per_user,
            ),
        )

    def _build_cloud_retention(self) -> Any:
        """Always built (a dry run and the user's own delete need it); the scheduled job deletes only
        when ``settings.cloud_retention`` says so. Collaborators are looked up at call time, so a
        deployment without a workspace manager or turn log simply has nothing of that kind to remove."""
        from .domain.identifiers import SessionId, UserId
        from .tools.cloud_retention import CloudSessionRetention

        async def clear_chat(owner: str, session_id: str) -> None:
            await self.episodic.clear(SessionId(session_id), UserId(owner))
            sink = getattr(self, "telemetry_sink", None)
            if sink is not None:
                await sink.purge_sessions({session_id})

        return CloudSessionRetention(
            store=self.cloud_sessions, clock=self.clock, settings=self.settings.cloud_retention,
            turn_logs=lambda: getattr(self, "turn_run_log", None), clear_chat=clear_chat,
            workspaces=lambda: getattr(self, "workspace_manager", None),
        )

    def _build_cloud_janitor(self) -> Any:
        """`None` unless the cloud runner exists. Scheduled by the owner, not by this process:
        ``scripts/cloud_sandbox_janitor.py`` (production has no Celery worker or beat)."""
        runner = getattr(self, "cloud_sandbox_runner", None)
        if runner is None or self.workspace_manager is None:
            return None
        from .tools.cloud_janitor import CloudSandboxJanitor

        return CloudSandboxJanitor(
            manager=self.workspace_manager, runner=runner, store=self.cloud_sandbox_records,
            clock=self.clock,
        )

    def _build_cloud_orphan_monitor(self) -> Any:
        """Read-only orphan count (WP-11). ``None`` unless the cloud runner exists, so with the
        flags off there is nothing to scan, nothing in the metrics and nothing in readiness."""
        runner = getattr(self, "cloud_sandbox_runner", None)
        if runner is None:
            return None
        from .tools.cloud_orphans import CloudOrphanMonitor

        return CloudOrphanMonitor(
            runner=runner, store=self.cloud_sandbox_records, clock=self.clock,
            telemetry=self.cloud_telemetry,
        )

    def _build_approval_holds(self) -> Any:
        """`None` -- the off state -- unless ``AURA_APPROVAL_HOLD_ENABLED`` and a cloud workspace
        manager exist (ADR-072 WP-06). The kernel then holds for an hour as before."""
        settings = self.settings.approval_hold
        manager = self.workspace_manager
        if not settings.enabled or manager is None or not getattr(manager, "saves_on_turn_end", False):
            return None
        from .execution.approval_holds import ApprovalHoldRegistry
        from .tools.approval_holds import ApprovalHoldCoordinator

        registry = ApprovalHoldRegistry(
            self.cache_backend, clock=self.clock.now, grace_s=settings.grace_s)
        return ApprovalHoldCoordinator(
            registry, manager, settings=settings, clock=self.clock.now,
            confirmations=self.tool_confirmations, sessions=self.cloud_sessions)

    def _save_cloud_workspaces_when_turns_end(self) -> None:
        """A cloud workspace is checkpointed when the turn that used it ends (ADR-072 decision 3
        and the Railway plan's decision 3). The turn's own completion is not held up: the save
        runs in the background, and a failed one leaves the sandbox running for the janitor."""
        manager = self.workspace_manager
        if manager is None or getattr(self, "cloud_sandbox_runner", None) is None:
            return
        from .domain.events import TurnCompleted, TurnFailed

        async def on_turn_end(event: Any) -> None:
            correlation = getattr(event, "correlation_id", None)
            if correlation is not None:
                holds = getattr(self, "approval_holds", None)
                # A turn that paused for approval is saved and released by the hold coordinator
                # (ADR-072 WP-06), which retries and records the outcome; any other turn as before.
                if holds is not None and holds.release_in_background(correlation.value):
                    return
                manager.finish_turn_in_background(correlation.value)

        self.events.subscribe(TurnCompleted, on_turn_end)
        self.events.subscribe(TurnFailed, on_turn_end)

    def _build_cloud_sandbox_store(self) -> Any:
        """The same backend switch as the workspace store: a deployment that kept workspaces in
        Postgres and their sandboxes in memory would destroy them at the next startup."""
        if self.settings.infrastructure.memory_backend == "postgres":
            from .adapters.postgres_cloud_sandboxes import PostgresCloudSandboxStore

            return PostgresCloudSandboxStore(
                self.settings.infrastructure.database_url, pool=self._postgres_pool()
            )
        return InMemoryCloudSandboxStore()

    def _build_docker_sandbox_runner(self) -> Any:
        """`None` unless both opted in (`sandbox.enabled`) and a Docker daemon is actually
        reachable -- the same opt-in-setting-plus-runtime-probe shape as `_build_ocr_engine`/
        `_build_stt_engine`. This is only the `CompositeSandboxRunner` fallback now; a `None`
        here just means no shared server-side sandbox, not "no engineer-agent tools" -- a
        connected desktop app still works."""
        if not self.settings.sandbox.enabled or self.settings.sandbox.provider != "docker":
            return None
        from .adapters.docker_sandbox import DockerSandboxRunner, docker_available

        if not docker_available():
            logger.warning(
                "sandbox.enabled is set but no Docker daemon is reachable; "
                "the server-side sandbox fallback will not be available (a connected desktop "
                "app is unaffected)"
            )
            return None
        return DockerSandboxRunner(
            image=self.settings.sandbox.image,
            network=self.settings.sandbox.network,
            memory_limit=self.settings.sandbox.memory_limit,
            cpu_limit=self.settings.sandbox.cpu_limit,
            host_root=self.settings.sandbox.host_root,
            proxy_url=self.settings.sandbox.proxy_url,
            # One command may not grow a workspace past its quota while it runs.
            disk_limit_mb=self.settings.sandbox.workspace_disk_quota_mb,
        )

    def _build_github_client(self) -> Any:
        """`None` unless opted in (`github.enabled`) and a token is actually configured -- a
        GitHub client with no token would register tools that can only ever fail, which is the
        same "don't advertise a capability with nothing behind it" rule `build_http_tool` follows
        for an empty host allowlist."""
        if not self.settings.github.enabled:
            return None
        if not self.settings.github.token:
            logger.warning(
                "github.enabled is set but %s is unset; GitHub tools will not be registered",
                self.settings.github.token_env,
            )
            return None
        from .adapters.github_client import GitHubClient

        return GitHubClient(
            token=self.settings.github.token, allowed_repos=self.settings.github.allowed_repos
        )

    async def _revoke_task_holds(self, task: Any) -> None:
        """Refuse the held confirmation of a task that is being cancelled (SEC-002).

        A held turn is one record: rejecting any one of its calls discards the turn, so none of them can be
        approved afterwards, through ``/chat`` or ``/approvals``. Same checks as ``POST /approvals/{id}/reject``
        (owner, conversation); a hold that is already gone is exactly the state wanted.
        """
        from .domain.errors import ConfirmationInvalidError
        from .domain.identifiers import UserId

        confirmations = getattr(self, "tool_confirmations", None)
        if confirmations is None:
            return
        pending = [
            str(p["approval_id"]) for p in ((task.result or {}).get("pending_tool_calls") or [])
            if isinstance(p, dict) and p.get("approval_id")
        ]
        if not pending:
            # AP-04: an approved task waiting in the queue has no ``pending_tool_calls`` any more
            # (approving cleared them) but its stored request still carries the approved ids, which
            # nothing has claimed yet. Cancelling it must end those holds too.
            try:
                spec = await self.agent_task_store.spec(task.owner, task.id)
            except Exception:
                spec = None
            pending = [str(i) for i in ((spec or {}).get("approval_ids") or []) if isinstance(i, str)]
        if not pending:
            return
        ledger = getattr(self, "approval_ledger", None)
        row = None
        if ledger is not None:
            try:
                row = await ledger.get(UserId(task.owner), pending[0])
            except Exception:
                row = None
        session_id = row.session_id if row is not None else task.session_id
        try:
            await confirmations.reject(pending[0], user_id=task.owner, session_id=session_id)
        except ConfirmationInvalidError:
            return

    async def _notify_task_update(self, task: Any) -> None:
        """ADR-065: tell the person a project's plan waits for them, or a task ended -- in the
        inbox (a kind and ids; the app words it) and as a generic push. Every persona a task
        accepts ends with one (FR-AG-11, AG-105): the Engineer, the analyst and custom agents on
        any base, since unattended runs are invisible without it. Approval-waiting already
        notifies on hold."""
        from .domain.notifications import NotificationKind
        from .tasks import TaskStatus

        # A custom agent's task names `custom:<id>`; the base persona it ran on is what decides
        # whether it is a plan to review (KAN-196).
        persona = (task.result or {}).get("resolved_base_agent") or task.persona
        if persona == "analyst" and task.status == TaskStatus.PLAN_READY:
            kind, params = NotificationKind.PLAN_READY, {"task_id": task.id}
        elif task.status in (
            TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED,
        ):
            kind, params = NotificationKind.TASK_FINISHED, {"task_id": task.id, "status": task.status}
        else:
            return
        stored = await self.inbox.notify(
            task.owner, kind, params, dedupe_key=f"task:{task.id}:{task.status}:{task.attempts}",
        )
        notifier = getattr(self, "push_notifier", None)
        if stored and notifier is not None and hasattr(notifier, "notify_task_update"):
            await notifier.notify_task_update(task.owner, kind=kind, task_id=task.id)

    def _build_github_client_resolver(self) -> Any:
        """Per-user `GitHubClient` factory for the engineer agent's GitHub tools, keyed by
        `ToolContext.user_id` (`tools/coding.py::build_github_tools`).

        `None` unless a GitHub credential of *some* kind is configured -- matches the
        "don't advertise a capability with nothing behind it" rule `_build_github_client`
        already follows. Two paths, in preference order:

        * `github.oauth_enabled`: each call looks up that user's own connected identity
          (`self.github_identities`), refreshing an expired access token first when a refresh
          token was stored, and returns `None` (so the tool call surfaces "not connected") for a
          user who never went through `/api/v3/integrations/github/connect`.
        * otherwise, `github.enabled`: every user shares the one admin-configured `GitHubClient`
          `self.github_client` already is -- the pre-OAuth behaviour, unchanged, wrapped in the
          same resolver shape so `build_github_tools` never has to know which path is active.

        Constructed `GitHubClient`s are cached per user id (rebuilt whenever the stored credential differs from the one they were built from) rather than
        rebuilt every call, and closed in `shutdown()` alongside `self.github_client`.
        """
        if self.settings.github.oauth_enabled:
            from .adapters.github_client import GitHubClient
            from .adapters.github_oauth import GitHubOAuthError
            from .adapters.github_oauth import refresh_access_token as oauth_refresh
            from .domain.github_identity import GitHubIdentity, token_usability

            identities = self.github_identities
            allowed_repos = self.settings.github.allowed_repos
            client_id = self.settings.github.oauth_client_id
            client_secret = self.settings.github.oauth_client_secret
            clock = self.clock

            locks: dict[str, asyncio.Lock] = {}
            fingerprints = self._github_client_fingerprints

            def _drop(key: str) -> Any:
                fingerprints.pop(key, None)
                return self._github_clients_by_user.pop(key, None)

            async def resolve(user_id: Any) -> Any:
                key = user_id.value
                # One resolve per user at a time in this process: GitHub refresh tokens are
                # single-use, so two concurrent refreshes would have one fail and report "not
                # connected". The identity is re-read inside the lock, so the loser adopts the
                # winner's stored result instead of refreshing again.
                lock = locks.setdefault(key, asyncio.Lock())
                async with lock:
                    identity = await identities.get(user_id)
                    if identity is None:
                        stale = _drop(key)  # disconnected (here or on another worker)
                        if stale is not None:
                            await stale.close()
                        return None

                    now = clock.now()
                    usable, _reason = token_usability(
                        token_expires_at=identity.token_expires_at,
                        has_refresh_token=bool(identity.refresh_token),
                        refresh_token_expires_at=identity.refresh_token_expires_at,
                        now=now,
                    )
                    if not usable:
                        logger.info("a user's GitHub connection is not usable: %s", _reason)
                        return None

                    if identity.token_expires_at is not None and identity.token_expires_at <= now:
                        try:
                            token = await oauth_refresh(
                                client_id=client_id, client_secret=client_secret,
                                refresh_token=identity.refresh_token,
                            )
                        except GitHubOAuthError as exc:
                            # Another worker may have spent the same single-use refresh token
                            # and stored the result: look once more before giving up.
                            latest = await identities.get(user_id)
                            if (
                                latest is None
                                or latest.access_token == identity.access_token
                                or (latest.token_expires_at is not None and latest.token_expires_at <= now)
                            ):
                                logger.warning("GitHub token refresh failed: %s", exc)
                                return None
                            identity = latest
                        else:
                            identity = GitHubIdentity(
                                github_user_id=identity.github_user_id,
                                github_login=identity.github_login,
                                access_token=token.access_token,
                                refresh_token=token.refresh_token or identity.refresh_token,
                                token_expires_at=(
                                    now + timedelta(seconds=token.expires_in)
                                    if token.expires_in else None
                                ),
                                refresh_token_expires_at=(
                                    now + timedelta(seconds=token.refresh_token_expires_in)
                                    if token.refresh_token_expires_in
                                    else identity.refresh_token_expires_at
                                ),
                                installation_id=identity.installation_id,
                                scopes=token.scope or identity.scopes,
                                connected_at=identity.connected_at,
                                updated_at=now,
                            )
                            await identities.upsert(user_id, identity)

                    # The cached client is only reusable for the exact credential the store holds
                    # *now*: a reconnect as another GitHub account, or a refresh done by another
                    # worker, changes it, and a client built on the old token must not be served.
                    fingerprint = (identity.github_user_id, identity.access_token)
                    cached = self._github_clients_by_user.get(key)
                    if cached is not None and fingerprints.get(key) == fingerprint:
                        return cached
                    if cached is not None:
                        await cached.close()
                    client = GitHubClient(token=identity.access_token, allowed_repos=allowed_repos)
                    self._github_clients_by_user[key] = client
                    fingerprints[key] = fingerprint
                    return client

            return resolve

        if self.github_client is None:
            return None

        static_client = self.github_client
        # Every caller who may use the GitHub tools acts as the one configured account. That is
        # right for a single operator and wrong for a multi-user install, where it lets each user
        # push as the admin; say so at boot rather than leaving it to be discovered from a commit
        # author. ``AURA_GITHUB_OAUTH_*`` switches to per-user identities (backlog item 13).
        logger.warning(
            "GitHub tools use one shared credential for every user; set the GitHub OAuth "
            "variables so each user acts as their own GitHub identity"
        )

        async def resolve_static(user_id: Any) -> Any:
            return static_client

        return resolve_static

    def _build_mcp_client(self) -> Any:
        """`None` unless opted in (`mcp.enabled`) and at least one server is configured. Tool
        discovery is async I/O, so bridging happens in `startup()`, not here -- this only builds
        the (unconnected) client each configured server lazily connects through on first use."""
        if not self.settings.mcp.enabled or not self.settings.mcp.servers:
            return None
        from .adapters.mcp_client import McpClient

        return McpClient(servers=self.settings.mcp.servers)

    # -- lifecycle ---------------------------------------------------------------------

    def _remove_rated_chat_files(self) -> None:
        """Delete training files an earlier version made from people's rated chats, if this host
        still has any (``FileDatasetStore.remove_rated_chat_files``). The log line is a count; a disk
        that refuses must not keep the gateway from serving, and the files are never read either way."""
        remove = getattr(self.datasets, "remove_rated_chat_files", None)
        if remove is None:
            return
        try:
            removed = remove()
        except OSError:
            logger.exception("training files made from rated chats could not be deleted")
            return
        if removed:
            logger.warning("deleted training files made from rated chats", extra={"files": removed})

    async def startup(self, *, eager_lexical_index: bool = True) -> None:
        """Prepare runtime state that needs I/O.

        Separate from ``__init__`` because it awaits: the index must exist before the first
        query, and the in-process lexical index is empty after a restart, which would silently
        degrade hybrid retrieval to dense-only.

        ``eager_lexical_index=False`` is for Celery pool processes (``tasks._ensure_worker_container``).
        The rebuild copies every chunk in the document store into this process's BM25 index, and
        each prefork child holding its own copy is what filled aura-worker's 2 GB on 2026-12-20.
        Background jobs rarely search, and a search does not need the eager copy: each shard it
        reads is brought up to date on first use (``KnowledgeEngine._converge_lexical``), so a
        worker holds only the shards its jobs actually touch.
        """
        # Re-arms shutdown(): a container started again after one (a test client re-entering
        # its lifespan, an evaluation run) reconnects lazily, and those clients must close too.
        self._shut_down = False
        self._remove_rated_chat_files()
        if self.task_queue is not None:
            await self.task_queue.start()
        await self.index_manager.ensure_ready()
        if self.settings.knowledge.hybrid_enabled and eager_lexical_index:
            await self.knowledge.rebuild_lexical_index()
        if self.workspace_manager is not None:
            # Durable workspaces outlive this process, so its in-memory view of them starts
            # empty and wrong. Reconciling here -- before the first request -- is what stops a
            # restart from leaking containers nobody can reach or resuming a workspace whose
            # container is gone. It never raises: a daemon that is not answering yet must not
            # keep the gateway from serving traffic that has nothing to do with sandboxes.
            try:
                await self.workspace_manager.reconcile()
            except Exception:
                logger.exception("workspace reconciliation failed; continuing startup")
        if self.mcp_client is not None:
            # Tool discovery is the one place registration happens after `_build_tools()` --
            # `list_tools()` is async I/O (may launch subprocesses / open connections), which
            # `Container.__init__` must never do. `ToolRegistry.register_all` is a plain dict
            # insert, so calling it here, once, before the first request is served, is safe.
            from .tools.coding import build_mcp_bridge_tools

            try:
                collisions: list[dict[str, str]] = []
                mcp_tools = await build_mcp_bridge_tools(
                    self.mcp_client,
                    safe_tools=self.settings.mcp.safe_tools,
                    collisions=collisions,
                )
                self.mcp_tool_collisions = tuple(collisions)
                self.tools.register_all(mcp_tools)
                logger.info(
                    "MCP tools registered",
                    extra={"count": len(mcp_tools), "collisions": len(collisions)},
                )
            except Exception:
                logger.exception("MCP tool discovery failed; continuing without MCP tools")
        if self.blueprint_deployment is not None:
            # Never raises: a blueprint that cannot load leaves the core personas serving.
            await self._start_blueprints()
            self._blueprint_sync_task = asyncio.get_running_loop().create_task(self._sync_blueprints())
        # Pins made before this process started (or by another worker) apply before the first
        # turn; a store that is not answering must not stop the gateway from serving -- the
        # templates' default versions are a working configuration, and the sync retries.
        try:
            await self.prompts.refresh_pins()
        except Exception:
            logger.exception("prompt pin load failed; serving default prompt versions until sync")
        if self._prompt_pin_sync_task is None or self._prompt_pin_sync_task.done():
            self._prompt_pin_sync_task = asyncio.get_running_loop().create_task(self._sync_prompt_pins())
        if self._should_warm_stt():
            # In the background: readiness must not wait on a Hub download, but the first
            # live-voice turn of a fresh container should not pay for it either (audit FSA-110).
            self._stt_warm_task = asyncio.get_running_loop().create_task(self._warm_stt())
        self._start_process_health()
        logger.info("container startup complete")

    def _start_process_health(self) -> None:
        """Record this worker's memory and report workers that died before it (KAN-365).

        uvicorn logs only ``Child process died``. This adds what the container knows: its memory
        against its limit, the kernel's OOM-kill counter, and each worker's last reading. Off
        outside staging and production; it never stops the gateway from starting."""
        obs = self.settings.observability
        if not obs.process_health or self._process_health is not None:
            return
        try:
            from .observability.process_health import ProcessHealth

            self._process_health = ProcessHealth(
                obs.process_health_dir,
                interval_s=obs.process_health_interval_s,
                log_every_s=obs.process_health_log_every_s,
                extra=self._process_health_extra,
            )
            self._process_health.start_background()
        except Exception:
            logger.warning("process health could not be started", exc_info=True)

    def _process_health_extra(self) -> dict[str, Any]:
        """What this worker holds that costs memory: the lazily loaded torch models."""
        def loaded(owner: Any) -> bool | None:
            # A reranker may wrap the cross-encoder; look one level down for the model.
            for candidate in (owner, getattr(owner, "_cross_encoder", None)):
                if candidate is not None and hasattr(candidate, "_model"):
                    return candidate._model is not None
            return None

        return {"models": {
            "embedder_loaded": loaded(getattr(self, "embedder", None)),
            "reranker_loaded": loaded(getattr(getattr(self, "knowledge", None), "_reranker", None)),
        }}

    async def _start_blueprints(self) -> None:
        """Load the live blueprint of every serving company.

        The legacy project goes first and exactly as it did before companies existed; a legacy
        project that has been switched off is left unloaded. A company store that cannot be read
        must not stop the gateway: it serves the legacy project and the next sync retries.
        """
        from .domain.companies import LEGACY_PROJECT_ID

        legacy_serves = True
        try:
            legacy = await self.companies.find(LEGACY_PROJECT_ID)
            legacy_serves = legacy is None or legacy.serves
        except Exception:
            logger.warning("could not read the company registry at startup; serving the legacy project",
                           exc_info=True)
        if legacy_serves:
            await self.blueprint_deployment.startup()
            if self.drift_watch is not None:
                await self.drift_watch.refresh()
        else:
            await self.blueprint_deployment.unload()
        await self.runtimes.startup()

    def _should_warm_stt(self) -> bool:
        engine = self.stt_engine
        if engine is None or not hasattr(engine, "warm"):
            return False
        explicit = self.settings.voice.stt_warm_on_startup
        return self.settings.environment.is_production_like if explicit is None else bool(explicit)

    async def _warm_stt(self) -> None:
        try:
            await self.stt_engine.warm()
            logger.info("speech-to-text model warmed", extra={"stt": getattr(self.stt_engine, "name", None)})
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("speech-to-text warm-up failed; the first transcription will load the model")

    async def _sync_blueprints(self) -> None:
        """Keep this worker on the store's active blueprint (a deploy swaps only its own process),
        on the drift watch's paused tools, and start the scheduled drift check when it is due."""
        interval = self.settings.adaptation.sync_s
        while True:
            await asyncio.sleep(interval)
            try:
                await self.runtimes.sync()
            except Exception:  # pragma: no cover - defensive; sync() already swallows store errors
                logger.exception("blueprint sync failed")
            await self._schedule_drift_check()

    async def _schedule_drift_check(self) -> None:
        every = self.settings.adaptation.drift_interval_s
        if every <= 0 or self.runtimes is None:
            return
        from datetime import timedelta

        from .domain.adaptation_ops import JobKind

        for company_id, runtime in self.runtimes.built.items():
            company = await self.companies.find(company_id)
            if company is None or not company.serves:
                continue
            try:
                # One worker wins the claim; the others see a job created inside the interval.
                await runtime.jobs.try_start(JobKind.DRIFT_CHECK, by="drift-watch",
                                             not_since=self.clock.now() - timedelta(seconds=every))
            except Exception:
                logger.exception("scheduled drift check could not start", extra={"company": company_id})

    async def _sync_prompt_pins(self) -> None:
        """Keep this worker on the shared prompt pins (INT-004): one store read per interval, so
        the per-turn ``prompts.get()`` stays an in-memory lookup."""
        while True:
            await asyncio.sleep(PIN_SYNC_INTERVAL_S)
            try:
                await self.prompts.refresh_pins()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("prompt pin sync failed; keeping the last known pins")

    def start_control_reconciler(self) -> bool:
        """Start the control center's rollback watcher in this process (the gateway's startup).

        Staging/production only, and only once per process. Every gateway worker runs one; the
        lease in Postgres lets exactly one act. Celery workers never call this.
        """
        settings = self.settings
        if (self._reconciler_task is not None or not settings.control.reconciler_enabled
                or not settings.environment.is_production_like):
            return False
        self._reconciler_task = asyncio.create_task(
            self.control_reconciler.run_forever(), name="control-reconciler"
        )
        return True

    def start_provider_health_refresh(self) -> bool:
        """Probe the model providers now and then on an interval, in the background (the gateway's
        startup). Readiness then reads that report instead of calling every provider itself.

        Gateway only: a Celery worker never answers readiness, so it would only add provider
        calls. Never blocks startup; the first readiness check joins the first probe if it is
        still running."""
        return self.router.start_health_refresh(self.settings.observability.readiness_provider_refresh_s)

    def _provider_health_max_age_s(self) -> float | None:
        """How old a provider report readiness accepts: three refresh intervals, so a refresher
        that stalls costs at most a live probe. ``None`` (probe live) when the refresh is off."""
        interval = self.settings.observability.readiness_provider_refresh_s
        return interval * 3 if interval > 0 else None

    async def _stop_control_reconciler(self) -> None:
        task, self._reconciler_task = self._reconciler_task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    async def shutdown(self) -> None:
        """Release every connection this container opened (R2.7). Idempotent; never raises.

        Called by the gateway's lifespan shutdown, which uvicorn runs only after its graceful
        drain (``--timeout-graceful-shutdown``) has let in-flight requests finish, and by each
        Celery worker process on exit, on that process's one event loop (``tasks.py``) -- the
        loop the asyncpg pool is bound to.

        Only what was actually constructed is closed. Every adapter here connects lazily, and
        each ``close`` returns at once when its client was never built; the Postgres pool is read
        from its memo rather than through ``_postgres_pool()``, which would create one. Building a
        client in order to close it would be a network call on the way out, often against the
        very dependency whose outage is why the process is stopping.

        The closes run concurrently, each bounded by ``SHUTDOWN_CLOSE_TIMEOUT_S``, and one
        failing or hanging is logged without stopping the rest.
        """
        if self._shut_down:
            return
        self._shut_down = True
        if getattr(self, "task_queue", None) is not None:
            # ADR-043 gateway queue: first, and on its own -- it cancels running tasks and writes
            # their final state to the cache, which must still be open while it does.
            await self._close_quietly("agent task queue", self.task_queue.stop)
        if getattr(self, "agent_tasks", None) is not None:
            # Background sub-turns live in this process: stop them and write their final records
            # first, before the cache they report to (and the providers they call) are closed.
            await self._close_quietly("agent tasks", self.agent_tasks.shutdown)
        if getattr(self, "company_ask", None) is not None:
            # Each question still being answered is marked as not answered while the cache is open.
            await self._close_quietly("company questions", self.company_ask.close)
        await self._stop_control_reconciler()
        if self._process_health is not None:
            await self._close_quietly("process health", self._process_health.stop)
        await self._close_quietly("provider health refresh", self.router.stop_health_refresh)
        if getattr(self, "cloud_sandbox_runner", None) is not None:
            # Before the closers: a boot or save still in progress records its result in
            # Postgres, so the pool must still be open while it finishes.
            await self._close_quietly("cloud sandbox", self.cloud_sandbox_runner.close)
        try:
            await self.kernel.wait_for_post_turn(timeout_s=POST_TURN_DRAIN_S)
        except Exception:  # pragma: no cover - defensive; shutdown never raises
            logger.warning("post-turn drain failed", exc_info=True)
        # R6: give shared admission slots back while the cache is still open, so other processes
        # need not wait out the lease TTL. A no-op for the per-process controller.
        await self._close_quietly("llm admission", self.router.admission.close)
        closers = self._shutdown_closers()
        await asyncio.gather(*(self._close_quietly(name, close) for name, close in closers))
        mark_dead = getattr(self.metrics, "mark_process_dead", None)
        if mark_dead is not None:
            mark_dead()
        logger.info("container shutdown complete", extra={"closed": [name for name, _ in closers]})

    def _build_shared_admission(self) -> Any:
        """Fleet-wide LLM admission slots (evaluation R6, ADR-075 exit criterion 1), or ``None``.

        Only with ``AURA_LLM_ADMISSION_SHARED`` and a cache every process shares: over an in-memory
        cache the "shared" slots would be this process's alone, so the per-process split stays."""
        if not self.settings.llm.admission_shared:
            return None
        if not getattr(self.cache_backend, "shared_across_processes", False):
            logger.warning(
                "AURA_LLM_ADMISSION_SHARED is on but the cache is not shared across processes; "
                "LLM admission stays per process"
            )
            return None
        import os

        from .llm.admission import SharedSlots

        return SharedSlots(
            self.cache_backend,
            owner=f"{self.settings.release.replica_id}:{os.getpid()}",
            wall=lambda: self.clock.now().timestamp(),
        )

    def _shutdown_closers(self) -> list[tuple[str, Any]]:
        """``(name, zero-argument coroutine function)`` for each resource to release."""
        closers: list[tuple[str, Any]] = []

        warm, self._stt_warm_task = self._stt_warm_task, None
        if warm is not None and not warm.done():
            warm.cancel()
        pin_sync, self._prompt_pin_sync_task = self._prompt_pin_sync_task, None
        if pin_sync is not None:
            pin_sync.cancel()

            async def stop_prompt_pin_sync() -> None:
                try:
                    await pin_sync
                except asyncio.CancelledError:
                    pass

            closers.append(("prompt pin sync", stop_prompt_pin_sync))
        task, self._blueprint_sync_task = self._blueprint_sync_task, None
        if task is not None:
            task.cancel()

            async def stop_blueprint_sync() -> None:
                try:
                    await task
                except asyncio.CancelledError:
                    pass

            closers.append(("blueprint sync", stop_blueprint_sync))
        if self.runtimes is not None:
            # Running jobs stop here and read back interrupted; nothing they did is undone.
            closers.append(("adaptation jobs", self.runtimes.shutdown))

        if getattr(self, "file_reading", None) is not None:
            closers.append(("file reading", self.file_reading.aclose))
        # Each provider holds its own httpx client (openai_compatible, ollama).
        for provider in self.providers:
            if isinstance(provider, Closeable):
                closers.append((f"provider {provider.name}", provider.close))

        for name, adapter in (
            ("embedder", self.embedder),
            ("cache", self.cache_backend),  # Redis
            ("vector store", self.vectors),  # Qdrant
            ("global corpus", getattr(getattr(self, "global_corpus", None), "store", None)),  # ADR-081
            ("docker sandbox", getattr(self, "docker_sandbox_runner", None)),
            ("host agent relay", getattr(getattr(self, "host_agent_registry", None), "relay", None)),
            ("github client", self.github_client),
            ("mcp client", self.mcp_client),
            ("structured extractor", getattr(self, "structured_extractor", None)),
        ):
            if adapter is not None and isinstance(adapter, Closeable):
                closers.append((name, adapter.close))

        user_clients = list(self._github_clients_by_user.values())
        self._github_clients_by_user.clear()
        self._github_client_fingerprints.clear()
        for client in user_clients:
            closers.append(("github client (user)", client.close))

        # Every Postgres store shares this one pool, so it is closed here once, not per store.
        if self._pg_pool is not None:
            pool = self._pg_pool
            # The pool's own budget is shorter than the outer one, so a connection still busy
            # gets terminated rather than abandoned when the outer timeout cancels the close.
            graceful_s = SHUTDOWN_CLOSE_TIMEOUT_S * 0.8
            closers.append(("postgres pool", lambda: pool.close(timeout_s=graceful_s)))

        return closers

    @staticmethod
    async def _close_quietly(name: str, close: Any) -> None:
        timeout = SHUTDOWN_CLOSE_TIMEOUT_S
        try:
            await asyncio.wait_for(close(), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("shutdown: %s did not close within %.1fs; abandoned", name, timeout)
        except Exception as exc:
            logger.warning(
                "shutdown: closing %s failed (%s: %s); continuing", name, type(exc).__name__, exc
            )

    def postgres_pool(self) -> Any:
        """The shared Postgres pool, for callers above this package.

        Public so the layer above can probe the database without standing up a second pool --
        the connection budget this pool is memoised to protect is a global, not a per-caller one.
        Valid only when a Postgres backend is configured.
        """
        return self._postgres_pool()

    def register_readiness_check(self, name: str, check: Any) -> None:
        """Contribute an extra probe to ``health()``.

        The extension point exists so the layer above can gate readiness on things this package
        must not know about. The concrete case is the Alembic schema (ADR-002): the platform
        tables belong to the legacy tree, `aura_core` has no view of its migrations, and yet a
        gateway serving `/api/v3/sync` against an unmigrated database is not ready.

        ``check`` is an awaitable returning a mapping. A falsey ``healthy`` key makes the whole
        probe unhealthy; anything else in the mapping is passed through for the operator to read.
        """
        self._readiness_checks[name] = check

    def mcp_status(self, *, detail: bool) -> dict[str, Any]:
        """Whether MCP tools are on, and how many were skipped because their name collided with
        another's or was too long for a provider to accept (KAN-41). ``detail`` adds the entries:
        server and tool names are configuration, so only the admin route asks for them."""
        status: dict[str, Any] = {
            "enabled": self.mcp_client is not None,
            "collisions": len(self.mcp_tool_collisions),
        }
        if detail:
            status["skipped"] = [dict(c) for c in self.mcp_tool_collisions]
        return status

    def tool_group_status(self) -> list[dict[str, Any]]:
        """Which opt-in tool groups this deployment registered, and why the others are not (NFR-TL-03,
        finding TL-006). One entry per condition in ``CONDITIONAL_TOOLS`` (a flag off or a dependency
        missing), with the tool names on each side. Names and the *setting names* the condition cites,
        never a setting's value, so it holds nothing secret; it is still only served to staff
        (``/admin/status``). Without it, which tools a live target really has can only be learnt by
        calling ``GET /tools`` with a token."""
        from .agents.registry import CONDITIONAL_TOOLS

        registered = set(self.tools.names())
        groups: dict[str, dict[str, list[str]]] = {}
        for name, condition in CONDITIONAL_TOOLS.items():
            bucket = groups.setdefault(condition, {"registered": [], "unregistered": []})
            bucket["registered" if name in registered else "unregistered"].append(name)
        return [
            {"condition": condition, "registered": sorted(parts["registered"]),
             "unregistered": sorted(parts["unregistered"]),
             "enabled": not parts["unregistered"]}
            for condition, parts in sorted(groups.items())
        ]

    def persona_grant_status(self, *, detail: bool) -> dict[str, Any]:
        """Which persona grants name a tool this deployment did not register.

        A tool whose dependency is not configured is dropped without an error, while the persona
        grants (``agents/registry.py``) still name it, so the persona's prompt may promise a tool
        the model is never offered (TB-02). Informational: a missing optional tool is a missing
        capability, not a reason to evict the gateway. ``detail`` adds each persona's missing
        names; the unauthenticated readiness route gets counts only, as for ``mcp_status``.
        ``allowed_tools=None`` (the orchestrator) names nothing, so it cannot have a gap.
        """
        registered = set(self.tools.names())
        missing: dict[str, list[str]] = {}
        for spec in self.agents:
            if spec.allowed_tools is None:
                continue
            gone = sorted(name for name in spec.allowed_tools if name not in registered)
            if gone:
                missing[spec.id] = gone
        status: dict[str, Any] = {
            "personas_affected": len(missing),
            "unregistered_grants": sum(len(v) for v in missing.values()),
        }
        if detail:
            status["missing"] = missing
        return status

    def task_store_status(self) -> dict[str, Any]:
        """Where agent task records live and whether they survive a restart.

        Tasks are stored in the cache (``AgentTaskStore``): with the in-memory cache a deploy
        erases every record and stored request, so an interrupted task cannot be retried.
        Informational, never gates readiness; no secret is reported, only the backend's name.
        """
        backend = self.settings.infrastructure.cache_backend
        return {
            "enabled": self.task_queue is not None,
            "backend": backend,
            "durable": backend == "redis",
        }

    def cache_status(self) -> dict[str, Any]:
        """Which cache backend is running and whether every worker sees the same keys (KAN-249).

        ``shared`` is read from the adapter actually built (``shared_across_processes``), not from
        the setting, so it is ``false`` for the in-memory cache and ``true`` for Redis. Informational,
        never gates readiness (``AuraSettings.validate`` already refuses an unshared cache in
        staging/production); no URL or secret is reported.
        """
        return {
            "backend": self.settings.infrastructure.cache_backend,
            "shared": bool(getattr(self.cache_backend, "shared_across_processes", False)),
        }

    async def _redis_eviction_state(self) -> dict[str, Any]:
        """The eviction policy and eviction count of the auth and cache Redis instances (KAN-232).

        Informational, never gating: an `auth` instance that can evict is a risk to report, not a
        reason to take the gateway out of the load balancer. The reading itself is
        ``redis_eviction_probe``, attached by ``aura_service`` because the Redis clients live in the
        legacy ``infrastructure`` package that ``aura_core`` may not import (ADR-002). Skipped where no
        probe is attached or no Redis is configured; never raises."""
        probe = self.redis_eviction_probe
        if probe is None or self.settings.infrastructure.cache_backend != "redis":
            return {"configured": False}
        try:
            state = await probe()
        except Exception as exc:  # a probe defect
            logger.warning("redis eviction probe failed", extra={"error": type(exc).__name__})
            return {"configured": True, "error": type(exc).__name__}
        for role in ("auth", "cache"):
            if state.get(role, {}).get("reachable"):
                self.metrics.redis_evicted_keys.labels(instance=role).set(state[role]["evicted_keys"])
        auth = state.get("auth", {})
        if auth.get("reachable"):
            self.metrics.redis_policy_unsafe.labels(instance="auth").set(
                0 if auth["policy_safe_for_auth_state"] else 1)
        return {"configured": True, **state}

    async def reconcile_vectors(
        self, *, repair: bool = True, stores: tuple[str, ...] = ("memory", "knowledge"),
        orphan_grace_s: float = 120.0,
    ) -> dict[str, Any]:
        """Compare memory and knowledge in Postgres with their Qdrant points, and repair the drift
        (KAN-231). ``repair=False`` only measures (and still sets the drift gauges). A store that
        raises is reported under its name and does not stop the other."""
        out: dict[str, Any] = {}
        jobs: dict[str, Any] = {}
        if "memory" in stores and self.memory is not None:
            jobs["memory"] = lambda: self.memory.reconciler.reconcile(repair=repair)
        if "knowledge" in stores:
            jobs["knowledge"] = lambda: self.knowledge.reconciler(orphan_grace_s=orphan_grace_s).reconcile(repair=repair)
        for name, job in jobs.items():
            try:
                out[name] = (await job()).as_dict()
            except Exception as exc:  # noqa: BLE001 - reported, not raised
                logger.exception("vector reconcile failed", extra={"store": name})
                out[name] = {"store": name, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        return out

    async def health(self) -> dict[str, Any]:
        """Dependency health, for the readiness probe."""
        providers = await self.router.health(max_age_s=self._provider_health_max_age_s())
        knowledge_index = await self.index_manager.status()
        # Informational, never gates readiness: chat works without knowledge, and only an admin
        # rebuild repairs this, so evicting the gateway from the load balancer would not help.
        # The gauge is what an alert reads (AuraKnowledgeIndexMismatch).
        self.metrics.knowledge_index_mismatch.set(0 if knowledge_index["matches_embedder"] else 1)
        # Memory has the same failure mode (KAN-226): an embedder change points recall at an empty
        # collection and it returns [] without an error. Informational for the same reason.
        memory_index: dict[str, Any] | None = None
        if self.memory is not None:
            try:
                memory_index = await self.memory.index_sync.status()
            except Exception as exc:  # a probe defect, not evidence about memory
                logger.warning("memory index status failed", extra={"error": type(exc).__name__})
                memory_index = {"matches_embedder": True, "detail": f"status raised {type(exc).__name__}"}
        # A passive provider (health_probe=passive) was not called, so its "healthy" means only
        # "not known to be broken". It cannot carry readiness on its own while a provider that
        # *was* checked is down; it counts only when every provider is passive.
        probed = [p for p in providers.values() if p.get("probe") != "passive"]
        healthy = any(p["healthy"] for p in (probed or providers.values()))

        checks: dict[str, Any] = {}
        for name, check in self._readiness_checks.items():
            try:
                result = dict(await check())
            except Exception as exc:
                # A probe that throws is a defect in the probe, not evidence about the
                # dependency, so it is reported and does not gate. The alternative -- letting a
                # buggy check evict a working gateway from the load balancer -- is the same
                # trade the liveness probe refuses to make.
                logger.exception("readiness check failed", extra={"check": name})
                result = {"healthy": True, "detail": f"check raised {type(exc).__name__}: {exc}"}
            checks[name] = result
            if not result.get("healthy", True):
                healthy = False

        # ADR-038. Informational, never gates readiness: an optional tool, and the adapter has no
        # free endpoint to probe, so this reports configuration and its own cooldown, never a call.
        extractor = self.structured_extractor
        extraction: dict[str, Any] = {"enabled": extractor is not None}
        if extractor is not None:
            extraction["model"] = extractor.model_id
            extraction["cooling_down"] = not (await extractor.health()).healthy

        redis_state = await self._redis_eviction_state()
        payload = {
            "providers": providers,
            "redis": redis_state,
            # KAN-249. Informational, never gates readiness: `shared: false` is the in-memory cache,
            # whose state (cancellation, idempotency keys, rate limits) is per process.
            "cache": self.cache_status(),
            "index": knowledge_index["published"],
            # Which index is published versus which the running embedder needs. A mismatch means
            # every retrieval returns nothing until an admin rebuilds (scripts/rebuild_index.py).
            "knowledge_index": knowledge_index,
            # Whether recall can see the memories that exist. `matches_embedder: false` means
            # recall returns nothing until `scripts/rebuild_index.py --memory` (KAN-226).
            "memory_index": memory_index,
            "tools": len(self.tools),
            "prompts": len(self.prompts),
            "agents": len(self.agents),
            "voice": {
                "tts": getattr(self.tts_engine, "name", None) if self.tts_engine else None,
                "stt": getattr(self.stt_engine, "name", None) if self.stt_engine else None,
                "live": bool(self.live_voice),
                # The detector live sessions actually get, after any fallback: "silero" only
                # when the model loaded, never just because it was asked for.
                "vad": self.live_vad_name if self.live_voice else None,
            },
            "environment": str(self.settings.environment),
            # Which embedder indexes and queries this deployment's knowledge and memory. The
            # hash embedder is refused in production by AuraSettings.validate(), but a reader
            # of this payload should not have to infer that: `semantic: false` names it
            # outright (audit FSA-031). Informational, never gates readiness.
            # Audit FSA-018: whether chunk text travels into vector payloads, decided by where the
            # vector store runs (settings.vector_payload_content_enabled). Informational.
            "vectors": {
                "backend": self.settings.infrastructure.vector_backend,
                "payload_content": self.vector_payload_content,
            },
            # ADR-081. Informational, never gates readiness: where the global corpus is embedded.
            "knowledge": {
                "global_inference": self.settings.knowledge.global_corpus_inference,
                **({"global_index": self.global_corpus.status()} if self.global_corpus else {}),
            },
            "embedding": {
                "provider": self.settings.llm.embedding_provider,
                "model": getattr(self.embedder, "model_id", None),
                "revision": self.settings.llm.embedding_model_revision or None,
                "dimension": getattr(self.embedder, "dimension", None),
                "semantic": not isinstance(self.embedder, HashEmbeddingProvider),
            },
            "extraction": extraction,
            # KAN-41. Informational, never gates readiness: a skipped MCP tool is a missing
            # capability, not a reason to evict the gateway. Counts only -- this route is
            # unauthenticated; which tools collided is on /admin/status.
            "mcp": self.mcp_status(detail=False),
            # TB-02. Informational, never gates readiness; counts only (names are on /admin/status).
            "persona_grants": self.persona_grant_status(detail=False),
            # Informational, never gates readiness: does an interrupted task survive a deploy?
            "task_store": self.task_store_status(),
            "healthy": healthy,
            # Informational, never gates readiness: `healthy` needs any provider, but a turn sent
            # with `require_local` (service callers such as Flame default to it) can only use a
            # local one, so it fails while `healthy` is true unless this is too.
            "local_healthy": any(p["healthy"] and p.get("is_local") for p in providers.values()),
        }
        if checks:
            payload["checks"] = checks
        # KAN-198. Informational, never gates readiness: a backlog is something to alert on, not a
        # reason to evict a healthy gateway. Fleet-wide, from the shared store; absent while the
        # queue is off, and "unknown" (not an error) when the store cannot be read.
        queue = getattr(self, "task_queue", None)
        if queue is not None:
            try:
                payload["task_queue"] = {**queue.stats(), **await queue.fleet_health()}
            except Exception:
                payload["task_queue"] = {**queue.stats(), "fleet": "unknown"}
        # ADR-072 WP-11. Informational, never gates readiness (a sandbox leak costs money, it
        # does not make the gateway unable to serve), and absent entirely while the cloud
        # sandbox is off, so the payload is unchanged for every deployment that has not opted in.
        # Reads the last scan only: readiness must not wait on the sandbox vendor.
        orphans = getattr(self, "cloud_orphans", None)
        if orphans is not None:
            scan = orphans.snapshot()
            payload["cloud_sandbox"] = {"orphans": None if scan is None else scan.as_dict()}
        return payload


class _TaskReservations:
    """How a task's reserved plan message outlives its process (KAN-191).

    The queue writes ``dump(reservation)`` beside the task's record and, when a process that did
    not take the reservation has to give it back (a crash, a restart), reads it with ``load`` and
    returns it through ``release``. Resolved at call time: ``plans`` is built before the queue.
    """

    def __init__(self, container: Any) -> None:
        self._container = container

    @staticmethod
    def dump(reservation: Any) -> dict[str, Any] | None:
        try:
            return {"workspace_id": reservation.workspace_id, "metric": reservation.metric,
                    "period": reservation.period, "amount": int(reservation.amount),
                    # The hour and day it was also counted in (2026-12-20); older records have none.
                    "extra_periods": list(getattr(reservation, "extra_periods", ()) or ()),
                    # A Team member's own hour and day, a Free team's page (2026-12-28).
                    "extra_counters": [list(c) for c in getattr(reservation, "extra_counters", ()) or ()]}
        except AttributeError:
            return None

    @staticmethod
    def load(record: Any) -> Any:
        from .plans.service import Reservation

        return Reservation(str(record["workspace_id"]), str(record["metric"]),
                           str(record["period"]), int(record["amount"]),
                           extra_periods=tuple(str(p) for p in (record.get("extra_periods") or ())),
                           extra_counters=tuple(
                               (str(w), str(m), str(p)) for w, m, p in (record.get("extra_counters") or ())))

    async def release(self, reservation: Any) -> None:
        plans = getattr(self._container, "plans", None)
        if plans is not None and reservation is not None:
            await plans.release(reservation)


def build_field_cipher(settings: AuraSettings, *, metrics: Any = None) -> Any:
    """Load the data-at-rest keys and build the cipher (P1.2/P5.1).

    The only place ``AURA_DATA_ENCRYPTION_KEYS`` is turned into a key object -- the stores and
    ``scripts/reencrypt_fields.py`` both get their cipher from here, so there is one answer to
    "what happens without a key":

    * **staging/production**: refuse (``ConfigurationError``). ``AuraSettings.validate`` already
      refuses at startup; this repeats the check for callers that loaded settings with
      ``validate=False``, because the failure mode it prevents -- personal data silently written
      in plaintext -- is not one to leave to the caller remembering to validate.
    * **local/development/test**: plaintext passthrough with a warning. Existing encrypted rows
      are still refused on read (``FieldCipher.decrypt``), never returned as ciphertext.
    """
    from .adapters.field_crypto import FieldCipher

    keys = data_encryption_keys()
    if keys:
        cipher = FieldCipher(keys, metrics=metrics)
        logger.info(
            "data encryption at rest enabled",
            extra={"primary_key_id": cipher.primary_key_id, "key_count": len(keys)},
        )
        return cipher
    if settings.environment.is_production_like:
        raise ConfigurationError(
            f"{DATA_ENCRYPTION_KEYS_ENV} must be set in staging/production",
            details={"setting": DATA_ENCRYPTION_KEYS_ENV},
        )
    logger.warning(
        "data encryption at rest DISABLED: no data key configured, memory content and "
        "personal-OS record fields will be stored in plaintext",
        extra={"setting": DATA_ENCRYPTION_KEYS_ENV, "environment": str(settings.environment)},
    )
    return FieldCipher.disabled()


def build_container(settings: AuraSettings | None = None) -> Container:
    """Build the graph from settings, loading and validating them if not supplied."""
    return Container(settings or load_settings())
