"""What an earlier step's output becomes in the next step's arguments (Dec 31).

A cloud session's edits were given a search's whole result as the file to change, and a command that quoted
an output ran each of its lines. A path is one checked file name, a command gets one quoted word, and raw
output is neither.
"""

from __future__ import annotations

import shlex

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus
from aura_core.domain.step_values import NoValue, command_ending, file_names, one_line, value_kind
from aura_core.execution import ExecutionEngine
from aura_core.execution.engine import _resolve_output_tokens
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_sandbox_tools
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry

#: The result on the person's screen: the search looked in a folder that is not there.
MISSING_FOLDER = (
    "exit_code=0\n--- stdout ---\n\n--- stderr ---\n"
    "grep: shop-backend-dev/src/Modules/OrderTracking: No such file or directory"
)


def _command(stdout: str, stderr: str = "", code: int = 0) -> str:
    return f"exit_code={code}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}"


def _plan(result: str, *, tool: str = "run_command", source_arguments: dict | None = None) -> Plan:
    return Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(PlanStep(
        id=StepId("s1"), kind=StepKind.TOOL, tool=tool, description="find it", status=StepStatus.SUCCEEDED,
        arguments=source_arguments or {"command": "grep -rln Refund src | head -1"}, result=result),))


def _resolve(target: str, arguments: dict, result: str, **source) -> tuple[dict, list[str], list[str]]:
    problems: list[str] = []
    resolved, unresolved = _resolve_output_tokens(arguments, _plan(result, **source), target, problems=problems)
    return resolved, unresolved, problems


class TestAFileName:
    @pytest.mark.parametrize("stdout", [
        "src/Payments/RefundPolicy.cs",
        "./src/Payments/RefundPolicy.cs\n",
        "src/Payments/RefundPolicy.cs:12:    public bool Allows()",
        "src/Payments/RefundPolicy.cs:12:a\nsrc/Payments/RefundPolicy.cs:40:b\n",
        "src/Payments/RefundPolicy.cs:    public bool Allows()",
    ])
    def test_the_one_file_a_search_found_is_the_path(self, stdout) -> None:
        resolved, unresolved, _ = _resolve("edit_file", {"path": "${s1.output}"}, _command(stdout))
        assert (resolved, unresolved) == ({"path": "src/Payments/RefundPolicy.cs"}, [])

    def test_a_search_that_failed_gives_no_name_and_says_why(self) -> None:
        resolved, unresolved, problems = _resolve("edit_file", {"path": "${s1.output}"}, MISSING_FOLDER)
        assert unresolved == ["s1"] and resolved == {"path": "${s1.output}"}
        assert "found nothing" in problems[0] and "No such file or directory" in problems[0]

    def test_several_files_are_named_instead_of_one_being_picked(self) -> None:
        _, unresolved, problems = _resolve("edit_file", {"path": "${s1.output}"}, _command("a.cs\nb.cs\nc.cs"))
        assert unresolved == ["s1"]
        assert "found 3 files" in problems[0] and "a.cs, b.cs, c.cs" in problems[0]

    @pytest.mark.parametrize("name", ["/etc/passwd", "../other/x.cs", "~/x", "C:\\x.cs", "a\x07b"])
    def test_a_name_outside_the_workspace_is_no_name(self, name) -> None:
        assert _resolve("edit_file", {"path": "${s1.output}"}, _command(name))[1] == ["s1"]

    def test_the_tools_that_work_on_one_file_hand_on_that_file(self) -> None:
        resolved, unresolved, _ = _resolve(
            "edit_file", {"path": "${s1.output}"}, "src/a.py, lines 1 to 2 of 2\nx = 1\ny = 2\n",
            tool="read_code", source_arguments={"path": "src/a.py"})
        assert (resolved, unresolved) == ({"path": "src/a.py"}, [])

    def test_a_file_reached_through_two_steps_is_still_one_file(self) -> None:
        search = _plan("src/a.py:3:x = 1", tool="search_code", source_arguments={"text": "x = 1"}).steps[0]
        read = PlanStep(id=StepId("s2"), kind=StepKind.TOOL, tool="read_code", description="read",
                        depends_on=(StepId("s1"),), arguments={"path": "${s1.output}"},
                        status=StepStatus.SUCCEEDED, result="src/a.py, lines 1 to 1 of 1\nx = 1\n")
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(search, read))
        assert _resolve_output_tokens({"path": "${s2.output}"}, plan, "edit_file") == ({"path": "src/a.py"}, [])

    def test_paths_inside_a_list_of_changes_are_checked_too(self) -> None:
        operations = [{"path": "${s1.output}", "content": "x"}]
        _, unresolved, _ = _resolve("write_files", {"operations": operations}, MISSING_FOLDER)
        assert unresolved == ["s1"]

    def test_a_route_file_in_brackets_is_a_file(self) -> None:
        assert file_names("run_command", {"command": "git ls-files"}, _command("[id].tsx")) == ("[id].tsx",)

    def test_a_branch_is_one_line(self) -> None:
        assert one_line("s1", "run_command", {"command": "git branch --show-current"}, _command("feature/x\n")) == "feature/x"
        with pytest.raises(NoValue):
            one_line("s1", "run_command", {"command": "git log"}, _command("one\ntwo"))


