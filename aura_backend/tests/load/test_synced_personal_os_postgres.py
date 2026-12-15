"""The agent's personal-OS store against a real Postgres, built by ``alembic upgrade head``.

Opt-in (``-m load``, ``AURA_TEST_DATABASE_URL``). It pins the behaviours the in-memory store must
copy (audit AG-032), which the default suite cannot see:

* ``update`` of a deleted record changes nothing and says so;
* a health day moved onto a day that has one is refused with a ``ValidationError`` (the unique
  ``(user, record_date)`` key), and the tool reports why;
* a health record written with a timezone-derived day lands on that calendar day (AG-018).
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

pytestmark = pytest.mark.load

from aura_core.adapters.postgres_store import PostgresPool
from aura_core.adapters.postgres_synced_personal_os import PostgresSyncedPersonalOsStore
from aura_core.adapters.user_data_keys import InMemoryUserDataKeyStore
from aura_core.domain.errors import ToolExecutionError, ValidationError
from aura_core.domain.identifiers import PersonalOsRecordId, UserId
from aura_core.domain.personal_os import PersonalOsRecord, RecordKind
from aura_core.ports.runtime import ToolContext
from aura_core.tools.records import build_personal_os_crud_tools
from tests.postgres_migrations import migrated_database

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
USER = UserId("pg-parity-user")
NOW = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
async def store():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "synced_pos_test") as url:
        yield PostgresSyncedPersonalOsStore(url, pool=PostgresPool(url), keys=InMemoryUserDataKeyStore())


def _rec(kind=RecordKind.TASK, **fields) -> PersonalOsRecord:
    return PersonalOsRecord(id=PersonalOsRecordId.new(), owner_id=USER, kind=kind, fields=fields,
                            created_at=NOW, updated_at=NOW)


async def test_update_reports_a_live_record_and_not_a_deleted_one(store) -> None:
    record = _rec(title="a")
    await store.put(record)
    assert await store.update(record.with_fields({"title": "b"}, updated_at=NOW)) is True
    assert (await store.get(record.id, owner_id=USER)).fields["title"] == "b"

    await store.delete(record.id, owner_id=USER)
    assert await store.update(record.with_fields({"title": "c"}, updated_at=NOW)) is False
    assert await store.get(record.id, owner_id=USER) is None


async def test_a_health_day_moved_onto_an_existing_day_is_refused(store) -> None:
    a = _rec(RecordKind.HEALTH_RECORD, record_date="2026-09-01", water_ml=100)
    b = _rec(RecordKind.HEALTH_RECORD, record_date="2026-09-02", water_ml=200)
    await store.put(a)
    await store.put(b)
    with pytest.raises(ValidationError):
        await store.update(b.with_fields({"record_date": "2026-09-01"}, updated_at=NOW))


async def test_the_tool_says_why_instead_of_failing_unexpectedly(store) -> None:
    tools = {t.spec.name: t for t in build_personal_os_crud_tools(store)}
    ctx = ToolContext(user_id=USER, correlation_id="c", deadline_s=30.0, metadata={"timezone": "Asia/Riyadh"})
    await tools["create_health_record"].execute({"record_date": "2026-09-01", "water_ml": 100}, ctx)
    made = await tools["create_health_record"].execute({"record_date": "2026-09-02", "water_ml": 200}, ctx)
    with pytest.raises(ToolExecutionError) as caught:
        await tools["update_health_record"].execute(
            {"record_id": made.rstrip(".").split()[-1], "record_date": "2026-09-01"}, ctx)
    assert "conflict" in caught.value.message


async def test_a_health_record_with_a_time_and_offset_merges_with_that_calendar_day(store) -> None:
    """AG-018: Postgres keys the day as a timestamptz, so the tool must hand it the bare date."""
    tools = {t.spec.name: t for t in build_personal_os_crud_tools(store)}
    ctx = ToolContext(user_id=USER, correlation_id="c", deadline_s=30.0, metadata={"timezone": "America/New_York"})
    await tools["create_health_record"].execute(
        {"record_date": "2026-09-01T23:00:00-05:00", "water_ml": 100}, ctx)
    await tools["create_health_record"].execute({"record_date": "2026-09-01", "water_ml": 50}, ctx)
    days = await store.list_for_owner(USER, kind=RecordKind.HEALTH_RECORD)
    assert len(days) == 1 and days[0].fields["water_ml"] == 150
