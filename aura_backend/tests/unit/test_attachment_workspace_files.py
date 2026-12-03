"""The attached files themselves reach the Engineer's workspace (Phase 8, ADR-068).

Until now an attachment's text was shown to the analyst and the Engineer as caller context, but the
file never existed in the workspace: a CSV the app must load, or a module the person wrote, had to be
retyped from the context by the model. Now each read file is recorded as ``(path, text)`` at upload,
carried whole in the task's stored request (and across the plan hand-off), and written under
``attachments/`` before the Engineer's first step, through the executor's own ``write_files``. A
file whose attachment context was quarantined is not written; a resumed turn writes nothing.
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.domain.caller_context import CallerContext  # noqa: E402
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.domain.planning import PlanStep, StepId, StepKind  # noqa: E402
from aura_core.kernel import TurnRequest  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from aura_core.tasks.intake import read_attachment, workspace_name  # noqa: E402
from tests.unit.test_agent_task_projects import (  # noqa: E402
    AUTH_E, ENG, PLAN, TASKS, _app, _engineer_ready, _wait,
)
from tests.unit.test_file_authoring import CAPS, _files, _Planner, _rig  # noqa: E402
from tests.unit.test_task_attachments import _upload  # noqa: E402

CSV = "id,title\n1,Buy milk\n2,Walk the dog\n"
MODULE = "def total(items):\n    return sum(items)\n"


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    return buf.getvalue()


def _spec(container, owner: str, task_id: str) -> dict:
    return asyncio.run(container.agent_task_store.spec(owner, task_id))


# -- intake --------------------------------------------------------------------------------------

def test_a_text_file_is_recorded_under_its_own_name() -> None:
    read = read_attachment("todos.csv", CSV.encode())
    assert read.files == (("todos.csv", CSV),)


def test_an_archive_records_each_readable_member_and_skips_binaries() -> None:
    data = _zip({"src/app.py": MODULE.encode(), "README.md": b"# Todo\n", "logo.png": b"\x89PNG\r\n\x1a\n\x00\x00"})
    read = read_attachment("project.zip", data)
    assert dict(read.files) == {"src/app.py": MODULE, "README.md": "# Todo\n"}


def test_extracted_text_never_poses_as_the_original() -> None:
    assert workspace_name("spec.pdf", "pdf") == "spec.pdf.txt"
    assert workspace_name("wireframe.png", "image") == "wireframe.png.txt"
    assert workspace_name("app.py", "text") == "app.py"


# -- the stored request and the hand-off ----------------------------------------------------------

def test_the_files_travel_with_the_task_and_across_the_plan_handoff(container) -> None:
    with TestClient(_app(container)) as client:
        _engineer_ready(container, client)
        one = _upload(client, "todos.csv", CSV.encode(), headers=AUTH_E).json()["attachment"]
        two = _upload(client, "starter.zip", _zip({"src/app.py": MODULE.encode()}), headers=AUTH_E).json()["attachment"]
        again = _upload(client, "todos.csv", b"id\n", headers=AUTH_E).json()["attachment"]
        container.router.get("echo").queue(ScriptedTurn(text=PLAN))
        analyst = client.post(TASKS, headers=AUTH_E, json={
            "goal": "Build a Todo API", "persona": "analyst", "plan": False, "use_tools": False,
            "attachments": [one["id"], two["id"], again["id"]]}).json()["task"]
        files = {f["path"]: f["text"] for f in _spec(container, ENG, analyst["id"])["workspace_files"]}
        assert files == {"attachments/todos.csv": CSV, "attachments/starter/src/app.py": MODULE,
                         "attachments/todos.csv.2": "id\n"}
        _wait(client, analyst["id"], AUTH_E, {"plan_ready"})
        engineer = client.post(f"{TASKS}/{analyst['id']}/plan/approve", headers=AUTH_E, json={}).json()["task"]
        carried = {f["path"] for f in _spec(container, ENG, engineer["id"])["workspace_files"]}
        assert carried == set(files)


# -- the kernel ------------------------------------------------------------------------------------

class _ReadingPlanner(_Planner):
    """The usual authoring plan, plus a first step that reads an attached file."""

    def __init__(self) -> None:
        super().__init__()
        self.goals: list[str] = []

    async def plan(self, goal, **kwargs):
        self.goals.append(goal.description)
        plan = await super().plan(goal, **kwargs)
        read = PlanStep(id=StepId("s0"), kind=StepKind.TOOL, description="read the data",
                        tool="run_command", arguments={"command": "cat attachments/todos.csv"})
        return type(plan)(id=plan.id, goal=plan.goal, steps=(read, *plan.steps),
                          max_steps=plan.max_steps, authoring=plan.authoring)


FILES = (
    {"path": "attachments/todos.csv", "text": CSV, "source": "attachment:todos.csv"},
    {"path": "attachments/evil.py", "text": "x = 1\n", "source": "attachment:evil.py"},
)


async def _engineer(container, *, context_sources: tuple[str, ...], agent: str = "engineer"):
    await container.engineer_consent.accept(
        UserId("wf"), ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    container.router.get("echo").queue(ScriptedTurn(text="def add(a, b):\n    return a + b\n"),
                                       ScriptedTurn(text="Done."))
    return await container.kernel.run(TurnRequest(
        message="Build the Todo app", user_id=UserId("wf"), agent=agent, capabilities=CAPS,
        plan=True, task_id="task-wf", workspace_files=FILES,
        caller_context=tuple(CallerContext.of(id=f"c{n}", text="attached", source=src)
                             for n, src in enumerate(context_sources)),
    ))


async def test_the_engineer_finds_the_files_before_its_first_step(container) -> None:
    planner = _ReadingPlanner()
    runner = await _rig(container, planner)
    result = await _engineer(container, context_sources=("attachment:todos.csv", "attachment:evil.py"))
    written = _files(runner)
    assert written["attachments/todos.csv"] == CSV and written["attachments/evil.py"] == "x = 1\n"
    steps = {s["id"]: s["status"] for s in result.plan_summary}
    assert steps["attach_files_1"] == "succeeded"
    assert steps["s0"] == "succeeded", "the plan's first step read the file the kernel placed"
    assert "attachments/todos.csv" in planner.goals[0] and "do not write them again" in planner.goals[0]


async def test_a_quarantined_attachment_is_not_written(container) -> None:
    """Only todos.csv's context survived guarding (evil.py's was dropped): only it is placed."""
    planner = _ReadingPlanner()
    runner = await _rig(container, planner)
    await _engineer(container, context_sources=("attachment:todos.csv",))
    written = _files(runner)
    assert "attachments/todos.csv" in written and "attachments/evil.py" not in written
    assert "evil.py" not in planner.goals[0]


async def test_only_the_engineer_places_files(container) -> None:
    planner = _ReadingPlanner()
    runner = await _rig(container, planner)
    await _engineer(container, context_sources=("attachment:todos.csv",), agent="orchestrator")
    assert not any(p.startswith("attachments/") for p in _files(runner))
