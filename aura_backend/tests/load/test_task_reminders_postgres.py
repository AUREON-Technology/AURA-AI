"""Task reminders against a real Postgres (migration 0073, ADR-091).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` is set. ``tests/unit/test_task_reminders.py`` proves
the rules; this proves the SQL: which rows are due, that a reminder is taken once however many processes look, that
a series moved by the person starts from its new time, and that none of it looks like an edit to a device.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.postgres_store import PostgresPool
from aura_core.adapters.postgres_task_reminders import PostgresTaskReminderStore
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
NOW = datetime(2026, 12, 30, 7, 0, 5, tzinfo=timezone.utc)  # 09:00:05 in Cairo
NINE = NOW - timedelta(seconds=5)
DAY = timedelta(days=1)


@pytest.fixture
async def pool():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "reminders") as url:
        opened = PostgresPool(url, min_size=4, max_size=4)
        conn_pool = await opened._get_pool()
        await conn_pool.execute(
            "INSERT INTO users (id, auth_subject, email, display_name, timezone) "
            "VALUES ($1, 'alice', 'a@example.com', '', 'Africa/Cairo')", uuid.uuid4())
        yield opened
        await opened.close()


async def _task(pool, **columns) -> str:
    db = await pool._get_pool()
    row_id = uuid.uuid4()
    names = ["id", "user_id", "title_enc", *columns]
    owner = await db.fetchval("SELECT id FROM users WHERE auth_subject = 'alice'")
    values = [row_id, owner, "x", *columns.values()]
    await db.execute(
        f"INSERT INTO tasks ({', '.join(names)}) VALUES ({', '.join(f'${i + 1}' for i in range(len(values)))})", *values)
    return str(row_id)


async def _set(pool, task: str, **columns) -> None:
    db = await pool._get_pool()
    sets = ", ".join(f"{name} = ${i + 2}" for i, name in enumerate(columns))
    await db.execute(f"UPDATE tasks SET {sets} WHERE id = $1", uuid.UUID(task), *columns.values())


async def _due(pool, now: datetime = NOW) -> list[tuple[str, str, datetime]]:
    alerts, _ = await PostgresTaskReminderStore("", pool=pool).claim_due(now, limit=100)
    return [(a.owner_id, a.task_id, a.at) for a in alerts]


async def test_only_what_is_due_and_open_is_taken_and_only_once(pool) -> None:
    due = await _task(pool, remind_at=NINE)
    await _task(pool, remind_at=NOW + timedelta(minutes=1))
    await _task(pool, remind_at=NINE, completed_at=NOW)
    await _task(pool, remind_at=NINE, deleted_at=NOW)
    await _task(pool, due_date=NINE)

    assert await _due(pool) == [("alice", due, NINE)]
    assert await _due(pool, NOW + DAY) != [("alice", due, NINE)]


async def test_a_reminder_moved_later_alerts_again(pool) -> None:
    task = await _task(pool, remind_at=NINE)
    await _due(pool)
    await _set(pool, task, remind_at=NINE + timedelta(hours=2))
    assert await _due(pool, NOW + timedelta(hours=1)) == []
    assert await _due(pool, NOW + timedelta(hours=2)) == [("alice", task, NINE + timedelta(hours=2))]


async def test_a_repeating_one_comes_round_until_it_is_changed(pool) -> None:
    task = await _task(pool, remind_at=NINE, repeat_rule="daily")
    assert await _due(pool) == [("alice", task, NINE)]
    assert await _due(pool, NOW + timedelta(hours=1)) == []
    assert await _due(pool, NOW + DAY) == [("alice", task, NINE + DAY)]

    later = NINE + 3 * DAY + timedelta(hours=4)  # the person moves it: the old next time must not fire
    await _set(pool, task, remind_at=later)
    assert await _due(pool, NOW + 2 * DAY) == []
    assert await _due(pool, later) == [("alice", task, later)]

    await _set(pool, task, repeat_rule=None)
    assert await _due(pool, later + DAY) == []


async def test_a_very_late_one_is_marked_and_not_sent(pool) -> None:
    await _task(pool, remind_at=NOW - 2 * DAY)
    store = PostgresTaskReminderStore("", pool=pool)
    assert await store.claim_due(NOW, limit=100) == ([], 1)
    assert await store.claim_due(NOW, limit=100) == ([], 0)


async def test_processes_looking_at_once_take_each_reminder_once(pool) -> None:
    tasks = {await _task(pool, remind_at=NINE) for _ in range(40)}
    store = PostgresTaskReminderStore("", pool=pool)
    taken = await asyncio.gather(*(store.claim_due(NOW, limit=15) for _ in range(6)))
    ids = [a.task_id for alerts, _ in taken for a in alerts]
    assert len(ids) == len(set(ids)) and set(ids) <= tasks
    ids += [a.task_id for a in (await store.claim_due(NOW, limit=100))[0]]
    assert sorted(ids) == sorted(tasks)


async def test_it_is_not_an_edit_to_any_device(pool) -> None:
    task = await _task(pool, remind_at=NINE)
    db = await pool._get_pool()
    read = "SELECT sync_txid, updated_at, client_updated_at, remind_at FROM tasks WHERE id = $1"
    before = await db.fetchrow(read, uuid.UUID(task))
    await _due(pool)
    assert await db.fetchrow(read, uuid.UUID(task)) == before


async def test_the_look_uses_its_indexes(pool) -> None:
    db = await pool._get_pool()
    names = {r["indexname"]: r["indexdef"] for r in await db.fetch(
        "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'tasks' AND indexname LIKE 'ix_tasks_reminder%'")}
    assert set(names) == {"ix_tasks_reminder_due", "ix_tasks_reminder_next"}
    async with db.acquire() as conn, conn.transaction():
        await conn.execute("SET LOCAL enable_seqscan = off")
        from aura_core.adapters.postgres_task_reminders import _DUE
        plan = "\n".join(r[0] for r in await conn.fetch("EXPLAIN " + _DUE, NOW, 100))
    assert "ix_tasks_reminder_due" in plan and "ix_tasks_reminder_next" in plan, plan
