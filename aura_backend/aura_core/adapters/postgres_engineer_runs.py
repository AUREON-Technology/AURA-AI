"""Postgres implementation of the ``EngineerRunStore`` port, and of the ``AgentRunStore``
extension that generalises it to every persona's run (GAP-024).

Its own table, sharing only the connection pool -- the same pattern
``postgres_personal_os.py`` uses. See ``aura_core/domain/engineering.py`` for why this is a
plaintext, server-owned table rather than an extension of the client-encrypted synced tables.

Deliberately its own table (``aura_engineer_runs``), not a row in the v2 ``SYNCABLE_MODELS``
schema (``infrastructure/db/models.py``): those tables key ``user_id`` to the v2 relational
``users.id`` UUID, while every ``aura_core`` domain object (this one included) is keyed by the
`UserId` value object's string form (the auth-subject claim) -- the same reason
``PersonalOsRecord`` isn't in ``SYNCABLE_MODELS`` either. The client reads this data through a
dedicated endpoint (``GET /api/v3/engineering/runs``) instead.

Agent runs (``aura_agent_runs``) and their steps (``aura_agent_steps``) live beside it in the same
adapter, on the same pool. Alembic owns all three tables (``0008_agent_runs`` and the ``0016``
baseline); the adapter issues no DDL (CB-20). Every read filters on ``user_id`` in SQL, not after
the fetch.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from ..domain.agent_runs import AgentBudget, AgentRun, AgentStep
from ..domain.engineering import EngineerRun, EngineerRunMeta
from ..domain.errors import DependencyUnavailableError
from ..domain.identifiers import AgentRunId, AgentStepId, EngineerRunId, UserId
from .postgres_store import PostgresPool

logger = logging.getLogger(__name__)

__all__ = ["PostgresEngineerRunStore", "PostgresAgentRunStore"]


def _json(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, str):
        return dict(json.loads(value))
    return dict(value)


def _json_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(json.loads(value) if isinstance(value, str) else value)


def _unavailable(message: str, **details: Any) -> DependencyUnavailableError:
    return DependencyUnavailableError(message, dependency="postgres", details=details or None)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class PostgresEngineerRunStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    @staticmethod
    def _run(row: Mapping[str, Any]) -> EngineerRun:
        return EngineerRun(
            id=EngineerRunId(row["id"]),
            user_id=UserId(row["user_id"]),
            turn_id=row["turn_id"],
            correlation_id=row["correlation_id"],
            persona=row["persona"],
            tool=row["tool"],
            call_id=row["call_id"],
            status=row["status"],
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
            pr_url=row["pr_url"],
            branch=row["branch"],
            commit_sha=row["commit_sha"],
            sandbox_transcript=row["sandbox_transcript"],
            path=row["path"],
            added=row["added"],
            removed=row["removed"],
            diff=row["diff"],
            blocks=tuple(_json_list(row["blocks"])),
        )

    async def get_for_user(self, user_id: UserId, run_id: str) -> EngineerRun | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM aura_engineer_runs WHERE user_id = $1 AND id = $2", user_id.value, run_id,
                )
        except Exception as exc:
            raise _unavailable(f"could not read engineer run: {exc}") from exc
        return self._run(row) if row is not None else None

    async def delete_for_user(self, user_id: UserId) -> int:
        pool = await self._pool._get_pool()
        removed = 0
        try:
            async with pool.acquire() as conn, conn.transaction():
                # Steps cascade from their run; they are counted by the run delete.
                for table in ("aura_agent_runs", "aura_engineer_runs"):
                    tag = str(await conn.execute(f"DELETE FROM {table} WHERE user_id = $1", user_id.value))  # noqa: S608 - fixed names
                    removed += int(tag.rsplit(" ", 1)[-1])
        except Exception as exc:
            raise _unavailable(f"could not erase agent runs: {exc}") from exc
        return removed

    async def purge_runs_before(self, cutoff: datetime) -> int:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                # Steps cascade from their run (revision 0008).
                tag = str(await conn.execute("DELETE FROM aura_agent_runs WHERE created_at < $1", cutoff))
        except Exception as exc:
            raise _unavailable(f"could not purge agent runs: {exc}") from exc
        return int(tag.rsplit(" ", 1)[-1])

    async def record(self, run: EngineerRun) -> None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO aura_engineer_runs
                        (id, user_id, turn_id, correlation_id, persona, tool, call_id, status,
                         pr_url, branch, commit_sha, sandbox_transcript, created_at, updated_at,
                         path, added, removed, diff, blocks)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
                            $15, $16, $17, $18, $19::jsonb)
                    ON CONFLICT (id) DO UPDATE SET
                        status = EXCLUDED.status, pr_url = EXCLUDED.pr_url,
                        branch = EXCLUDED.branch, commit_sha = EXCLUDED.commit_sha,
                        sandbox_transcript = EXCLUDED.sandbox_transcript,
                        path = EXCLUDED.path, added = EXCLUDED.added, removed = EXCLUDED.removed,
                        diff = EXCLUDED.diff, blocks = EXCLUDED.blocks,
                        updated_at = EXCLUDED.updated_at
                    """,
                    run.id.value, run.user_id.value, run.turn_id, run.correlation_id,
                    run.persona, run.tool, run.call_id, run.status,
                    run.pr_url, run.branch, run.commit_sha, run.sandbox_transcript,
                    run.created_at, run.updated_at,
                    run.path, run.added, run.removed, run.diff, json.dumps([dict(b) for b in run.blocks]),
                )
        except Exception as exc:
            raise _unavailable(f"could not write engineer run: {exc}") from exc

    async def record_many(self, runs: Sequence[EngineerRun]) -> None:
        if not runs:
            return
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.executemany(
                        """
                        INSERT INTO aura_engineer_runs
                            (id, user_id, turn_id, correlation_id, persona, tool, call_id, status,
                             pr_url, branch, commit_sha, sandbox_transcript, created_at,
                             updated_at, path, added, removed, diff, blocks)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
                                $15, $16, $17, $18, $19::jsonb)
                        ON CONFLICT (id) DO UPDATE SET
                            status = EXCLUDED.status, pr_url = EXCLUDED.pr_url,
                            branch = EXCLUDED.branch, commit_sha = EXCLUDED.commit_sha,
                            sandbox_transcript = EXCLUDED.sandbox_transcript,
                            path = EXCLUDED.path, added = EXCLUDED.added, removed = EXCLUDED.removed,
                            diff = EXCLUDED.diff, blocks = EXCLUDED.blocks,
                            updated_at = EXCLUDED.updated_at
                        """,
                        [
                            (
                                r.id.value, r.user_id.value, r.turn_id, r.correlation_id,
                                r.persona, r.tool, r.call_id, r.status, r.pr_url, r.branch,
                                r.commit_sha, r.sandbox_transcript, r.created_at, r.updated_at,
                                r.path, r.added, r.removed, r.diff,
                                json.dumps([dict(b) for b in r.blocks]),
                            )
                            for r in runs
                        ],
                    )
        except Exception as exc:
            raise _unavailable(f"could not write engineer runs: {exc}") from exc

    async def list_for_user(
        self, user_id: UserId, *, since: datetime | None = None, limit: int = 200,
    ) -> Sequence[EngineerRun]:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                if since is not None:
                    rows = await conn.fetch(
                        """
                        SELECT * FROM aura_engineer_runs
                        WHERE user_id = $1 AND created_at >= $2
                        ORDER BY created_at DESC LIMIT $3
                        """,
                        user_id.value, since, limit,
                    )
                else:
                    rows = await conn.fetch(
                        """
                        SELECT * FROM aura_engineer_runs
                        WHERE user_id = $1
                        ORDER BY created_at DESC LIMIT $2
                        """,
                        user_id.value, limit,
                    )
        except Exception as exc:
            raise _unavailable(f"could not list engineer runs: {exc}") from exc
        return [self._run(row) for row in rows]

    async def list_recent_across_users(
        self, *, since: datetime, limit: int = 200,
    ) -> Sequence[EngineerRunMeta]:
        """The operator view's read (ENG-A01). Selects the metadata columns only: the transcript,
        diff, path and output blocks never leave the database on this path."""
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT id, user_id, persona, tool, status, created_at
                    FROM aura_engineer_runs
                    WHERE created_at >= $1
                    ORDER BY created_at DESC, id DESC LIMIT $2
                    """,
                    since, max(0, int(limit)),
                )
        except Exception as exc:
            raise _unavailable(f"could not list engineer runs: {exc}") from exc
        return [
            EngineerRunMeta(
                id=EngineerRunId(str(row["id"])), user_id=UserId(str(row["user_id"])),
                persona=row["persona"], tool=row["tool"], status=row["status"],
                created_at=_utc(row["created_at"]),
            )
            for row in rows
        ]

    # -- agent runs (any persona, GAP-024) -------------------------------------------------

    @staticmethod
    def _agent_run(row: Mapping[str, Any]) -> AgentRun:
        budget = _json(row["budget"])
        return AgentRun(
            id=AgentRunId(row["id"]),
            user_id=UserId(row["user_id"]),
            agent_id=row["agent_id"],
            turn_id=row["turn_id"],
            correlation_id=row["correlation_id"],
            status=row["status"],
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
            goal_digest=row["goal_digest"],
            goal_chars=int(row["goal_chars"]),
            budget=AgentBudget(
                max_iterations=int(budget.get("max_iterations") or 0),
                token_budget=budget.get("token_budget"),
                time_budget_s=budget.get("time_budget_s"),
                tool_budget=budget.get("tool_budget"),
                risk_budget=budget.get("risk_budget"),
            ),
            iterations=int(row["iterations"]),
            replans=int(row["replans"]),
            replans_recovered=int(row["replans_recovered"]),
            tokens_used=int(row["tokens_used"]),
            tool_calls=int(row["tool_calls"]),
            tool_calls_ok=int(row["tool_calls_ok"]),
            risk_spent=int(row["risk_spent"]),
            # float(): a DOUBLE PRECISION column comes back as float already, but an aggregate
            # or a NUMERIC migration would hand back Decimal -- normalise at the boundary.
            elapsed_s=float(row["elapsed_s"]),
            unsafe_prevented=int(row["unsafe_prevented"]),
            plan_steps_total=int(row["plan_steps_total"]),
            plan_steps_succeeded=int(row["plan_steps_succeeded"]),
            retry_of=row["retry_of"],
            tainted_preapproved_calls=int(row["tainted_preapproved_calls"]),
            stop_reason=row["stop_reason"],
            exhausted_budget=row["exhausted_budget"],
            finished_at=_utc(row["finished_at"]),
        )

    @staticmethod
    def _agent_step(row: Mapping[str, Any]) -> AgentStep:
        return AgentStep(
            id=AgentStepId(row["id"]),
            run_id=AgentRunId(row["run_id"]),
            user_id=UserId(row["user_id"]),
            seq=int(row["seq"]),
            iteration=int(row["iteration"]),
            phase=row["phase"],
            kind=row["kind"],
            created_at=_utc(row["created_at"]),
            status=row["status"],
            tool=row["tool"],
            call_id=row["call_id"],
            error_kind=row["error_kind"],
            arguments_digest=row["arguments_digest"],
            risk_cost=int(row["risk_cost"]),
            detail=_json(row["detail"]),
        )

    async def save_run(self, run: AgentRun) -> None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                result = await conn.execute(
                    """
                    INSERT INTO aura_agent_runs
                        (id, user_id, agent_id, turn_id, correlation_id, status, goal_digest,
                         goal_chars, budget, iterations, replans, replans_recovered, tokens_used,
                         tool_calls, tool_calls_ok, risk_spent, elapsed_s, unsafe_prevented,
                         plan_steps_total, plan_steps_succeeded, stop_reason, exhausted_budget,
                         created_at, updated_at, finished_at, retry_of, tainted_preapproved_calls)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10, $11, $12, $13, $14,
                            $15, $16, $17, $18, $19, $20, $21, $22, $23, $24, $25, $26, $27)
                    ON CONFLICT (id) DO UPDATE SET
                        status = EXCLUDED.status, budget = EXCLUDED.budget,
                        iterations = EXCLUDED.iterations, replans = EXCLUDED.replans,
                        replans_recovered = EXCLUDED.replans_recovered,
                        tokens_used = EXCLUDED.tokens_used, tool_calls = EXCLUDED.tool_calls,
                        tool_calls_ok = EXCLUDED.tool_calls_ok, risk_spent = EXCLUDED.risk_spent,
                        elapsed_s = EXCLUDED.elapsed_s,
                        unsafe_prevented = EXCLUDED.unsafe_prevented,
                        plan_steps_total = EXCLUDED.plan_steps_total,
                        plan_steps_succeeded = EXCLUDED.plan_steps_succeeded,
                        stop_reason = EXCLUDED.stop_reason,
                        exhausted_budget = EXCLUDED.exhausted_budget,
                        updated_at = EXCLUDED.updated_at, finished_at = EXCLUDED.finished_at,
                        tainted_preapproved_calls = EXCLUDED.tainted_preapproved_calls
                    WHERE aura_agent_runs.user_id = EXCLUDED.user_id
                    """,
                    run.id.value, run.user_id.value, run.agent_id, run.turn_id,
                    run.correlation_id, run.status, run.goal_digest, run.goal_chars,
                    json.dumps(run.budget.as_dict()), run.iterations, run.replans,
                    run.replans_recovered, run.tokens_used, run.tool_calls, run.tool_calls_ok,
                    run.risk_spent, float(run.elapsed_s), run.unsafe_prevented,
                    run.plan_steps_total, run.plan_steps_succeeded, run.stop_reason,
                    run.exhausted_budget, run.created_at, run.updated_at, run.finished_at,
                    run.retry_of, run.tainted_preapproved_calls,
                )
        except Exception as exc:
            raise _unavailable(f"could not write agent run: {exc}") from exc
        # The conflict clause's WHERE makes an upsert from a different user a no-op ("INSERT 0
        # 0"), never a cross-user overwrite; surface it the same way the in-memory store does.
        if str(result).strip().endswith(" 0"):
            raise ValueError("agent run id already belongs to another user")

    async def append_step(self, step: AgentStep) -> None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO aura_agent_steps
                        (id, run_id, user_id, seq, iteration, phase, kind, status, tool, call_id,
                         error_kind, arguments_digest, risk_cost, detail, created_at)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb,
                            $15)
                    """,
                    step.id.value, step.run_id.value, step.user_id.value, step.seq,
                    step.iteration, step.phase, step.kind, step.status, step.tool, step.call_id,
                    step.error_kind, step.arguments_digest, step.risk_cost,
                    json.dumps(dict(step.detail)), step.created_at,
                )
        except Exception as exc:
            raise _unavailable(f"could not write agent step: {exc}") from exc

    async def append_steps(self, steps: Sequence[AgentStep]) -> None:
        if not steps:
            return
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.executemany(
                        """
                        INSERT INTO aura_agent_steps
                            (id, run_id, user_id, seq, iteration, phase, kind, status, tool,
                             call_id, error_kind, arguments_digest, risk_cost, detail, created_at)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,
                                $14::jsonb, $15)
                        """,
                        [
                            (
                                st.id.value, st.run_id.value, st.user_id.value, st.seq,
                                st.iteration, st.phase, st.kind, st.status, st.tool, st.call_id,
                                st.error_kind, st.arguments_digest, st.risk_cost,
                                json.dumps(dict(st.detail)), st.created_at,
                            )
                            for st in steps
                        ],
                    )
        except Exception as exc:
            raise _unavailable(f"could not write agent steps: {exc}") from exc

    async def get_run(self, run_id: AgentRunId, *, user_id: UserId) -> AgentRun | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM aura_agent_runs WHERE id = $1 AND user_id = $2",
                    run_id.value, user_id.value,
                )
        except Exception as exc:
            raise _unavailable(f"could not read agent run: {exc}") from exc
        return self._agent_run(row) if row is not None else None

    async def list_runs(
        self,
        user_id: UserId,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        since: datetime | None = None,
        until: datetime | None = None,
        retry_of: str | None = None,
        before: tuple[datetime, str] | None = None,
    ) -> Sequence[AgentRun]:
        pool = await self._pool._get_pool()
        before_at, before_id = before if before is not None else (None, None)
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT * FROM aura_agent_runs
                    WHERE user_id = $1
                      AND ($2::text IS NULL OR agent_id = $2::text)
                      AND ($3::text IS NULL OR status = $3::text)
                      AND ($5::timestamptz IS NULL OR created_at >= $5::timestamptz)
                      AND ($6::timestamptz IS NULL OR created_at < $6::timestamptz)
                      AND ($7::text IS NULL OR retry_of = $7::text)
                      AND ($8::timestamptz IS NULL OR (created_at, id) < ($8::timestamptz, $9::text))
                    ORDER BY created_at DESC, id DESC
                    LIMIT $4
                    """,
                    user_id.value, agent_id, status, limit, since, until, retry_of,
                    before_at, before_id,
                )
        except Exception as exc:
            raise _unavailable(f"could not list agent runs: {exc}") from exc
        return [self._agent_run(row) for row in rows]

    async def list_steps(
        self, run_id: AgentRunId, *, user_id: UserId, limit: int = 500, after_seq: int = -1,
    ) -> Sequence[AgentStep]:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT s.* FROM aura_agent_steps s
                    JOIN aura_agent_runs r ON r.id = s.run_id
                    WHERE s.run_id = $1 AND r.user_id = $2 AND s.user_id = $2 AND s.seq > $4
                    ORDER BY s.seq ASC
                    LIMIT $3
                    """,
                    run_id.value, user_id.value, limit, after_seq,
                )
        except Exception as exc:
            raise _unavailable(f"could not list agent steps: {exc}") from exc
        return [self._agent_step(row) for row in rows]


#: The same adapter under the name of the port it now fully implements.
PostgresAgentRunStore = PostgresEngineerRunStore
