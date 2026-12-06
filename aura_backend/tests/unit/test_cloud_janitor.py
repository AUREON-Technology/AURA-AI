"""The janitor and the orphan sweep, over the stand-in broker. Idempotent, and it never removes
what a record names or what is too young to have been recorded yet."""

from __future__ import annotations

import pytest

from aura_core.domain.engineering import WorkspaceStatus
from aura_core.tools.cloud_janitor import CloudSandboxJanitor
from aura_core.tools.cloud_limits import CloudLimits

from ._fake_sandbox_broker import FakeSandboxBroker
from .test_cloud_capacity import ANA, BEN, Rig


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def rig(broker):
    built = Rig(broker, limits=CloudLimits())
    await built.agree(ANA, BEN)
    built.janitor = CloudSandboxJanitor(
        manager=built.manager, runner=built.runner, store=built.metered, clock=built.clock,
        orphan_grace_s=1800.0)
    yield built
    await built.runner.close()


def _iso(clock, seconds_ago: float) -> str:
    from datetime import timedelta

    return (clock.now() - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")


class TestOrphans:
    async def test_a_sandbox_and_a_checkpoint_nobody_records_are_removed(self, rig) -> None:
        ghost = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        rig.broker.checkpoints["ws-" + "d" * 32] = rig.broker.sandboxes[ghost]  # a saved copy
        rig.broker.stamps[ghost] = _iso(rig.clock, 7200)
        rig.broker.stamps["ws-" + "d" * 32] = _iso(rig.clock, 7200)

        summary = await rig.janitor.run_once()

        assert summary["orphan_sandboxes"] == 1 and summary["orphan_checkpoints"] == 1
        assert summary["errors"] == 0
        assert ghost not in rig.broker.sandboxes
        assert "ws-" + "d" * 32 not in rig.broker.checkpoints

    async def test_what_a_record_names_is_never_removed(self, rig) -> None:
        opened = await rig.boot(ANA, "ana/one")
        await rig.manager.end_turn(ANA, ["ana/one"])  # a saved checkpoint, no sandbox
        await rig.boot(BEN, "ben/one")  # a running sandbox
        for ident in list(rig.broker.sandboxes) + list(rig.broker.checkpoints):
            rig.broker.stamps[ident] = _iso(rig.clock, 86400)
        before = (set(rig.broker.sandboxes), set(rig.broker.checkpoints))

        summary = await rig.janitor.run_once()

        assert (set(rig.broker.sandboxes), set(rig.broker.checkpoints)) == before
        assert summary.get("orphan_sandboxes", 0) == 0 and summary.get("orphan_checkpoints", 0) == 0
        assert opened.record.id.value  # the checkpoint belongs to this key

    async def test_a_sandbox_too_young_to_have_been_recorded_is_left_alone(self, rig) -> None:
        # Created at the vendor a moment ago, the record not yet written: not an orphan.
        young = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        rig.broker.stamps[young] = _iso(rig.clock, 30)

        await rig.janitor.run_once()

        assert young in rig.broker.sandboxes

    async def test_one_without_a_creation_time_is_left_alone(self, rig) -> None:
        mystery = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        rig.broker.stamps[mystery] = "not a time"

        await rig.janitor.run_once()

        assert mystery in rig.broker.sandboxes

    async def test_a_checkpoint_name_that_is_not_ours_is_never_touched(self, rig) -> None:
        rig.broker.checkpoints["someone-elses-backup"] = rig.broker.root_for_tests()
        rig.broker.stamps["someone-elses-backup"] = _iso(rig.clock, 86400 * 30)

        summary = await rig.janitor.run_once()

        assert "someone-elses-backup" in rig.broker.checkpoints
        assert summary.get("orphan_checkpoints", 0) == 0
        assert rig.broker.count("delete_checkpoint") == 0

    async def test_it_is_idempotent_and_a_second_pass_finds_nothing(self, rig) -> None:
        ghost = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        rig.broker.stamps[ghost] = _iso(rig.clock, 7200)
        first = await rig.janitor.run_once()
        second = await rig.janitor.run_once()

        assert first["orphan_sandboxes"] == 1
        assert second.get("orphan_sandboxes", 0) == 0 and second["errors"] == 0

    async def test_a_vendor_failure_is_counted_and_does_not_stop_the_other_steps(self, rig) -> None:
        from ._fake_sandbox_broker import Fault

        ghost = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        rig.broker.stamps[ghost] = _iso(rig.clock, 7200)
        rig.broker.fail("destroy", Fault(status=502, code="provider_error"))

        summary = await rig.janitor.run_once()

        assert summary["errors"] >= 1
        assert ghost in rig.broker.sandboxes  # the next pass retries


class TestSweepingTheWorkspaces:
    async def test_an_abandoned_running_workspace_is_saved_and_its_meter_closes(self, rig) -> None:
        await rig.boot(ANA, "ana/one")  # the turn "ended" without saving it
        rig.clock.advance(1800)  # hot_idle_s is 900

        summary = await rig.janitor.run_once()

        assert summary["paused"] == 1
        row = await rig.records.get((await rig.workspaces.get(ANA, "ana/one")).id.value)
        assert row.sandbox_id is None and row.checkpoint_name is not None
        assert await rig.usage.running_count() == 0
        assert (await rig.allowance.hours_left(ANA)).used_hours == 0.5

    async def test_a_workspace_unused_for_72_hours_is_removed_with_its_checkpoint(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        await rig.manager.end_turn(ANA, ["ana/one"])
        rig.clock.advance(72 * 3600 + 60)

        summary = await rig.janitor.run_once()

        assert summary["expired"] == 1
        assert await rig.workspaces.get(ANA, "ana/one") is None
        assert not rig.broker.checkpoints and not rig.broker.sandboxes

    async def test_an_unrecorded_boot_is_metered_and_a_gone_one_is_closed(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        key = (await rig.workspaces.get(ANA, "ana/one")).id.value
        row = await rig.records.get(key)
        # Simulate the two metering gaps: the open was never written, and a detach closed nothing.
        rig.usage._spans.clear()
        assert await rig.usage.running_count() == 0

        first = await rig.janitor.run_once()
        assert first["spans_opened"] == 1 and await rig.usage.running_count() == 1

        await rig.records.detach(key, row.sandbox_id)  # the unmetered path: straight at the inner store
        second = await rig.janitor.run_once()
        assert second["spans_closed"] == 1 and await rig.usage.running_count() == 0

    async def test_a_stale_single_task_sandbox_is_removed(self, rig) -> None:
        handle = await rig.runner.create_task(user_id=ANA)
        await rig.runner.write_file(handle, "x.txt", "x")
        rig.clock.advance(7 * 3600)

        summary = await rig.janitor.run_once()

        assert summary["stale_tasks_removed"] == 1
        assert await rig.records.get(handle.task_id) is None

    async def test_status_says_when_the_last_pass_finished(self, rig) -> None:
        assert rig.janitor.status()["last_finished_at"] is None
        await rig.janitor.run_once()
        assert rig.janitor.status()["last_finished_at"] == rig.clock.now().isoformat()
