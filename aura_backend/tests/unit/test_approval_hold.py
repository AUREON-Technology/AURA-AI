"""Approval hold and restore for Engineer sessions (ADR-072 decision 3, WP-06), over the real cloud
runner, the real confirmation store and the stand-in broker (``_fake_sandbox_broker``). Nothing
here has met the real broker.

The promises pinned here: a pause saves the workspace and releases the sandbox so **no hours are
metered while waiting**; Approve restores it (at 23 h) or says **expired** (at 25 h); a **lost
checkpoint** is a defined state that runs nothing and creates nothing; a **failed save never
destroys** the workspace; Stop while waiting ends the hold and leaves the saved copy; and what is
approved stays bound to the exact call.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from aura_core.adapters.railway_sandbox import WorkspaceLostError
from aura_core.config.settings import ApprovalHoldSettings
from aura_core.domain.engineering import WorkspaceStatus
from aura_core.domain.errors import ConfirmationInvalidError, DependencyUnavailableError
from aura_core.domain.identifiers import PlanId, StepId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.execution.approval_holds import ApprovalHoldRegistry
from aura_core.execution.confirmations import PendingCall, PendingConfirmationStore
from aura_core.llm.cache import InMemoryCache
from aura_core.tools.approval_holds import ApprovalHoldCoordinator
from aura_core.tools.cloud_limits import CloudLimits
from aura_core.tools.workspaces import workspace_key

from ._fake_sandbox_broker import Fault, FakeSandboxBroker
from .test_cloud_capacity import ANA, BEN, Rig

REPO = "ana/app"
SESSION = "s-1"
DAY = 24 * 3600


class Hold:
    """A held Engineer turn: the confirmation, the coordinator and the cloud rig around them."""

    def __init__(self, rig: Rig, **settings) -> None:
        self.rig = rig
        self.cache = InMemoryCache()
        self.confirmations = PendingConfirmationStore(self.cache, ttl_s=3600)
        values = dict(enabled=True, engineer_ttl_s=DAY, release_attempts=2, release_retry_s=0.0)
        values.update(settings)
        self.settings = ApprovalHoldSettings(**values)
        self.registry = ApprovalHoldRegistry(self.cache, clock=rig.clock.now)
        self.coordinator = ApprovalHoldCoordinator(
            self.registry, rig.manager, settings=self.settings, clock=rig.clock.now,
            confirmations=self.confirmations)
        self.ids: dict[str, str] = {}
        self.correlation = "turn-1"

    async def pause(self, *, target: str = "origin") -> dict[str, str]:
        """A turn that used the workspace, held a push for approval, and ended."""
        self.rig.manager.note_turn(self.correlation, ANA, REPO)
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(
            PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="git_push", description="push",
                     arguments={"remote": target}),))
        self.ids = await self.confirmations.issue(
            user_id="ana", session_id=SESSION, agent="engineer", message="push it", plan=plan,
            tainted=False, calls=[PendingCall("s1", "step_s1", "git_push", {"remote": target})],
            ttl_s=DAY)
        await self.coordinator.note_hold(
            approval_ids=list(self.ids.values()), user_id="ana", session_id=SESSION,
            correlation_id=self.correlation, ttl_s=DAY)
        assert self.coordinator.release_in_background(self.correlation) is True
        await asyncio.gather(*self.coordinator._background)
        return self.ids

    @property
    def token(self) -> str:
        return next(iter(self.ids.values())).split(".")[1]

    async def hold(self):
        return await self.registry.get(self.token)

    async def approve(self):
        """What the kernel does on Approve: restore (or refuse), then claim."""
        approval_ids = list(self.ids.values())
        await self.coordinator.before_resume(approval_ids, user_id="ana", session_id=SESSION)
        resumed = await self.confirmations.claim(approval_ids, user_id="ana", session_id=SESSION)
        await self.coordinator.resumed(approval_ids, user_id="ana", session_id=SESSION)
        return resumed

    async def sandbox_record(self):
        return await self.rig.records.get(workspace_key(ANA, REPO))


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def rig(broker):
    built = Rig(broker, limits=CloudLimits())
    await built.agree(ANA, BEN)
    yield built
    await built.runner.close()


@pytest.fixture
async def hold(rig):
    await rig.boot(ANA, REPO)  # a running sandbox with work.txt in it
    return Hold(rig)


async def _hours(rig: Rig) -> float:
    return (await rig.allowance.hours_left(ANA)).used_hours


class TestPauseSavesAndReleases:
    async def test_the_workspace_is_saved_and_the_sandbox_released(self, hold, rig, broker) -> None:
        await hold.pause()

        record = await hold.sandbox_record()
        assert record.sandbox_id is None and record.checkpoint_name in broker.checkpoints
        assert not broker.sandboxes
        row = await hold.hold()
        assert row.state == "saved" and row.saved == {REPO: record.checkpoint_name}
        assert (await rig.workspaces.get(ANA, REPO)).status == WorkspaceStatus.WARM

    async def test_no_hours_are_metered_while_waiting(self, hold, rig) -> None:
        rig.clock.advance(1800)  # half an hour of work before the pause
        await hold.pause()
        used = await _hours(rig)
        assert 0.49 < used < 0.51

        rig.clock.advance(20 * 3600)  # twenty hours waiting for the person

        assert await _hours(rig) == used
        assert (await rig.allowance.hours_left(ANA)).platform_used_hours == pytest.approx(used, abs=1e-3)

    async def test_a_turn_that_held_nothing_is_left_to_the_plain_turn_end_save(self, hold) -> None:
        assert hold.coordinator.release_in_background("some-other-turn") is False


class TestApproveRestores:
    async def test_approve_at_23_hours_restores_the_work_and_releases_the_call(self, hold, rig, broker) -> None:
        await hold.pause()
        creates = broker.count("create")
        rig.clock.advance(23 * 3600)

        resumed = await hold.approve()

        assert resumed.approved_call_ids == ("step_s1",)
        record = await hold.sandbox_record()
        assert record.sandbox_id is not None and broker.count("create") == creates + 1
        handle = await rig.runner.open_workspace(workspace_key(ANA, REPO))
        assert await rig.runner.read_file(handle, "work.txt") == "ana:ana/app"  # the saved copy came back
        assert (await rig.workspaces.get(ANA, REPO)).status == WorkspaceStatus.HOT
        assert (await hold.hold()).state == "resumed"

    async def test_hours_meter_again_only_once_it_is_restored(self, hold, rig) -> None:
        await hold.pause()
        before = await _hours(rig)
        rig.clock.advance(23 * 3600)
        assert await _hours(rig) == before
        await hold.approve()
        rig.clock.advance(3600)
        assert await _hours(rig) == pytest.approx(before + 1.0, abs=0.01)

    async def test_what_runs_is_exactly_what_was_approved(self, hold) -> None:
        await hold.pause(target="origin")
        resumed = await hold.approve()

        assert resumed.grant.admits("step_s1", "git_push", {"remote": "origin"}) is True

    async def test_an_approval_for_a_changed_argument_is_refused(self, hold) -> None:
        await hold.pause(target="origin")
        resumed = await hold.approve()

        assert resumed.grant.admits("step_s1", "git_push", {"remote": "evil"}) is False
        assert resumed.grant.refused == ["step_s1"]

    async def test_approve_at_25_hours_is_expired_and_nothing_starts(self, hold, rig, broker) -> None:
        await hold.pause()
        creates = broker.count("create")
        rig.clock.advance(25 * 3600)

        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "approval_expired"
        assert broker.count("create") == creates
        assert (await hold.sandbox_record()).sandbox_id is None
        assert (await hold.hold()).state == "expired"
        # Expiry is not deletion: the saved workspace is still there to ask again on.
        assert (await hold.sandbox_record()).checkpoint_name in broker.checkpoints

    async def test_a_hold_is_reported_as_expired_not_as_unknown_after_the_confirmation_is_gone(
        self, hold, rig
    ) -> None:
        await hold.pause()
        rig.clock.advance(26 * 3600)
        await self.cache_forgets(hold)

        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "approval_expired"

    @staticmethod
    async def cache_forgets(hold: Hold) -> None:
        await hold.cache.delete(f"tool-confirm:pending:v1:{hold.token}")

    async def test_someone_elses_approval_learns_nothing_from_the_hold(self, hold, rig) -> None:
        await hold.pause()
        rig.clock.advance(26 * 3600)  # expired: but not Ben's to be told so

        await hold.coordinator.before_resume(list(hold.ids.values()), user_id="ben", session_id=SESSION)
        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.confirmations.claim(list(hold.ids.values()), user_id="ben", session_id=SESSION)

        assert "reason" not in (raised.value.details or {})
        assert (await hold.sandbox_record()).sandbox_id is None  # nothing was restored for Ben


class TestALostCheckpoint:
    async def test_a_deleted_checkpoint_is_a_defined_state_and_nothing_runs(self, hold, rig, broker) -> None:
        await hold.pause()
        broker.checkpoints.clear()  # the vendor lost it

        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "workspace_lost"
        assert not broker.sandboxes  # nothing started
        assert (await hold.hold()).state == "lost"
        # It was not turned into an empty workspace, and the record was not destroyed.
        assert (await rig.workspaces.get(ANA, REPO)) is not None
        record = await hold.sandbox_record()
        assert record is not None and record.sandbox_id is None
        # ...and the approval was not consumed or run: asking again says the same thing.
        with pytest.raises(ConfirmationInvalidError) as again:
            await hold.approve()
        assert again.value.details["reason"] == "workspace_lost"

    async def test_a_deleted_sandbox_record_is_not_silently_recreated_empty(self, hold, rig, broker) -> None:
        await hold.pause()
        await rig.records.delete(workspace_key(ANA, REPO), sandbox_id=None,
                                 checkpoint_name=(await hold.sandbox_record()).checkpoint_name)

        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "workspace_lost"
        assert await hold.sandbox_record() is None  # no fresh empty record was written
        assert not broker.sandboxes

    async def test_a_deleted_workspace_row_is_lost_too(self, hold, rig) -> None:
        await hold.pause()
        await rig.manager.destroy((await rig.workspaces.get(ANA, REPO)))

        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "workspace_lost"

    async def test_the_runner_names_the_loss_with_its_own_type(self, hold, rig, broker) -> None:
        await hold.pause()
        broker.checkpoints.clear()
        handle = await rig.runner.open_workspace(workspace_key(ANA, REPO))
        with pytest.raises(WorkspaceLostError):
            await rig.runner.restore_workspace(handle, require_saved=True)


class TestAFailedSaveNeverDestroys:
    async def test_the_sandbox_is_left_running_with_its_work_and_the_hold_says_so(self, hold, rig, broker) -> None:
        for _ in range(2):  # both attempts
            broker.fail("checkpoint", Fault(status=500))

        await hold.pause()

        row = await hold.hold()
        assert row.state == "save_failed"
        record = await hold.sandbox_record()
        assert record.sandbox_id in broker.sandboxes  # still there
        handle = await rig.runner.open_workspace(workspace_key(ANA, REPO))
        assert await rig.runner.read_file(handle, "work.txt") == "ana:ana/app"
        assert broker.destroyed == []

    async def test_approving_a_hold_whose_save_failed_still_works_and_runs_the_same_call(self, hold, broker) -> None:
        for _ in range(2):
            broker.fail("checkpoint", Fault(status=500))
        await hold.pause()

        resumed = await hold.approve()

        assert resumed.grant.admits("step_s1", "git_push", {"remote": "origin"}) is True

    async def test_a_second_attempt_that_works_saves_it(self, hold, broker) -> None:
        broker.fail("checkpoint", Fault(status=500))  # first attempt only

        await hold.pause()

        assert (await hold.hold()).state == "saved"
        assert not broker.sandboxes


class TestARestoreThatCannotReachTheVendor:
    async def test_it_is_retryable_and_spends_nothing(self, hold, broker) -> None:
        await hold.pause()
        broker.fail("create", Fault(unreachable=True))

        with pytest.raises(DependencyUnavailableError) as raised:
            await hold.approve()

        assert raised.value.details["reason"] == "workspace_restore_failed"
        assert (await hold.hold()).state == "saved"  # not lost: the copy is still there
        assert (await hold.approve()).approved_call_ids == ("step_s1",)  # and trying again works


class TestStopWhileWaiting:
    async def test_stop_ends_the_hold_leaves_the_saved_copy_and_refuses_a_later_approve(self, hold, rig, broker) -> None:
        await hold.pause()
        before = await _hours(rig)

        assert await hold.coordinator.cancel("ana", SESSION) is True

        assert (await hold.hold()).state == "cancelled"
        record = await hold.sandbox_record()
        assert record.checkpoint_name in broker.checkpoints and not broker.sandboxes  # never destroyed
        with pytest.raises(ConfirmationInvalidError):
            await hold.confirmations.claim(list(hold.ids.values()), user_id="ana", session_id=SESSION)
        with pytest.raises(ConfirmationInvalidError) as raised:
            await hold.approve()
        assert raised.value.details["reason"] == "approval_cancelled"
        rig.clock.advance(3600)
        assert await _hours(rig) == before
        assert await hold.coordinator.cancel("ana", SESSION) is False  # idempotent

    async def test_there_is_nothing_to_stop_for_someone_else_or_a_session_with_no_hold(self, hold) -> None:
        await hold.pause()
        assert await hold.coordinator.cancel("ben", SESSION) is False
        assert await hold.coordinator.cancel("ana", "other-session") is False
        assert (await hold.hold()).state == "saved"


class TestOtherPeopleAreUntouched:
    async def test_pausing_and_restoring_one_persons_workspace_never_touches_anothers(self, hold, rig, broker) -> None:
        await rig.boot(BEN, "ben/app")
        await hold.pause()
        await hold.approve()

        ben = await rig.records.get(workspace_key(BEN, "ben/app"))
        assert ben.sandbox_id in broker.sandboxes and ben.checkpoint_name is None
