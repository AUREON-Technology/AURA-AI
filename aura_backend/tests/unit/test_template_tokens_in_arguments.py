"""``${...}`` inside tool arguments (audit AG-001).

Only a *step reference* -- ``${<step>.output}``, the data-flow syntax ``planning/engine.py`` and
``execution/engine.py`` share -- is a placeholder. Any other ``${...}`` is ordinary content: shell
parameter expansion, JS/TS template literals, Dart/Kotlin interpolation, GitHub Actions
``${{ ... }}``. Rejecting those made the Engineer unable to run or write most real code, and a
real reference nested inside an array/object argument was neither resolved nor rejected, so the
literal token was written into the file.
"""

from __future__ import annotations

import pytest

from aura_core.domain.errors import ValidationError
from aura_core.domain.identifiers import PlanId, StepId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus
from aura_core.domain.tools import ParameterSpec, ToolSpec
from aura_core.execution import ExecutionEngine
from aura_core.execution.engine import _resolve_output_tokens
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import param, tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from aura_core.tools.schema import validate_arguments


def _text_tool() -> ToolSpec:
    return ToolSpec(
        name="t", description="d",
        parameters=(ParameterSpec(name="text", type="string", description="d"),),
    )


def _operations_tool() -> ToolSpec:
    return ToolSpec(
        name="write_many", description="d",
        parameters=(
            ParameterSpec(name="operations", type="array", item_type="object", description="d"),
        ),
    )


def _plan(*steps: PlanStep) -> Plan:
    return Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)


LEGITIMATE_CONTENT = [
    'for f in *.py; do echo "${f}"; done',
    'echo "${HOME}"',
    "const greeting = `hello ${name}`;",
    "Text('${user.name}')",
    "echo ${{ secrets.TOKEN }}",
    "x ${ y } z",
    "${}",
    "}${a}",
    "${ ${a}",
    "${output}",  # no step-reference shape: no ".output" suffix
    "${a.outputs}",
]


class TestSchemaAcceptsOrdinaryInterpolation:
    @pytest.mark.parametrize("text", LEGITIMATE_CONTENT)
    def test_a_string_argument_with_non_reference_interpolation_is_accepted(self, text) -> None:
        assert validate_arguments(_text_tool(), {"text": text}) == {"text": text}

    def test_the_same_content_nested_in_an_array_of_objects_is_accepted(self) -> None:
        operations = [{"path": "a.sh", "content": 'echo "${HOME}"'}]
        assert validate_arguments(_operations_tool(), {"operations": operations}) == {
            "operations": operations
        }


class TestSchemaStillRejectsStepReferences:
    @pytest.mark.parametrize("text", [
        "${s1.output}",
        "Summary: ${read_readme.output}",
        "x ${ s9.output } y",
        "${a-b.c.output}",
    ])
    def test_a_surviving_step_reference_is_rejected(self, text) -> None:
        with pytest.raises(ValidationError) as excinfo:
            validate_arguments(_text_tool(), {"text": text})
        assert excinfo.value.kind == "unresolved_argument"

    def test_a_surviving_step_reference_is_rejected_at_any_nesting_depth(self) -> None:
        operations = [{"path": "a.txt", "content": "ok"},
                      {"path": "b.txt", "meta": {"note": ["fine", "see ${s9.output}"]}}]
        with pytest.raises(ValidationError) as excinfo:
            validate_arguments(_operations_tool(), {"operations": operations})
        assert excinfo.value.kind == "unresolved_argument"

    def test_a_reference_shaped_value_in_a_dict_key_is_not_treated_as_content(self) -> None:
        # Keys are structure, not model-authored data; only values are scanned.
        operations = [{"${s9.output}": "value"}]
        assert validate_arguments(_operations_tool(), {"operations": operations})