class TestACommand:
    @pytest.mark.parametrize("stdout", [
        "a.txt\ntouch owned", "a.txt; touch owned", "$(touch owned)", "`touch owned`", "a.txt && touch owned",
        "a b.txt", "it's.txt",
    ])
    @pytest.mark.parametrize("template", ["cat ${s1.output}", 'cat "${s1.output}"', "cat '${s1.output}' | head"])
    def test_an_output_is_one_word_or_nothing(self, template, stdout) -> None:
        resolved, unresolved, _ = _resolve("run_command", {"command": template}, _command(stdout))
        if unresolved:
            assert resolved == {"command": template}
            return
        assert shlex.split(resolved["command"])[1] == stdout

    def test_two_lines_are_never_two_commands(self) -> None:
        assert _resolve("run_command", {"command": "cat ${s1.output}"}, _command("a.txt\ntouch owned"))[1] == ["s1"]

    def test_the_search_that_failed_is_not_run_as_a_command(self) -> None:
        assert _resolve("run_command", {"command": "cat ${s1.output}"}, MISSING_FOLDER)[1] == ["s1"]

    def test_a_name_that_needs_quotes_is_refused_inside_a_nested_command(self) -> None:
        template = 'sh -c "cat ${s1.output} | wc -l"'
        assert _resolve("run_command", {"command": template}, _command("a b.txt"))[1] == ["s1"]
        assert _resolve("run_command", {"command": template}, _command("a.txt"))[0] == {
            "command": 'sh -c "cat a.txt | wc -l"'}

    def test_a_name_that_begins_with_a_dash_is_not_an_option(self) -> None:
        assert _resolve("run_command", {"command": "cat ${s1.output}"}, _command("-rf"))[0] == {"command": "cat ./-rf"}

    def test_an_arabic_file_name_is_quoted(self) -> None:
        resolved, unresolved, _ = _resolve("run_command", {"command": "cat ${s1.output}"}, _command("تقرير مالي.txt"))
        assert unresolved == [] and shlex.split(resolved["command"]) == ["cat", "تقرير مالي.txt"]


class TestTextAndEverythingElse:
    def test_a_file_is_written_from_what_was_printed_without_our_headings(self) -> None:
        resolved, unresolved, _ = _resolve("write_file", {"path": "b.txt", "content": "${s1.output}"}, _command("one\ntwo"))
        assert (resolved["content"], unresolved) == ("one\ntwo", [])

    def test_a_file_is_not_written_from_an_output_that_was_cut(self) -> None:
        cut = _command("one\n[aura] 900 characters of stdout omitted from the middle (output was 999 characters)\ntwo")
        assert _resolve("write_file", {"path": "b.txt", "content": "${s1.output}"}, cut)[1] == ["s1"]

    def test_other_arguments_get_the_whole_result(self) -> None:
        assert _resolve("remember_fact", {"text": "${s1.output}"}, MISSING_FOLDER)[0] == {"text": MISSING_FOLDER}

    def test_the_arguments_of_somebody_elses_tool_are_left_alone(self) -> None:
        assert value_kind("mcp_files_read", "path") == "whole"


