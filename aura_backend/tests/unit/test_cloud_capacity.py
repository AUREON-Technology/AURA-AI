"""Per-person capacity, hours metering and saving on turn end, over the real cloud runner and the
stand-in broker (``_fake_sandbox_broker``). Nothing here has met the real broker.

The rule this pins is the Railway plan's: **one person's request never saves or deletes another's
workspace**. The Docker policy it replaces for cloud kept one least-recently-used list for
everybody, so a customer opening their third workspace could remove a stranger's.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner  # noqa: F401 (docker-shaped twin)
from aura_core.adapters.memory_cloud_limits import (
    InMemoryCloudConsentStore,
    InMemorySandboxUsageStore,
)
from aura_core.adapters.memory_stores import InMemoryCloudSandboxStore, InMemoryWorkspaceStore
from aura_core.adapters.metered_cloud_sandboxes import MeteredCloudSandboxStore
from aura_core.adapters.railway_sandbox import RailwaySandboxRunner
from aura_core.adapters.runtime import FrozenClock
from aura_core.domain.cloud_sandbox import (
    CLOUD_CONSENT_NOTICE_VERSION,
    CloudConsentRequiredError,
    SandboxCapacityError,
    SandboxHoursExhaustedError,
)
from aura_core.domain.engineering import WorkspaceStatus
from aura_core.domain.identifiers import UserId
from aura_core.ports.cloud_limits import SandboxScope
from aura_core.tools.cloud_limits import CloudAllowance, CloudLimits
from aura_core.tools.workspaces import WorkspaceManager, workspace_key

from ._fake_sandbox_broker import BROKER_TOKEN, BROKER_URL, FakeSandboxBroker

ANA, BEN = UserId("ana"), UserId("ben")
START = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


class Rig:
    """One broker, one set of records, one manager: what a deployment is, in miniature."""

    def __init__(self, broker, *, limits: CloudLimits, per_user_workspaces=2, per_user_running=1,
                 scopes=None) -> None:
        self.clock = FrozenClock(START)
        self.broker = broker
        self.consent = InMemoryCloudConsentStore()
        self.usage = InMemorySandboxUsageStore()
        table = scopes if scopes is not None else {
            "ana": SandboxScope("ws-ana", 1, True), "ben": SandboxScope("ws-ben", 1, True)}

        async def resolve(user_id: str):
            return table.get(user_id)

        self.allowance = CloudAllowance(
            consent=self.consent, usage=self.usage, limits=limits, clock=self.clock,
            scope_resolver=resolve)

        async def scope_of(owner: str):
            scope = await resolve(owner)
            return scope.scope_id if scope else None

        self.records = InMemoryCloudSandboxStore()
        self.metered = MeteredCloudSandboxStore(
            self.records, self.usage, clock=self.clock, scope_of=scope_of)
        self.runner = RailwaySandboxRunner(
            broker_url=BROKER_URL, token=BROKER_TOKEN, store=self.metered, transport=broker,
            clock=self.clock, save_wait_s=5.0, poll_s=0.01)
        self.workspaces = InMemoryWorkspaceStore()
        self.manager = WorkspaceManager(
            runner=self.runner, store=self.workspaces, clock=self.clock, provider="railway",
            limits=self.allowance, max_workspaces_per_user=per_user_workspaces,
            max_running_per_user=per_user_running, memory_limit="0", min_free_memory_mb=0)

    async def agree(self, *users: UserId) -> None:
        for user in users:
            await self.consent.accept(user, CLOUD_CONSENT_NOTICE_VERSION, at=START)

    async def boot(self, user: UserId, repo: str):
        """Open a workspace and run something in it, so that a sandbox really exists."""
        opened = await self.manager.open(user, repo)
        await self.runner.write_file(opened.handle, "work.txt", f"{user.value}:{repo}")
        return opened

    def record(self, user: UserId, repo: str):
        return self.workspaces.get(user, repo)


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


async def _status(rig: Rig, user: UserId, repo: str):
    row = await rig.workspaces.get(user, repo)
    return None if row is None else row.status


class TestOnePersonNeverTouchesAnothers:
    async def test_a_second_workspace_saves_only_my_own_first_one(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        await rig.boot(BEN, "ben/one")

        opened = await rig.boot(ANA, "ana/two")  # Ana's running limit is 1

        assert opened.evicted == ("saved ana/one",)
        assert await _status(rig, ANA, "ana/one") == WorkspaceStatus.WARM
        assert await _status(rig, BEN, "ben/one") == WorkspaceStatus.HOT
        ben = await rig.records.get(workspace_key(BEN, "ben/one"))
        assert ben.sandbox_id is not None and ben.checkpoint_name is None  # never saved

    async def test_a_third_workspace_removes_only_my_oldest_and_says_which(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        rig.clock.advance(60)
        await rig.boot(BEN, "ben/one")
        rig.clock.advance(60)
        await rig.boot(ANA, "ana/two")
        rig.clock.advance(60)

        opened = await rig.boot(ANA, "ana/three")

        assert any("removed ana/one" in note for note in opened.evicted)
        assert await rig.workspaces.get(ANA, "ana/one") is None
        assert await rig.workspaces.get(BEN, "ben/one") is not None
        assert await rig.records.get(workspace_key(BEN, "ben/one")) is not None

    async def test_the_other_person_filling_the_platform_is_a_refusal_not_an_eviction(
        self, broker
    ) -> None:
        rig = Rig(broker, limits=CloudLimits(platform_max_running=1))
        try:
            await rig.agree(ANA, BEN)
            await rig.boot(BEN, "ben/one")

            with pytest.raises(SandboxCapacityError) as refused:
                await rig.manager.open(ANA, "ana/one")

            assert refused.value.kind == "sandbox_capacity"
            assert await _status(rig, BEN, "ben/one") == WorkspaceStatus.HOT  # untouched
            assert await rig.workspaces.get(ANA, "ana/one") is None  # nothing created
        finally:
            await rig.runner.close()

    async def test_one_persons_slow_save_does_not_hold_up_another_person(self, rig) -> None:
        import asyncio

        await rig.boot(ANA, "ana/one")
        gate = rig.broker.hold("checkpoint")
        slow = asyncio.ensure_future(rig.manager.end_turn(ANA, ["ana/one"]))
        await asyncio.sleep(0.05)

        # Ben's open must finish while Ana's checkpoint is still in flight.
        opened = await asyncio.wait_for(rig.manager.open(BEN, "ben/one"), timeout=2)

        assert not slow.done()
        assert opened.record.user_id == BEN
        gate.set()
        assert (await slow)["saved"] == ["ana/one"]

    async def test_my_other_workspace_running_a_command_is_a_refusal_not_a_loss(self, rig) -> None:
        first = await rig.boot(ANA, "ana/one")
        before = await rig.records.get(workspace_key(ANA, "ana/one"))
        # A command in the first workspace holds its sandbox: the save cannot proceed.
        await rig.metered.begin_use(
            before.key, before.sandbox_id, at=rig.clock.now(),
            until=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))

        with pytest.raises(SandboxCapacityError):
            await rig.manager.open(ANA, "ana/two")

        after = await rig.records.get(before.key)
        assert after.sandbox_id == before.sandbox_id  # still running, nothing lost
        assert await _status(rig, ANA, "ana/one") == WorkspaceStatus.HOT
        assert first.record.id.value == before.key


class TestAdmission:
    async def test_no_consent_runs_nothing(self, broker) -> None:
        rig = Rig(broker, limits=CloudLimits())
        try:
            with pytest.raises(CloudConsentRequiredError) as refused:
                await rig.manager.open(ANA, "ana/one")
            assert refused.value.kind == "cloud_consent_required"
            assert broker.count("create") == 0
            assert await rig.workspaces.get(ANA, "ana/one") is None
        finally:
            await rig.runner.close()

    async def test_hours_used_up_refuses_the_next_open_not_the_running_one(self, rig) -> None:
        opened = await rig.boot(ANA, "ana/one")
        rig.clock.advance(20 * 3600)  # the allowance runs out while the sandbox is still up

        # The command in flight is not interrupted...
        await rig.runner.write_file(opened.handle, "late.txt", "still allowed")
        # ...the next call that asks the platform for a workspace is refused.
        with pytest.raises(SandboxHoursExhaustedError) as refused:
            await rig.manager.open(ANA, "ana/one")
        assert refused.value.kind == "sandbox_hours_exhausted"
        assert (await rig.allowance.hours_left(BEN)).left_hours == 20.0  # Ben is unaffected
        await rig.manager.open(BEN, "ben/one")

    async def test_hours_are_counted_boot_to_destroy(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        rig.clock.advance(1800)
        await rig.manager.end_turn(ANA, ["ana/one"])  # saved, sandbox destroyed
        rig.clock.advance(7200)  # two idle hours with no sandbox cost nothing

        status = await rig.allowance.hours_left(ANA)

        assert status.used_hours == 0.5
        assert rig.usage._spans and all(s.ended_at for s in rig.usage._spans.values())

    async def test_a_boot_after_a_save_opens_a_new_span(self, rig) -> None:
        await rig.boot(ANA, "ana/one")
        rig.clock.advance(3600)
        await rig.manager.end_turn(ANA, ["ana/one"])
        await rig.boot(ANA, "ana/one")
        rig.clock.advance(1800)

        assert (await rig.allowance.hours_left(ANA)).used_hours == 1.5
        assert await rig.usage.running_count_for("ana") == 1


class TestSaveOnTurnEnd:
    async def test_a_turn_ending_saves_what_it_used_and_a_later_turn_gets_the_files_back(
        self, rig
    ) -> None:
        opened = await rig.boot(ANA, "ana/one")
        rig.manager.note_turn("turn-1", ANA, "ana/one")

        report = await rig.manager.finish_turn("turn-1")

        assert report == {"saved": ["ana/one"], "failed": []}
        row = await rig.records.get(opened.record.id.value)
        assert row.sandbox_id is None and row.checkpoint_name is not None
        assert await _status(rig, ANA, "ana/one") == WorkspaceStatus.WARM

        again = await rig.manager.open(ANA, "ana/one")
        assert await rig.runner.read_file(again.handle, "work.txt") == "ana:ana/one"

    async def test_a_failed_save_never_destroys_the_sandbox(self, rig) -> None:
        from ._fake_sandbox_broker import Fault

        opened = await rig.boot(ANA, "ana/one")
        key = opened.record.id.value
        before = await rig.records.get(key)
        rig.broker.fail("checkpoint", Fault(status=502, code="provider_error"))

        report = await rig.manager.end_turn(ANA, ["ana/one"])

        assert report == {"saved": [], "failed": ["ana/one"]}
        after = await rig.records.get(key)
        assert after.sandbox_id == before.sandbox_id  # still attached
        assert before.sandbox_id in rig.broker.sandboxes  # still alive at the vendor
        assert rig.broker.destroyed == []
        assert await _status(rig, ANA, "ana/one") == WorkspaceStatus.HOT  # the sweep retries it
        assert await rig.runner.read_file(opened.handle, "work.txt") == "ana:ana/one"

    async def test_a_turn_that_used_nothing_saves_nothing(self, rig) -> None:
        assert await rig.manager.finish_turn("never-seen") == {"saved": [], "failed": []}

    async def test_the_docker_policy_is_unchanged(self) -> None:
        from aura_core.adapters.coding_fakes import InMemorySandboxRunner

        manager = WorkspaceManager(
            runner=InMemorySandboxRunner(), store=InMemoryWorkspaceStore(), provider="docker",
            min_free_memory_mb=0)
        manager.note_turn("t", ANA, "a/b")
        assert await manager.finish_turn("t") == {"saved": [], "failed": []}
