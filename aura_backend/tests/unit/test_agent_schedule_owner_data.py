"""A person's schedules leave with their account and travel in their export (KAN-284)."""

from __future__ import annotations

from tests.agent_schedule_store_cases import occurrence, schedule


class TestOwnerData:
    async def test_account_erasure_removes_the_schedules_and_their_history_and_no_one_elses(self, container) -> None:
        from api.admin_platform import _erase_core

        mine, theirs = schedule(owner="ana"), schedule(owner="ben")
        for made in (mine, theirs):
            await container.agent_schedules.create(made)
            await container.agent_schedules.claim(occurrence(made))

        counts, failed = await _erase_core(container, "ana", set())

        assert failed == [] and counts["agent_schedules"] == 1
        assert await container.agent_schedules.list_for_owner("ana") == []
        assert len(await container.agent_schedules.occurrences("ben", theirs.id, limit=10)) == 1
