"""Audit A1: only a successful *side-effecting* step (or a pending confirmation) backs a claim.

Before, any succeeded tool backed it, so a turn that ran ``list_tasks`` and then answered
"I've added the task" was left alone.
"""

from __future__ import annotations

import json

from aura_core.domain.identifiers import UserId
from aura_core.domain.telemetry import ToolTelemetry
from aura_core.kernel import AIKernel, TurnRequest
from aura_core.llm.providers.echo import EchoProvider, ScriptedTurn

CLAIM = "Done! I've added the task to your list."


def _echo(container) -> EchoProvider:
    return next(p for p in container.router._providers.values() if isinstance(p, EchoProvider))


def _plan(*steps: dict) -> ScriptedTurn:
    return ScriptedTurn(text=json.dumps({"steps": list(steps)}))


LIST_TASKS = {"id": "s1", "kind": "tool", "tool": "list_tasks", "description": "List tasks",
              "arguments": {}}
PROPOSE_TASK = {"id": "s2", "kind": "tool", "tool": "propose_task", "description": "Create a task",
                "arguments": {"title": "Buy milk"}}


def _request(message: str) -> TurnRequest:
    return TurnRequest(message=message, user_id=UserId("claim-user"), agent="task_planner")


def _t(name: str, *, ok: bool = True, side_effecting: bool = True, allowed: bool = True):
    return ToolTelemetry(name=name, ok=ok, duration_ms=1.0, allowed=allowed,
                         side_effecting=side_effecting)


class TestTheRule:
    def test_a_succeeded_read_does_not_back_a_claim(self) -> None:
        assert AIKernel._is_unbacked_claim(CLAIM, [_t("list_tasks", side_effecting=False)], [], [])

    def test_a_succeeded_write_backs_it(self) -> None:
        assert not AIKernel._is_unbacked_claim(CLAIM, [_t("propose_task")], [], [])

    def test_a_read_and_a_write_together_back_it(self) -> None:
        tools = [_t("list_tasks", side_effecting=False), _t("propose_task")]
        assert not AIKernel._is_unbacked_claim(CLAIM, tools, [], [])

    def test_a_failed_or_refused_write_does_not_back_it(self) -> None:
        assert AIKernel._is_unbacked_claim(CLAIM, [_t("propose_task", ok=False)], [], [])
        assert AIKernel._is_unbacked_claim(CLAIM, [_t("propose_task", allowed=False)], [], [])

    def test_a_pending_confirmation_backs_it(self) -> None:
        assert not AIKernel._is_unbacked_claim(CLAIM, [], ["write_file"], [])
        assert not AIKernel._is_unbacked_claim(CLAIM, [], [], [{"call_id": "step_s1"}])

    def test_an_unknown_tool_is_never_a_false_hit(self) -> None:
        # ToolTelemetry's default: a tool whose spec could not be read counts as side-effecting.
        assert not AIKernel._is_unbacked_claim(
            CLAIM, [ToolTelemetry(name="mystery", ok=True, duration_ms=1.0)], [], []
        )


class TestThroughTheKernel:
    async def test_a_read_then_a_false_write_claim_is_flagged_on_the_stream(self, container) -> None:
        await container.startup()
        _echo(container).queue(_plan(LIST_TASKS), ScriptedTurn(text=CLAIM))
        frames = [f async for f in container.kernel.stream(_request("list my tasks"))]
        done = frames[-1]
        assert any(t["name"] == "list_tasks" and t["ok"] for t in done["tools"])
        assert "unbacked_action_claim" in done["degraded_reasons"]
        assert [f for f in frames if f.get("reason") == "unbacked_action_claim"]

    async def test_a_read_then_a_false_write_claim_is_flagged_on_run(self, container) -> None:
        await container.startup()
        _echo(container).queue(_plan(LIST_TASKS), ScriptedTurn(text=CLAIM))
        result = await container.kernel.run(_request("list my tasks"))
        assert "unbacked_action_claim" in result.telemetry.degraded_reasons
        assert "no action was actually taken" in result.text

    async def test_a_successful_propose_task_is_not_flagged(self, container) -> None:
        await container.startup()
        _echo(container).queue(_plan(PROPOSE_TASK), ScriptedTurn(text=CLAIM))
        frames = [f async for f in container.kernel.stream(_request("add a task to buy milk"))]
        done = frames[-1]
        assert any(t["name"] == "propose_task" and t["ok"] for t in done["tools"])
        assert "unbacked_action_claim" not in done["degraded_reasons"]
        assert not [f for f in frames if f.get("reason") == "unbacked_action_claim"]

    async def test_a_read_and_a_successful_write_is_not_flagged(self, container) -> None:
        await container.startup()
        step2 = {**PROPOSE_TASK, "depends_on": []}
        _echo(container).queue(_plan(LIST_TASKS, step2), ScriptedTurn(text=CLAIM))
        result = await container.kernel.run(_request("check my tasks then add a task to buy milk"))
        assert "unbacked_action_claim" not in result.telemetry.degraded_reasons