class TestResolverReachesNestedValues:
    def _plan_with_result(self, result: str) -> Plan:
        done = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="x", description="d",
                        status=StepStatus.SUCCEEDED, result=result)
        return _plan(done)

    def test_a_reference_inside_an_array_of_objects_is_replaced_with_the_real_output(self) -> None:
        arguments = {"operations": [{"path": "README.md", "content": "Summary: ${s1.output}"}],
                     "note": "plain"}
        resolved, unresolved = _resolve_output_tokens(arguments, self._plan_with_result("REAL"))
        assert unresolved == []
        assert resolved == {"operations": [{"path": "README.md", "content": "Summary: REAL"}],
                            "note": "plain"}

    def test_an_unresolvable_nested_reference_is_reported_not_written(self) -> None:
        arguments = {"operations": [{"content": "see ${s7.output}"}]}
        resolved, unresolved = _resolve_output_tokens(arguments, self._plan_with_result("REAL"))
        assert unresolved == ["s7"]
        assert resolved == arguments

    def test_non_reference_interpolation_is_left_untouched_at_every_depth(self) -> None:
        arguments = {"command": 'echo "${HOME}"', "operations": [{"content": "`${a}`"}]}
        resolved, unresolved = _resolve_output_tokens(arguments, self._plan_with_result("REAL"))
        assert unresolved == []
        assert resolved == arguments

    def test_the_input_arguments_are_not_mutated(self) -> None:
        arguments = {"operations": [{"content": "v: ${s1.output}"}]}
        _resolve_output_tokens(arguments, self._plan_with_result("REAL"))
        assert arguments == {"operations": [{"content": "v: ${s1.output}"}]}


class TestEndToEndThroughTheExecutionEngine:
    @pytest.fixture
    def registry(self) -> ToolRegistry:
        registry = ToolRegistry(policy=ToolPolicy())

        @tool("source", "Returns fixed text.")
        async def source() -> str:
            return "FROM-S1"

        @tool("run_shell", "Echoes the command it was given.",
              param("command", "string", "A shell command."))
        async def run_shell(command: str) -> str:
            return command

        @tool("write_many", "Echoes what it would write.",
              param("operations", "array", "Files to write.", item_type="object"))
        async def write_many(operations: list) -> str:
            return "|".join(op["content"] for op in operations)

        registry.register_all([source, run_shell, write_many])
        return registry

    @pytest.fixture
    def context(self) -> ToolContext:
        from aura_core.domain.identifiers import UserId

        return ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0)

    async def test_a_shell_command_using_parameter_expansion_runs(self, registry, context) -> None:
        command = 'for f in *.py; do echo "${f}"; done'
        plan = _plan(PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="run_shell",
                              description="Loop", arguments={"command": command}))
        outcome = await ExecutionEngine(tools=registry).execute(plan, context=context)
        assert outcome.succeeded is True
        assert outcome.results["s1"] == command

    async def test_a_nested_reference_is_substituted_before_the_tool_runs(
        self, registry, context
    ) -> None:
        plan = _plan(
            PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="source", description="Read"),
            PlanStep(id=StepId("s2"), kind=StepKind.TOOL, tool="write_many",
                     description="Write", depends_on=(StepId("s1"),),
                     arguments={"operations": [{"path": "a.txt", "content": "got ${s1.output}"}]}),
        )
        outcome = await ExecutionEngine(tools=registry).execute(plan, context=context)
        assert outcome.succeeded is True
        assert outcome.results["s2"] == "got FROM-S1"

    async def test_an_unresolvable_nested_reference_fails_the_step_without_dispatch(
        self, registry, context
    ) -> None:
        plan = _plan(PlanStep(
            id=StepId("s2"), kind=StepKind.TOOL, tool="write_many", description="Write",
            arguments={"operations": [{"path": "a.txt", "content": "got ${s1.output}"}]},
        ))
        outcome = await ExecutionEngine(tools=registry).execute(plan, context=context)
        step = outcome.plan.step(StepId("s2"))
        assert outcome.succeeded is False
        assert step.status is StepStatus.FAILED
        assert step.error_kind == "unresolved_reference"
        assert outcome.tool_reports == []
