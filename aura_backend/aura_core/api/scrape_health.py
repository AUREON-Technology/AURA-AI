"""Dependency health read at scrape time, so alerts see it without anyone calling readiness.

Nothing here gates ``/health/ready``: a scrape only reports. Every read is bounded, because a
scrape has to answer exactly when something is down.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Mapping

__all__ = ["DATASTORE_TIMEOUT_S", "datastore_pings", "refresh_datastore_gauges"]

DATASTORE_TIMEOUT_S = 2.0

logger = logging.getLogger(__name__)

Ping = Callable[[], Awaitable[bool]]


def datastore_pings(container: Any) -> Mapping[str, Ping]:
    """The datastores this deployment actually uses. An in-memory adapter is not a dependency."""
    infra = container.settings.infrastructure
    pings: dict[str, Ping] = {}
    pool = getattr(container, "_pg_pool", None)
    if pool is not None:
        pings["postgres"] = pool.ping
    if infra.cache_backend == "redis":
        pings["redis"] = container.cache_backend.ping
    if infra.vector_backend == "qdrant":
        pings["qdrant"] = container.vectors.ping
    return pings


async def _reachable(ping: Ping) -> bool:
    try:
        return bool(await asyncio.wait_for(ping(), timeout=DATASTORE_TIMEOUT_S))
    except Exception:
        logger.debug("datastore ping failed", exc_info=True)
        return False


async def refresh_datastore_gauges(container: Any) -> None:
    pings = datastore_pings(container)
    results = await asyncio.gather(*(_reachable(ping) for ping in pings.values()))
    for name, ok in zip(pings, results):
        container.metrics.dependency_up.labels(dependency=name).set(1 if ok else 0)
