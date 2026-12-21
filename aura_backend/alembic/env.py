import asyncio
import os
from pathlib import Path
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

from config import settings
from infrastructure.db.downgrade_guard import guarded
from infrastructure.db.base import Base, with_asyncpg_driver
from infrastructure.db.migration_safety import migration_server_settings, retry_on_lock_timeout
from infrastructure.db import models  # noqa: F401 — registers all tables on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _guard_downgrades() -> None:
    """KAN-80: refuse a downgrade past a data-deleting revision unless explicitly allowed.

    Call after ``context.configure``. The migration context holds the command's own work function
    (it yields the steps to run); wrapping it runs the check before any step executes, in online
    and ``--sql`` mode alike. ``_migrations_fn`` is Alembic-private, which is why
    ``tests/load/test_migration_data_guards_postgres.py`` drives the real CLI: an Alembic upgrade
    that renames it fails there instead of silently disabling the guard.
    """
    migration_context = context.get_context()
    fn = getattr(migration_context, "_migrations_fn", None)
    if fn is None:
        raise RuntimeError("alembic no longer exposes _migrations_fn; the downgrade guard cannot attach")
    versions = Path(__file__).resolve().parent / "versions"
    migration_context._migrations_fn = guarded(fn, versions, context.get_x_argument(as_dictionary=True))


def include_object(object_, name, type_, reflected, compare_to):
    """Keep autogenerate away from the ``aura_*`` tables.

    They are created by raw-SQL migrations (no adapter issues DDL), not modelled
    in ``Base.metadata``, so autogenerate saw every one as a table to drop -- documents, chunks,
    memories, the audit log (audit F-27). Their migrations are written by hand.
    """
    if type_ == "table" and name and name.startswith("aura_"):
        return False
    if type_ == "index" and getattr(object_, "table", None) is not None:
        return not str(object_.table.name).startswith("aura_")
    return True


def _database_url_from_secret_file() -> str | None:
    """Build the DSN from a Docker secret file, the way aura_service.py hydrates
    AURA_DATABASE_URL at app startup (SEC-08: the password never sits in an env var on
    disk). `docker compose run ... alembic` invokes this module directly, bypassing that
    hydration, so deploy/docker-compose.prod.yml's AURA_DATABASE_URL_FILE would otherwise
    be silently ignored and this would fall through to the localhost default."""
    path = os.environ.get("AURA_DATABASE_URL_FILE")
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        password = handle.read().strip()
    if not password:
        return None
    host = os.environ.get("POSTGRES_HOST", "postgres")
    return f"postgresql+asyncpg://aura:{password}@{host}:5432/aura"


# Single source of truth for the connection string: config.settings (populated from
# DATABASE_URL), falling back to the Docker-secret-file DSN when DATABASE_URL itself was
# never set, then to localhost as a last resort for a bare local run with neither.
# `with_asyncpg_driver` (infrastructure/db/base.py) is shared with the live FastAPI runtime's
# own engine construction -- both need the identical bare-DSN-to-asyncpg rewrite, and drift
# between two copies of this logic is exactly how the runtime path went unfixed after this one
# already carried the fix (see that function's own docstring for the production incident).
config.set_main_option(
    "sqlalchemy.url",
    with_asyncpg_driver(
        settings.database_url or _database_url_from_secret_file() or "postgresql+asyncpg://localhost/aura"
    ),
)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    _guard_downgrades()
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(
        connection=connection, target_metadata=target_metadata, include_object=include_object
    )
    _guard_downgrades()
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    # KAN-256: lock/statement timeouts for every revision, sent at connect (no transaction needed).
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"server_settings": migration_server_settings()},
    )

    async def upgrade_once() -> None:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)

    try:
        # The whole run is one transaction, so a lock timeout rolls it back and a retry starts clean --
        # except a revision that builds an index concurrently (0059, 0064): its autocommit block commits
        # what ran before it. Those steps are idempotent, and an index the timeout left INVALID is
        # dropped and rebuilt on the retry (migration_safety.create_index_concurrently).
        await retry_on_lock_timeout(upgrade_once)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
