"""Who may say a run is unattended (FR-TL-04, SEC-TL-06, ADR-077 sections 1 and 6).

``ToolContext.unattended`` lets a pre-approved tool run on a tainted turn. It is a fact the *runner* sets,
never something a request, a header or a model can claim. So the places in ``aura_core`` that pass it must
be a short, named list. KAN-284 (ADR-087 section 1, under ADR-077) added the runner for schedules: one function
marks a task, and the mark travels task record -> turn -> tool context.

A new producer anywhere else fails this test, and so does a listed one that no longer passes the flag.
"""

from __future__ import annotations

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "aura_core"

#: Module paths (relative to aura_core) that may pass ``unattended=``.
UNATTENDED_PRODUCERS: frozenset[str] = frozenset({
    "api/agent_tasks.py",     # fire_occurrence -> _submit_task
    "tasks/runner.py",        # spec_to_turn: the turn of a task whose record has an origin
    "kernel/kernel.py",       # that turn's tool context
})

#: Where the field is declared and read, not produced.
DECLARATION_ONLY = frozenset({"ports/runtime.py", "tools/policy.py", "tools/registry.py"})


def _passes_unattended(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call)
            and any(kw.arg == "unattended" for kw in node.keywords)]


def _found() -> dict[str, list[int]]:
    found = {}
    for path in CORE.rglob("*.py"):
        rel = path.relative_to(CORE).as_posix()
        if rel in DECLARATION_ONLY:
            continue
        lines = _passes_unattended(path)
        if lines:
            found[rel] = lines
    return found


def test_only_a_listed_runner_passes_the_unattended_flag() -> None:
    unlisted = {rel: lines for rel, lines in _found().items() if rel not in UNATTENDED_PRODUCERS}
    assert not unlisted, (
        f"{unlisted} pass ToolContext(unattended=...). Only the runner for schedules and triggers may "
        "(ADR-077 section 1, condition 1): add it to UNATTENDED_PRODUCERS in the change that introduces it, "
        "with a test that a request cannot reach it."
    )


def test_a_listed_producer_still_passes_it() -> None:
    stale = sorted(UNATTENDED_PRODUCERS - set(_found()))
    assert not stale, f"{stale} no longer pass the flag: remove them from UNATTENDED_PRODUCERS"


def test_the_registry_and_policy_only_read_the_flag() -> None:
    for rel in ("tools/policy.py", "tools/registry.py"):
        assert not _passes_unattended(CORE / rel), f"{rel} must read the flag, never construct a context with it"


def test_only_fire_occurrence_marks_a_task() -> None:
    marking = set()
    for path in CORE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "AgentTask" \
                    and any(k.arg == "origin" for k in node.keywords):
                marking.add(path.relative_to(CORE).as_posix())
    assert marking == {"api/agent_tasks.py"}
    source = ast.parse((CORE / "api" / "agent_tasks.py").read_text(encoding="utf-8"))
    passers = {
        fn.name for fn in ast.walk(source) if isinstance(fn, ast.AsyncFunctionDef)
        for node in ast.walk(fn) if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "_submit_task" and any(k.arg == "unattended" for k in node.keywords)
    }
    assert passers - {"register_agent_task_ops"} == {"fire_occurrence"}


def test_a_client_request_has_no_field_that_marks_a_turn() -> None:
    for module in ("api/v3.py", "tasks/runner.py"):
        tree = ast.parse((CORE / module).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name.endswith("Request"):
                names = {s.target.id for s in node.body
                         if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
                assert "unattended" not in names, (module, node.name)


def test_unattended_runs_reach_tools_only_through_the_execution_engine() -> None:
    """A run's tools go through ExecutionEngine. Two other callers of ``tools.execute``, a route and the
    adaptation gate, are no part of a run and may not mark a context unattended (above). The last two are the
    kernel's first look at the open folder and at a cloud turn's repository: one read-only tool each, which
    the next tests hold them to."""
    callers = {
        path.relative_to(CORE).as_posix()
        for path in CORE.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute"
        and isinstance(node.func.value, ast.Attribute) and node.func.value.attr in ("tools", "_tools")
    }
    assert callers == {
        "execution/engine.py", "api/engineering_jobs.py", "adaptation/gate.py", "kernel/folder_turns.py",
        "kernel/repository_turns.py"}
    assert not {"api/engineering_jobs.py", "adaptation/gate.py"} & UNATTENDED_PRODUCERS


def test_the_look_at_a_folder_can_run_nothing_but_the_look() -> None:
    from aura_core.tools.part_reading import build_part_reading_tools

    source = (CORE / "kernel" / "folder_turns.py").read_text(encoding="utf-8")
    assert source.count("tools.execute(") == 1 and 'name=_LOOK' in source and '_LOOK = LOOK_TOOL' in source
    assert "context.allowed_tools, context.allowed_tool_prefixes = frozenset({_LOOK}), frozenset()" in source
    look = next(t for t in build_part_reading_tools(None, None) if t.spec.name == "look_in_folder")
    assert look.spec.side_effecting is False and look.spec.requires_confirmation is False


def test_the_look_at_a_repository_can_run_nothing_but_the_look() -> None:
    from aura_core.tools.repository_look import build_repository_look_tool

    source = (CORE / "kernel" / "repository_turns.py").read_text(encoding="utf-8")
    assert source.count("tools.execute(") == 1 and "name=LOOK_REPOSITORY_TOOL" in source
    assert ("context.allowed_tools, context.allowed_tool_prefixes = frozenset({LOOK_REPOSITORY_TOOL}), "
            "frozenset()") in source
    look = build_repository_look_tool(None, None, None)
    assert look.spec.side_effecting is False and look.spec.requires_confirmation is False