@pytest.mark.parametrize("command, result, ending", [
    ("grep -rn requisition src", _command("", code=1), "nothing"),
    ("grep -rn x src/OrderTracking | head -20", MISSING_FOLDER, "failed"),
    ("cat a.cs", _command("", "cat: a.cs: No such file or directory", 1), "failed"),
    ("grep -rn x src", _command("src/a.cs:1:x"), "ok"),
    ("ls missing", _command("", "ls: cannot access 'missing'", 2), "failed"),
    ("mkdir -p a", _command(""), "ok"),
    ("pytest -q", _command("1 failed", code=1), "failed"),
    ("cat a.cs", "the text of a PDF", "ok"),
])
def test_how_a_command_really_ended(command, result, ending) -> None:
    assert command_ending(command, result) == ending


class TestThroughTheEngine:
    @pytest.fixture
    def runner(self) -> InMemorySandboxRunner:
        return InMemorySandboxRunner()

    @pytest.fixture
    def registry(self, runner) -> ToolRegistry:
        registry = ToolRegistry(policy=ToolPolicy())
        registry.register_all(build_sandbox_tools(runner))
        return registry

    async def test_a_new_file_is_not_made_under_a_name_from_an_output(self, registry) -> None:
        context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0,
                              capabilities=("engineer_agent",))
        plan = _plan(_command("src/not-there.cs"))
        plan = Plan(id=plan.id, goal=plan.goal, steps=(*plan.steps, PlanStep(
            id=StepId("s2"), kind=StepKind.TOOL, tool="write_file", description="write", depends_on=(StepId("s1"),),
            arguments={"path": "${s1.output}", "content": "x"})))
        outcome = await ExecutionEngine(tools=registry).execute(plan, context=context, capabilities=("engineer_agent",))
        assert outcome.plan.step(StepId("s2")).status is StepStatus.FAILED
        assert "there is no text file" in outcome.failure_messages["s2"]

    async def test_a_step_without_a_file_name_says_so_to_the_next_plan(self, registry) -> None:
        context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0, capabilities=("engineer_agent",))
        plan = _plan(MISSING_FOLDER)
        plan = Plan(id=plan.id, goal=plan.goal, steps=(*plan.steps, PlanStep(
            id=StepId("s2"), kind=StepKind.TOOL, tool="edit_file", description="edit", depends_on=(StepId("s1"),),
            arguments={"path": "${s1.output}", "find": "a", "replace": "b"})))
        outcome = await ExecutionEngine(tools=registry).execute(plan, context=context, capabilities=("engineer_agent",))
        assert outcome.plan.step(StepId("s2")).error_kind == "unresolved_reference"
        assert outcome.tool_reports == [] and "found nothing" in outcome.failure_messages["s2"]


class TestHowACommandEndedIsShown:
    """"Find the refund code" was ticked when the search had looked in a folder that is not there."""

    async def _frames(self, command: str, language: str | None = None):
        registry = ToolRegistry(policy=ToolPolicy())
        for t in build_sandbox_tools(InMemorySandboxRunner()):
            registry.register(t)
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=(PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="run_command", description="Find it",
            arguments={"command": command}),))
        frames = []
        outcome = await ExecutionEngine(tools=registry).execute(
            plan, context=ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0,
                                      metadata={"language": language} if language else {}),
            capabilities=("engineer_agent",), on_event=frames.append)
        return outcome, [f.as_dict() for f in frames if f.status != "running"][-1]

    async def test_a_search_that_found_nothing_is_not_ticked(self) -> None:
        outcome, frame = await self._frames("grep -rn nothing-like-this . | head -5")
        assert (frame["status"], frame["detail"]) == ("degraded", "Found nothing")
        assert outcome.succeeded, "the plan goes on: that it found nothing is what the next step reads"

    async def test_a_command_that_ended_with_an_error_is_shown_as_failed(self) -> None:
        _, frame = await self._frames("ls no-such-folder")
        assert frame["status"] == frame["outcome"] == "failed"
        assert frame["detail"].startswith("It ended with an error")

    async def test_one_that_worked_is_ticked_with_no_remark(self) -> None:
        _, frame = await self._frames("echo done")
        assert (frame["status"], frame["detail"]) == ("succeeded", "")

    async def test_the_words_are_in_the_persons_language(self) -> None:
        _, frame = await self._frames("grep -rn nothing-like-this .", "ar")
        assert frame["status"] == "degraded" and "Found" not in frame["detail"]
