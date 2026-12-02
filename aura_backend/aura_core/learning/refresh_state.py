"""What the last knowledge refresh did, left where the gateway can read it.

The nightly refresh runs in a Celery worker, which Grafana does not scrape, so a gauge the worker
set would never be exported. The worker leaves the result in the shared cache and the gateway
turns it into gauges at scrape time, as it does for the model monitor.
"""

from __future__ import annotations

import json
import logging
from typing import Any

__all__ = ["REFRESH_STATE_KEY", "last_state", "record_attempt", "record_result"]

REFRESH_STATE_KEY = "aura:refresh:state:v1"
_TTL_S = 30 * 24 * 3600

logger = logging.getLogger(__name__)


async def last_state(cache: Any) -> dict[str, Any] | None:
    raw = await cache.get(REFRESH_STATE_KEY)
    try:
        state = json.loads(raw) if raw else None
    except ValueError:
        return None
    return state if isinstance(state, dict) else None


async def _write(cache: Any, state: dict[str, Any]) -> None:
    await cache.set(REFRESH_STATE_KEY, json.dumps(state).encode("utf-8"), ttl_s=_TTL_S)


async def record_attempt(cache: Any, *, at: float) -> None:
    """A run has started. A cache failure is logged and never fails the run."""
    try:
        state = await last_state(cache) or {"last_success": 0.0, "held": 0}
        state["last_attempt"] = at
        await _write(cache, state)
    except Exception:
        logger.warning("could not record a knowledge refresh attempt", exc_info=True)


async def record_result(cache: Any, *, at: float, succeeded: bool, held: int) -> None:
    """A run has ended. A failed run keeps the earlier success time."""
    try:
        state = await last_state(cache) or {"last_attempt": at, "last_success": 0.0}
        if succeeded:
            state["last_success"] = at
        state["held"] = held
        await _write(cache, state)
    except Exception:
        logger.warning("could not record a knowledge refresh result", exc_info=True)
