"""Step progress for a background task (Phase 6, ADR-066, UX-05).

The executor and the agent loop always took an ``on_event`` callback; the kernel never passed one
on the non-streaming path a background task uses, so a running task said only "running". Now the
task queue sets a progress sink around the runner; the kernel hands it to execution; and the
queue keeps ``{done, total, current}`` on the task record (every heartbeat, and at the end).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.execution.engine import StepEvent  # noqa: E402
from aura_core.execution.progress import StepProgress, progress_scope, progress_sink  # noqa: E402
from aura_core.kernel import TurnRequest  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_A, TASKS, _app, _wait  # noqa: E402

PLAN = ('{"steps": [{"id": "s1", "kind": "tool", "tool": "calculator", '
        '"arguments": {"expression": "2+2"}, "description": "Add two and two"}]}')


from tests.unit._task_personas import task_persona  # noqa: E402

def _event(step: str, status: str, description: str = "") -> StepEvent:
    return StepEvent(step_id=step, kind="tool", status=status, description=description)


def test_progress_counts_steps_and_the_current_one() -> None:
    progress = StepProgress()
    progress.note(_event("s1", "running", "Read the spec"))
    progress.note(_event("s2", "running", "Write app.py"))
    assert progress.view()["done"] == 0 and progress.view()["total"] == 2
    progress.note(_event("s1", "succeeded", "Read the spec"))
    view = progress.view()
    assert view["done"] == 1 and view["total"] == 2 and view["current"] == "Write app.py"


def test_progress_counts_across_a_replan() -> None:
    progress = StepProgress()
    for step in ("s1", "s2"):
        progress.note(_event(step, "running", step))
        progress.note(_event(step, "succeeded", step))
    progress.note(_event("s3", "running", "a step the replan added"))
    view = progress.view()
    assert view["done"] == 2 and view["total"] == 3 and view["current"] == "a step the replan added"


def test_without_a_sink_nothing_is_emitted() -> None:
    assert progress_sink() is None
    seen: list[StepEvent] = []
    with progress_scope(seen.append):
        assert progress_sink() is not None
    assert progress_sink() is None


async def test_the_kernel_hands_step_events_to_the_sink(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text=PLAN), ScriptedTurn(text="It is 4."))
    seen: list[StepEvent] = []
    with progress_scope(seen.append):
        await container.kernel.run(TurnRequest(message="what is 2+2, use the calculator",
                                               user_id=UserId("p1"), plan=True))
    assert [(e.step_id, e.status) for e in seen if e.step_id == "s1"][-1] == ("s1", "succeeded")


def test_the_finished_task_keeps_its_progress(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text=PLAN), ScriptedTurn(text="It is 4."))
    with TestClient(_app(container)) as client:
        task = client.post(TASKS, headers=AUTH_A, json={"persona": task_persona(client, AUTH_A), "goal": "what is 2+2, use the calculator",
                                                        "plan": True}).json()["task"]
        done = _wait(client, task["id"], AUTH_A, {"succeeded", "failed"})
        assert done["progress"]["done"] == 1 and done["progress"]["total"] == 1
        assert done["progress"]["current"] in (None, "Add two and two")
