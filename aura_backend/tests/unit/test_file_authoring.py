"""The Engineer authors files in their own generations (audit COMP-002, Phase 2 Task 2, ADR-062).

A ``generate`` step with ``{path, instructions}`` writes one file's content in its own model
call; the plan's ``write_file`` step saves it through ``${sN.output}``. File bodies therefore never
travel through the planner's capped JSON, and every write still goes through the tool registry.

The planner is scripted (a real one needs a real model); the kernel, executor, file author,
registry, policy and tools are the real ones, and the model is the scripted echo provider.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.identifiers import UserId
from aura_core.domain.planning import Goal, Plan, PlanId, PlanStep, StepId, StepKind
from aura_core.execution.authoring import strip_wrapping_fence
from aura_core.kernel import TurnRequest
from aura_core.llm.providers.echo import ScriptedTurn
from aura_core.planning import PlanningEngine
from aura_core.prompts import build_default_registry

CAPS = ("engineer_agent",)
APP = "def add(a, b):\n    return a + b\n"
TEST = (
    "import unittest\n\nfrom app import add\n\n\n"
    "class AddTest(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"
)


class _Planner:
    """Plans ``generate`` then ``write_file`` for one path, and records how it was asked."""

    def __init__(self, path: str = "app.py") -> None:
        self.path = path
        self.calls: list[dict] = []

    def needs_plan(self, message, *, available_tools=(), force=None, previous_reply=None) -> bool:
        return True

    @staticmethod
    def goal_from_message(message, *, criteria=()) -> Goal:
        return Goal(description=message.strip(), success_criteria=tuple(criteria))

    async def plan(self, goal, *, available_tools=(), max_steps=None, agentic=False,
                   total_steps=None, authoring=False) -> Plan:
        self.calls.append({"authoring": authoring, "total_steps": total_steps})
        steps = (
            PlanStep(id=StepId("s1"), kind=StepKind.GENERATE, description="write the app",
                     arguments={"path": self.path, "instructions": "A minimal Flask app."}),
            PlanStep(id=StepId("s2"), kind=StepKind.TOOL, description="save the app",
                     tool="write_file", depends_on=(StepId("s1"),),
                     arguments={"path": self.path, "content": "${s1.output}"}),
            PlanStep(id=StepId("s3"), kind=StepKind.TOOL, description="add a test",
                     tool="write_file", arguments={"path": "test_app.py", "content": TEST}),
            # The critic blocks a code change nothing checks (no_verification), as it should; this
            # one really runs the generated code.
            PlanStep(id=StepId("s4"), kind=StepKind.TOOL, description="run the tests",
                     tool="run_command", depends_on=(StepId("s2"), StepId("s3")),
                     arguments={"command": "python3 -m unittest -q test_app"}),
        )
        return Plan(id=PlanId.new(), goal=goal, steps=steps, max_steps=total_steps or 12,
                    authoring=authoring)

    def can_replan(self, plan, *, limit=None) -> bool:
        return False


async def _rig(container, planner):
    """The container's own sandbox tools over the in-memory runner, as `_loop_harness` does it:
    the default test container has no sandbox (no Docker, no paired desktop), so an Engineer
    turn would be offered no file tools at all."""
    await container.startup()
    runner = InMemorySandboxRunner()
    container.sandbox_runner._fallback = runner
    container.kernel._deps.planner = planner
    return runner


def _files(runner) -> dict[str, str]:
    out: dict[str, str] = {}
    for root in runner._scratch_dirs.values():
        for path in root.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                out[path.relative_to(root).as_posix()] = path.read_text()
    return out


async def _engineer_turn(container, user: str = "eng-author"):
    # An Engineer turn needs the person's consent to the current notice, as the app records it.
    await container.engineer_consent.accept(
        UserId(user), ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    return await container.kernel.run(TurnRequest(
        message="Build a Flask app", user_id=UserId(user), agent="engineer", capabilities=CAPS,
        plan=True,
    ))


async def test_an_engineer_plan_generates_then_writes_each_file(container) -> None:
    planner = _Planner()
    runner = await _rig(container, planner)
    echo = container.router.get("echo")
    echo.queue(ScriptedTurn(text=APP), ScriptedTurn(text="Done: wrote app.py."))
    result = await _engineer_turn(container)
    assert _files(runner) == {"app.py": APP, "test_app.py": TEST}, result.text
    statuses = {s["id"]: s["status"] for s in result.plan_summary}
    assert statuses["s4"] == "succeeded", "the generated module passed its test"
    assert "write_file" in result.tool_calls
    assert planner.calls[0]["authoring"] is True
    assert planner.calls[0]["total_steps"] == 48


async def test_the_author_call_is_sized_like_the_planner(container) -> None:
    planner = _Planner()
    await _rig(container, planner)
    echo = container.router.get("echo")
    seen = []
    original = echo.complete

    async def spy(request):
        seen.append(request)
        return await original(request)

    echo.complete = spy
    echo.queue(ScriptedTurn(text=APP), ScriptedTurn(text="ok"))
    await _engineer_turn(container, "eng-size")
    authored = [r for r in seen if "app.py" in str(r.conversation)]
    assert authored, "the author call reached the provider"
    request = authored[0]
    assert request.sampling.max_output_tokens == 700
    assert request.preferred_max_output_tokens == container.settings.reasoning.engineer_author_max_tokens


async def test_a_failed_generation_fails_its_step_and_nothing_is_written(container) -> None:
    planner = _Planner()
    runner = await _rig(container, planner)
    echo = container.router.get("echo")
    echo.queue(ScriptedTurn(text="   "), ScriptedTurn(text="I could not write it."))
    result = await _engineer_turn(container, "eng-fail")
    assert "app.py" not in _files(runner), "an empty generation must not be written"
    assert "${s1.output}" not in "".join(_files(runner).values())
    # The failed generate step sent the loop back to planning (a real model would now try
    # again); the file it was meant to fill was never written, empty or with the token.
    assert "replan" in result.agent_loop["trace"]


async def test_other_personas_get_no_generate_handler(container) -> None:
    planner = _Planner()
    runner = await _rig(container, planner)
    echo = container.router.get("echo")
    echo.queue(ScriptedTurn(text="answer"))
    result = await container.kernel.run(TurnRequest(
        message="Build a Flask app", user_id=UserId("orc"), agent="orchestrator",
        capabilities=CAPS, plan=True))
    assert planner.calls[0]["authoring"] is False
    assert "app.py" not in _files(runner)
    statuses = {s["id"]: s["status"] for s in result.plan_summary}
    assert statuses["s1"] != "failed", "skipped with 'no handler', exactly as before"


def test_one_wrapping_fence_is_removed_and_inner_fences_are_kept() -> None:
    assert strip_wrapping_fence("```python\nprint(1)\n```") == "print(1)\n"
    assert strip_wrapping_fence("```\nx = 1\n```\n") == "x = 1\n"
    readme = "# Title\n\n```bash\nmake\n```\n"
    assert strip_wrapping_fence(readme) == readme, "a fence inside the file is content"
    assert strip_wrapping_fence("plain\n") == "plain\n"


def test_the_planner_prompt_teaches_authoring_only_when_asked() -> None:
    prompts = build_default_registry()
    base = {"goal": "g", "tools": "", "max_steps": "12"}
    plain = prompts.render("task.plan_decomposition", base).text
    authoring = prompts.render("task.plan_decomposition", {**base, "authoring": "true"}).text
    assert "generate step" not in plain
    assert "generate step" in authoring and "${sN.output}" in authoring


async def test_a_replan_keeps_authoring() -> None:
    class Router:
        async def complete(self, request):  # noqa: ANN001
            class R:
                text = '{"steps": [{"id": "s1", "kind": "respond", "description": "answer"}]}'
            self.text = request.conversation
            return R()

    router = Router()
    engine = PlanningEngine(router=router, prompts=build_default_registry(), max_replans=3)
    plan = await engine.plan(Goal(description="g"), authoring=True)
    assert plan.authoring is True
    revised = await engine.replan(plan, reason="again", limit=3)
    assert revised.authoring is True
    assert "generate step" in str(router.text)


async def test_a_generate_step_naming_no_file_is_not_a_file_step(container) -> None:
    """The Engineer's "write a concise summary" step (a text answer the planner labelled
    ``generate``) must not fail with ExecutionError and strand the turn."""
    from aura_core.kernel import TurnRequest as _TurnRequest

    request = _TurnRequest(message="summarise the attached file", user_id=UserId("eng-sum"),
                           agent="engineer", capabilities=CAPS, plan=True)
    plan = Plan(id=PlanId.new(), goal=Goal(description="summarise"), steps=(
        PlanStep(id=StepId("s1"), kind=StepKind.GENERATE, description="Write a concise summary"),
    ))
    handlers = container.kernel._authoring_handlers(request, request.message, plan, ())
    assert handlers is not None
    out = await handlers[StepKind.GENERATE](plan.steps[0])
    assert "nothing was written" in out


@pytest.mark.parametrize("arguments", [{"path": "a.py"}, {"instructions": "x"}, {}])
async def test_a_generate_step_without_path_or_instructions_fails(container, arguments) -> None:
    from aura_core.domain.errors import ExecutionError
    from aura_core.execution.authoring import FileAuthor

    author = FileAuthor(container.router, container.prompts, max_tokens=700, preferred_max_tokens=4096)
    step = PlanStep(id=StepId("s1"), kind=StepKind.GENERATE, description="d", arguments=arguments)
    with pytest.raises(ExecutionError):
        await author.author(step, goal="g", planned_paths=(), context=())
