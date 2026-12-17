"""Behaviour every ``ToolPreapprovalStore`` adapter must have (WP-TL-03, DATA-TL-02).

Run by ``tests/unit/test_tool_preapproval_store.py`` (in memory) and ``tests/load/test_tool_preapprovals_postgres.py``
(a real server, opt-in), so the two cannot drift apart.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.domain.errors import ConflictError
from aura_core.domain.tool_preapprovals import ToolPreapproval, new_preapproval_id

T0 = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


def pre(owner="u1", agent="task_planner", tool="create_task", at=T0) -> ToolPreapproval:
    return ToolPreapproval(id=new_preapproval_id(), owner_id=owner, agent_ref=agent, tool=tool,
                           approved_by=owner, approved_at=at)


class ToolPreapprovalStoreCases:
    async def test_a_grant_is_stored_and_active(self, store) -> None:
        record, created = await store.grant(pre(), limit=10)
        assert created and record.active
        assert (await store.active("u1", "task_planner", "create_task")).id == record.id
        assert [r.tool for r in await store.list_for_agent("u1", "task_planner")] == ["create_task"]

    async def test_granting_twice_is_idempotent_and_keeps_the_first(self, store) -> None:
        first, created_first = await store.grant(pre(), limit=10)
        second, created_second = await store.grant(pre(), limit=10)
        assert created_first and not created_second and second.id == first.id
        assert len(await store.list_for_agent("u1", "task_planner")) == 1

    async def test_an_approval_covers_exactly_one_agent_and_one_tool(self, store) -> None:
        await store.grant(pre(), limit=10)
        assert await store.active("u1", "task_planner", "update_task") is None, "another tool"
        assert await store.active("u1", "finance_advisor", "create_task") is None, "another agent"

    async def test_revoking_ends_it_but_keeps_the_row(self, store) -> None:
        record, _ = await store.grant(pre(), limit=10)
        assert await store.revoke("u1", "task_planner", "create_task", at=T0 + timedelta(minutes=1))
        assert await store.active("u1", "task_planner", "create_task") is None
        assert await store.list_for_agent("u1", "task_planner") == []
        kept = await store.list_for_agent("u1", "task_planner", include_revoked=True)
        assert [(r.id, r.revoked_at is not None) for r in kept] == [(record.id, True)]
        assert not await store.revoke("u1", "task_planner", "create_task", at=T0), "nothing active to revoke"

    async def test_approving_again_after_a_revoke_is_a_new_row(self, store) -> None:
        first, _ = await store.grant(pre(), limit=10)
        await store.revoke("u1", "task_planner", "create_task", at=T0 + timedelta(minutes=1))
        second, created = await store.grant(pre(at=T0 + timedelta(minutes=2)), limit=10)
        assert created and second.id != first.id and second.active
        assert len(await store.list_for_agent("u1", "task_planner", include_revoked=True)) == 2

    async def test_the_per_agent_limit_refuses_the_one_past_it_and_a_revoke_makes_room(self, store) -> None:
        for tool in ("create_task", "update_task"):
            await store.grant(pre(tool=tool), limit=2)
        with pytest.raises(ConflictError):
            await store.grant(pre(tool="remember_fact"), limit=2)
        assert (await store.grant(pre(tool="update_task"), limit=2))[1] is False, "an existing one is not 'one more'"
        await store.revoke("u1", "task_planner", "update_task", at=T0)
        assert (await store.grant(pre(tool="remember_fact"), limit=2))[1]

    async def test_another_persons_approvals_are_invisible_and_untouchable(self, store) -> None:
        await store.grant(pre(owner="u1"), limit=10)
        assert await store.active("u2", "task_planner", "create_task") is None
        assert await store.list_for_agent("u2", "task_planner") == []
        assert not await store.revoke("u2", "task_planner", "create_task", at=T0)
        assert await store.active("u1", "task_planner", "create_task") is not None, "u1's is untouched"

    async def test_racing_grants_of_one_approval_create_exactly_one(self, store) -> None:
        results = await asyncio.gather(*[store.grant(pre(), limit=10) for _ in range(20)])
        assert sum(1 for _, created in results if created) == 1
        assert len({r.id for r, _ in results}) == 1, "every caller was handed the same record"
        assert len(await store.list_for_agent("u1", "task_planner")) == 1

    async def test_racing_grants_cannot_slip_under_the_limit(self, store) -> None:
        tools = [f"tool_{n}" for n in range(12)]
        results = await asyncio.gather(*[store.grant(pre(tool=t), limit=5) for t in tools], return_exceptions=True)
        assert sum(1 for r in results if not isinstance(r, Exception)) == 5
        assert len(await store.list_for_agent("u1", "task_planner")) == 5

    async def test_erasure_removes_every_row_of_that_person_revoked_ones_included(self, store) -> None:
        await store.grant(pre(tool="create_task"), limit=10)
        await store.grant(pre(tool="update_task"), limit=10)
        await store.revoke("u1", "task_planner", "update_task", at=T0)
        await store.grant(pre(owner="u2"), limit=10)
        assert await store.delete_all_for_owner("u1") == 2
        assert await store.list_for_agent("u1", "task_planner", include_revoked=True) == []
        assert await store.active("u2", "task_planner", "create_task") is not None

    async def test_listing_for_the_export_covers_every_agent_and_revoked_rows(self, store) -> None:
        await store.grant(pre(agent="task_planner", tool="create_task"), limit=10)
        await store.grant(pre(agent="research_agent", tool="remember_fact", at=T0 + timedelta(minutes=1)), limit=10)
        await store.revoke("u1", "task_planner", "create_task", at=T0 + timedelta(minutes=2))
        await store.grant(pre(owner="u2"), limit=10)
        rows = await store.list_for_owner("u1")
        assert [(r.agent_ref, r.tool, r.active) for r in rows] == [
            ("research_agent", "remember_fact", True), ("task_planner", "create_task", False)]

    async def test_an_approval_owned_by_a_team_scope_survives_its_authors_erasure(self, store) -> None:
        """WP-TL-09 / DATA-TL-03: a team agent's approvals belong to the team scope, not to whoever clicked, so
        erasing or removing the author leaves them in place and keeps them out of the author's own listing."""
        team = "workspace:team-1"
        await store.grant(ToolPreapproval(id=new_preapproval_id(), owner_id=team, agent_ref="agent-x",
                                          tool="create_task", approved_by="alice", approved_at=T0), limit=10)
        await store.grant(pre(owner="alice"), limit=10)
        assert [r.owner_id for r in await store.list_for_owner("alice")] == ["alice"], "not in the author's export"
        assert await store.delete_all_for_owner("alice") == 1, "only what alice owns"
        survivor = await store.active(team, "agent-x", "create_task")
        assert survivor is not None and survivor.approved_by == "alice"
        assert await store.active("alice", "agent-x", "create_task") is None
