"""``aura_client_min_builds`` (Alembic 0065): the minimum app build per platform set in the console.

The table is owned by the migration; no DDL here (CB-20).
"""

from __future__ import annotations

from datetime import timezone

from ..domain.client_updates import ClientMinBuild
from .postgres_store import PostgresPool

__all__ = ["PostgresClientMinBuildStore"]


class PostgresClientMinBuildStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def list_all(self) -> list[ClientMinBuild]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT platform, min_build, updated_at, updated_by FROM aura_client_min_builds ORDER BY platform")
        out = []
        for row in rows:
            at = row["updated_at"]
            out.append(ClientMinBuild(
                platform=row["platform"], min_build=int(row["min_build"]),
                updated_at=at if at.tzinfo else at.replace(tzinfo=timezone.utc), updated_by=row["updated_by"]))
        return out

    async def put(self, row: ClientMinBuild) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_client_min_builds (platform, min_build, updated_at, updated_by) "
                "VALUES ($1, $2, $3, $4) ON CONFLICT (platform) DO UPDATE SET "
                "min_build = EXCLUDED.min_build, updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by",
                row.platform, row.min_build, row.updated_at, row.updated_by)

    async def delete(self, platform: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_client_min_builds WHERE platform = $1", platform)
        return status.endswith(" 1")
