"""Remote control (migrations 0044/0045) against a real Postgres.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN. The database is
built by ``alembic upgrade head``. What the in-memory store cannot show: a key is spent once even
when two workers (two pools) redeem it at the same instant, revoking a link cascades in SQL,
sequence numbers stay gapless under concurrent appends, JSONB blocks and timestamptz round-trip, and
the engineer-run and notification-settings columns added by 0045 are read and written.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.postgres_engineer_runs import PostgresEngineerRunStore
from aura_core.adapters.postgres_notifications import PostgresNotificationSettingsStore
from aura_core.adapters.postgres_remote_control import PostgresRemoteControlStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.engineering import EngineerRun
from aura_core.domain.errors import ConflictError
from aura_core.domain.identifiers import EngineerRunId, UserId
from aura_core.domain.notifications import NotificationSettings, QuietHours
from aura_core.domain.remote import DeviceLink, FileChange, PairingKey, RemoteProject, RemoteSession
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
T0 = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
async def stores():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "remote_control") as url:
        a, b = PostgresPool(url, min_size=1, max_size=3), PostgresPool(url, min_size=1, max_size=3)
        try:
            yield url, PostgresRemoteControlStore(url, pool=a), PostgresRemoteControlStore(url, pool=b), a
        finally:
            await a.close()
            await b.close()


def _link(link_id: str = "l1", owner: str = "alice") -> DeviceLink:
    return DeviceLink(link_id=link_id, owner_id=owner, device_name="PC", platform="windows", created_at=T0,
                      desktop_seen_at=T0, idle_timeout_minutes=30)


async def test_a_key_is_spent_once_across_workers(stores) -> None:
    _, a, b, _ = stores
    await a.create_key(PairingKey("p1", "alice", "A7K92XMNPQR3", T0, T0 + timedelta(minutes=10), phone_name="Pixel"))
    results = await asyncio.gather(
        a.link_with_key("alice", "A7K92XMNPQR3", _link("l1"), T0), b.link_with_key("alice", "A7K92XMNPQR3", _link("l2"), T0))
    assert sorted(r is None for r in results) == [False, True]
    won = next(r for r in results if r is not None)
    assert won.phone_name == "Pixel" and (await a.get_key("alice", "p1")).status == "linked"
    assert await b.link_with_key("bob", "A7K92XMNPQR3", _link("l3", "bob"), T0) is None


async def test_pairing_again_reuses_the_link_and_the_limit_leaves_the_key_unspent(stores) -> None:
    _, a, b, _ = stores
    expires = T0 + timedelta(minutes=10)
    await a.create_key(PairingKey("p1", "alice", "AAAAAAAAAAAA", T0, expires))
    first = await a.link_with_key("alice", "AAAAAAAAAAAA", _link("l1"), T0, max_links=1)
    await a.upsert_session(RemoteSession("alice", "l1", "s1", "p", "t", "running", T0, T0))
    later = T0 + timedelta(minutes=5)
    await a.create_key(PairingKey("p2", "alice", "BBBBBBBBBBBB", T0, expires))
    again = await b.link_with_key(
        "alice", "BBBBBBBBBBBB", replace(_link("l2"), desktop_seen_at=later, idle_timeout_minutes=None), later, max_links=1)
    assert again.link_id == first.link_id == "l1" and again.created_at == T0
    [stored] = await a.list_links("alice")
    assert stored == again and stored.phone_seen_at == later and stored.idle_timeout_minutes == 30
    assert (await a.get_key("alice", "p2")).link_id == "l1" and await a.get_session("alice", "s1") is not None
    # A NULL platform matches a NULL platform, not "windows".
    await a.create_key(PairingKey("p3", "alice", "CCCCCCCCCCCC", T0, expires))
    with pytest.raises(ConflictError):
        await a.link_with_key("alice", "CCCCCCCCCCCC", replace(_link("l3"), platform=None), T0, max_links=1)
    assert (await b.get_key("alice", "p3")).status == "pending"
    assert (await a.link_with_key("alice", "CCCCCCCCCCCC", replace(_link("l3"), platform=None), T0, max_links=2)).link_id == "l3"
    await a.create_key(PairingKey("p4", "alice", "DDDDDDDDDDDD", T0, expires))
    assert (await a.link_with_key("alice", "DDDDDDDDDDDD", replace(_link("l4"), platform=None), T0, max_links=2)).link_id == "l3"


async def test_expiry_cancellation_and_counts(stores) -> None:
    _, a, _, _ = stores
    await a.create_key(PairingKey("p1", "alice", "AAAAAAAAAAAA", T0, T0 + timedelta(minutes=10)))
    await a.create_key(PairingKey("p2", "alice", "BBBBBBBBBBBB", T0, T0 + timedelta(minutes=10)))
    assert (await a.get_key("alice", "p1")).status == "cancelled"
    assert await a.link_with_key("alice", "BBBBBBBBBBBB", _link(), T0 + timedelta(minutes=11)) is None
    assert await a.keys_created_since("alice", T0 - timedelta(seconds=1)) == 2
    await a.note_failed_accept("alice", T0)
    assert await a.failed_accepts_since("alice", T0 - timedelta(minutes=10)) == 1
    assert await a.failed_accepts_since("bob", T0 - timedelta(minutes=10)) == 0


async def test_revoking_a_link_cascades_and_other_owners_see_nothing(stores) -> None:
    _, a, b, _ = stores
    await a.create_key(PairingKey("p1", "alice", "AAAAAAAAAAAA", T0, T0 + timedelta(minutes=10)))
    link = await a.link_with_key("alice", "AAAAAAAAAAAA", _link(), T0)
    await a.upsert_project(RemoteProject("alice", link.link_id, "p", "aura", T0, file_count=12, branch="main"))
    s = await a.upsert_session(RemoteSession("alice", link.link_id, "s1", "p", "t", "running", T0, T0))
    await a.append_events("alice", "s1", [{"kind": "message", "role": "user", "text": "hi", "blocks": [{"type": "x", "n": 1}]}], T0)
    await a.save_file("alice", "s1", FileChange("a.py", 2, 1, "@@", T0, content="x"))
    await a.add_command("alice", "s1", "c1", "message", "go", T0)
    assert await b.get_session("bob", "s1") is None and await b.list_links("bob") == []
    assert (await b.list_projects("alice"))[0].file_count == 12
    assert await a.delete_link("bob", link.link_id) is False
    assert await a.delete_link("alice", link.link_id) is True
    assert await b.get_session("alice", s.session_id) is None
    assert await b.list_events("alice", "s1", after=0, limit=10) == []
    assert await b.get_file("alice", "s1", "a.py") is None and await b.list_commands("alice", "s1", after=0, limit=10) == []


async def test_events_are_gapless_under_concurrent_appends_and_round_trip(stores) -> None:
    _, a, b, _ = stores
    await a.create_key(PairingKey("p1", "alice", "AAAAAAAAAAAA", T0, T0 + timedelta(minutes=10)))
    link = await a.link_with_key("alice", "AAAAAAAAAAAA", _link(), T0)
    await a.upsert_session(RemoteSession("alice", link.link_id, "s1", "p", "t", "running", T0, T0))
    await asyncio.gather(*(
        (a if i % 2 else b).append_events("alice", "s1", [{"kind": "step", "text": f"e{i}"}, {"kind": "step", "text": f"f{i}"}], T0)
        for i in range(10)))
    events = await a.list_events("alice", "s1", after=0, limit=100)
    assert [e.seq for e in events] == list(range(1, 21))
    await a.append_events("alice", "s1", [{"kind": "output", "blocks": [{"type": "command", "exit_code": 1}],
                                           "file": {"path": "a", "added": 1, "removed": 0}}], T0)
    last = (await a.list_events("alice", "s1", after=20, limit=5))[0]
    assert last.blocks[0]["exit_code"] == 1 and last.file == {"path": "a", "added": 1, "removed": 0} and last.at == T0
    cmds = await asyncio.gather(*(b.add_command("alice", "s1", f"c{i}", "message", "x", T0) for i in range(5)))
    assert sorted(c.seq for c in cmds) == [1, 2, 3, 4, 5]
    stats = await a.session_stats("alice", "s1")
    assert stats["last_seq"] == 21 and stats["files_changed"] == 0


async def test_link_updates_and_file_upsert(stores) -> None:
    _, a, _, _ = stores
    await a.create_key(PairingKey("p1", "alice", "AAAAAAAAAAAA", T0, T0 + timedelta(minutes=10)))
    link = await a.link_with_key("alice", "AAAAAAAAAAAA", _link(), T0)
    await a.save_link(replace(link, idle_timeout_minutes=None, phone_seen_at=T0 + timedelta(minutes=1)))
    got = await a.get_link("alice", link.link_id)
    assert got.idle_timeout_minutes is None and got.phone_seen_at == T0 + timedelta(minutes=1)
    await a.upsert_session(RemoteSession("alice", link.link_id, "s1", "p", "t", "running", T0, T0))
    again = await a.upsert_session(RemoteSession("alice", link.link_id, "s1", "p", "t2", "done", T0 + timedelta(hours=1), T0 + timedelta(hours=1)))
    assert again.created_at == T0 and again.title == "t2" and again.status == "done"
    await a.save_file("alice", "s1", FileChange("a.py", 1, 0, "d1", T0, content="one"))
    await a.save_file("alice", "s1", FileChange("a.py", 5, 2, "d2", T0, content="two"))
    assert (await a.get_file("alice", "s1", "a.py")).content == "two"
    [listed] = await a.list_files("alice", "s1")
    assert (listed.added, listed.removed, listed.diff, listed.content) == (5, 2, "", None)


async def test_engineer_run_detail_and_notification_settings_columns(stores) -> None:
    url, _, _, pool = stores
    runs = PostgresEngineerRunStore(url, pool=pool)
    run = EngineerRun(id=EngineerRunId("r1"), user_id=UserId("alice"), turn_id="t", correlation_id="c", persona="engineer",
                      tool="edit_file", call_id="c1", status="succeeded", created_at=T0, updated_at=T0,
                      path="a.py", added=2, removed=1, diff="@@", blocks=({"type": "diff", "path": "a.py"},))
    plain = EngineerRun(id=EngineerRunId("r2"), user_id=UserId("alice"), turn_id="t", correlation_id="c", persona="engineer",
                        tool="calculator", call_id="c2", status="succeeded", created_at=T0, updated_at=T0)
    await runs.record(run)
    await runs.record_many([plain])
    got = await runs.get_for_user(UserId("alice"), "r1")
    assert (got.path, got.added, got.removed, got.diff) == ("a.py", 2, 1, "@@") and got.blocks[0]["type"] == "diff"
    assert (await runs.get_for_user(UserId("alice"), "r2")).blocks == ()
    assert await runs.get_for_user(UserId("bob"), "r1") is None
    settings = PostgresNotificationSettingsStore(url, pool=pool)
    assert await settings.get(UserId("alice")) is None
    q = QuietHours(enabled=True, start="22:30", end="06:15", timezone="Africa/Cairo")
    await settings.put(UserId("alice"), NotificationSettings(disabled_kinds=frozenset({"run_failed"}), push_enabled=False, quiet_hours=q), at=T0)
    back = await settings.get(UserId("alice"))
    assert back.push_enabled is False and back.quiet_hours == q and back.disabled_kinds == {"run_failed"} and back.updated_at == T0
