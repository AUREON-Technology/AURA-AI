"""Behaviour every ``ToolUsageCounter`` adapter must have (FR-TL-02, DATA-TL-02).

Run by ``tests/unit/test_tool_usage_counter.py`` (in memory) and ``tests/load/test_tool_usage_postgres.py``
(a real server, opt-in), so the two cannot drift apart.
"""

from __future__ import annotations

import asyncio

DAY = "2026-12-13"


class ToolUsageCounterCases:
    async def test_it_admits_up_to_the_cap_then_refuses(self, counter) -> None:
        results = [await counter.admit("u1", "web_search", DAY, 3) for _ in range(5)]
        assert results == [(True, 1), (True, 2), (True, 3), (False, 3), (False, 3)]

    async def test_a_refused_call_is_not_counted(self, counter) -> None:
        for _ in range(4):
            await counter.admit("u1", "web_search", DAY, 2)
        assert await counter.used("u1", "web_search", DAY) == 2

    async def test_each_person_tool_and_day_has_its_own_count(self, counter) -> None:
        assert (await counter.admit("u1", "web_search", DAY, 1))[0]
        assert not (await counter.admit("u1", "web_search", DAY, 1))[0]
        assert (await counter.admit("u2", "web_search", DAY, 1))[0], "another person"
        assert (await counter.admit("u1", "fetch_url", DAY, 1))[0], "another tool"
        assert (await counter.admit("u1", "web_search", "2026-12-14", 1))[0], "the next day"

    async def test_racing_callers_cannot_both_take_the_last_unit(self, counter) -> None:
        results = await asyncio.gather(*[counter.admit("u1", "web_search", DAY, 10) for _ in range(40)])
        assert sum(1 for ok, _ in results if ok) == 10
        assert await counter.used("u1", "web_search", DAY) == 10, "no increment lost, none over the cap"

    async def test_an_unused_key_reads_zero(self, counter) -> None:
        assert await counter.used("nobody", "web_search", DAY) == 0

    async def test_erasure_removes_only_that_persons_counts(self, counter) -> None:
        await counter.admit("u1", "web_search", DAY, 5)
        await counter.admit("u1", "fetch_url", DAY, 5)
        await counter.admit("u2", "web_search", DAY, 5)
        assert await counter.delete_all_for_owner("u1") == 2
        assert await counter.used("u1", "web_search", DAY) == 0
        assert await counter.used("u2", "web_search", DAY) == 1
