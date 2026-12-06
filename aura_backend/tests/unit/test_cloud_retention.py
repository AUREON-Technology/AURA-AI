"""WP-07: the 30-day purge, delete-with-records, and erasure of cloud sessions (ADR-072 decision 4).

Everything on a ``FrozenClock`` -- no test waits. The vendor side is the stand-in broker, never the
real one, and nothing here touches real data.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from aura_core.adapters.cache_turn_run_log import CacheTurnRunLog
from aura_core.adapters.cloud_sessions import InMemoryCloudSessionStore
from aura_core.config.settings import CloudRetentionSettings
from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload, RETENTION_DAYS, retention_cutoff
from aura_core.llm.cache import InMemoryCache
from aura_core.tools.cloud_retention import CloudSessionRetention

from ._fake_sandbox_broker import FakeSandboxBroker
from .test_cloud_capacity import ANA, BEN, Rig
from aura_core.tools.cloud_limits import CloudLimits

DAY = 86400.0


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def rig(broker):
    built = Rig(broker, limits=CloudLimits(), per_user_workspaces=4, per_user_running=4)
    await built.agree(ANA, BEN)
    yield built
    await built.runner.close()


class World:
    """Sessions + turn logs + a chat table + (optionally) the real workspace manager."""

    def __init__(self, clock, *, enabled=True, dry_run=False, manager=None, batch_limit=200) -> None:
        self.clock = clock
        self.store = InMemoryCloudSessionStore()
        self.cache = InMemoryCache(max_entries=10_000)
        self.logs = CacheTurnRunLog(self.cache, clock=clock.now)
        self.chats: set[tuple[str, str]] = set()
        self.chat_fails = False
        self.manager = manager
        self.settings = CloudRetentionSettings(enabled=enabled, dry_run=dry_run, batch_limit=batch_limit)

        async def clear_chat(owner: str, session_id: str) -> None:
            if self.chat_fails:
                raise RuntimeError("transcript store is down")
            self.chats.discard((owner, session_id))

        self.retention = CloudSessionRetention(
            store=self.store, clock=clock, settings=self.settings, turn_logs=lambda: self.logs,
            clear_chat=clear_chat, workspaces=lambda: self.manager)

    async def session(self, owner: str, repo: str, sid: str, *, archived: bool = False) -> CloudSession:
        at = self.clock.now()
        made, _ = await self.store.create_or_get(CloudSession(
            session_id=sid, owner_id=owner, repo=repo, status="done", created_at=at, updated_at=at,
            last_activity_at=at, payload=CloudSessionPayload(title=sid, text="secret code")))
        if archived:
            await self.store.archive(owner, sid, at)
        self.chats.add((owner, sid))
        run = f"run-{owner}-{sid}"
        await self.logs.open(run, owner, f"{owner}:{sid}")
        await self.logs.append(run, "token", {"text": "output"})
        await self.logs.finish(run, "done")
        return made

    async def has_run(self, owner: str, sid: str) -> bool:
        return await self.logs.meta(f"run-{owner}-{sid}") is not None

    async def ids(self, owner: str | None = None) -> set[str]:
        return {r.session_id for r in await self.store.list_refs(owner_id=owner, limit=1000)}


@pytest.fixture
def world(clock):
    return World(clock)


class TestDefaults:
    def test_the_purge_defaults_to_dry_run_and_off(self) -> None:
        defaults = CloudRetentionSettings()
        assert defaults.enabled is False and defaults.dry_run is True and defaults.deletes is False
        assert defaults.retention_days == RETENTION_DAYS == 30

    @pytest.mark.parametrize("enabled,dry_run,deletes", [(False, True, False), (True, True, False),
                                                         (False, False, False), (True, False, True)])
    def test_both_switches_must_be_changed_to_delete(self, enabled, dry_run, deletes) -> None:
        assert CloudRetentionSettings(enabled=enabled, dry_run=dry_run).deletes is deletes

    def test_the_environment_defaults_are_dry(self, monkeypatch) -> None:
        for name in ("AURA_CLOUD_RETENTION_ENABLED", "AURA_CLOUD_RETENTION_DRY_RUN"):
            monkeypatch.delenv(name, raising=False)
        assert CloudRetentionSettings.from_env().deletes is False

    async def test_a_dry_run_reports_and_deletes_nothing(self, clock) -> None:
        w = World(clock, enabled=True, dry_run=True)
        await w.session("ana", "acme/app", "old")
        clock.advance(40 * DAY)

        summary = await w.retention.run_once()

        assert summary["mode"] == "dry_run" and summary["candidates"] == 1 and summary["deleted"] == 0
        assert await w.ids() == {"old"} and ("ana", "old") in w.chats and await w.has_run("ana", "old")

    async def test_enabled_alone_does_not_delete(self, clock) -> None:
        w = World(clock, enabled=True, dry_run=True)
        await w.session("ana", "acme/app", "old")
        clock.advance(90 * DAY)
        assert (await w.retention.run_once())["deleted"] == 0
        assert await w.ids() == {"old"}

    async def test_a_forced_dry_run_overrides_enforcing_settings(self, clock) -> None:
        w = World(clock)  # enabled, not dry-run: would delete
        await w.session("ana", "acme/app", "old")
        clock.advance(40 * DAY)
        summary = await w.retention.run_once(force_dry_run=True)
        assert summary["mode"] == "dry_run" and await w.ids() == {"old"}


class TestTheThirtyDayBoundary:
    def test_the_cutoff_is_thirty_days_back(self, clock) -> None:
        assert retention_cutoff(clock.now()) == clock.now() - timedelta(days=30)

    async def test_29_days_stays_and_31_days_goes(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        clock.advance(29 * DAY)
        assert (await world.retention.run_once())["deleted"] == 0
        assert await world.ids() == {"s1"} and ("ana", "s1") in world.chats and await world.has_run("ana", "s1")

        clock.advance(2 * DAY)  # 31 days since the last activity
        summary = await world.retention.run_once()

        assert summary["deleted"] == 1 and summary["mode"] == "enforce"
        assert await world.ids() == set()
        assert ("ana", "s1") not in world.chats, "the chat goes with the session"
        assert not await world.has_run("ana", "s1"), "and so do its turn logs"

    async def test_exactly_30_days_is_due(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        clock.advance(30 * DAY)
        assert (await world.retention.run_once())["deleted"] == 1

    async def test_activity_resets_the_clock(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        clock.advance(25 * DAY)
        await world.store.update("ana", "s1", at=clock.now())  # a turn ran
        clock.advance(25 * DAY)  # 50 days since creation, 25 since the activity
        assert (await world.retention.run_once())["deleted"] == 0
        clock.advance(6 * DAY)
        assert (await world.retention.run_once())["deleted"] == 1

    async def test_an_archived_session_is_purged_by_its_last_activity_not_its_archiving(self, world, clock) -> None:
        await world.session("ana", "acme/app", "old", archived=True)
        clock.advance(31 * DAY)
        assert (await world.retention.run_once())["deleted"] == 1

    async def test_a_session_with_a_turn_still_running_is_skipped(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        assert await world.logs.claim_session("ana:s1", "live-run", ttl_s=3600)
        clock.advance(40 * DAY)
        summary = await world.retention.run_once()
        assert summary["skipped_running"] == 1 and summary["deleted"] == 0 and await world.ids() == {"s1"}

    async def test_it_is_idempotent_and_a_rerun_finds_nothing(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        await world.session("ben", "acme/app", "s2")
        clock.advance(31 * DAY)
        first = await world.retention.run_once()
        second = await world.retention.run_once()
        assert first["deleted"] == 2
        assert second["candidates"] == 0 and second["deleted"] == 0 and second["failed"] == 0

    async def test_a_backlog_drains_in_batches(self, clock) -> None:
        w = World(clock, batch_limit=2)
        for n in range(5):
            await w.session("ana", f"acme/r{n}", f"s{n}")
        clock.advance(31 * DAY)
        first = await w.retention.run_once()
        assert first["candidates"] == 2 and first["more"] is True and first["deleted"] == 2
        await w.retention.run_once()
        last = await w.retention.run_once()
        assert last["more"] is False and await w.ids() == set()

    async def test_status_says_when_the_last_pass_finished(self, world) -> None:
        assert world.retention.status()["last_finished_at"] is None
        await world.retention.run_once()
        status = world.retention.status()
        assert status["last_finished_at"] is not None and status["deletes"] is True


class TestFailures:
    async def test_a_chat_that_cannot_be_deleted_keeps_the_record_and_is_reported(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        clock.advance(31 * DAY)
        world.chat_fails = True
        summary = await world.retention.run_once()
        assert summary["failed"] == 1 and summary["deleted"] == 0
        assert await world.ids() == {"s1"}, "the record is the pointer a retry needs"

        world.chat_fails = False
        retry = await world.retention.run_once()
        assert retry["deleted"] == 1 and await world.ids() == set()

    async def test_one_failure_does_not_stop_the_rest(self, world, clock) -> None:
        await world.session("ana", "acme/a", "bad")
        await world.session("ben", "acme/b", "good")
        clock.advance(31 * DAY)
        original = world.retention._clear_chat

        async def flaky(owner: str, session_id: str) -> None:
            if session_id == "bad":
                raise RuntimeError("boom")
            await original(owner, session_id)

        world.retention._clear_chat = flaky
        summary = await world.retention.run_once()
        assert summary["deleted"] == 1 and summary["failed"] == 1 and await world.ids() == {"bad"}

    async def test_a_turn_log_that_survives_its_delete_is_an_error_not_a_success(self, world, clock) -> None:
        await world.session("ana", "acme/app", "s1")
        clock.advance(31 * DAY)

        async def refuse(key: str) -> None:  # the cache swallows its own errors, as the port says
            return None

        world.cache.delete = refuse
        summary = await world.retention.run_once()
        assert summary["failed"] == 1 and await world.ids() == {"s1"}


class TestVendorObjects:
    async def _with_workspace(self, rig, clock_world: World, user, repo: str, sid: str):
        opened = await rig.boot(user, repo)
        await rig.manager.end_turn(user, [repo])  # a saved checkpoint at the vendor
        await clock_world.session(user.value, repo, sid)
        return opened

    async def test_deleting_the_last_session_for_a_repo_removes_its_workspace_and_checkpoint(self, rig) -> None:
        w = World(rig.clock, manager=rig.manager)
        await self._with_workspace(rig, w, ANA, "ana/one", "a1")
        assert len(rig.broker.checkpoints) == 1

        result = await w.retention.delete_session("ana", "a1")

        assert result == {"session_id": "a1", "deleted": True, "workspace": "removed"}
        assert rig.broker.checkpoints == {} and rig.broker.sandboxes == {}
        assert await rig.workspaces.list_for_user(ANA) == []

    async def test_a_sibling_session_for_the_same_repo_keeps_the_workspace(self, rig) -> None:
        w = World(rig.clock, manager=rig.manager)
        await self._with_workspace(rig, w, ANA, "ana/one", "old")
        await w.store.archive("ana", "old", rig.clock.now())
        await w.session("ana", "Ana/One", "new")  # the open one: same repo, other spelling

        result = await w.retention.delete_session("ana", "old")

        assert result["deleted"] is True and result["workspace"] == "kept"
        assert len(rig.broker.checkpoints) == 1 and len(await rig.workspaces.list_for_user(ANA)) == 1

    async def test_a_vendor_refusal_is_reported_and_does_not_undo_the_local_deletion(self, rig, broker) -> None:
        w = World(rig.clock, manager=rig.manager)
        await self._with_workspace(rig, w, ANA, "ana/one", "a1")
        real = rig.manager.destroy

        async def refused(workspace) -> None:
            raise RuntimeError("vendor says no")

        rig.manager.destroy = refused
        result = await w.retention.delete_session("ana", "a1")

        assert result["deleted"] is True and result["workspace"] == "failed"
        assert await w.ids() == set() and ("ana", "a1") not in w.chats
        # The manager's own record is still there, so the reaper and the orphan sweep retry it.
        assert len(await rig.workspaces.list_for_user(ANA)) == 1 and len(rig.broker.checkpoints) == 1
        rig.manager.destroy = real

    async def test_a_purge_reports_workspace_failures_in_the_summary(self, rig) -> None:
        w = World(rig.clock, manager=rig.manager)
        await self._with_workspace(rig, w, ANA, "ana/one", "a1")

        async def refused(workspace) -> None:
            raise RuntimeError("vendor says no")

        rig.manager.destroy = refused
        rig.clock.advance(31 * DAY)
        summary = await w.retention.run_once()
        assert summary["deleted"] == 1 and summary["workspace_failed"] == 1

    async def test_another_persons_workspace_is_never_touched(self, rig) -> None:
        w = World(rig.clock, manager=rig.manager)
        await self._with_workspace(rig, w, ANA, "shared/repo", "a1")
        await self._with_workspace(rig, w, BEN, "shared/repo", "b1")  # same repo name, other owner
        ben_checkpoints = {r.checkpoint_name for r in await rig.records.list_for_owner("ben")}

        await w.retention.delete_session("ana", "a1")

        assert {r.checkpoint_name for r in await rig.records.list_for_owner("ben")} == ben_checkpoints
        assert set(rig.broker.checkpoints) == ben_checkpoints
        assert len(await rig.workspaces.list_for_user(BEN)) == 1 and await w.ids("ben") == {"b1"}


class TestDeleteSessionIsOwnerScoped:
    async def test_another_persons_session_is_not_found_and_nothing_is_deleted(self, world) -> None:
        await world.session("ana", "acme/app", "a1")
        assert await world.retention.delete_session("ben", "a1") is None
        assert await world.ids() == {"a1"} and ("ana", "a1") in world.chats and await world.has_run("ana", "a1")

    async def test_an_unknown_session_is_not_found(self, world) -> None:
        assert await world.retention.delete_session("ana", "nope") is None

    async def test_one_persons_log_index_never_reaches_anothers_runs(self, world) -> None:
        await world.session("ana", "acme/app", "same-id")
        await world.session("ben", "acme/app", "same-id")  # the same session id, another owner
        assert await world.logs.purge_session("ana", "same-id") == 1
        assert not await world.has_run("ana", "same-id") and await world.has_run("ben", "same-id")

    async def test_a_poisoned_index_entry_cannot_delete_a_run_of_another_owner(self, world) -> None:
        await world.session("ben", "acme/app", "b1")
        # An index under Ana's key that names Ben's run (as a bug or an attack might write it).
        await world.cache.append_capped("aura:turnrun:v1:session:ana:x:runs", b"run-ben-b1", max_len=10, ttl_s=60)
        await world.logs.purge_session("ana", "x")
        assert await world.has_run("ben", "b1")


class TestErasure:
    async def test_every_session_of_the_person_goes_archived_ones_too_and_nobody_elses(self, world) -> None:
        await world.session("ana", "acme/a", "a1")
        await world.session("ana", "acme/b", "a2", archived=True)
        await world.session("ben", "acme/a", "b1")

        removed = await world.retention.erase_owner("ana")

        assert removed == 2
        assert await world.ids("ana") == set() and await world.ids("ben") == {"b1"}
        assert not await world.has_run("ana", "a1") and not await world.has_run("ana", "a2")
        assert await world.has_run("ben", "b1") and ("ben", "b1") in world.chats
        assert {c for c in world.chats if c[0] == "ana"} == set()

    async def test_it_raises_when_a_session_cannot_be_removed_so_the_account_is_kept(self, world) -> None:
        await world.session("ana", "acme/a", "a1")
        world.chat_fails = True
        with pytest.raises(RuntimeError):
            await world.retention.erase_owner("ana")
        assert await world.ids("ana") == {"a1"}

    async def test_a_second_erasure_finds_nothing(self, world) -> None:
        await world.session("ana", "acme/a", "a1")
        assert await world.retention.erase_owner("ana") == 1
        assert await world.retention.erase_owner("ana") == 0

    async def test_account_erasure_removes_sessions_and_vendor_objects_through_the_real_path(
        self, rig, container
    ) -> None:
        """``_erase_core`` against the in-memory container, with the stand-in broker behind it."""
        from api.admin_platform import _erase_core

        w = World(rig.clock, manager=rig.manager)
        await rig.boot(ANA, "ana/one")
        await rig.manager.end_turn(ANA, ["ana/one"])
        await rig.boot(BEN, "ben/one")
        await rig.manager.end_turn(BEN, ["ben/one"])
        await w.session("ana", "ana/one", "a1")
        await w.session("ben", "ben/one", "b1")
        ben_checkpoints = {r.checkpoint_name for r in await rig.records.list_for_owner("ben")}

        container.workspace_manager = rig.manager
        container.cloud_sandbox_runner = rig.runner
        container.cloud_retention = w.retention

        counts, failed = await _erase_core(container, "ana", set())

        assert failed == [], failed
        assert counts["cloud_sessions"] == 1 and counts["cloud_sandboxes"] >= 1
        assert await w.ids("ana") == set() and not await w.has_run("ana", "a1")
        assert set(rig.broker.checkpoints) == ben_checkpoints, "only Ben's checkpoint remains at the vendor"
        assert await w.ids("ben") == {"b1"} and await w.has_run("ben", "b1")

    async def test_erasure_reports_a_failing_session_step_instead_of_swallowing_it(self, container, clock) -> None:
        from api.admin_platform import _erase_core

        w = World(clock)
        await w.session("ana", "acme/a", "a1")
        w.chat_fails = True
        container.cloud_retention = w.retention

        counts, failed = await _erase_core(container, "ana", set())

        assert "cloud_sessions" in failed and "cloud_sessions" not in counts
        assert await w.ids("ana") == {"a1"}


class TestTurnLogIndex:
    async def test_runs_opened_for_a_session_are_found_and_removed(self, clock) -> None:
        cache = InMemoryCache(max_entries=1000)
        log = CacheTurnRunLog(cache, clock=clock.now)
        for run in ("r1", "r2"):
            await log.open(run, "ana", "ana:s1")
            await log.append(run, "token", {"text": "x"})
        await log.open("r3", "ana", "ana:other")

        assert await log.purge_session("ana", "s1") == 2
        assert await log.meta("r1") is None and await log.meta("r2") is None and await log.meta("r3") is not None
        assert await log.purge_session("ana", "s1") == 0  # idempotent

    async def test_a_session_with_no_runs_is_a_noop(self, clock) -> None:
        log = CacheTurnRunLog(InMemoryCache(max_entries=100), clock=clock.now)
        assert await log.purge_session("ana", "never") == 0

    def test_a_turn_log_session_key_matches_the_one_the_api_builds(self) -> None:
        from aura_core.api.turn_runs import _session_key
        from aura_core.domain.cloud_sessions import turn_log_session_key

        assert turn_log_session_key("ana", "s1") == _session_key("ana", "s1")


