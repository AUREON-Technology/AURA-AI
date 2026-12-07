"""Account erasure reaches the cloud sandbox: sandboxes and checkpoints at the vendor, the
consent record and the hours records. Against the stand-in broker, never the real one."""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import UserId

from ._fake_sandbox_broker import FakeSandboxBroker, Fault
from .test_cloud_capacity import ANA, BEN, Rig
from aura_core.tools.cloud_limits import CloudLimits


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def rig(broker):
    built = Rig(broker, limits=CloudLimits(), per_user_workspaces=3, per_user_running=3)
    await built.agree(ANA, BEN)
    yield built
    await built.runner.close()


async def _populate(rig: Rig) -> None:
    for user, name in ((ANA, "ana"), (BEN, "ben")):
        await rig.boot(user, f"{name}/saved")
        await rig.manager.end_turn(user, [f"{name}/saved"])  # a checkpoint, no sandbox
        await rig.boot(user, f"{name}/running")  # a running sandbox
        task = await rig.runner.create_task(user_id=user)  # a single-task sandbox
        await rig.runner.write_file(task, "t.txt", "t")


class TestEraseOwner:
    async def test_every_sandbox_and_checkpoint_of_the_person_is_gone_and_nobody_elses(self, rig) -> None:
        await _populate(rig)
        ben_ids = {r.sandbox_id for r in await rig.records.list_for_owner("ben") if r.sandbox_id}
        ben_checkpoints = {r.checkpoint_name for r in await rig.records.list_for_owner("ben")
                           if r.checkpoint_name}
        assert len(rig.broker.sandboxes) == 4 and len(rig.broker.checkpoints) == 2

        removed = await rig.manager.erase_owner(ANA)

        assert removed >= 3
        assert await rig.records.list_for_owner("ana") == []
        assert await rig.workspaces.list_for_user(ANA) == []
        assert set(rig.broker.sandboxes) == ben_ids  # only Ben's remain
        assert set(rig.broker.checkpoints) == ben_checkpoints
        assert len(await rig.workspaces.list_for_user(BEN)) == 2

    async def test_the_hours_and_consent_rows_are_deleted_too(self, rig) -> None:
        await _populate(rig)
        await rig.manager.erase_owner(ANA)

        assert await rig.consent.delete_for_owner(ANA) == 1
        assert await rig.usage.delete_for_owner("ana") >= 1
        assert await rig.usage.running_count_for("ana") == 0
        assert await rig.consent.get(BEN) is not None

    async def test_a_vendor_refusal_raises_and_keeps_the_record_so_a_retry_finishes(self, rig) -> None:
        await _populate(rig)
        rig.broker.fail("destroy", Fault(status=502, code="provider_error"))

        with pytest.raises(Exception):
            await rig.manager.erase_owner(ANA)

        leftover = await rig.records.list_for_owner("ana")
        assert leftover, "the record must survive so the retry knows what to remove"

        await rig.manager.erase_owner(ANA)  # the fault was one-shot: the retry completes

        assert await rig.records.list_for_owner("ana") == []
        assert not any(
            sid for sid in rig.broker.sandboxes
            if sid in {r.sandbox_id for r in leftover})

    async def test_a_person_with_no_cloud_workspace_erases_cleanly(self, rig) -> None:
        assert await rig.manager.erase_owner(UserId("nobody")) == 0
