"""Postgres implementation of the ``TelemetrySink`` port (Phase G1).

Before this phase, ``KernelDependencies.telemetry_sink`` was wired nowhere: every turn built a
complete :class:`~aura_core.domain.telemetry.TurnTelemetry` record and nothing kept it past the
request that produced it, beyond a Prometheus counter or two. The roadmap's own scorecard could
therefore never be more than hand-maintained numbers -- "a live dashboard fed by real evaluation
runs and ``TurnTelemetry``" needs something to feed *from*. This is that something: a real,
queryable history, in its own aura_core-owned table (``CREATE TABLE IF NOT EXISTS``, the same
self-managed-schema pattern as ``postgres_audit.py`` and ``postgres_outbox.py``).

Flat columns carry what the scorecard aggregates over; ``payload`` keeps the full
``TurnTelemetry.as_dict()`` for anything this file's own aggregation queries do not anticipate.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from ..domain.errors import DependencyUnavailableError
from ..domain.telemetry import TurnTelemetry, usage_view_from
from .postgres_store import PostgresPool

logger = logging.getLogger(__name__)

__all__ = ["PostgresTelemetrySink"]


def _unavailable(message: str, **details: Any) -> DependencyUnavailableError:
    return DependencyUnavailableError(message, dependency="postgres", details=details or None)


class PostgresTelemetrySink:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def record_turn(self, telemetry: TurnTelemetry) -> None:
        pool = await self._pool._get_pool()
        payload = telemetry.as_dict()
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO aura_turn_telemetry (
                        turn_id, correlation_id, started_at, route, agent, outcome, error_kind,
                        provider, model, total_ms, prompt_tokens, completion_tokens, cost_usd,
                        degraded, cache_hit, tool_calls, tool_failures, groundedness, payload,
                        owner_ref
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19::jsonb,$20)
                    ON CONFLICT (turn_id) DO NOTHING
                    """,
                    telemetry.turn_id.value, telemetry.correlation_id.value, telemetry.started_at,
                    telemetry.route, telemetry.agent, str(telemetry.outcome), telemetry.error_kind,
                    telemetry.provider, telemetry.model, telemetry.total_ms,
                    telemetry.prompt_tokens, telemetry.completion_tokens, telemetry.cost_usd,
                    telemetry.degraded, telemetry.cache.hit,
                    len(telemetry.tools), sum(1 for t in telemetry.tools if not t.ok),
                    telemetry.groundedness, json.dumps(payload),
                    telemetry.owner_ref,
                )
        except Exception as exc:
            # Telemetry must never fail the turn it describes -- log and move on, the same
            # reasoning InMemoryEventBus uses for a handler exception.
            logger.warning("could not record turn telemetry: %s", exc)

    async def purge_before(self, cutoff: datetime) -> int:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute("DELETE FROM aura_turn_telemetry WHERE started_at < $1", cutoff)
        except Exception as exc:
            raise _unavailable(f"could not purge turn telemetry: {exc}") from exc
        # asyncpg reports the command tag ("DELETE 3"); the count is its last word.
        return int(str(status).rsplit(" ", 1)[-1] or 0)

    async def purge_sessions(self, session_ids: Any) -> int:
        doomed = [str(s) for s in session_ids]
        if not doomed:
            return 0
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute(
                    "DELETE FROM aura_turn_telemetry WHERE payload->>'session_id' = ANY($1::text[])", doomed
                )
        except Exception as exc:
            raise _unavailable(f"could not purge turn telemetry: {exc}") from exc
        # asyncpg reports the command tag ("DELETE 3"); the count is its last word.
        return int(str(status).rsplit(" ", 1)[-1] or 0)

    async def get_turn_usage(self, turn_id: str, owner_ref: str) -> dict[str, Any] | None:
        """The owner-facing usage view of one turn, or ``None`` (unknown, not yours, or recorded
        without an owner -- indistinguishable on purpose). ``owner_ref`` is compared in SQL with
        ``=``: it is a keyed 128-bit digest, not a secret to guess one character at a time."""
        if not owner_ref:
            return None
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT started_at, payload
                    FROM aura_turn_telemetry
                    WHERE turn_id = $1 AND owner_ref = $2
                    """,
                    turn_id, owner_ref,
                )
        except Exception as exc:
            raise _unavailable(f"could not read turn usage: {exc}") from exc
        if row is None:
            return None
        payload = row["payload"]
        record = json.loads(payload) if isinstance(payload, str) else dict(payload)
        return usage_view_from(record, started_at=row["started_at"])

    async def usage_by_day(self, owner_ref: str, *, since: datetime, until: datetime) -> list[dict[str, Any]]:
        """One owner's tokens and cost per UTC day. ``owner_ref`` is compared with ``=`` like
        ``get_turn_usage``. Token sums are ``bigint`` and cost a ``DOUBLE PRECISION`` sum, so both
        arrive as plain numbers; they are coerced here only so the result is JSON-ready whatever the
        driver returns for an aggregate."""
        if not owner_ref:
            return []
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT (started_at AT TIME ZONE 'UTC')::date AS day,
                           count(*) AS turns,
                           COALESCE(sum(prompt_tokens), 0) AS prompt_tokens,
                           COALESCE(sum(completion_tokens), 0) AS completion_tokens,
                           COALESCE(sum(cost_usd), 0) AS cost_usd,
                           count(*) FILTER (WHERE (payload::jsonb -> 'tokens' ->> 'estimated') = 'true') AS estimated_turns
                    FROM aura_turn_telemetry
                    WHERE owner_ref = $1 AND started_at >= $2 AND started_at < $3
                    GROUP BY 1 ORDER BY 1 DESC
                    """,
                    owner_ref, since, until,
                )
        except Exception as exc:
            raise _unavailable(f"could not total token usage: {exc}") from exc
        return [
            {
                "day": r["day"].isoformat(), "turns": int(r["turns"]), "prompt_tokens": int(r["prompt_tokens"]),
                "completion_tokens": int(r["completion_tokens"]), "cost_usd": float(r["cost_usd"]),
                "estimated_turns": int(r["estimated_turns"]),
            }
            for r in rows
        ]

    async def purge_owner(self, owner_ref: str) -> int:
        if not owner_ref:
            return 0
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute("DELETE FROM aura_turn_telemetry WHERE owner_ref = $1", owner_ref)
        except Exception as exc:
            raise _unavailable(f"could not purge turn telemetry: {exc}") from exc
        return int(str(status).rsplit(" ", 1)[-1] or 0)

    async def recent_summary_by_model(self, *, since: datetime, min_turns: int = 1) -> dict[str, dict[str, Any]]:
        """:meth:`recent_summary`'s figures per ``model`` (models with fewer than ``min_turns`` turns left out)."""
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT
                        model,
                        count(*) AS turns,
                        avg(CASE WHEN outcome != 'success' THEN 1.0 ELSE 0.0 END) AS error_rate,
                        avg(CASE WHEN degraded THEN 1.0 ELSE 0.0 END) AS degraded_rate,
                        avg(CASE WHEN outcome = 'blocked' THEN 1.0 ELSE 0.0 END) AS refusal_rate,
                        avg(CASE WHEN cache_hit THEN 1.0 ELSE 0.0 END) AS cache_hit_rate,
                        percentile_cont(0.5) WITHIN GROUP (ORDER BY total_ms) AS p50_latency_ms,
                        percentile_cont(0.95) WITHIN GROUP (ORDER BY total_ms) AS p95_latency_ms,
                        avg(prompt_tokens) AS avg_prompt_tokens,
                        avg(completion_tokens) AS avg_completion_tokens,
                        avg(cost_usd) AS avg_cost_usd,
                        sum(tool_calls) AS tool_calls,
                        sum(tool_failures) AS tool_failures,
                        avg(groundedness) AS avg_groundedness
                    FROM aura_turn_telemetry
                    WHERE started_at >= $1 AND model IS NOT NULL AND model != ''
                    GROUP BY model
                    HAVING count(*) >= $2
                    """,
                    since, max(1, int(min_turns)),
                )
        except Exception as exc:
            raise _unavailable(f"could not summarise turn telemetry by model: {exc}") from exc
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            calls, failures = row["tool_calls"] or 0, row["tool_failures"] or 0
            out[str(row["model"])] = {
                "turns": row["turns"] or 0, "since": since.astimezone(timezone.utc).isoformat(),
                "error_rate": _r(row["error_rate"]), "degraded_rate": _r(row["degraded_rate"]),
                "refusal_rate": _r(row["refusal_rate"]),
                "cache_hit_rate": _r(row["cache_hit_rate"]), "p50_latency_ms": _r(row["p50_latency_ms"]),
                "p95_latency_ms": _r(row["p95_latency_ms"]), "avg_prompt_tokens": _r(row["avg_prompt_tokens"]),
                "avg_completion_tokens": _r(row["avg_completion_tokens"]),
                "avg_cost_usd": _r(row["avg_cost_usd"], digits=6),
                "tool_success_rate": round(1 - failures / calls, 4) if calls else None,
                "avg_groundedness": _r(row["avg_groundedness"]),
            }
        return out

    async def recent_summary(self, *, since: datetime) -> dict[str, Any]:
        """Real aggregate numbers over every turn recorded since ``since`` -- the query the
        scorecard endpoint reads from, not a hand-maintained figure."""
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT
                        count(*) AS turns,
                        avg(CASE WHEN outcome != 'success' THEN 1.0 ELSE 0.0 END) AS error_rate,
                        avg(CASE WHEN degraded THEN 1.0 ELSE 0.0 END) AS degraded_rate,
                        avg(CASE WHEN cache_hit THEN 1.0 ELSE 0.0 END) AS cache_hit_rate,
                        percentile_cont(0.5) WITHIN GROUP (ORDER BY total_ms) AS p50_latency_ms,
                        percentile_cont(0.95) WITHIN GROUP (ORDER BY total_ms) AS p95_latency_ms,
                        avg(prompt_tokens) AS avg_prompt_tokens,
                        avg(completion_tokens) AS avg_completion_tokens,
                        avg(cost_usd) AS avg_cost_usd,
                        sum(tool_calls) AS tool_calls,
                        sum(tool_failures) AS tool_failures,
                        avg(groundedness) AS avg_groundedness
                    FROM aura_turn_telemetry
                    WHERE started_at >= $1
                    """,
                    since,
                )
        except Exception as exc:
            raise _unavailable(f"could not summarise turn telemetry: {exc}") from exc

        turns = row["turns"] or 0
        tool_calls = row["tool_calls"] or 0
        tool_failures = row["tool_failures"] or 0
        return {
            "turns": turns,
            "since": since.astimezone(timezone.utc).isoformat(),
            "error_rate": _r(row["error_rate"]),
            "degraded_rate": _r(row["degraded_rate"]),
            "cache_hit_rate": _r(row["cache_hit_rate"]),
            "p50_latency_ms": _r(row["p50_latency_ms"]),
            "p95_latency_ms": _r(row["p95_latency_ms"]),
            "avg_prompt_tokens": _r(row["avg_prompt_tokens"]),
            "avg_completion_tokens": _r(row["avg_completion_tokens"]),
            "avg_cost_usd": _r(row["avg_cost_usd"], digits=6),
            "tool_success_rate": (
                round(1 - tool_failures / tool_calls, 4) if tool_calls else None
            ),
            "avg_groundedness": _r(row["avg_groundedness"]),
        }


def _r(value: Any, *, digits: int = 2) -> float | None:
    """``avg``/``percentile_cont`` come back from asyncpg as ``Decimal``, not ``float`` -- cast
    before rounding so the response is plain-JSON-serialisable (``json.dumps`` cannot encode a
    ``Decimal`` on its own) and shaped identically to :class:`InMemoryTelemetrySink`'s output."""
    return round(float(value), digits) if value is not None else None
