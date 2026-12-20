"""Behaviour every ``PlanToolCapStore`` adapter must have (WP-TL-08).

Run in memory by ``tests/unit/test_plan_tool_caps.py`` and on a real server by
``tests/load/test_plan_tool_caps_postgres.py`` (opt-in), so the two cannot drift apart.
"""

from __future__ import annotations

from datetime import datetime, timezone

from aura_core.domain.plans import PlanToolCap

AT = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


def cap(plan="free", tool="web_search", calls=5, by="sa@example.com") -> PlanToolCap:
    return PlanToolCap(plan, tool, calls, AT, by)


class PlanToolCapStoreCases:
    async def test_it_starts_empty(self, store) -> None:
        assert await store.list_all() == []

    async def test_put_then_list_round_trips(self, store) -> None:
        await store.put(cap(calls=7))
        assert await store.list_all() == [cap(calls=7)]

    async def test_put_replaces_the_same_plan_and_tool(self, store) -> None:
        await store.put(cap(calls=7))
        await store.put(cap(calls=9, by="other@example.com"))
        assert await store.list_all() == [cap(calls=9, by="other@example.com")]

    async def test_zero_is_stored_as_zero(self, store) -> None:
        await store.put(cap(calls=0))
        assert (await store.list_all())[0].calls == 0

    async def test_plans_and_tools_are_independent_and_listed_in_order(self, store) -> None:
        await store.put(cap("pro", "web_search", 1))
        await store.put(cap("free", "web_search", 2))
        await store.put(cap("free", "fetch_url", 3))
        assert [(c.plan_id, c.tool, c.calls) for c in await store.list_all()] == [
            ("free", "fetch_url", 3), ("free", "web_search", 2), ("pro", "web_search", 1)]

    async def test_delete_removes_only_that_row_and_says_whether_it_existed(self, store) -> None:
        await store.put(cap("free", "web_search", 2))
        await store.put(cap("pro", "web_search", 1))
        assert await store.delete("free", "web_search") is True
        assert await store.delete("free", "web_search") is False
        assert [(c.plan_id, c.tool) for c in await store.list_all()] == [("pro", "web_search")]
