"""Postgres ``PricingStore`` (WP-17). Tables owned by Alembic revision 0052; no DDL here."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from ..domain.pricing import PriceVersion, Sale, WorkspaceDiscount
from .postgres_store import PostgresPool

__all__ = ["PostgresPricingStore"]

_VERSION = "kind, plan_id, value, created_at, created_by, existing_from"
_SALE = "id, plan_id, percent, starts_at, ends_at, created_at, created_by, canceled_at, canceled_by"
_DISCOUNT = "workspace_id, percent, set_at, set_by, note"


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _version(r: Mapping[str, Any]) -> PriceVersion:
    return PriceVersion(kind=r["kind"], plan_id=r["plan_id"], value=int(r["value"]), created_at=_utc(r["created_at"]),
                        created_by=r["created_by"], existing_from=_utc(r["existing_from"]))


def _sale(r: Mapping[str, Any]) -> Sale:
    return Sale(id=r["id"], plan_id=r["plan_id"], percent=int(r["percent"]), starts_at=_utc(r["starts_at"]),
                ends_at=_utc(r["ends_at"]), created_at=_utc(r["created_at"]), created_by=r["created_by"],
                canceled_at=_utc(r["canceled_at"]), canceled_by=r["canceled_by"])


def _discount(r: Mapping[str, Any]) -> WorkspaceDiscount:
    return WorkspaceDiscount(workspace_id=r["workspace_id"], percent=int(r["percent"]), set_at=_utc(r["set_at"]),
                             set_by=r["set_by"], note=r["note"])


class PostgresPricingStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def add_version(self, v: PriceVersion) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_price_versions ({_VERSION}) VALUES ($1, $2, $3, $4, $5, $6)",
                v.kind, v.plan_id, v.value, v.created_at, v.created_by, v.existing_from,
            )

    async def versions(self) -> list[PriceVersion]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(f"SELECT {_VERSION} FROM aura_price_versions ORDER BY created_at, id")
        return [_version(r) for r in rows]

    async def put_sale(self, s: Sale) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_sales ({_SALE}) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) "
                "ON CONFLICT (id) DO UPDATE SET canceled_at = EXCLUDED.canceled_at, canceled_by = EXCLUDED.canceled_by",
                s.id, s.plan_id, s.percent, s.starts_at, s.ends_at, s.created_at, s.created_by,
                s.canceled_at, s.canceled_by,
            )

    async def get_sale(self, sale_id: str) -> Sale | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {_SALE} FROM aura_sales WHERE id = $1", sale_id)
        return _sale(row) if row else None

    async def sales(self, *, since: datetime | None = None) -> list[Sale]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_SALE} FROM aura_sales WHERE ($1::timestamptz IS NULL OR ends_at > $1) "
                "ORDER BY starts_at DESC, id DESC LIMIT 500",
                since,
            )
        return [_sale(r) for r in rows]

    async def get_discount(self, workspace_id: str) -> WorkspaceDiscount | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {_DISCOUNT} FROM aura_workspace_discounts WHERE workspace_id = $1",
                                      workspace_id)
        return _discount(row) if row else None

    async def put_discount(self, d: WorkspaceDiscount) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_workspace_discounts ({_DISCOUNT}) VALUES ($1, $2, $3, $4, $5) "
                "ON CONFLICT (workspace_id) DO UPDATE SET percent = EXCLUDED.percent, set_at = EXCLUDED.set_at, "
                "set_by = EXCLUDED.set_by, note = EXCLUDED.note",
                d.workspace_id, d.percent, d.set_at, d.set_by, d.note,
            )

    async def delete_discount(self, workspace_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute("DELETE FROM aura_workspace_discounts WHERE workspace_id = $1", workspace_id)
        return status.endswith(" 1")

    async def discounts(self) -> list[WorkspaceDiscount]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(f"SELECT {_DISCOUNT} FROM aura_workspace_discounts ORDER BY workspace_id LIMIT 1000")
        return [_discount(r) for r in rows]
