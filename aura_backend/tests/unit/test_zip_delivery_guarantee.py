"""A cloud project with no repository always ends with its ZIP (Phase 7, ADR-067, COMP-004).

ADR-063 told the Engineer's planner to call ``package_workspace`` last, but nothing made it: a
plan that forgot, or a replan that dropped the step, finished "succeeded" with nothing to
download. Now the kernel checks after execution: a task turn delivered as a ZIP that ran to
success without packaging is packaged once, in the same turn and workspace, through the same
executor (capability grants and all). Nothing else changes: chat turns, pull-request and folder
deliveries, failed or held turns, turns that ran no tool, and plans that packaged themselves.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone

import pytest

from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.identifiers import UserId
from aura_core.domain.planning import PlanStep, StepId, StepKind
from aura_core.kernel import TurnRequest
from aura_core.llm.providers.echo import ScriptedTurn
from tests.unit.test_file_authoring import APP, CAPS, TEST, _Planner, _rig

ZIP = {"mode": "zip", "target": "cloud"}


class _PackagingPlanner(_Planner):
    """The same plan, ending with its own ``package_workspace`` step."""

    async def plan(self, goal, **kwargs):
        plan = await super().plan(goal, **kwargs)
        step = PlanStep(id=StepId("s5"), kind=StepKind.TOOL, description="package it",
                        tool="package_workspace", depends_on=(StepId("s4"),))
        return type(plan)(id=plan.id, goal=plan.goal, steps=(*plan.steps, step),
                          max_steps=plan.max_steps, authoring=plan.authoring)


class _UnverifiedPlanner(_Planner):
    """A plan the critic sends back (it never runs its change); the replan only answers."""

    async def plan(self, goal, **kwargs):
        plan = await super().plan(goal, **kwargs)
        return type(plan)(id=plan.id, goal=plan.goal, steps=plan.steps[:2],
                          max_steps=plan.max_steps, authoring=plan.authoring)


async def _turn(container, *, user: str, task_id: str | None, delivery=ZIP):
    await container.engineer_consent.accept(
        UserId(user), ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    container.router.get("echo").queue(ScriptedTurn(text=APP), ScriptedTurn(text="Done."))
    return await container.kernel.run(TurnRequest(
        message="Build a small module", user_id=UserId(user), agent="engineer",
        capabilities=CAPS, plan=True, delivery=delivery, task_id=task_id,
    ))


async def test_a_zip_task_that_forgot_to_package_is_packaged(container) -> None:
    await _rig(container, _Planner())
    result = await _turn(container, user="z1", task_id="task-zip-1")
    stored = await container.task_artifacts.get("z1", "task-zip-1")
    assert stored is not None, result.text
    data, meta = stored
    names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert {"app.py", "test_app.py"} <= names
    assert meta["name"].endswith(".zip")
    steps = {s["id"]: s for s in result.plan_summary}
    assert steps["deliver_zip"]["status"] == "succeeded"
    assert result.tool_calls.count("package_workspace") == 1


async def test_a_plan_that_packaged_itself_is_not_packaged_twice(container) -> None:
    await _rig(container, _PackagingPlanner())
    result = await _turn(container, user="z2", task_id="task-zip-2")
    assert await container.task_artifacts.get("z2", "task-zip-2") is not None
    assert result.tool_calls.count("package_workspace") == 1
    assert "deliver_zip" not in {s["id"] for s in result.plan_summary}


@pytest.mark.parametrize("succeeded, held", [(False, False), (True, True)])
async def test_a_failed_or_held_turn_is_not_packaged(container, succeeded, held) -> None:
    """The rule itself, on an outcome the executor returned: nothing runs."""
    from aura_core.domain.planning import Goal, Plan, PlanId
    from aura_core.execution.confirmations import PendingCall
    from aura_core.execution.engine import ExecutionOutcome

    class _Report:
        tool, ok = "write_file", True

    plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(
        PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="write_file", description="w"),))
    outcome = ExecutionOutcome(
        plan=plan, results={}, tool_reports=[_Report()], succeeded=succeeded,
        pending_calls=[PendingCall(step_id="s1", call_id="c1", tool="git_push", arguments={})] if held else [],
    )

    class _Never:
        async def execute(self, *args, **kwargs):
            raise AssertionError("nothing may run")

    container.kernel._deps.executor = _Never()
    request = TurnRequest(message="m", user_id=UserId("z3"), agent="engineer", capabilities=CAPS,
                          delivery=ZIP, task_id="task-zip-3")
    got = await container.kernel._package_if_missing(
        request, outcome, [{"name": "package_workspace"}], context=None, sink=None)
    assert got is outcome and len(got.plan.steps) == 1


async def test_only_a_zip_task_is_packaged(container) -> None:
    await _rig(container, _Planner())
    chat = await _turn(container, user="z4", task_id=None)
    assert "package_workspace" not in chat.tool_calls
    pr = await _turn(container, user="z5", task_id="task-pr-5", delivery={
        "mode": "pull_request", "repo": "acme/app", "target": "cloud", "agent_branch": "aura/x-y"})
    assert "package_workspace" not in pr.tool_calls
    assert await container.task_artifacts.get("z5", "task-pr-5") is None


async def test_a_turn_that_ran_nothing_is_not_packaged(container) -> None:
    await _rig(container, _UnverifiedPlanner())
    result = await _turn(container, user="z6", task_id="task-zip-6")
    assert await container.task_artifacts.get("z6", "task-zip-6") is None
    assert "deliver_zip" not in {s["id"] for s in result.plan_summary}
