"""SEC-002 / INT-050 against a real Postgres: the card on file is sealed at rest (revision 0053), and
the Google purchase that holds the period round-trips (revision 0054).

Opt-in, like everything under ``tests/load``: the ``load`` marker keeps it out of the default run,
and it skips unless ``AURA_TEST_DATABASE_URL`` names a database (the role needs ``CREATEDB``: every
test builds its own database with ``alembic upgrade`` and drops it). Only Postgres is needed::

    AURA_TEST_DATABASE_URL=postgresql://aura:aura@localhost:55433/postgres \\
        pytest tests/load/test_billing_encryption_postgres.py -m load -q

What the in-memory store cannot show and this does: the ciphertext is what lands in
``aura_subscriptions`` (read with raw SQL, not through the adapter), the migration seals rows written
before it and its downgrade opens them again, and the rotation script covers the table.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from aura_core.adapters.field_crypto import ENVELOPE_PREFIX, FieldCipher, key_id
from aura_core.adapters.postgres_billing import PostgresSubscriptionStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.billing import Subscription, SubscriptionStatus
from aura_core.domain.errors import DataIntegrityError
from tests.postgres_migrations import alembic, migrate, migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
KEY_OLD = Fernet.generate_key().decode()
KEY_NEW = Fernet.generate_key().decode()
CARD, PROFILE = "card-tok-4242", "profile-ws"


def _sub(ws: str, *, card: str | None = CARD, profile: str | None = PROFILE, ref: str | None = None) -> Subscription:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return Subscription(
        workspace_id=ws, plan_id="pro", seats=1, status=SubscriptionStatus.ACTIVE, provider="fawry",
        period_start=now, period_end=now + timedelta(days=30), updated_at=now,
        card_token=card, customer_profile_id=profile, store_purchase_ref=ref,
    )


async def _workspace(conn) -> str:
    ws = uuid.uuid4().hex
    await conn.execute(
        "INSERT INTO aura_workspaces (id, kind, name, created_by) VALUES ($1, 'team', 'T', 'owner')", ws)
    return ws


async def _raw(conn, ws: str):
    return await conn.fetchrow(
        "SELECT card_token, customer_profile_id FROM aura_subscriptions WHERE workspace_id = $1", ws)


async def _insert_plain(conn, ws: str, card: str | None, profile: str | None) -> None:
    await conn.execute(
        "INSERT INTO aura_subscriptions (workspace_id, plan_id, seats, status, provider, period_start, "
        "period_end, card_token, customer_profile_id) VALUES ($1, 'pro', 1, 'active', 'fawry', now(), "
        "now() + interval '30 days', $2, $3)", ws, card, profile)


@pytest.fixture
def admin_url():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    return _URL


async def test_store_seals_the_card_and_reads_it_back(admin_url) -> None:
    import asyncpg

    async with migrated_database(admin_url, "bill_enc") as url:
        conn = await asyncpg.connect(url)
        pool = PostgresPool(url, min_size=1, max_size=2)
        try:
            store = PostgresSubscriptionStore(url, pool=pool, cipher=FieldCipher([KEY_OLD]))
            ws, other = await _workspace(conn), await _workspace(conn)
            await store.put(_sub(ws, ref="a" * 64))
            raw = await _raw(conn, ws)
            for column, plain in (("card_token", CARD), ("customer_profile_id", PROFILE)):
                assert raw[column] != plain and plain not in raw[column]
                assert raw[column].startswith(f"{ENVELOPE_PREFIX}{key_id(KEY_OLD)}:")
            got = await store.get(ws)
            assert (got.card_token, got.customer_profile_id, got.store_purchase_ref) == (CARD, PROFILE, "a" * 64)
            assert [s.card_token for s in await store.list_page(10, None)] == [CARD]

            # Removing the card stores NULL, not a sealed empty value.
            await store.put(_sub(ws, card=None, profile=None))
            assert tuple(await _raw(conn, ws)) == (None, None)

            # A sealed card copied into another workspace's row does not open there.
            await store.put(_sub(ws))
            await store.put(_sub(other, card=None, profile=None))
            await conn.execute(
                "UPDATE aura_subscriptions SET card_token = (SELECT card_token FROM aura_subscriptions "
                "WHERE workspace_id = $1) WHERE workspace_id = $2", ws, other)
            with pytest.raises(DataIntegrityError):
                await store.get(other)
        finally:
            await pool.close()
            await conn.close()


async def test_migration_seals_existing_rows_and_downgrade_opens_them(admin_url, monkeypatch) -> None:
    import asyncpg

    monkeypatch.setenv("AURA_DATA_ENCRYPTION_KEYS", KEY_OLD)
    async with migrated_database(admin_url, "bill_mig", revision="0052") as url:
        conn = await asyncpg.connect(url)
        pool = PostgresPool(url, min_size=1, max_size=2)
        try:
            ws, empty = await _workspace(conn), await _workspace(conn)
            await _insert_plain(conn, ws, CARD, PROFILE)
            await _insert_plain(conn, empty, None, None)

            migrate(url, "head")
            raw = await _raw(conn, ws)
            assert raw["card_token"] != CARD and FieldCipher.is_encrypted(raw["card_token"])
            assert raw["customer_profile_id"] != PROFILE and FieldCipher.is_encrypted(raw["customer_profile_id"])
            assert tuple(await _raw(conn, empty)) == (None, None)
            store = PostgresSubscriptionStore(url, pool=pool, cipher=FieldCipher([KEY_OLD]))
            got = await store.get(ws)
            assert (got.card_token, got.customer_profile_id, got.store_purchase_ref) == (CARD, PROFILE, None)

            sealed = tuple(raw)
            result = alembic(url, "downgrade", "0052")
            assert result.returncode == 0, result.stderr[-3000:]
            assert tuple(await _raw(conn, ws)) == (CARD, PROFILE)
            assert await conn.fetchval(
                "SELECT count(*) FROM information_schema.columns WHERE table_name = 'aura_subscriptions' "
                "AND column_name = 'store_purchase_ref'") == 0
            migrate(url, "head")
            resealed = tuple(await _raw(conn, ws))
            assert all(FieldCipher.is_encrypted(v) for v in resealed) and resealed != sealed
        finally:
            await pool.close()
            await conn.close()


async def test_migration_without_a_key_leaves_plain_text(admin_url, monkeypatch) -> None:
    import asyncpg

    monkeypatch.delenv("AURA_DATA_ENCRYPTION_KEYS", raising=False)
    async with migrated_database(admin_url, "bill_nokey", revision="0052") as url:
        conn = await asyncpg.connect(url)
        try:
            ws = await _workspace(conn)
            await _insert_plain(conn, ws, CARD, PROFILE)
            migrate(url, "head")
            assert tuple(await _raw(conn, ws)) == (CARD, PROFILE)
        finally:
            await conn.close()


def _report(capsys) -> dict:
    out = capsys.readouterr().out
    return json.loads(out[out.index("{"):])


def _load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "reencrypt_fields.py"
    spec = importlib.util.spec_from_file_location("reencrypt_fields", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


async def test_rotation_script_moves_the_card_to_the_new_key(admin_url, monkeypatch, capsys) -> None:
    import asyncpg

    monkeypatch.setenv("AURA_ENVIRONMENT", "local")
    script = _load_script()
    async with migrated_database(admin_url, "bill_rot") as url:
        conn = await asyncpg.connect(url)
        pool = PostgresPool(url, min_size=1, max_size=2)
        try:
            ws = await _workspace(conn)
            await PostgresSubscriptionStore(url, pool=pool, cipher=FieldCipher([KEY_OLD])).put(_sub(ws, profile=None))
            monkeypatch.setenv("AURA_DATA_ENCRYPTION_KEYS", f"{KEY_NEW},{KEY_OLD}")
            capsys.readouterr()
            assert await script.run(dry_run=False, batch=2, tables="subscriptions", database_url=url) == 0
            report = _report(capsys)
            (table,) = [t for t in report["tables"] if t["table"] == "aura_subscriptions"]
            assert (table["old_key"], table["written"], table["failed"]) == (1, 1, 0)
            raw = await _raw(conn, ws)
            assert raw["card_token"].startswith(f"{ENVELOPE_PREFIX}{key_id(KEY_NEW)}:") and raw[1] is None
            got = await PostgresSubscriptionStore(url, pool=pool, cipher=FieldCipher([KEY_NEW])).get(ws)
            assert got.card_token == CARD
            assert await script.run(dry_run=False, batch=2, tables="subscriptions", database_url=url) == 0
            report = _report(capsys)
            assert [t["examined"] for t in report["tables"] if t["table"] == "aura_subscriptions"] == [0]
        finally:
            await pool.close()
            await conn.close()
