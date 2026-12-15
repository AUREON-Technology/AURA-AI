"""The in-memory personal-OS store behaves like the Postgres one, and its failures are honest (AG-032).

Differences that let a test pass against memory and then misbehave in production:

* ``update`` of a record that was deleted put it back in memory (Postgres updates nothing), and
  either way the tool answered "Updated" for a change that did not happen.
* Moving a health record onto a day another record holds was silently allowed in memory; Postgres
  refuses it (unique key) and the tool then reported "failed unexpectedly" with no reason.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.memory_stores import InMemoryPersonalOsStore
from aura_core.domain import UserId
from aura_core.domain.errors import ToolExecutionError, ValidationError
from aura_core.domain.personal_os import PersonalOsRecord, PersonalOsRecordId, RecordKind
from aura_core.ports.runtime import ToolContext
from aura_core.tools.records import build_personal_os_crud_tools

USER = UserId("parity-user")
OTHER = UserId("someone-else")
NOW = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)


def _record(kind=RecordKind.TASK, owner=USER, **fields) -> PersonalOsRecord:
    return PersonalOsRecord(id=PersonalOsRecordId.new(), owner_id=owner, kind=kind,
                            fields=fields, created_at=NOW, updated_at=NOW)


class TestUpdateOnlyChangesALiveRecord:
    async def test_it_says_whether_anything_was_updated(self) -> None:
        store = InMemoryPersonalOsStore()
        record = _record(title="a")
        await store.put(record)
        assert await store.update(record.with_fields({"title": "b"}, updated_at=NOW)) is True

    async def test_a_deleted_record_is_not_brought_back(self) -> None:
        store = InMemoryPersonalOsStore()
        record = _record(title="a")
        await store.put(record)
        await store.delete(record.id, owner_id=USER)

        assert await store.update(record.with_fields({"title": "b"}, updated_at=NOW)) is False
        assert await store.get(record.id, owner_id=USER) is None
        assert await store.list_for_owner(USER) == []

    async def test_another_owners_record_is_not_touched(self) -> None:
        store = InMemoryPersonalOsStore()
        record = _record(title="mine")
        await store.put(record)
        stolen = PersonalOsRecord(id=record.id, owner_id=OTHER, kind=record.kind,
                                  fields={"title": "theirs"}, created_at=NOW, updated_at=NOW)

        assert await store.update(stolen) is False
        assert (await store.get(record.id, owner_id=USER)).fields["title"] == "mine"

    async def test_a_health_day_cannot_be_moved_onto_a_day_that_has_one(self) -> None:
        store = InMemoryPersonalOsStore()
        a = _record(RecordKind.HEALTH_RECORD, record_date="2026-09-01", water_ml=100)
        b = _record(RecordKind.HEALTH_RECORD, record_date="2026-09-02", water_ml=200)
        await store.put(a)
        await store.put(b)

        with pytest.raises(ValidationError):
            await store.update(b.with_fields({"record_date": "2026-09-01"}, updated_at=NOW))
        assert (await store.get(b.id, owner_id=USER)).fields["record_date"] == "2026-09-02"


class _VanishingStore(InMemoryPersonalOsStore):
    """Deletes the record the moment the tool has looked it up: the user deleted it in the app
    between the agent's read and its write."""

    vanish = False

    async def get(self, record_id, *, owner_id):
        found = await super().get(record_id, owner_id=owner_id)
        if self.vanish and found is not None:
            await super().delete(record_id, owner_id=owner_id)
        return found


def _ctx() -> ToolContext:
    return ToolContext(user_id=USER, correlation_id="c", deadline_s=30.0)


class TestTheToolsAreHonest:
    async def test_updating_a_record_deleted_meanwhile_does_not_say_updated(self) -> None:
        store = _VanishingStore()
        tools = {t.spec.name: t for t in build_personal_os_crud_tools(store)}
        created = await tools["create_task"].execute({"title": "write report"}, _ctx())
        record_id = created.rstrip(".").split()[-1]
        store.vanish = True

        reply = await tools["update_task"].execute(
            {"record_id": record_id, "title": "write the report"}, _ctx())

        assert "Updated" not in reply
        assert "No task found" in reply
        assert await store.list_for_owner(USER) == []

    async def test_a_store_that_refuses_the_values_says_why(self) -> None:
        store = InMemoryPersonalOsStore()
        tools = {t.spec.name: t for t in build_personal_os_crud_tools(store)}
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 100}, _ctx())
        created = await tools["create_health_record"].execute(
            {"record_date": "2026-09-02", "water_ml": 200}, _ctx())
        record_id = created.rstrip(".").split()[-1]

        with pytest.raises(ToolExecutionError) as caught:
            await tools["update_health_record"].execute(
                {"record_id": record_id, "record_date": "2026-09-01"}, _ctx())
        assert "conflict" in caught.value.message
