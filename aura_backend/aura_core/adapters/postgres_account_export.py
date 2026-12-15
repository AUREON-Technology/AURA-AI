"""``SyncedAccountReader`` over the app's own synced tables (KAN-229)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Mapping, Sequence

from ..domain.errors import DataIntegrityError, DependencyUnavailableError, ValidationError
from ..domain.identifiers import UserId
from ..ports.account_export import SYNCED_TABLES
from .personal_data_crypto import decrypt_field
from .postgres_app_users import account_profile, find_user_id
from .postgres_store import PostgresPool

__all__ = ["PostgresSyncedAccountReader"]

#: Never part of a download: ownership is implied, the rest is sync bookkeeping.
_OMIT = frozenset({"user_id", "sync_txid", "client_updated_at"})


def _json(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


class PostgresSyncedAccountReader:
    def __init__(self, url: str, *, pool: PostgresPool | None = None, keys: Any) -> None:
        self._pool = pool or PostgresPool(url)
        #: A ``UserDataKeyStore``: how the server opens the person's ``gcm2`` values.
        self._keys = keys

    async def read_page(
        self, owner_subject: str, table: str, *, after: str | None, limit: int,
    ) -> tuple[Sequence[Mapping[str, Any]], str | None]:
        if table not in SYNCED_TABLES:  # the name is interpolated below: only a fixed set reaches it
            raise ValidationError(f"{table!r} is not a synced table")
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                user_id = await find_user_id(conn, owner_subject)
                if user_id is None:
                    return [], None
                cursor = uuid.UUID(after) if after else None
                rows = await conn.fetch(
                    f"SELECT * FROM {table} WHERE user_id = $1 "  # noqa: S608 - name checked above
                    "AND ($2::uuid IS NULL OR id > $2) "
                    + ("AND deleted_at IS NULL " if table != "insights" else "")
                    + "ORDER BY id LIMIT $3",
                    user_id, cursor, limit + 1,
                )
        except (ValueError, ValidationError):
            raise
        except Exception as exc:
            raise DependencyUnavailableError(f"could not read {table} for export: {exc}") from exc
        has_more = len(rows) > limit
        page = rows[:limit]
        keyring = await self._keys.keyring(UserId(owner_subject), create=False) if page else None
        out = [self._shape(dict(r), keyring) for r in page]
        return out, (str(page[-1]["id"]) if has_more and page else None)

    @staticmethod
    def _shape(row: dict[str, Any], keyring: Any) -> dict[str, Any]:
        shaped: dict[str, Any] = {}
        for name, value in row.items():
            if name in _OMIT:
                continue
            if name.endswith("_enc"):
                plain_name = name[: -len("_enc")]
                plain = None
                if value is not None and keyring is not None:
                    try:
                        plain = decrypt_field(keyring, value)
                    except DataIntegrityError:
                        plain = None
                if value is None:
                    shaped[plain_name] = None
                elif plain is None:
                    shaped[plain_name] = None
                    shaped[f"{plain_name}_unreadable_by_server"] = True
                else:
                    shaped[plain_name] = plain
            else:
                shaped[name] = _json(value)
        return shaped

    async def account(self, owner_subject: str) -> Mapping[str, Any] | None:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                return await account_profile(conn, owner_subject)
        except Exception as exc:
            raise DependencyUnavailableError(f"could not read the account for export: {exc}") from exc
