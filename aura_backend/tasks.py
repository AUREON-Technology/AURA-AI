import asyncio
import logging
import os
import socket
import uuid
from celery.signals import task_success, worker_process_shutdown, worker_shutdown
from datetime import datetime, timezone
from celery_app import celery_app
from config import settings
from services.rag import rag_service
from services.learning_pipeline import learning_pipeline, _atomic_write

logger = logging.getLogger("aura_backend.tasks")

#: One event loop for the life of this worker process.
_worker_loop: asyncio.AbstractEventLoop | None = None


def _run_async(coro):
    """Run ``coro`` to completion on this worker process's one long-lived event loop.

    Every task used to call ``asyncio.run``, which builds a fresh loop and closes it afterwards.
    But the container below (``_ensure_worker_container``), and with it the asyncpg pool and the
    SQLAlchemy engine, is cached per process, and both bind to the loop of the first task that
    used them. From the second task on, every query hit a pool attached to a closed loop and the
    task failed -- the outbox drain every 60 s, nightly consolidation, the hourly insights -- with
    the error swallowed into ``{"status": "error"}``. Celery's prefork workers run one task at a
    time per process, so one loop per process is safe to reuse.

    Reusing the loop is also why an interrupted run must not leave its coroutine behind. A soft
    time limit (celery_app.py) raises ``SoftTimeLimitExceeded`` from a signal handler, which
    unwinds ``run_until_complete`` but leaves the task scheduled on the loop -- and the *next*
    task's ``run_until_complete`` would resume it, interleaved with unrelated work. So whatever
    ends the run early, the abandoned task is cancelled and allowed to unwind first.
    """
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
    task = _worker_loop.create_task(coro)
    try:
        return _worker_loop.run_until_complete(task)
    except BaseException:
        if not task.done():
            task.cancel()
            try:
                _worker_loop.run_until_complete(task)
            except BaseException:  # the cancellation itself, or whatever cleanup raised
                pass
        raise

# Audit FSA-043 / Phase 1 regression (tests/unit/test_celery_queue_consumers.py): a task that
# names no queue lands on Celery's default `celery` queue, which no compose worker consumes, so it
# is accepted by the broker and never runs. Both ingestion tasks go to the `ingestion` queue
# that worker-ingestion already listens on. `build_lora_dataset_task` stays unrouted on purpose
# and is listed there with its reason.
@celery_app.task(name="tasks.ingest_document_task", queue="ingestion")
def ingest_document_task(doc_id: str, content: str, metadata: dict) -> bool:
    """Task to ingest plain text document into Qdrant vector store in the background."""
    logger.info(f"Celery task: Ingesting document {doc_id} in background...")
    try:
        success = rag_service.ingest_document(doc_id=doc_id, content=content, metadata=metadata)
        return success
    except Exception as e:
        logger.error(f"Failed to ingest document in task: {e}")
        return False

@celery_app.task(name="tasks.ingest_pdf_task", queue="ingestion")
def ingest_pdf_task(file_id: str, file_name: str, local_path: str, user_id: str) -> bool:
    """Ingest a Drive PDF already downloaded into the shared workspace.

    ``local_path`` is a file under ``settings.data_dir``. The Google OAuth token
    and the PDF bytes must never appear on the Redis broker.
    """
    logger.info(f"Celery task: Ingesting Google Drive PDF '{file_name}' ({file_id}) for user {user_id}...")
    # Task arguments come off the broker, so they are checked, not trusted: the file must be a
    # regular file (not a symlink) directly inside *this* user's staging directory, judged after
    # resolving symlinks and `..`. The old lexical "somewhere under data_dir" check let crafted
    # arguments follow a symlink out of the volume, claim another user's staged PDF, and -- since
    # the file is deleted below -- remove any file in the shared volume
    # (tests/security/test_celery_boundaries.py).
    from services.drive import staging_dir

    expected_dir = os.path.realpath(staging_dir(user_id))
    resolved = os.path.realpath(local_path)
    if (
        os.path.islink(local_path)
        or os.path.dirname(resolved) != expected_dir
        or not os.path.isfile(resolved)
    ):
        logger.error(f"Refusing ingest path outside this user's staging area: {local_path}")
        return False

    try:
        with open(resolved, "rb") as handle:
            pdf_bytes = handle.read()
        if not pdf_bytes:
            logger.error(f"Staged PDF {file_id} is empty.")
            return False

        metadata = {
            "source": "google_drive",
            "file_name": file_name,
            "file_id": file_id,
            "user_id": user_id,
        }
        return rag_service.ingest_pdf(doc_id=file_id, pdf_bytes=pdf_bytes, metadata=metadata)
    except Exception as e:
        logger.error(f"Failed to ingest PDF in task: {e}")
        return False
    finally:
        try:
            os.remove(resolved)
        except OSError as exc:
            logger.warning(f"Could not delete staged PDF {resolved}: {exc}")

