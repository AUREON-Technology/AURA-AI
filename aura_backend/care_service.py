"""The system care runner (ADR-093, docs/plans/system-care_plan.md): ``python care_service.py``.

A service of its own, started from the gateway's image, so a long look never takes room from people's chats and a
gateway that is down is still looked at. It builds what it needs and no more: a small database pool, its sources
and the words of this code. It never builds the container, so it has no model, no tool and no user session.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path

from infrastructure.secret_hydration import hydrate_secrets_from_files

logger = logging.getLogger("aura.care")


def build_runner(settings, pool=None):  # noqa: ANN001, ANN201 -- an entry point; the types are in aura_core
    from aura_core.adapters.care_sources import (
        GitHubChecks, GitHubTree, HealthProbe, RailwayLogs, RailwayRequests,
    )
    from aura_core.adapters.postgres_care_store import PostgresCareStore
    from aura_core.adapters.runtime import SystemClock
    from aura_core.care.runner import CareRunner
    from aura_core.care.words import code_vocabulary

    care = settings.care
    probe = HealthProbe(care.gateway_url) if care.gateway_url else None
    sources = []
    if care.railway_token:
        sources += [RailwayLogs(care.railway_token), RailwayRequests(care.railway_token)]
    if care.github_repo:
        sources.append(GitHubChecks(care.github_repo))
    if probe is not None:
        sources.append(probe)
    return CareRunner(
        PostgresCareStore(settings.infrastructure.database_url, pool=pool), sources,
        code_vocabulary(Path(__file__).resolve().parent / "aura_core"), SystemClock(), probe=probe,
        tree=GitHubTree(care.github_repo) if care.github_repo else None, commit=settings.release.git_sha or "",
    )


async def main() -> int:
    hydrate_secrets_from_files()
    from aura_core.config.settings import AuraSettings
    from aura_core.observability.logging import configure_logging

    settings = AuraSettings.from_env()
    configure_logging(level=settings.observability.log_level, fmt="json", service="aura-care")
    logging.captureWarnings(True)
    problems = settings.care.problems()
    if not settings.care.enabled:
        problems.append("AURA_CARE_ENABLED is not true")
    if settings.infrastructure.document_backend != "postgres":
        problems.append("system care needs Postgres")
    if problems:
        logger.error("system care did not start", extra={"problems": problems})
        return 2
    runner = build_runner(settings)
    turning = asyncio.create_task(runner.run(), name="care-runner")
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        loop.add_signal_handler(getattr(signal, name), turning.cancel)
    logger.info("system care is running")
    try:
        await turning
    except asyncio.CancelledError:
        logger.info("system care stopped")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
