"""Copilot does not save records the app has no screen for.

Life Hub -- calendar, money and health -- was hidden on 2026-11-17 (docs/plans/
mobile-desktop-split_plan.md), but Copilot kept proposing and creating those records, so a person
could save an expense that no screen would ever show. Tasks get their screen back (owner decision
F-8, 2026-12-10). ``AURA_PERSONAL_OS_HIDDEN_KINDS`` withholds the creating tools of the hidden
kinds; listing, updating and deleting stay so records already saved remain reachable, and nothing
already saved is touched.
"""

from __future__ import annotations

import pytest

from aura_core.config.settings import DEFAULT_PERSONAL_OS_HIDDEN_KINDS, ToolSettings
from aura_core.tools.builtin import default_tools
from aura_core.tools.personal_os import (
    CREATION_TOOLS_BY_KIND,
    creation_tools_for,
    matching_personal_os_tool,
)

HIDDEN_CREATORS = {
    "propose_event", "create_calendar_event",
    "propose_expense", "propose_income", "create_finance_record",
    "propose_health_log", "create_health_record",
}
STILL_OFFERED = {
    "propose_task", "create_task", "list_tasks", "update_task", "delete_task",
    "list_calendar_events", "update_calendar_event", "delete_calendar_event",
    "list_finance_records", "update_finance_record", "delete_finance_record",
    "list_health_records", "update_health_record", "delete_health_record",
}


def test_the_default_hides_calendar_money_and_health_but_not_tasks() -> None:
    assert set(DEFAULT_PERSONAL_OS_HIDDEN_KINDS) == {
        "calendar_event", "finance_record", "health_record",
    }
    assert ToolSettings().personal_os_hidden_kinds == DEFAULT_PERSONAL_OS_HIDDEN_KINDS
    assert creation_tools_for(DEFAULT_PERSONAL_OS_HIDDEN_KINDS) == HIDDEN_CREATORS


def test_every_record_kind_names_its_creating_tools() -> None:
    assert set(CREATION_TOOLS_BY_KIND) == {
        "task", "calendar_event", "finance_record", "health_record",
    }
    every = {t.spec.name for t in default_tools(personal_os_store=_store())}
    for tools in CREATION_TOOLS_BY_KIND.values():
        assert set(tools) <= every


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="calender"):
        creation_tools_for(["calender"])


class TestTheEnvironmentSetting:
    def test_unset_keeps_the_default(self, monkeypatch) -> None:
        monkeypatch.delenv("AURA_PERSONAL_OS_HIDDEN_KINDS", raising=False)
        assert ToolSettings.from_env().personal_os_hidden_kinds == DEFAULT_PERSONAL_OS_HIDDEN_KINDS

    @pytest.mark.parametrize("raw", ["none", "None", "", " "])
    def test_none_hides_nothing(self, monkeypatch, raw) -> None:
        monkeypatch.setenv("AURA_PERSONAL_OS_HIDDEN_KINDS", raw)
        assert ToolSettings.from_env().personal_os_hidden_kinds == ()

    def test_a_list_is_read(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_PERSONAL_OS_HIDDEN_KINDS", " Health_Record , finance_record")
        assert ToolSettings.from_env().personal_os_hidden_kinds == (
            "health_record", "finance_record",
        )

    def test_a_typo_stops_start_up(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_PERSONAL_OS_HIDDEN_KINDS", "calendar")
        with pytest.raises(ValueError, match="calendar"):
            ToolSettings.from_env()


class TestDefaultTools:
    def test_nothing_is_hidden_unless_asked(self) -> None:
        names = {t.spec.name for t in default_tools(personal_os_store=_store())}
        assert HIDDEN_CREATORS <= names

    def test_hidden_kinds_lose_only_their_creating_tools(self) -> None:
        names = {
            t.spec.name for t in default_tools(
                personal_os_store=_store(),
                hidden_record_kinds=DEFAULT_PERSONAL_OS_HIDDEN_KINDS,
            )
        }
        assert not HIDDEN_CREATORS & names
        assert STILL_OFFERED <= names


class TestTheDefaultContainer:
    async def test_copilot_is_not_offered_the_hidden_creators(self, container) -> None:
        await container.startup()
        registered = set(container.tools.names())
        assert not HIDDEN_CREATORS & registered
        assert STILL_OFFERED <= registered

    async def test_orchestrator_and_personas_still_declare_tasks_and_reads(
        self, container, user
    ) -> None:
        from tests.unit.test_agents import _request

        await container.startup()
        for agent in ("orchestrator", "task_planner", "finance_advisor", "health_companion"):
            declared = {
                d["name"] for d in await container.kernel._tool_declarations(
                    _request(agent=agent, user_id=user)
                )
            }
            assert not HIDDEN_CREATORS & declared, agent
        orchestrator = {
            d["name"] for d in await container.kernel._tool_declarations(
                _request(agent="orchestrator", user_id=user)
            )
        }
        assert {"propose_task", "list_finance_records", "list_health_records"} <= orchestrator

    async def test_setting_none_brings_them_back(self, container_with_every_record_kind) -> None:
        await container_with_every_record_kind.startup()
        assert HIDDEN_CREATORS <= set(container_with_every_record_kind.tools.names())


class TestPlanningRoute:
    """``matching_personal_os_tool`` only routes to a tool that is offered, so "log an expense"
    no longer starts a plan for a save that cannot happen; a task still does."""

    def _offered(self) -> list[str]:
        return [
            t.spec.name for t in default_tools(
                personal_os_store=_store(),
                hidden_record_kinds=DEFAULT_PERSONAL_OS_HIDDEN_KINDS,
            )
        ]

    @pytest.mark.parametrize("message", [
        "log an expense of 50 EGP for lunch",
        "schedule a meeting with Sara tomorrow at 3pm",
        "I drank 500ml of water",
    ])
    def test_hidden_kinds_do_not_route(self, message) -> None:
        assert matching_personal_os_tool(message, self._offered()) is None

    def test_a_task_still_routes(self) -> None:
        assert matching_personal_os_tool(
            "remind me to call the bank on Thursday", self._offered()
        ) == "propose_task"


def _store():
    from aura_core.adapters.memory_stores import InMemoryPersonalOsStore

    return InMemoryPersonalOsStore()
