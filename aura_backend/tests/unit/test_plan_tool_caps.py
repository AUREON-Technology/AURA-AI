"""WP-TL-08: daily tool caps a SuperAdmin sets per plan, changeable at runtime."""

from __future__ import annotations

import pytest

from aura_core.adapters.plans import InMemoryPlanToolCapStore
from aura_core.domain.errors import ValidationError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.plans import PLAN_CAPPABLE_TOOLS
from aura_core.domain.tool_usage import DAILY_CAP_KIND
from aura_core.ports.runtime import ToolContext
from tests.plan_tool_cap_store_cases import PlanToolCapStoreCases
from tests.unit.test_tool_daily_caps import Rig

pytestmark = pytest.mark.asyncio


class TestInMemoryStore(PlanToolCapStoreCases):
    @pytest.fixture
    def store(self):
        return InMemoryPlanToolCapStore()


class TestService:
    async def test_the_console_figure_wins_over_the_catalogue_and_deleting_returns_to_it(self, container) -> None:
        plans = container.plans
        free = plans.catalogue["free"]
        assert await plans.effective_tool_cap(free, "web_search") is None
        await plans.set_tool_cap("sa", "free", "web_search", 7)
        assert await plans.effective_tool_cap(free, "web_search") == 7
        await plans.set_tool_cap("sa", "free", "web_search", None)
        assert await plans.effective_tool_cap(free, "web_search") is None

    async def test_zero_means_no_cap_on_that_plan_and_is_not_the_same_as_unset(self, container) -> None:
        plans = container.plans
        await plans.set_tool_cap("sa", "pro", "fetch_url", 0)
        assert await plans.effective_tool_cap(plans.catalogue["pro"], "fetch_url") == 0
        table = {(r["plan"], r["tool"]): r for r in await plans.tool_cap_table()}
        assert table[("pro", "fetch_url")]["source"] == "console" and table[("pro", "fetch_url")]["calls"] == 0
        assert table[("pro", "web_search")]["source"] == "none" and table[("pro", "web_search")]["calls"] is None

    async def test_the_table_lists_every_plan_and_cappable_tool(self, container) -> None:
        table = await container.plans.tool_cap_table()
        assert {(r["plan"], r["tool"]) for r in table} == {
            (p, t) for p in container.plans.catalogue for t in PLAN_CAPPABLE_TOOLS}

    @pytest.mark.parametrize("plan,tool,calls", [
        ("nope", "web_search", 1), ("free", "create_task", 1), ("free", "web_search", -1),
        ("free", "web_search", True), ("free", "web_search", 1_000_001)])
    async def test_a_bad_request_is_refused_and_changes_nothing(self, container, plan, tool, calls) -> None:
        with pytest.raises(ValidationError):
            await container.plans.set_tool_cap("sa", plan, tool, calls)
        assert await container.plans.tool_caps.list_all() == []

    async def test_a_change_is_audited_with_before_and_after(self, container) -> None:
        await container.plans.set_tool_cap("sa", "free", "web_search", 5)
        await container.plans.set_tool_cap("sa", "free", "web_search", 0)
        await container.plans.set_tool_cap("sa", "free", "web_search", None)
        events = list(reversed(await container.audit.query(action="plan.tool_cap")))
        assert [(e.detail["from"], e.detail["to"]) for e in events] == [(None, 5), (5, 0), (0, None)]
        assert {e.resource for e in events} == {"plan:free:web_search"} and {e.actor for e in events} == {"sa"}

    async def test_this_worker_sees_its_own_change_at_once_and_others_within_the_ttl(self, container) -> None:
        plans = container.plans
        free = plans.catalogue["free"]
        assert await plans.effective_tool_cap(free, "web_search") is None  # fills the cache
        # Another worker writes straight to the shared store: this one still holds its copy ...
        from aura_core.domain.plans import PlanToolCap

        await plans.tool_caps.put(PlanToolCap("free", "web_search", 3, container.clock.now(), "other-worker"))
        assert await plans.effective_tool_cap(free, "web_search") is None
        # ... until the TTL passes.
        plans.tool_caps_ttl_s = 0.0
        assert await plans.effective_tool_cap(free, "web_search") == 3


class TestEnforcement:
    """End to end through the container's own resolver: a change in the console is felt by the next call."""

    def _rig(self, container, env_caps=None) -> Rig:
        rig = Rig(env_caps or {})
        rig.registry._plan_daily_cap = container._plan_daily_cap
        rig.registry._plan_capped_tools = container._plan_capped_tools()
        return rig

    async def test_a_cap_set_at_runtime_applies_to_the_next_call_and_lifting_it_stops_it(self, container) -> None:
        rig = self._rig(container)
        assert (await rig.call("web_search"))[0].ok            # no cap yet, and nothing is counted
        await container.plans.set_tool_cap("sa", "free", "web_search", 2)
        assert (await rig.call("web_search"))[0].ok
        assert (await rig.call("web_search"))[0].ok
        assert (await rig.call("web_search"))[0].error_kind == DAILY_CAP_KIND
        await container.plans.set_tool_cap("sa", "free", "web_search", None)
        assert (await rig.call("web_search"))[0].ok
        assert rig.calls["web_search"] == 4, "the refused call never reached the tool"

    async def test_zero_on_a_plan_lifts_the_operator_wide_cap(self, container) -> None:
        rig = self._rig(container, {"web_search": 1})
        assert (await rig.call("web_search"))[0].ok
        assert (await rig.call("web_search"))[0].error_kind == DAILY_CAP_KIND
        await container.plans.set_tool_cap("sa", "free", "web_search", 0)
        assert (await rig.call("web_search"))[0].ok

    async def test_another_plan_is_not_affected(self, container) -> None:
        rig = self._rig(container)
        await container.plans.set_tool_cap("sa", "team", "web_search", 1)
        for _ in range(3):
            assert (await rig.call("web_search"))[0].ok, "a personal (free) workspace has no cap"

    async def test_the_counter_exists_without_any_configured_cap(self, container) -> None:
        assert container.tool_usage is not None
