"""The edit tools say how many lines they changed, and the kernel keeps it on the run."""
from __future__ import annotations

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.change_summary import parse_changes
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_sandbox_tools

_ALICE = UserId("alice")


def _ctx() -> ToolContext:
    return ToolContext(user_id=_ALICE, correlation_id="c1", deadline_s=60.0)


@pytest.fixture
def tools() -> dict:
    return {t.spec.name: t for t in build_sandbox_tools(InMemorySandboxRunner())}


async def test_a_new_file_is_all_added(tools) -> None:
    result = await tools["write_file"].execute({"path": "a.py", "content": "x\ny\nz\n"}, _ctx())
    assert result.startswith("Wrote 6 bytes to a.py") and result.endswith("(+3 -0)")
    assert parse_changes("write_file", result, {"path": "a.py"})[0].lines_added == 3


async def test_an_overwrite_counts_against_the_previous_content(tools) -> None:
    ctx = _ctx()
    await tools["write_file"].execute({"path": "a.py", "content": "one\ntwo\nthree\n"}, ctx)
    result = await tools["write_file"].execute({"path": "a.py", "content": "one\nTWO\nthree\nfour\n"}, ctx)
    assert result.endswith("(+2 -1)")


async def test_an_edit_reports_its_lines_and_keeps_its_old_prefix(tools) -> None:
    ctx = _ctx()
    await tools["write_file"].execute({"path": "a.py", "content": "a\nb\nc\n"}, ctx)
    result = await tools["edit_file"].execute({"path": "a.py", "find": "b\n", "replace": "B1\nB2\n"}, ctx)
    assert result.startswith("Edited a.py (1 replacement)")
    assert "(+2 -1)" in result


async def test_a_delete_reports_the_lines_it_removed(tools) -> None:
    ctx = _ctx()
    await tools["write_file"].execute({"path": "a.py", "content": "a\nb\n"}, ctx)
    result = await tools["delete_file"].execute({"path": "a.py"}, ctx)
    assert result == "Deleted a.py (+0 -2)"


async def test_write_files_lists_counts_per_file(tools) -> None:
    ctx = _ctx()
    await tools["write_file"].execute({"path": "a.py", "content": "a\nb\n"}, ctx)
    result = await tools["write_files"].execute({"operations": [
        {"path": "a.py", "find": "a\n", "replace": "A\nAA\n"},
        {"path": "new.py", "content": "x\n"},
    ]}, ctx)
    changes = parse_changes("write_files", result, {})
    assert [(c.path, c.lines_added, c.lines_removed) for c in changes] == [("a.py", 2, 1), ("new.py", 1, None)]
