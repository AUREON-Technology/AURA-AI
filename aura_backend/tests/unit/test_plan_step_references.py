"""Step-output references are made canonical when the plan is parsed.

A production Coding Agent plan named ``${s0.output}`` (no step has that id; steps are ``s1..sN``)
and the step failed at execution with "could not resolve reference(s) to an earlier step's
output: s0". A reference to the model's own raw id, to no step, or to the step itself is now
fixed or dropped before anything runs.
"""

from __future__ import annotations

import json

from aura_core.domain.identifiers import StepId
from aura_core.planning import PlanningEngine
from aura_core.planning.engine import _canonicalise_output_tokens, _remap_output_tokens
from aura_core.prompts import build_default_registry

TOOLS = {"read_file", "list_files", "write_files"}


def _parse(steps: list[dict]) -> list:
    engine = PlanningEngine(router=object(), prompts=build_default_registry())
    return engine._parse_steps(json.dumps({"steps": steps}), available_tools=TOOLS)


def test_a_reference_to_step_zero_is_dropped_not_kept() -> None:
    steps = _parse([
        {"id": "s1", "kind": "tool", "tool": "list_files", "description": "list", "arguments": {}},
        {"id": "s2", "kind": "tool", "tool": "read_file", "description": "extract structure",
         "arguments": {"path": "${s0.output}"}},
    ])
    assert "path" not in steps[1].arguments
    assert "s0" not in json.dumps(steps[1].arguments)


def test_a_raw_step_id_is_rewritten_to_its_canonical_id() -> None:
    steps = _parse([
        {"id": "list", "kind": "tool", "tool": "list_files", "description": "list", "arguments": {}},
        {"id": "read", "kind": "tool", "tool": "read_file", "description": "read",
         "arguments": {"path": "${list.output}"}},
    ])
    assert steps[1].arguments["path"] == "${s1.output}"
    assert StepId("s1") in steps[1].depends_on


def test_a_reference_to_the_step_itself_is_dropped() -> None:
    steps = _parse([
        {"id": "s1", "kind": "tool", "tool": "read_file", "description": "read",
         "arguments": {"path": "src/${s1.output}"}},
    ])
    assert steps[0].arguments["path"] == "src/"
    assert steps[0].depends_on == ()


def test_a_reference_nested_in_an_array_becomes_canonical_and_a_dependency() -> None:
    steps = _parse([
        {"id": "a", "kind": "tool", "tool": "read_file", "description": "read", "arguments": {}},
        {"id": "b", "kind": "tool", "tool": "write_files", "description": "write",
         "arguments": {"operations": [{"path": "x.md", "content": "${a.output}"}]}},
    ])
    assert steps[1].arguments["operations"][0]["content"] == "${s1.output}"
    assert StepId("s1") in steps[1].depends_on


def test_a_later_step_number_is_kept_for_a_replan_to_resolve() -> None:
    args, referenced, dropped = _canonicalise_output_tokens(
        {"path": "${s7.output}"}, {"s1": "s1"}, "s1",
    )
    assert args == {"path": "${s7.output}"}
    assert referenced == set() and dropped == []


def test_ordinary_interpolation_is_left_alone() -> None:
    args, _, dropped = _canonicalise_output_tokens(
        {"command": 'echo "${HOME}"'}, {"s1": "s1"}, "s1",
    )
    assert args == {"command": 'echo "${HOME}"'} and dropped == []


def test_renumbering_reaches_nested_references() -> None:
    out = _remap_output_tokens(
        {"operations": [{"content": "${s2.output}"}]}, {"s2": "s1"},
    )
    assert out == {"operations": [{"content": "${s1.output}"}]}
