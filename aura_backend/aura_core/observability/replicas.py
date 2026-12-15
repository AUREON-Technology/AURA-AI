"""Detect a second gateway replica (ADR-075).

The gateway keeps state per process that is not shared across replicas: agent-task execution, LLM
admission, sub-tasks, several caps and the BM25 index (ADR-075 lists them). Until that state moves
to Redis or Postgres, the service must run one replica. A replica count is a dashboard setting, so
this makes a second replica *visible* rather than silently multiplying every cap.

Each replica holds a lease in the shared cache under its own id, refreshed whenever readiness or a
scrape runs. A replica that finds another's live lease reports ``single: false``. It never refuses
to serve: a rolling deploy runs two replicas for a minute or two, and refusing would make every
deploy an outage. The alert (``AuraGatewayMultipleReplicas``) waits longer than any deploy overlap.

Stdlib and ports only, like every observability module.
"""

from __future__ import annotations

import json
from typing import Any

from ..ports.storage import Cache

__all__ = ["LEASE_TTL_S", "REPLICA_LEASE_KEY", "check_single_replica"]

REPLICA_LEASE_KEY = "gateway:replica:lease"

#: Three scrape intervals at Grafana Cloud's 60 s: a holder that is scraped keeps its lease; one that
#: stopped (the old side of a deploy) lets go within three minutes.
LEASE_TTL_S = 180


def _decode(raw: bytes | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("replica"), str) else None


async def check_single_replica(cache: Cache, *, replica: str, now: float) -> dict[str, Any]:
    """Take or refresh this replica's lease, and say whether another replica holds it.

    Every uvicorn worker of one replica shares its id, so they refresh one lease together. Raises
    what the cache raises (``compare_and_set`` does on a backend failure); callers report that.
    """
    mine = json.dumps({"replica": replica, "at": now}).encode()
    current = await cache.get(REPLICA_LEASE_KEY)
    holder = _decode(current)
    if holder is None and current is None:
        if await cache.compare_and_set(REPLICA_LEASE_KEY, None, mine, ttl_s=LEASE_TTL_S):
            return {"single": True, "replica": replica}
        current = await cache.get(REPLICA_LEASE_KEY)  # another process took it first
        holder = _decode(current)
    if holder is None:
        # Unreadable or vanished between two reads: nothing shows another replica.
        return {"single": True, "replica": replica}
    if holder["replica"] == replica:
        # Losing this race only means another worker of this replica refreshed first.
        await cache.compare_and_set(REPLICA_LEASE_KEY, current, mine, ttl_s=LEASE_TTL_S)
        return {"single": True, "replica": replica}
    at = holder.get("at")
    return {
        "single": False,
        "replica": replica,
        "other": holder["replica"],
        "other_age_s": (now - float(at)) if isinstance(at, (int, float)) else None,
    }
