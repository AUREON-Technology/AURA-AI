"""X-24: a service key's idempotent request is stored under ``service:<key name>``, on real PostgreSQL.

The in-memory idempotency store cannot show what lands in the persisted row, which is what a later audit or
a replay by the same key reads. This claims through the store with the principal a real service key builds,
reads the row back with plain SQL, and shows a person cannot take that namespace.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


async def test_a_service_key_claim_is_persisted_under_its_namespaced_principal() -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    import asyncpg

    from aura_core.adapters.postgres_idempotency import PostgresIdempotencyStore
    from aura_core.adapters.postgres_store import PostgresPool
    from aura_core.api.v3 import Principal
    from aura_core.domain.idempotency import ClaimOutcome
    from aura_core.domain.service_keys import ServiceKey
    from tests.postgres_migrations import migrated_database

    key = ServiceKey(key_id="0123456789abcdef", name="ci-bot", digest="sha256:" + "a" * 64,
                     created_at=NOW, created_by="admin")
    principal = Principal.for_service(key)
    assert principal.user_id.value == "service:ci-bot"

    async with migrated_database(_URL, "x24") as url:
        pool = PostgresPool(url, min_size=1, max_size=2)
        try:
            store = PostgresIdempotencyStore(url, pool=pool)
            claim = await store.claim(user_id=principal.user_id, operation="POST /api/v3/chat", key="k1",
                                      request_hash="h" * 64, now=NOW, ttl=timedelta(hours=24), lease=timedelta(minutes=2))
            assert claim.outcome is ClaimOutcome.CLAIMED
            conn = await asyncpg.connect(url)
            try:
                rows = await conn.fetch("SELECT user_id, operation, idem_key FROM aura_idempotency_keys")
            finally:
                await conn.close()
            assert [tuple(r) for r in rows] == [("service:ci-bot", "POST /api/v3/chat", "k1")]
        finally:
            await pool.close()


def test_a_person_cannot_hold_the_service_namespace() -> None:
    from aura_core.domain.identifiers import is_reserved_principal

    assert is_reserved_principal("service:ci-bot") and not is_reserved_principal("ci-bot")
