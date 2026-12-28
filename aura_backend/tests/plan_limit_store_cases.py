"""Behaviour every ``PlanLimitStore`` adapter must have (daily and hourly limits, 2026-12-20).

Run in memory by ``tests/unit/test_plan_limit_store.py`` and on a real server by
``tests/load/test_plan_limits_postgres.py`` (opt-in), so the two cannot drift apart.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from aura_core.domain.plans import PlanLimitOverride

AT = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


def row(plan="free", day=10, share=40, tokens_day=40_000, month=150, tokens_month=600_000, by="sa@example.com"):
    return PlanLimitOverride(plan, day, share, tokens_day, month, tokens_month, AT, by)


class PlanLimitStoreCases:
    async def test_it_starts_empty(self, store) -> None:
        assert await store.list_all() == []

    async def test_put_then_list_round_trips(self, store) -> None:
        await store.put(row())
        assert await store.list_all() == [row()]

    async def test_put_replaces_the_same_plan(self, store) -> None:
        await store.put(row(day=10))
        await store.put(row(day=0, share=0, by="other@example.com"))
        assert await store.list_all() == [row(day=0, share=0, by="other@example.com")]

    async def test_large_token_figures_survive(self, store) -> None:
        await store.put(row(tokens_day=5_000_000_000, tokens_month=90_000_000_000))
        stored = (await store.list_all())[0]
        assert (stored.tokens_per_user_per_day, stored.tokens_per_user_per_month) == (5_000_000_000, 90_000_000_000)

    async def test_coding_tokens_are_kept_and_unset_stays_unset(self, store) -> None:
        await store.put(replace(row("free"), coding_tokens_per_user_per_month=100_000))
        await store.put(replace(row("pro"), coding_tokens_per_user_per_month=0))
        await store.put(row("team"))
        assert [r.coding_tokens_per_user_per_month for r in await store.list_all()] == [100_000, 0, None]

    async def test_plans_are_listed_in_order_and_delete_removes_one(self, store) -> None:
        await store.put(row("team"))
        await store.put(row("free"))
        await store.put(row("pro"))
        assert [r.plan_id for r in await store.list_all()] == ["free", "pro", "team"]
        assert await store.delete("pro") is True
        assert await store.delete("pro") is False
        assert [r.plan_id for r in await store.list_all()] == ["free", "team"]
