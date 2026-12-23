"""What keeps a pre-deploy migration from blocking live traffic (KAN-256, audit A-07).

``alembic upgrade head`` runs while the previous release is still serving. Any DDL that has to wait
for a lock queues *behind* a long query and then every later query queues behind it, so a migration
that cannot get its lock quickly is an outage in the making, not just a slow deploy. Two defences:

* **Timeouts, set once for every revision** (``migration_server_settings``): ``lock_timeout`` makes a
  statement give up after a few seconds instead of queueing, and ``statement_timeout`` cancels one
  that runs on past the pre-deploy script's own ``timeout`` (so the *server* rolls back, rather than
  a client being killed mid-statement). Both are session settings sent in the connection's startup
  packet, so no transaction is opened to carry them. ``AURA_MIGRATION_LOCK_TIMEOUT`` and
  ``AURA_MIGRATION_STATEMENT_TIMEOUT`` override them; ``0`` turns one off (a deliberate backfill).
* **A retry that is only for lock timeouts** (``retry_on_lock_timeout``): the whole upgrade is one
  transaction, so a lock timeout rolls everything back and running it again is safe. Any other
  failure is not retried.

Helpers for the one DDL that cannot run inside a transaction: ``create_index_concurrently`` and
``drop_index_concurrently``. Use them for an index on a table that already has rows in production.

Stdlib only; ``alembic`` is imported by the helpers only when they run inside a migration.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Awaitable, Callable, Mapping, Sequence

__all__ = [
    "DEFAULT_LOCK_TIMEOUT", "DEFAULT_STATEMENT_TIMEOUT", "LOCK_NOT_AVAILABLE", "create_index_concurrently",
    "drop_index_concurrently", "is_lock_timeout", "migration_server_settings", "retry_on_lock_timeout",
]

#: SQLSTATE 55P03: ``lock_timeout`` expired (``LockNotAvailable``).
LOCK_NOT_AVAILABLE = "55P03"
DEFAULT_LOCK_TIMEOUT = "5s"
#: Below ``railway-predeploy.sh``'s outer ``timeout 200``, so Postgres cancels (and rolls back) first.
DEFAULT_STATEMENT_TIMEOUT = "150s"


def migration_server_settings(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The ``server_settings`` for the migration connection (asyncpg ``connect_args``)."""
    source = os.environ if env is None else env
    settings: dict[str, str] = {}
    for name, variable, default in (
        ("lock_timeout", "AURA_MIGRATION_LOCK_TIMEOUT", DEFAULT_LOCK_TIMEOUT),
        ("statement_timeout", "AURA_MIGRATION_STATEMENT_TIMEOUT", DEFAULT_STATEMENT_TIMEOUT),
    ):
        settings[name] = (source.get(variable) or "").strip() or default  # blank means unset
    return settings


def is_lock_timeout(exc: BaseException | None) -> bool:
    """Whether ``exc`` or anything it wraps is Postgres's ``lock_not_available``."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if getattr(exc, "sqlstate", None) == LOCK_NOT_AVAILABLE or getattr(exc, "pgcode", None) == LOCK_NOT_AVAILABLE:
            return True
        exc = getattr(exc, "orig", None) or exc.__cause__ or exc.__context__
    return False


async def retry_on_lock_timeout(
    run: Callable[[], Awaitable[Any]], *, delays: Sequence[float] = (2.0, 5.0, 10.0),
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, log: Callable[[str], None] = print,
) -> Any:
    """Run ``run``; if it fails because a lock could not be had in time, wait and run it again, up to
    ``len(delays)`` more times. Anything else is raised at once."""
    attempt = 0
    while True:
        try:
            return await run()
        except Exception as exc:  # noqa: BLE001 -- narrowed just below
            if not is_lock_timeout(exc) or attempt >= len(delays):
                raise
            log(f"migration: lock timeout (attempt {attempt + 1} of {len(delays) + 1}); "
                f"retrying in {delays[attempt]:g}s")
            await sleep(delays[attempt])
            attempt += 1


def create_index_concurrently(
    name: str, table: str, columns: Sequence[str], *, unique: bool = False, where: str | None = None,
) -> None:
    """``CREATE INDEX CONCURRENTLY IF NOT EXISTS``, outside the migration's transaction. Takes no lock that
    blocks writes. A build cut off by ``lock_timeout``/``statement_timeout`` leaves an INVALID index that
    ``IF NOT EXISTS`` would skip on the retry, so an invalid index of this name is dropped (concurrently)
    first and built again (review of 0059, 2026-12-21)."""
    from alembic import op

    sql = (f"CREATE {'UNIQUE ' if unique else ''}INDEX CONCURRENTLY IF NOT EXISTS {name} "
           f"ON {table} ({', '.join(columns)})" + (f" WHERE {where}" if where else ""))
    with op.get_context().autocommit_block():
        if _index_is_invalid(name):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
        op.execute(sql)


def _index_is_invalid(name: str) -> bool:
    """Whether an index called ``name`` exists and Postgres marked it INVALID (an interrupted build).
    Offline (``--sql``) runs cannot ask, and read as not invalid."""
    from alembic import op

    if op.get_context().as_sql:
        return False
    from sqlalchemy import text

    row = op.get_bind().execute(
        text("SELECT NOT i.indisvalid FROM pg_index i WHERE i.indexrelid = to_regclass(:name)"),
        {"name": name},
    ).first()
    return bool(row and row[0])


def drop_index_concurrently(name: str) -> None:
    from alembic import op

    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
