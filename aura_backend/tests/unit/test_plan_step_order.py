"""The plan the Research Agent showed in a screen recording (Dec 15): search, then "summarise", then
"read the top result". The summary step stands for the answer, so it is listed (and runs) after
every tool step, and a loose reference to the search's output reaches the read as the real token.
"""

from __future__ import annotations

import json

from aura_core.domain.identifiers import StepId
from aura_core.domain.planning import StepKind
from aura_core.planning import PlanningEngine
from aura_core.prompts import build_default_registry

TOOLS = {"web_search", "fetch_url", "read_file"}


def _parse(steps: list[dict]) -> list:
    engine = PlanningEngine(router=object(), prompts=build_default_registry())
    return engine._parse_steps(json.dumps({"steps": steps}), available_tools=TOOLS)


def test_tool_steps_come_before_the_summary_step() -> None:
    steps = _parse([
        {"id": "s1", "kind": "tool", "tool": "web_search", "description": "Search",
         "arguments": {"query": "biochemistry"}},
        {"id": "s2", "kind": "respond", "description": "Summarise", "depends_on": ["s1"]},
        {"id": "s3", "kind": "tool", "tool": "fetch_url", "description": "Read the top result",
         "arguments": {"url": "${s1.output}"}, "depends_on": ["s1"]},
    ])

    assert [(s.id.value, s.kind, s.tool) for s in steps] == [
        ("s1", StepKind.TOOL, "web_search"),
        ("s2", StepKind.TOOL, "fetch_url"),
        ("s3", StepKind.RESPOND, None),
    ]
    assert steps[1].arguments == {"url": "${s1.output}"}
    assert steps[1].depends_on == (StepId("s1"),)
    # The summary waits for the read too, so it never runs beside it.
    assert steps[2].depends_on == (StepId("s1"), StepId("s2"))


def test_references_follow_the_new_numbers() -> None:
    steps = _parse([
        {"id": "s1", "kind": "respond", "description": "Say what will happen"},
        {"id": "s2", "kind": "tool", "tool": "web_search", "description": "Search",
         "arguments": {"query": "q"}},
        {"id": "s3", "kind": "tool", "tool": "fetch_url", "description": "Read",
         "arguments": {"url": "${s2.output}"}, "depends_on": ["s2"]},
    ])

    assert [s.tool for s in steps] == ["web_search", "fetch_url", None]
    assert steps[1].arguments == {"url": "${s1.output}"}
    assert steps[1].depends_on == (StepId("s1"),)


def test_an_ordered_plan_is_unchanged() -> None:
    raw = [
        {"id": "s1", "kind": "tool", "tool": "web_search", "description": "Search",
         "arguments": {"query": "q"}},
        {"id": "s2", "kind": "respond", "description": "Answer", "depends_on": ["s1"]},
    ]
    steps = _parse(raw)
    assert [(s.id.value, s.tool) for s in steps] == [("s1", "web_search"), ("s2", None)]
    assert steps[1].depends_on == (StepId("s1"),)


def test_loose_output_references_become_the_token() -> None:
    for written in ("{{s1.output}}", "${s1.output.results[0].url}", "${s1.output[0]}",
                    "${ s1.output }"):
        steps = _parse([
            {"id": "s1", "kind": "tool", "tool": "web_search", "description": "Search",
             "arguments": {"query": "q"}},
            {"id": "s2", "kind": "tool", "tool": "fetch_url", "description": "Read",
             "arguments": {"url": written}},
        ])
        assert steps[1].arguments == {"url": "${s1.output}"}, written
        assert steps[1].depends_on == (StepId("s1"),), written


def test_a_reference_to_no_step_is_left_alone() -> None:
    steps = _parse([
        {"id": "s1", "kind": "tool", "tool": "read_file", "description": "Read",
         "arguments": {"path": "{{name.output}}"}},
    ])
    assert steps[0].arguments == {"path": "{{name.output}}"}