@celery_app.task(name="tasks.build_lora_dataset_task")
def build_lora_dataset_task(user_id: str) -> dict:
    """Task to build the LoRA dataset in the background."""
    logger.info(f"Celery task: Building LoRA dataset in background...")
    try:
        dataset = learning_pipeline.build_lora_dataset("alpaca")
        # Written under settings.data_dir, not the container-local cwd â€” the
        # Celery worker and the API run in *separate containers*, so a file
        # written to either one's cwd is invisible to the other and is lost on
        # the next redeploy. Only a shared mounted volume makes this artifact
        # retrievable at all.
        filename = os.path.join(settings.data_dir, "train_lora.json")
        _atomic_write(filename, dataset)
        return {"status": "success", "total_records": len(dataset), "file_saved": filename}
    except Exception as e:
        logger.error(f"Failed to build LoRA dataset in task: {e}")
        return {"status": "error", "message": str(e)}


@celery_app.task(name="tasks.finetune_job_task", queue="training")
def finetune_job_task(job_id: str) -> dict:
    """Run an approved Loop B fine-tune job on the learning worker."""
    logger.info("Celery task: Running fine-tune job %s", job_id)
    try:
        return _run_async(_run_finetune_job(job_id))
    except Exception as e:
        logger.error("Fine-tune job task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__, "message": str(e)}


@celery_app.task(name="tasks.drain_finetune_queue_task", queue="training")
def drain_finetune_queue_task() -> dict:
    """Pick up QUEUED Loop B jobs left by the gateway (ADR-002: aura_core never imports tasks)."""
    logger.info("Celery task: Draining fine-tune queue...")
    try:
        return _run_async(_drain_finetune_queue())
    except Exception as e:
        logger.error("Fine-tune drain failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


async def _run_finetune_job(job_id: str) -> dict:
    container = await _ensure_worker_container()
    job = await container.finetune_jobs.run(job_id)
    return {"status": str(job.status), "job": job.as_dict()}


async def _drain_finetune_queue() -> dict:
    """Audit FSA-091: this used to build a fresh container -- an asyncpg pool, a Redis client,
    every provider -- on every 120 s beat tick and never close it. The worker's one container
    (``_ensure_worker_container``) serves it like every other task."""
    from aura_core.learning.finetune import FineTuneJobStatus

    container = await _ensure_worker_container()
    ran = []
    for job in await container.finetune_jobs.list(limit=20):
        if job.status is FineTuneJobStatus.QUEUED:
            done = await container.finetune_jobs.run(job.id)
            ran.append(done.as_dict())
    return {"status": "success", "ran": len(ran), "jobs": ran}


async def _generate_insights_for_all_users() -> int:
    from sqlalchemy import select
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User
    from services.insights import generate_insights_for_user

    if not is_configured():
        logger.info("Skipping insights generation: DATABASE_URL not configured.")
        return 0

    session_factory = get_session_factory()
    count = 0
    async with session_factory() as db:
        users = (await db.execute(select(User))).scalars().all()
        for user in users:
            try:
                await generate_insights_for_user(db, user.id)
                count += 1
            except Exception as e:
                logger.error(f"Insight generation failed for user {user.id}: {e}")
        await db.commit()
    return count


@celery_app.task(name="tasks.generate_insights_for_all_users_task", queue="realtime")
def generate_insights_for_all_users_task() -> dict:
    """Beat-scheduled wrapper bridging Celery's sync task execution into
    the async SQLAlchemy service (services/insights.py) â€” each run gets
    its own event loop, same pattern as any sync-context-calls-async-code
    integration."""
    logger.info("Celery task: Generating insights for all users...")
    try:
        count = _run_async(_generate_insights_for_all_users())
        return {"status": "success", "users_processed": count}
    except Exception as e:
        logger.error(f"Failed to generate insights for all users: {e}")
        return {"status": "error", "message": str(e)}


async def _generate_daily_briefings_for_all_users(now: datetime | None = None) -> int:
    """Briefs every user for whom it is now at or past 06:00 *their* time and who has had no
    briefing yet today (``services.daily_briefing.briefing_due``). Beat runs this hourly, so
    each user's briefing lands in their own morning rather than at 06:00 UTC (audit F-17)."""
    from sqlalchemy import func, select
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import Insight, User
    from services.daily_briefing import briefing_due, generate_daily_briefing_for_user
    from services.user_time import resolve_timezone

    if not is_configured():
        logger.info("Skipping daily briefing generation: DATABASE_URL not configured.")
        return 0

    now = now or datetime.now(timezone.utc)
    session_factory = get_session_factory()
    count = 0
    async with session_factory() as db:
        users = (await db.execute(select(User))).scalars().all()
        last_sent = dict((await db.execute(
            select(Insight.user_id, func.max(Insight.created_at))
            .where(Insight.kind == "daily_briefing")
            .group_by(Insight.user_id)
        )).all())
        for user in users:
            if not briefing_due(now, resolve_timezone(user.timezone), last_sent.get(user.id)):
                continue
            try:
                await generate_daily_briefing_for_user(db, user.id, now=now)
                count += 1
            except Exception as e:
                logger.error(f"Daily briefing generation failed for user {user.id}: {e}")
        await db.commit()
    return count


@celery_app.task(name="tasks.generate_daily_briefings_task", queue="realtime")
def generate_daily_briefings_task() -> dict:
    """Beat-scheduled, once a day (see celery_app.py). Same sync-Celery-calls-async-service
    bridging as generate_insights_for_all_users_task."""
    logger.info("Celery task: Generating daily briefings for all users...")
    try:
        count = _run_async(_generate_daily_briefings_for_all_users())
        return {"status": "success", "users_processed": count}
    except Exception as e:
        logger.error(f"Failed to generate daily briefings for all users: {e}")
        return {"status": "error", "message": str(e)}


_worker_container = None
_worker_started = False


def _worker_settings():
    """Settings for a Celery worker's container: the gateway's, with the host-agent relay off.

    The relay (``aura_core/adapters/host_agent_relay.py``) lets any process that shares Redis
    reach a user's paired desktop. A background job has no live chat turn behind it, and none
    today runs a tool, so a worker process gets no route to anyone's machine: its registry stays
    single-process, where no daemon ever connects. Lifting that is a decision for whoever adds a
    background job that should reach a desktop, not a side effect of sharing Redis.
    """
    import os

    from aura_core.config import load_settings

    os.environ["AURA_HOST_AGENT_RELAY"] = "false"
    # No background job transcribes, yet every prefork child builds a container and runs
    # startup(). Warming Whisper there (audit FSA-110's startup warm) would load the model into
    # four realtime children under a 1 GB limit for nothing; the gateway's workers warm it.
    os.environ["AURA_VOICE_STT_WARM_ON_STARTUP"] = "false"
    return load_settings(refresh=True)


async def _ensure_worker_container():
    """Build the v3 container once per worker process.

    Gateway workers already call ``build_container()``; Celery workers did not,
    so refresh/consolidate had nowhere to run.
    """
    global _worker_container, _worker_started
    from infrastructure.secret_hydration import hydrate_secrets_from_files
    from aura_core.container import build_container

    hydrate_secrets_from_files()
    if _worker_container is None:
        _worker_container = build_container(_worker_settings())
    if not _worker_started:
        # No eager BM25 copy of the whole corpus per pool process (container.startup's docstring).
        await _worker_container.startup(eager_lexical_index=False)
        _worker_started = True
    return _worker_container


async def _record_background_success(task_name: str, result: object) -> None:
    """Leave ``task_name``'s last success in the shared cache for /health/ready (ADR-074 decision 6).

    Judged by the task's own result, not Celery's: every task here catches its exception and returns
    ``{"status": "error"}``, which Celery reports as a success.
    """
    from aura_core.observability.background_jobs import outcome_succeeded, record_job_success

    if not outcome_succeeded(result):
        return
    container = await _ensure_worker_container()
    await record_job_success(container.cache_backend, task_name, at=container.clock.now().timestamp())


@task_success.connect
def _on_task_success(sender=None, result=None, **_: object) -> None:
    """Runs in the pool child right after a task returns. Never raises: a lost record only makes a
    job look older than it is (an alert errs towards firing), while a raise here would be logged as
    the task's own failure."""
    name = getattr(sender, "name", None)
    if not name:
        return
    try:
        _run_async(_record_background_success(name, result))
    except Exception:  # noqa: BLE001 -- see the docstring
        logger.warning("could not record the success of %s", name, exc_info=True)


@worker_process_shutdown.connect
@worker_shutdown.connect
def _shutdown_worker_container(**_: object) -> None:
    """Close this process's container -- its asyncpg pool, Redis, Qdrant and provider clients --
    before the process exits (R2.7).

    ``worker_process_shutdown`` fires in each prefork child as it exits, which with
    ``--max-tasks-per-child`` is routinely, not only at deploy time; ``worker_shutdown`` covers a
    solo/threads pool, where tasks run in the main process. Before this, every recycled child left
    its Postgres connections for the server to time out.

    The close runs on the worker loop, not a fresh one: the pool is bound to the loop it was
    created on, and asyncpg refuses to operate it from another. A process that never ran a
    container-backed task builds nothing here. Never raises -- a signal handler that throws would
    only turn a clean exit into a noisy one.
    """
    global _worker_container, _worker_started, _worker_loop
    container, _worker_container = _worker_container, None
    _worker_started = False
    # The legacy SQLAlchemy engine (insights, sync, erasure tasks) is per process too and was
    # never disposed (audit FSA-073).
    try:
        from infrastructure.db.base import dispose_engine

        _run_async(dispose_engine())
    except Exception:  # noqa: BLE001 -- see the docstring
        logger.exception("legacy engine dispose failed")
    if container is None:
        return
    try:
        _run_async(container.shutdown())
    except Exception:  # noqa: BLE001 -- see the docstring
        logger.exception("worker container shutdown failed")
    loop, _worker_loop = _worker_loop, None
    if loop is not None and not loop.is_closed():
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
        except Exception:  # noqa: BLE001
            pass
        loop.close()


async def _memory_owner_ids(container) -> list:
    # One access path to the memory table: the store's own port method (KAN-87).
    return list(await container.memory_store.owner_ids())


async def _run_knowledge_refresh() -> dict:
    from aura_core.learning.jobs import run_knowledge_refresh

    container = await _ensure_worker_container()
    return await run_knowledge_refresh(
        container.refresh_pipeline,
        enabled=container.settings.learning.refresh_enabled,
    )


async def _run_memory_consolidate() -> dict:
    from aura_core.learning.jobs import run_memory_consolidate

    container = await _ensure_worker_container()
    owners = await _memory_owner_ids(container)
    return await run_memory_consolidate(
        container.memory,
        owners,
        enabled=container.settings.memory.consolidation_enabled,
    )


@celery_app.task(name="tasks.knowledge_refresh_task", queue="learning")
def knowledge_refresh_task() -> dict:
    """02:00 UTC knowledge refresh (ADR-008). Empty registry is a successful no-op."""
    logger.info("Celery task: Running knowledge refresh...")
    try:
        return _run_async(_run_knowledge_refresh())
    except Exception as e:
        logger.error("Knowledge refresh task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


async def _run_osv_sync() -> dict:
    from aura_core.adapters.osv_feed import HttpOsvFeed
    from aura_core.learning.osv_sync import run_osv_sync

    container = await _ensure_worker_container()
    cfg = container.settings.advisories
    if not cfg.sync_enabled:
        return {"status": "skipped", "reason": "osv_sync_disabled"}
    feed = HttpOsvFeed(archive_max_bytes=cfg.archive_max_mb * 1024 * 1024)
    return await run_osv_sync(
        container.advisory_store, feed, ecosystems=cfg.ecosystems, include_malware=cfg.include_malware)


@celery_app.task(name="tasks.osv_sync_task", queue="learning")
def osv_sync_task() -> dict:
    """Copy the public OSV advisories into the local store (off unless AURA_OSV_SYNC_ENABLED)."""
    logger.info("Celery task: syncing vulnerability advisories...")
    try:
        return _run_async(_run_osv_sync())
    except Exception as e:
        logger.error("OSV sync task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


async def _run_model_monitor() -> dict:
    from aura_core.learning.model_monitor import run_model_monitor

    container = await _ensure_worker_container()
    cfg = container.settings.learning
    if not cfg.model_monitor_enabled:
        return {"status": "skipped", "reason": "model_monitor_disabled"}
    report = await run_model_monitor(
        container.telemetry_sink, container.cache_backend,
        window_hours=cfg.model_monitor_window_hours, min_turns=cfg.model_monitor_min_turns)
    return {"status": "success", "observations": report["observations"], "drift": len(report["drift"]),
            "models": report["models_observed"]}


@celery_app.task(name="tasks.model_monitor_task", queue="learning")
def model_monitor_task() -> dict:
    """Hourly production-inference monitoring (off unless AURA_MODEL_MONITOR_ENABLED)."""
    logger.info("Celery task: monitoring production inference...")
    try:
        return _run_async(_run_model_monitor())
    except Exception as e:
        logger.error("Model monitor task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.memory_consolidate_task", queue="learning")
def memory_consolidate_task() -> dict:
    """Daily memory consolidation at 02:30 UTC, after refresh."""
    logger.info("Celery task: Consolidating memories...")
    try:
        return _run_async(_run_memory_consolidate())
    except Exception as e:
        logger.error("Memory consolidate task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


async def _run_outbox_drain() -> dict:
    from aura_core.learning.jobs import run_outbox_drain
    from aura_core.triggers import decode_durable_event

    from aura_core.learning.jobs import run_outbox_drain_exclusive
    from celery_app import TASK_TIME_LIMIT_S

    container = await _ensure_worker_container()

    async def drain() -> dict:
        return await run_outbox_drain(
            container.event_outbox, decode_durable_event,
            lambda event: container.triggers.handle(event, context=container.trigger_context),
        )

    # One drain at a time across every pool process. The lock outlives the hard time limit, so a
    # killed run frees it by expiry (run_outbox_drain_exclusive's docstring).
    return await run_outbox_drain_exclusive(
        container.cache_backend, drain,
        owner=f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex}",
        ttl_s=TASK_TIME_LIMIT_S + 30,
    )


@celery_app.task(name="tasks.drain_event_outbox_task", queue="realtime")
def drain_event_outbox_task() -> dict:
    """Phase E1: deliver durable events (Phase E2's triggers) that a live handler failure, or a
    crash between publish and dispatch, must not lose. Runs frequently (see celery_app.py's beat
    schedule) since delivery latency here is this trigger's whole user-visible lag."""
    logger.info("Celery task: Draining event outbox...")
    try:
        return _run_async(_run_outbox_drain())
    except Exception as e:
        logger.error("Outbox drain task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}

async def _run_workspace_reap() -> dict:
    container = await _ensure_worker_container()
    manager = getattr(container, "workspace_manager", None)
    if manager is None:
        # No sandbox runner on this deployment, so there is nothing to reap. Not an error: the
        # beat entry is unconditional, and a deployment with the engineer agent switched off
        # should not log a failure every half hour because of it.
        return {"status": "skipped", "reason": "workspaces_not_enabled"}
    summary = await manager.reap(run_sink=container.engineer_runs)
    return {"status": "ok", **summary}


@celery_app.task(name="tasks.reap_agent_workspaces_task", queue="realtime")
def reap_agent_workspaces_task() -> dict:
    """Pause idle engineer-agent workspaces, delete expired ones, and reconcile drift.

    The only thing bounding this feature's disk and memory over time. A workspace is deleted
    after AURA_SANDBOX_WORKSPACE_TTL_HOURS (72 by default) with no activity, measured from its
    last use rather than its creation, so an actively used workspace is never reaped out from
    under someone mid-task.

    Runs on `realtime` rather than a heavier queue because it is short and mostly Docker API
    calls, and it must not queue behind an ingestion job -- a reaper that runs late is a reaper
    that lets a disk fill.
    """
    logger.info("Celery task: Reaping agent workspaces...")
    try:
        return _run_async(_run_workspace_reap())
    except Exception as e:
        logger.error("Workspace reap task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


async def _run_idempotency_purge() -> dict:
    container = await _ensure_worker_container()
    store = getattr(container, "idempotency", None)
    if store is None:
        return {"status": "skipped", "reason": "idempotency_not_configured"}
    purged = await store.purge_expired(now=container.clock.now())
    return {"status": "ok", "purged": purged}


async def _run_retention_purge() -> dict:
    """Apply the audit, telemetry and agent-run retention (audit FSA-016, DATA-AG-01). ``0`` keeps."""
    from datetime import timedelta

    container = await _ensure_worker_container()
    now = container.clock.now()
    observability = container.settings.observability
    audit_purged = telemetry_purged = runs_purged = 0
    if observability.audit_retention_days > 0:
        audit_purged = await container.audit.purge_before(now - timedelta(days=observability.audit_retention_days))
    if observability.telemetry_retention_days > 0:
        telemetry_purged = await container.telemetry_sink.purge_before(
            now - timedelta(days=observability.telemetry_retention_days)
        )
    runs = getattr(container, "agent_runs", None)
    if runs is not None and observability.agent_run_retention_days > 0:
        runs_purged = await runs.purge_runs_before(now - timedelta(days=observability.agent_run_retention_days))
    return {"status": "ok", "audit_purged": audit_purged, "telemetry_purged": telemetry_purged,
            "runs_purged": runs_purged}


@celery_app.task(name="tasks.purge_audit_and_telemetry_task", queue="realtime")
def purge_audit_and_telemetry_task() -> dict:
    """Delete audit events and turn telemetry past their retention (audit FSA-016).

    Both tables hold personal data (actor email or subject and source IP; a user's conversation
    ids) and were kept forever. Retention is AURA_AUDIT_RETENTION_DAYS / AURA_TELEMETRY_RETENTION_DAYS.
    """
    logger.info("Celery task: Purging audit events and telemetry past retention...")
    try:
        return _run_async(_run_retention_purge())
    except Exception as e:
        logger.error("Retention purge task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.reconcile_vectors_task", queue="learning")
def reconcile_vectors_task() -> dict:
    """Compare memory and knowledge in Postgres with their Qdrant points and repair the drift (KAN-231),
    then read again the documents the knowledge graph is missing (``knowledge/graph_catch_up.py``).

    Sets ``aura_vector_drift_ratio`` (what the ``AuraVectorDrift`` alert reads). Where no beat runs
    (Railway today) use ``scripts/reconcile_vectors.py`` from a cron instead.
    """
    logger.info("Celery task: Reconciling memory and knowledge vectors with Postgres...")

    async def run() -> dict:
        container = await _ensure_worker_container()
        stores = await container.reconcile_vectors(repair=True)
        try:
            catch_up = container.knowledge.graph_catch_up()
            if catch_up is not None:
                stores["knowledge_graph"] = (await catch_up.run()).as_dict()
        except Exception as exc:  # noqa: BLE001 - reported like a store that raises; the vectors are done
            logger.error("Knowledge graph catch-up failed: %s", type(exc).__name__)
            stores["knowledge_graph"] = {"store": "knowledge_graph", "error": type(exc).__name__}
        return stores

    try:
        return {"status": "ok", "stores": _run_async(run())}
    except Exception as e:
        logger.error("Vector reconcile task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.purge_usage_windows_task", queue="realtime")
def purge_usage_windows_task() -> dict:
    """Delete hour usage counters older than two days and day counters older than 40 days (review
    of #588, 2026-12-21). Months and storage are kept: the usage page and the monthly ceiling read them."""
    logger.info("Celery task: Purging old hourly and daily usage counters...")

    async def run() -> dict:
        container = await _ensure_worker_container()
        plans = getattr(container, "plans", None)
        if plans is None:
            return {"status": "skipped", "reason": "no_plans"}
        return {"status": "ok", "deleted": await plans.purge_old_windows()}

    try:
        return _run_async(run())
    except Exception as e:
        logger.error("Usage window purge failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.purge_sync_tombstones_task", queue="realtime")
def purge_sync_tombstones_task() -> dict:
    """Delete sync tombstones older than ``AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS`` (KAN-230).

    The same function ``scripts/sync_tombstone_gc.py`` runs; it also moves the purge watermark that
    tells a long-offline device to resync. Without a beat (Railway today) run the script from a cron.
    """
    logger.info("Celery task: Purging old sync tombstones...")

    async def run() -> dict:
        from infrastructure.db.base import get_session_factory, is_configured
        from services import sync_retention

        if not is_configured():
            return {"status": "skipped", "reason": "database_not_configured"}
        return await sync_retention.purge_tombstones(get_session_factory())

    try:
        return _run_async(run())
    except Exception as e:
        logger.error("Sync tombstone purge failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.purge_idempotency_keys_task", queue="realtime")
def purge_idempotency_keys_task() -> dict:
    """Delete `Idempotency-Key` records past their TTL (roadmap P1.4).

    Correctness does not depend on this: an expired record is already treated as absent by
    every claim. It only bounds the table's size -- each keyed request leaves one row, and a
    client that keys every write would otherwise grow it forever.
    """
    logger.info("Celery task: Purging expired idempotency keys...")
    try:
        return _run_async(_run_idempotency_purge())
    except Exception as e:
        logger.error("Idempotency purge task failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}


@celery_app.task(name="tasks.render_generated_file_task", queue="render")
def render_generated_file_task(request: dict) -> dict:
    """ADR-084: render one made file for the gateway (``AURA_GENERATED_MEDIA_RENDER_MODE=queue``).

    Plain JSON in and out; runs nothing from the content. Served by the ``aura-render`` worker
    (``-Q render -c 1``), so a large render never shares memory with the realtime queue."""

    async def run() -> dict:
        from aura_core.adapters.queued_renderer import render_request

        container = await _ensure_worker_container()
        return await render_request(container.inline_file_renderer(), request)

    try:
        return _run_async(run())
    except Exception as e:
        logger.error("Render task failed: %s", type(e).__name__)
        return {"error": type(e).__name__, "kind": "render_error"}


@celery_app.task(name="tasks.purge_expired_generated_files_task", queue="realtime")
def purge_expired_generated_files_task() -> dict:
    """ADR-084: delete made files whose plan keeps them for a limited time (Free: 30 days)."""
    logger.info("Celery task: Purging expired generated files...")

    async def run() -> dict:
        container = await _ensure_worker_container()
        batch = container.settings.generated_media.purge_batch
        # Batches until one comes back short (review of #590, 2026-12-21): one batch a day fell
        # behind once more than ``purge_batch`` files expired in a day. Bounded so one run cannot
        # hold the worker; what is left goes next time, and expired files already read as gone.
        deleted = 0
        for _ in range(50):
            done = await container.generated_documents.purge_expired(container.clock.now(), limit=batch)
            deleted += done
            if done < batch:
                break
        return {"status": "ok", "deleted": deleted}

    try:
        return _run_async(run())
    except Exception as e:
        logger.error("Generated file purge failed: %s", e, exc_info=True)
        return {"status": "error", "error": type(e).__name__}
