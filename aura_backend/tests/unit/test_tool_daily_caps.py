"""FR-TL-02 / TL-012 (owner decision R15): a daily per-person allowance on costly tools.

Real registry, real policy, the in-memory counter, ``FrozenClock``. The cap is enforced in the registry so
every caller path draws on one allowance: a turn, delegation, and ``research_topic``'s own nested calls.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.adapters.tool_usage import InMemoryToolUsageCounter
from aura_core.config.settings import AuraSettings
from aura_core.domain.errors import ConfigurationError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.telemetry import ToolTelemetry
from aura_core.domain.tool_usage import DAILY_CAP_KIND, next_reset, parse_daily_caps, usage_day
from aura_core.domain.tools import ToolSensitivity
from aura_core.execution.recovery import FailureClass, classify_failure
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import param, tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from aura_core.tools.research import build_research_tools


class Rig:
    def __init__(self, caps: dict[str, int], usage=None, clock=None) -> None:
        self.calls: dict[str, int] = {"web_search": 0, "fetch_url": 0, "notes": 0}
        self.clock = clock or FrozenClock()
        self.usage = usage if usage is not None else InMemoryToolUsageCounter()
        outer = self

        @tool("web_search", "search", param("query", "string", "q"),
              param("limit", "integer", "how many", required=False), sensitivity=ToolSensitivity.PUBLIC)
        async def web_search(query: str, limit: int | None = None) -> str:
            outer.calls["web_search"] += 1
            return '{"results": []}'

        @tool("fetch_url", "fetch", param("url", "string", "u"), sensitivity=ToolSensitivity.PUBLIC)
        async def fetch_url(url: str) -> str:
            outer.calls["fetch_url"] += 1
            return "page"

        @tool("notes", "not capped", sensitivity=ToolSensitivity.PUBLIC)
        async def notes() -> str:
            outer.calls["notes"] += 1
            return "ok"

        self.registry = ToolRegistry(policy=ToolPolicy(), usage=self.usage, daily_caps=caps,
                                     clock=self.clock.now)
        for t in (web_search, fetch_url, notes):
            self.registry.register(t)

    async def call(self, name: str, user: str = "u1", **arguments):
        context = ToolContext(user_id=UserId(user), correlation_id="c", deadline_s=30.0)
        return await self.registry.execute(
            ToolCall(id=ToolCallId.new(), name=name, arguments=arguments or ({"query": "x"} if name == "web_search"
                                                                              else {"url": "https://e.x"} if name == "fetch_url" else {})),
            context)


async def test_call_n_plus_one_is_refused_with_the_cap_kind_and_the_tool_does_not_run() -> None:
    rig = Rig({"web_search": 3})
    for _ in range(3):
        result, _ = await rig.call("web_search")
        assert result.ok
    result, report = await rig.call("web_search")
    assert not result.ok and result.error_kind == DAILY_CAP_KIND
    assert "daily limit" in result.content and "UTC" in result.content, "readable, says when it resets"
    assert rig.calls["web_search"] == 3, "the refused call never reached the tool"
    assert report.allowed is False


async def test_the_next_utc_day_starts_a_fresh_allowance() -> None:
    rig = Rig({"web_search": 1})
    assert (await rig.call("web_search"))[0].ok
    assert not (await rig.call("web_search"))[0].ok
    rig.clock.advance((next_reset(rig.clock.now()) - rig.clock.now() + timedelta(seconds=1)).total_seconds())
    assert (await rig.call("web_search"))[0].ok, "after the reset the first call succeeds"


async def test_people_do_not_share_a_counter_and_an_uncapped_tool_is_untouched() -> None:
    rig = Rig({"web_search": 1})
    assert (await rig.call("web_search", user="alice"))[0].ok
    assert not (await rig.call("web_search", user="alice"))[0].ok
    assert (await rig.call("web_search", user="bob"))[0].ok
    for _ in range(5):
        assert (await rig.call("notes"))[0].ok and (await rig.call("fetch_url"))[0].ok


async def test_a_refused_call_does_not_count_and_is_its_own_metric_outcome() -> None:
    from aura_core.observability.metrics import PROMETHEUS_AVAILABLE, Metrics

    rig = Rig({"web_search": 1})
    if PROMETHEUS_AVAILABLE:
        metrics = Metrics(enabled=True)
        rig.registry._metrics = metrics
    await rig.call("web_search")
    await rig.call("web_search")
    await rig.call("web_search")
    assert await rig.usage.used("u1", "web_search", usage_day(rig.clock.now())) == 1
    if PROMETHEUS_AVAILABLE:
        got = lambda o: metrics.registry.get_sample_value(  # noqa: E731
            "aura_tool_calls_total", {"tool": "web_search", "outcome": o}) or 0.0
        assert got("ok") == 1.0 and got("daily_cap") == 2.0 and got("error") == 0.0


async def test_research_topics_own_nested_calls_draw_on_the_same_allowance() -> None:
    rig = Rig({"web_search": 2})
    (research,) = build_research_tools(lambda: rig.registry)
    rig.registry.register(research)
    context = ToolContext(user_id=UserId("u1"), correlation_id="c", deadline_s=60.0)
    await research.execute({"topic": "heat pumps", "queries": ["a", "b"], "use_local": False,
                            "max_sources": 0}, context)
    # three questions, so three web_search attempts: two admitted, the third refused by the cap.
    assert rig.calls["web_search"] == 2
    assert await rig.usage.used("u1", "web_search", usage_day(rig.clock.now())) == 2
    # and the person's own call now finds the allowance already spent.
    assert (await rig.call("web_search"))[0].error_kind == DAILY_CAP_KIND


async def test_a_counter_outage_fails_open_and_the_call_runs() -> None:
    class Broken:
        async def admit(self, *a):
            raise ConnectionError("database down")

    rig = Rig({"web_search": 1}, usage=Broken())
    for _ in range(3):
        assert (await rig.call("web_search"))[0].ok
    assert rig.calls["web_search"] == 3


async def test_no_cap_configured_means_no_counting_at_all() -> None:
    rig = Rig({})
    for _ in range(5):
        assert (await rig.call("web_search"))[0].ok
    assert await rig.usage.used("u1", "web_search", usage_day(rig.clock.now())) == 0


def test_a_spent_allowance_is_never_retried_and_the_chip_says_refused() -> None:
    assert classify_failure(DAILY_CAP_KIND) is FailureClass.DENIED
    assert ToolTelemetry(name="web_search", ok=False, duration_ms=0.0, allowed=False,
                         error_kind=DAILY_CAP_KIND).outcome == "refused"


class TestSetting:
    def test_the_format_parses_to_pairs(self) -> None:
        assert parse_daily_caps("web_search=50, fetch_url=100") == (("web_search", 50), ("fetch_url", 100))
        assert parse_daily_caps("") == ()

    @pytest.mark.parametrize("bad", ["web_search", "web_search=0", "web_search=-1", "web_search=x",
                                     "=5", "web_search=5,web_search=6"])
    def test_a_malformed_list_is_refused_at_startup(self, bad, monkeypatch) -> None:
        monkeypatch.setenv("AURA_TOOLS_DAILY_CAPS", bad)
        with pytest.raises(ConfigurationError, match="AURA_TOOLS_DAILY_CAPS"):
            AuraSettings.from_env()

    def test_unset_means_no_cap(self, monkeypatch) -> None:
        monkeypatch.delenv("AURA_TOOLS_DAILY_CAPS", raising=False)
        assert AuraSettings.from_env().tools.daily_caps == ()

    def test_the_container_always_builds_a_counter_because_a_plan_cap_can_appear_at_runtime(self, monkeypatch) -> None:
        from aura_core.config.settings import load_settings
        from aura_core.container import Container

        monkeypatch.delenv("AURA_TOOLS_DAILY_CAPS", raising=False)
        try:
            # WP-TL-08: a SuperAdmin can set a plan cap in the console at any time, so the counter is built
            # even with no cap configured (nothing connects until a capped call is counted).
            assert isinstance(Container(load_settings(refresh=True, validate=False)).tool_usage,
                              InMemoryToolUsageCounter)
            monkeypatch.setenv("AURA_TOOLS_DAILY_CAPS", "web_search=5")
            container = Container(load_settings(refresh=True, validate=False))
            assert isinstance(container.tool_usage, InMemoryToolUsageCounter)
        finally:
            monkeypatch.undo()
            load_settings(refresh=True, validate=False)
