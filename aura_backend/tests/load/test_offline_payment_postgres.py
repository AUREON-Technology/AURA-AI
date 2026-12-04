"""SaaS P1-G on a real Postgres: recording a payment received outside the system.

The in-memory suite proves the rules; this proves asyncpg's types and the schema accept them: a
``manual`` subscription, an ``OFFLINE:<kind>`` payment row with its receipt number, the Customers
page reading both back, and a second payment extending from the first's end. The database is built
by ``alembic upgrade head`` (``tests/postgres_migrations.py``). Opt-in: needs
``AURA_TEST_DATABASE_URL`` (a plain ``postgresql://`` DSN of a server where databases may be created).
"""

from __future__ import annotations

import os
from datetime import timedelta

import pytest

pytestmark = pytest.mark.load

_ADMIN_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


async def test_an_offline_payment_round_trips_through_postgres(monkeypatch) -> None:
    if not _ADMIN_URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    from aura_core.config import load_settings
    from aura_core.container import Container
    from tests.postgres_migrations import migrated_database

    async with migrated_database(_ADMIN_URL, "offline_pay") as url:
        monkeypatch.setenv("AURA_DATABASE_URL", url)
        monkeypatch.setenv("AURA_DOCUMENT_BACKEND", "postgres")
        monkeypatch.setenv("AURA_BILLING_ENABLED", "true")
        container = Container(load_settings(refresh=True, validate=False))
        await container.startup()
        try:
            billing = container.billing
            workspace = (await container.tenancy.ensure_personal("pg-ann")).id
            today = container.clock.now().date()
            first = await billing.record_offline_payment(
                "sa@example.com", workspace, plan_id="pro", seats=1, amount_piastres=12345, method="vodafone_cash",
                reference="VC-PG-1", paid_on=today - timedelta(days=3), note="pg", email=None)
            assert first["provider"] == "manual"
            sub = await billing.subscriptions.get(workspace)
            assert sub.provider == "manual" and sub.status.value == "active"
            [row] = [r for r in (await billing.customers(50, None))["customers"] if r["workspace_id"] == workspace]
            assert row["last_payment"]["method"] == "OFFLINE:vodafone_cash"
            assert row["last_payment"]["reference"] == "VC-PG-1" and row["last_payment"]["amount_piastres"] == 12345
            await billing.record_offline_payment(
                "sa@example.com", workspace, plan_id="pro", seats=1, amount_piastres=15000, method="cash",
                reference="CASH-2", paid_on=today, email=None)
            assert (await billing.subscriptions.get(workspace)).period_start == sub.period_end
            assert len(await billing.payments.for_workspace(workspace, limit=10)) == 2
        finally:
            await container.shutdown()
