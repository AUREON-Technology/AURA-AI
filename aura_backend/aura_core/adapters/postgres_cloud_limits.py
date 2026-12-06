"""Postgres cloud consent and sandbox-usage stores (``aura_cloud_consents``,
``aura_sandbox_usage``; Alembic ``0047``, no DDL here).

Both share the container's ``PostgresPool``. A usage span is keyed ``(key, sandbox_id)`` and every
change is one conditional statement, so workers racing to record the same boot or destroy are
settled by the row, and a repeat changes nothing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

from ..domain.cloud_sandbox import CloudConsent, SandboxSpan
from ..domain.errors import DependencyUnavailableError
from ..domain.identifiers import UserId
from .postgres_store import PostgresPool

__all__ = ["PostgresCloudConsentStore", "PostgresSandboxUsageStore"]


def _utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo:
        return value
    return value.replace(tzinfo=timezone.utc)


class _Base:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def close(self) -> None:
        await self._pool.close()

    async def _query(self, method: str, sql: str, *args: Any) -> Any:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                return await getattr(conn, method)(sql, *args)
        except Exception as exc:
            raise DependencyUnavailableError(
                f"could not reach the cloud sandbox limits records: {exc}", dependency="postgres"
            ) from exc

    @staticmethod
    def _count(status: Any) -> int:
        return int(str(status).split()[-1]) if status else 0


_CONSENT_COLUMNS = "user_id, notice_version, accepted_at, withdrawn_at"


def _consent(row: Any) -> CloudConsent | None:
    if row is None:
        return None
    return CloudConsent(
        user_id=UserId(row["user_id"]), notice_version=row["notice_version"],
        accepted_at=_utc(row["accepted_at"]), withdrawn_at=_utc(row["withdrawn_at"]),
    )


class PostgresCloudConsentStore(_Base):
    async def get(self, user_id: UserId) -> CloudConsent | None:
        return _consent(await self._query(
            "fetchrow", f"SELECT {_CONSENT_COLUMNS} FROM aura_cloud_consents WHERE user_id = $1",
            user_id.value))

    async def accept(self, user_id: UserId, notice_version: str, *, at: datetime) -> CloudConsent:
        row = await self._query(
            "fetchrow",
            "INSERT INTO aura_cloud_consents (user_id, notice_version, accepted_at, withdrawn_at) "
            "VALUES ($1, $2, $3, NULL) ON CONFLICT (user_id) DO UPDATE SET "
            "notice_version = EXCLUDED.notice_version, accepted_at = EXCLUDED.accepted_at, "
            f"withdrawn_at = NULL RETURNING {_CONSENT_COLUMNS}",
            user_id.value, notice_version, at)
        consent = _consent(row)
        assert consent is not None
        return consent

    async def withdraw(self, user_id: UserId, *, at: datetime) -> CloudConsent | None:
        # COALESCE keeps the first withdrawal time: withdrawing twice must not rewrite it.
        return _consent(await self._query(
            "fetchrow",
            "UPDATE aura_cloud_consents SET withdrawn_at = COALESCE(withdrawn_at, $2) "
            f"WHERE user_id = $1 RETURNING {_CONSENT_COLUMNS}",
            user_id.value, at))

    async def delete_for_owner(self, user_id: UserId) -> int:
        return self._count(await self._query(
            "execute", "DELETE FROM aura_cloud_consents WHERE user_id = $1", user_id.value))


def _span(row: Any) -> SandboxSpan:
    return SandboxSpan(
        key=row["key"], sandbox_id=row["sandbox_id"], owner_id=row["owner_id"],
        scope_id=row["scope_id"], started_at=_utc(row["started_at"]),
        ended_at=_utc(row["ended_at"]),
    )


#: The seconds a span contributes to ``[$1, $2)``, a running span lasting until ``$3``.
_OVERLAP = (
    "COALESCE(SUM(GREATEST(0, EXTRACT(EPOCH FROM "
    "(LEAST(COALESCE(ended_at, $3::timestamptz), $2::timestamptz) "
    "- GREATEST(started_at, $1::timestamptz))))), 0)"
)


class PostgresSandboxUsageStore(_Base):
    async def begin(self, span: SandboxSpan) -> None:
        await self._query(
            "execute",
            "INSERT INTO aura_sandbox_usage (key, sandbox_id, owner_id, scope_id, started_at, ended_at) "
            "VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (key, sandbox_id) DO NOTHING",
            span.key, span.sandbox_id, span.owner_id, span.scope_id, span.started_at, span.ended_at)

    async def end(self, key: str, sandbox_id: str | None, *, at: datetime) -> int:
        return self._count(await self._query(
            "execute",
            "UPDATE aura_sandbox_usage SET ended_at = GREATEST($3::timestamptz, started_at) "
            "WHERE key = $1 AND ended_at IS NULL AND ($2::text IS NULL OR sandbox_id = $2)",
            key, sandbox_id, at))

    async def seconds_used(
        self, *, start: datetime, end: datetime, scope_id: str | None = None,
        owner_id: str | None = None, now: datetime,
    ) -> float:
        row = await self._query(
            "fetchrow",
            f"SELECT {_OVERLAP} AS seconds FROM aura_sandbox_usage "
            "WHERE ($4::text IS NULL OR scope_id = $4) AND ($5::text IS NULL OR owner_id = $5)",
            start, end, now, scope_id, owner_id)
        return float(row["seconds"])

    async def running_count(self) -> int:
        return int(await self._query(
            "fetchval", "SELECT count(*) FROM aura_sandbox_usage WHERE ended_at IS NULL"))

    async def running_count_for(self, owner_id: str) -> int:
        return int(await self._query(
            "fetchval",
            "SELECT count(*) FROM aura_sandbox_usage WHERE ended_at IS NULL AND owner_id = $1",
            owner_id))

    async def open_spans(self) -> Sequence[SandboxSpan]:
        rows = await self._query(
            "fetch", "SELECT * FROM aura_sandbox_usage WHERE ended_at IS NULL ORDER BY started_at")
        return [_span(row) for row in rows]

    async def delete_for_owner(self, owner_id: str) -> int:
        return self._count(await self._query(
            "execute", "DELETE FROM aura_sandbox_usage WHERE owner_id = $1", owner_id))
