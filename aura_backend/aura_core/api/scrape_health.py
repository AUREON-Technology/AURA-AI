"""Dependency health read at scrape time, so alerts see it without anyone calling readiness.

Nothing here gates ``/health/ready``: a scrape only reports. Every read is bounded, because a
scrape has to answer exactly when something is down.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable, Mapping

__all__ = [
    "DATASTORE_TIMEOUT_S", "PROBE_WAIT_S", "PROVIDER_HEALTH_KEY", "datastore_pings",
    "refresh_datastore_gauges", "refresh_provider_gauges",
]

DATASTORE_TIMEOUT_S = 2.0
PROVIDER_HEALTH_KEY = "aura:metrics:provider-health:v1"
#: How long one scrape waits for a probe. A slower probe still finishes and is exported next time.
PROBE_WAIT_S = 5.0
_CACHE_TIMEOUT_S = 2.0
_SCRAPE_SLACK_S = 10.0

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


# -- model providers ----------------------------------------------------------------------


def _interval(container: Any) -> float:
    return float(container.settings.observability.metrics_provider_probe_interval_s)


async def _shared_state(container: Any) -> dict[str, Any] | None:
    try:
        raw = await asyncio.wait_for(container.cache_backend.get(PROVIDER_HEALTH_KEY), _CACHE_TIMEOUT_S)
        state = json.loads(raw) if raw else None
        return state if isinstance(state, dict) and "at" in state else None
    except Exception:
        logger.debug("shared provider health could not be read", exc_info=True)
        return None


async def _probe(container: Any) -> dict[str, Any]:
    # Stamped at the start: stamped at the end, a probe interval equal to the scrape interval
    # would find the state a probe-duration too young and probe only every other scrape.
    started = time.time()
    report = await container.router.health()
    state = {"at": started, "providers": {name: bool(s["healthy"]) for name, s in report.items()}}
    # Kept in this process too, so a dead cache cannot turn every scrape into a probe.
    container._provider_health = state
    try:
        await asyncio.wait_for(
            container.cache_backend.set(
                PROVIDER_HEALTH_KEY, json.dumps(state).encode("utf-8"),
                ttl_s=int(max(_interval(container) * 10, 600)),
            ),
            _CACHE_TIMEOUT_S,
        )
    except Exception:
        logger.debug("provider health could not be shared", exc_info=True)
    return state


async def refresh_provider_gauges(container: Any) -> None:
    """Export provider health no older than the probe interval, probing when nothing recent exists."""
    interval = _interval(container)
    if interval <= 0:
        return
    known = [s for s in (await _shared_state(container), getattr(container, "_provider_health", None)) if s]
    newest = max(known, key=lambda s: s["at"], default=None)
    # Due slightly early, so a scrape that arrives a fraction before the interval still probes.
    due_after = interval - min(_SCRAPE_SLACK_S, interval * 0.2)
    if newest is None or time.time() - newest["at"] >= due_after:
        task = getattr(container, "_provider_probe", None)
        if task is None or task.done():
            task = container._provider_probe = asyncio.create_task(_probe(container))
        try:
            newest = await asyncio.wait_for(asyncio.shield(task), PROBE_WAIT_S)
        except Exception:
            logger.debug("provider probe did not finish within the scrape", exc_info=True)
    # Only providers this gateway has: the shared state outlives a deploy, and a series exported
    # for a removed provider would stay until restart -- alerting forever, or hiding an outage.
    current = set(container.router.provider_names)
    for name, ok in (newest or {}).get("providers", {}).items():
        if name in current:
            container.metrics.dependency_up.labels(dependency=f"provider:{name}").set(1 if ok else 0)
