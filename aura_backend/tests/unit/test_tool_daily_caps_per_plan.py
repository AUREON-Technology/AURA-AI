"""WP-TL-08: a plan can set the per-person daily cap for a tool (``tool_daily_calls``)."""

from __future__ import annotations

import json

import pytest

from aura_core.adapters.tool_usage import InMemoryToolUsageCounter
from aura_core.domain.errors import ConfigurationError
from aura_core.domain.plans import DEFAULT_CATALOGUE, load_catalogue
from aura_core.domain.tool_usage import DAILY_CAP_KIND
from tests.unit.test_tool_daily_caps import Rig

pytestmark = pytest.mark.asyncio

_FREE = {"workspace_kinds": ["personal", "team"], "min_seats": 1, "max_seats": 3,
         "messages_per_month": 10, "storage_bytes": 1}


def _catalogue(**extra):
    return json.dumps({"free": {**_FREE, **extra}})


class TestCatalogue:
    async def test_built_in_plans_name_no_tool_cap_until_the_owner_decides(self) -> None:
        assert all(p.tool_daily_calls == () for p in DEFAULT_CATALOGUE.values())
        assert DEFAULT_CATALOGUE["free"].tool_daily_cap("web_search") is None

    async def test_a_catalogue_can_set_caps_and_zero_means_none(self) -> None:
        plan = load_catalogue(_catalogue(tool_daily_calls={"web_search": 20, "fetch_url": 0}))["free"]
        assert plan.tool_daily_cap("web_search") == 20
        assert plan.tool_daily_cap("fetch_url") is None
        assert plan.tool_daily_cap("other") is None

    @pytest.mark.parametrize("bad", [[1], {"web_search": -1}, {"web_search": "5"}, {"": 3}, {"web_search": True}])
    async def test_a_bad_figure_stops_boot(self, bad) -> None:
        with pytest.raises(ConfigurationError):
            load_catalogue(_catalogue(tool_daily_calls=bad))


class TestRegistry:
    async def _rig(self, env_caps, plan_caps, *, fail=False):
        rig = Rig(env_caps)

        async def resolver(context, tool):
            if fail:
                raise RuntimeError("plan store down")
            return plan_caps.get(tool)

        rig.registry._plan_daily_cap = resolver
        rig.registry._plan_capped_tools = frozenset(plan_caps)
        return rig

    async def test_the_plan_cap_applies_with_no_operator_cap(self) -> None:
        rig = await self._rig({}, {"web_search": 2})
        for _ in range(2):
            assert (await rig.call("web_search"))[0].ok
        result, _ = await rig.call("web_search")
        assert result.error_kind == DAILY_CAP_KIND and rig.calls["web_search"] == 2

    async def test_the_plan_cap_wins_over_the_operator_cap(self) -> None:
        rig = await self._rig({"web_search": 1}, {"web_search": 3})
        for _ in range(3):
            assert (await rig.call("web_search"))[0].ok
        assert (await rig.call("web_search"))[0].error_kind == DAILY_CAP_KIND

    async def test_a_tool_the_plan_does_not_name_keeps_the_operator_cap(self) -> None:
        rig = await self._rig({"fetch_url": 1}, {"web_search": 5})
        assert (await rig.call("fetch_url"))[0].ok
        assert (await rig.call("fetch_url"))[0].error_kind == DAILY_CAP_KIND

    async def test_a_failed_plan_lookup_falls_back_to_the_operator_cap(self) -> None:
        rig = await self._rig({"web_search": 1}, {"web_search": 9}, fail=True)
        assert (await rig.call("web_search"))[0].ok
        assert (await rig.call("web_search"))[0].error_kind == DAILY_CAP_KIND

    async def test_an_uncapped_tool_never_asks_the_plan(self) -> None:
        rig = await self._rig({}, {"web_search": 1})
        asked: list[str] = []

        async def spy(context, tool):
            asked.append(tool)
            return None

        rig.registry._plan_daily_cap = spy
        await rig.call("notes")
        assert asked == []


class TestContainer:
    async def test_the_container_resolves_the_cap_from_the_callers_plan(self, monkeypatch) -> None:
        from aura_core.config.settings import load_settings
        from aura_core.container import Container
        from aura_core.domain.identifiers import UserId
        from aura_core.ports.runtime import ToolContext

        monkeypatch.delenv("AURA_TOOLS_DAILY_CAPS", raising=False)
        monkeypatch.setenv("AURA_PLAN_CATALOGUE", _catalogue(tool_daily_calls={"web_search": 7}))
        try:
            container = Container(load_settings(refresh=True, validate=False))
            assert isinstance(container.tool_usage, InMemoryToolUsageCounter), "a plan cap needs a counter"
            context = ToolContext(user_id=UserId("u-plan"), correlation_id="c", deadline_s=5.0)
            assert await container._plan_daily_cap(context, "web_search") == 7
            assert await container._plan_daily_cap(context, "fetch_url") is None
        finally:
            monkeypatch.undo()
            load_settings(refresh=True, validate=False)


class TestCounterOutage:
    class _Down:
        async def admit(self, *a, **k):
            raise RuntimeError("down")

    async def _call(self, unattended: bool):
        from aura_core.domain.identifiers import ToolCallId, UserId
        from aura_core.domain.messages import ToolCall
        from aura_core.ports.runtime import ToolContext

        rig = Rig({"web_search": 5}, usage=self._Down())
        context = ToolContext(user_id=UserId("u1"), correlation_id="c", deadline_s=30.0, unattended=unattended)
        result, _ = await rig.registry.execute(
            ToolCall(id=ToolCallId.new(), name="web_search", arguments={"query": "x"}), context)
        return result, rig

    async def test_an_interactive_turn_fails_open(self) -> None:
        result, rig = await self._call(False)
        assert result.ok and rig.calls["web_search"] == 1

    async def test_an_unattended_run_fails_closed(self) -> None:
        result, rig = await self._call(True)
        assert result.error_kind == DAILY_CAP_KIND and rig.calls["web_search"] == 0
