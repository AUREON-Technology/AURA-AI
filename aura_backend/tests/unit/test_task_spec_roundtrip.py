"""What survives the wait between a task's acceptance and its run (KAN-197).

Approve, retry and the queue itself rebuild the ``TurnRequest`` from the stored spec, so a field the
spec does not carry is *reset to its default* -- for a trust or grant field, a widening: a tainted
turn resumes clean, a narrowed delegation resumes with its full tool set. These tests make that a
decision instead of an accident:

* every ``TurnRequest`` field is in exactly one of four lists (persisted, rebuilt from the task,
  deliberately not carried, refused when set), so adding a field fails here until someone chooses;
* every persisted field really round-trips, with a value that is not its default;
* a turn carrying a field a task cannot keep is refused at enqueue (422), and its reserved message
  is given back.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest

from aura_core.domain.caller_context import CallerContext
from aura_core.domain.company_ask import CompanyAskScope
from aura_core.domain.custom_agents import CustomAgent
from aura_core.domain.identifiers import CorrelationId, SessionId, UserId
from aura_core.domain.images import ImageInput
from aura_core.domain.llm import DataClassification, RoutingPolicy, WorkloadClass
from aura_core.domain.reasoning import ReasoningStrategy
from aura_core.domain.tools import ToolSensitivity
from aura_core.kernel.kernel import TurnRequest
from aura_core.tasks import AgentTask, TaskStatus
from aura_core.tasks.runner import (
    NOT_CARRIED_FIELDS,
    PERSISTED_FIELDS,
    REBUILT_FIELDS,
    REFUSED_IF_SET_FIELDS,
    TurnNotQueueableError,
    refused_fields,
    spec_to_turn,
    turn_to_spec,
)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
ALL_FIELDS = {f.name for f in dataclasses.fields(TurnRequest)}

#: A value that is not the field's default, for each persisted field.
NON_DEFAULTS = {
    "message": "do the thing",
    "plan_charge": {"workspace_id": "ws-1", "period": "2026-12"},
    "user_id": UserId("alice"),
    "session_id": SessionId("sess-1"),
    "knowledge_owner": UserId("team-1"),
    "agent": "researcher",
    "custom_agent": None,  # covered by its own test: the spec keeps only the id
    "use_knowledge": False,
    "use_memory": False,
    "use_tools": False,
    "plan": True,
    "plan_mode": "review",
    "complexity": "complex",
    "delivery": {"kind": "project", "repo": "acme/app"},
    "workspace_files": ({"path": "attachments/a.txt", "text": "hello", "source": "upload"},),
    "success_criteria": ("tests pass",),
    "strategy": ReasoningStrategy.CHAIN_OF_THOUGHT if hasattr(ReasoningStrategy, "CHAIN_OF_THOUGHT")
    else next(iter(ReasoningStrategy)),
    "routing_policy": RoutingPolicy.QUALITY_FIRST,
    "require_local": True,
    "inherited_classification": DataClassification.SENSITIVE,
    "capabilities": ("engineer_agent",),
    "approval_ids": ("appr-1",),
    "max_output_tokens": 2048,
    "temperature": 0.9,
    "delegated_tool_grant": frozenset({"search_knowledge"}),
    "desktop_task_isolation": True,
    "workspace_root": "/work/app",
    "chat_repo": "acme/app",
    "place": "github",
    "origin": "phone",
    "caller_context": (CallerContext.of(id="c1", text="a document", source="upload"),),
    "preferred_language": "ar",
    "timezone": "Africa/Cairo",
}

#: A value that is not the field's default, for each field a task cannot keep.
REFUSED_SAMPLES = {
    "approval_edits": ({"approval_id": "appr-1", "push": False},),
    "inherited_taint": True,
    "handoff_context": (CallerContext.of(id="handoff:1", text="goal", source="handoff"),),
    "delegated_tool_prefixes": frozenset({"read_"}),
    "delegated_risk_ceiling": ToolSensitivity.PERSONAL,
    "delegation_depth": 1,
    "host_device_id": "dev-1",
    "images": (ImageInput(media_type="image/png", data=b"x", width=1, height=1),),
    "chat_files": (CallerContext.of(id="chat-file-1-h", text="a file", source="chat file 1"),),
    "chat_files_report": ({"id": "1", "name": "a.txt", "mode": "whole", "chars_used": 6},),
    "chat_files_prompt_tokens": 6000,
    "chat_files_skipped": True,
    "keep_image_descriptions": True,
    "image_names": ("meter.jpg",),
    "image_description_limit": 3,
    "image_description_storage": ("ws-1", None, None),
    "company_scope": CompanyAskScope(company="acme", company_name="Acme", person="u_7", tables=frozenset({"orders"})),
    "response_schema": {"type": "object"},
    "pinned_model": "some-model",
    "pinned_skill": "meeting-notes",
    "confirm_model_override": True,
    "retry_of": "run-1",
    "route": "voice",
    "workload": WorkloadClass.VOICE,
}


from tests.unit._task_personas import task_persona  # noqa: E402

def _task() -> AgentTask:
    return AgentTask(
        id="task-1", owner="alice", goal="g", persona="orchestrator", status=TaskStatus.QUEUED,
        priority="normal", created_at=NOW, updated_at=NOW, heartbeat_at=NOW,
        correlation_id="corr-1",
    )


def _full_turn() -> TurnRequest:
    values = {k: v for k, v in NON_DEFAULTS.items() if k != "custom_agent"}
    return TurnRequest(**values)


class TestEveryFieldIsClassified:
    def test_each_field_of_turn_request_is_in_exactly_one_list(self) -> None:
        lists = {
            "PERSISTED_FIELDS": set(PERSISTED_FIELDS), "REBUILT_FIELDS": set(REBUILT_FIELDS),
            "NOT_CARRIED_FIELDS": set(NOT_CARRIED_FIELDS), "REFUSED_IF_SET_FIELDS": set(REFUSED_IF_SET_FIELDS),
        }
        classified = set().union(*lists.values())
        unclassified = ALL_FIELDS - classified
        assert not unclassified, (
            f"TurnRequest has field(s) {sorted(unclassified)} that a stored task neither carries nor "
            "refuses. A task rebuilds its turn from the spec, so the field would reset to its default "
            "when the task runs. Decide in aura_core/tasks/runner.py: write it in turn_to_spec and "
            "read it in spec_to_turn (PERSISTED_FIELDS), or say why it may be dropped "
            "(NOT_CARRIED_FIELDS / REBUILT_FIELDS), or refuse to enqueue it (REFUSED_IF_SET_FIELDS)."
        )
        stale = classified - ALL_FIELDS
        assert not stale, f"these names are no longer TurnRequest fields: {sorted(stale)}"
        names = list(lists)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                assert not lists[a] & lists[b], f"{a} and {b} both list {sorted(lists[a] & lists[b])}"

    def test_every_dropped_or_refused_field_says_why(self) -> None:
        for table in (REBUILT_FIELDS, NOT_CARRIED_FIELDS, REFUSED_IF_SET_FIELDS):
            assert all(len(reason) > 20 for reason in table.values())

    def test_the_fixtures_cover_every_persisted_and_refused_field(self) -> None:
        assert set(NON_DEFAULTS) == set(PERSISTED_FIELDS), "a persisted field needs a sample value"
        assert set(REFUSED_SAMPLES) == set(REFUSED_IF_SET_FIELDS), "a refused field needs a sample value"


class TestPersistedFieldsRoundTrip:
    def test_the_spec_writes_exactly_the_persisted_fields(self) -> None:
        spec = turn_to_spec(_full_turn())
        assert set(spec) - {"v"} == set(PERSISTED_FIELDS)

    @pytest.mark.parametrize("name", sorted(set(PERSISTED_FIELDS) - {"custom_agent"}))
    def test_each_persisted_field_survives_with_a_non_default_value(self, name: str) -> None:
        turn = _full_turn()
        field = next(f for f in dataclasses.fields(TurnRequest) if f.name == name)
        original = getattr(turn, name)
        if field.default is not dataclasses.MISSING:
            assert original != field.default, f"the sample for {name} is its default: it proves nothing"
        back = spec_to_turn(turn_to_spec(turn), task=_task())
        got = getattr(back, name)
        if name == "caller_context":
            assert [(c.id, c.text.raw(), c.source) for c in got] == [(c.id, c.text.raw(), c.source) for c in original]
        else:
            assert got == original, f"{name} did not survive the round trip"

    def test_the_rebuilt_fields_come_from_the_task_record(self) -> None:
        back = spec_to_turn(turn_to_spec(_full_turn()), task=_task())
        assert back.task_id == "task-1" and back.correlation_id == CorrelationId("corr-1")

    def test_a_custom_agent_travels_as_its_id_only(self) -> None:
        agent = CustomAgent(
            id="custom:abc", owner_id=UserId("alice"), name="n", base_agent_id="researcher",
            created_at=NOW, updated_at=NOW, allowed_tools=("search_knowledge",))
        spec = turn_to_spec(dataclasses.replace(_full_turn(), custom_agent=agent))
        assert spec["custom_agent"] == "custom:abc"
        assert "allowed_tools" not in repr(spec), "the agent's own narrowing is looked up again, under its owner"

    def test_a_delegated_grant_of_nothing_stays_nothing(self) -> None:
        """An empty grant (a service key) is not 'no grant': it must not widen to every tool."""
        turn = dataclasses.replace(_full_turn(), delegated_tool_grant=frozenset())
        back = spec_to_turn(turn_to_spec(turn), task=_task())
        assert back.delegated_tool_grant == frozenset()


class TestWhatATaskCannotKeepIsRefused:
    @pytest.mark.parametrize("name", sorted(REFUSED_IF_SET_FIELDS))
    def test_a_turn_carrying_it_is_refused_not_resumed_without_it(self, name: str) -> None:
        turn = dataclasses.replace(_full_turn(), **{name: REFUSED_SAMPLES[name]})
        assert refused_fields(turn) == [name]
        with pytest.raises(TurnNotQueueableError) as refused:
            turn_to_spec(turn)
        assert refused.value.fields == [name] and name in str(refused.value)
        assert refused.value.http_status == 422

    def test_every_refused_sample_really_differs_from_the_default(self) -> None:
        for name, sample in REFUSED_SAMPLES.items():
            assert refused_fields(dataclasses.replace(_full_turn(), **{name: sample})) == [name]

    def test_an_ordinary_turn_is_not_refused(self) -> None:
        assert refused_fields(_full_turn()) == []

    def test_a_tainted_delegated_turn_names_everything_it_would_lose(self) -> None:
        turn = dataclasses.replace(
            _full_turn(), inherited_taint=True, delegation_depth=1,
            delegated_tool_prefixes=frozenset({"read_"}))
        with pytest.raises(TurnNotQueueableError) as refused:
            turn_to_spec(turn)
        assert refused.value.fields == ["delegation_depth", "delegated_tool_prefixes", "inherited_taint"]

    @pytest.mark.parametrize("name", sorted(NOT_CARRIED_FIELDS))
    def test_a_per_request_object_is_dropped_not_stored(self, name: str) -> None:
        sample = {
            "code_session": True,
            "connector_tokens": {"drive": object()},
            "previous_agent": "finance_advisor",
            "route_custom_agents": (object(),),
            "permission_mode": "auto",
            "permission_paid": False,
            "remember": ({"approval_id": "apr.x.y", "scope": "chat", "pattern": None},),
        }[name]
        turn = dataclasses.replace(_full_turn(), **{name: sample})
        spec = turn_to_spec(turn)
        assert name not in spec and "object at" not in repr(spec)
        field = next(f for f in dataclasses.fields(TurnRequest) if f.name == name)
        assert getattr(spec_to_turn(spec, task=_task()), name) == field.default


class TestThroughTheRealRoute:
    """The three places that enqueue a turn (submit, approve, retry) all go through ``turn_to_spec``;
    a refusal there must be a 422 that leaves nothing queued and costs the person no message."""

    def test_a_producer_that_queues_a_tainted_turn_is_refused_and_the_message_given_back(
        self, container, monkeypatch
    ) -> None:
        from fastapi.testclient import TestClient

        import aura_core.api.agent_tasks as route
        from tests.unit.test_agent_task_gateway import AUTH_A, TASKS, _app

        real = route.turn_to_spec
        monkeypatch.setattr(route, "turn_to_spec", lambda turn: real(dataclasses.replace(turn, inherited_taint=True)))
        with TestClient(_app(container)) as client:
            refused = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": "x", "plan": False, "use_tools": False}, headers=AUTH_A)
            listed = client.get(TASKS, headers=AUTH_A).json()
        assert refused.status_code == 422, refused.text
        assert "inherited_taint" in refused.text
        assert listed["tasks"] == [], "nothing was queued"
        import asyncio

        async def used() -> int:
            ws = (await container.tenancy.ensure_personal("alice")).id
            return (await container.plans.usage(ws))["messages_used"]

        assert asyncio.run(used()) == 0, "the refused request still used up one of the person's messages"


class TestAQueuedTaskIsChargedToThePlan:
    """KAN-197 follow-up: a queued task's tokens count against the person's monthly allowance, and
    a background child it starts reserves a message, exactly as for a live turn."""

    def _tokens(self, container, person: str = "alice") -> int:
        import asyncio

        async def read() -> int:
            ws = (await container.tenancy.ensure_personal(person)).id
            return (await container.plans.member_tokens(ws, [person]))[person]

        return asyncio.run(read())

    def _run_one(self, container, goal: str = "say hi"):
        from fastapi.testclient import TestClient

        from tests.unit.test_agent_task_gateway import AUTH_A, TASKS, _app, _wait

        with TestClient(_app(container)) as client:
            made = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": goal, "plan": False, "use_tools": False}, headers=AUTH_A)
            assert made.status_code in (200, 201, 202), made.text
            done = _wait(client, made.json()["task"]["id"], AUTH_A, {"succeeded", "failed"})
        return made, done

    def test_the_tasks_tokens_raise_the_monthly_meter(self, container) -> None:
        assert self._tokens(container) == 0
        _made, done = self._run_one(container)
        assert done["status"] == "succeeded", done
        assert self._tokens(container) > 0, "a queued task's tokens were never counted"

    def test_a_task_over_the_allowance_makes_the_next_submit_402(self, container) -> None:
        from types import MappingProxyType

        from fastapi.testclient import TestClient

        from tests.unit.test_agent_task_gateway import AUTH_A, TASKS, _app

        free = container.plans.catalogue["free"]
        container.plans.catalogue = MappingProxyType(
            {**container.plans.catalogue, "free": dataclasses.replace(free, tokens_per_user_per_month=1)})
        _made, done = self._run_one(container)
        assert done["status"] == "succeeded", done
        with TestClient(_app(container)) as client:
            again = client.post(TASKS, json={"persona": task_persona(client, AUTH_A), "goal": "again", "plan": False, "use_tools": False}, headers=AUTH_A)
        assert again.status_code == 402, again.text

    def test_the_rebuilt_admit_child_reserves_and_gives_back_a_message(self, container) -> None:
        import asyncio

        from aura_core.tasks.runner import KernelTaskRunner

        async def go() -> tuple[int, int]:
            ws = (await container.tenancy.ensure_personal("alice")).id
            runner = KernelTaskRunner(container.kernel, plans=lambda: container.plans)
            turn = runner._charge(dataclasses.replace(
                _full_turn(), user_id=UserId("alice"),
                plan_charge={"workspace_id": ws, "period": "2026-12"}))
            assert turn.on_tokens is not None and turn.admit_child is not None
            give_back = await turn.admit_child()
            used = (await container.plans.usage(ws))["messages_used"]
            await give_back()
            return used, (await container.plans.usage(ws))["messages_used"]

        assert asyncio.run(go()) == (1, 0)

    def test_a_task_with_no_plan_charge_stays_uncharged(self, container) -> None:
        from aura_core.tasks.runner import KernelTaskRunner

        turn = KernelTaskRunner(container.kernel, plans=lambda: container.plans)._charge(
            dataclasses.replace(_full_turn(), plan_charge=None))
        assert turn.on_tokens is None and turn.admit_child is None
