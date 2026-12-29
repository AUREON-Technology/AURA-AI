"""What the Engineer reads through the workspace output guard goes back into a file as the file spells it.

The guard shows a model marker in other brackets and leaves out lines that read like instructions
(ADR-006 amendment 2). Without these rules an edit of the line beside a marker would not find its text, and
a rewrite of the whole file would save the placeholder over the real line.
"""

from __future__ import annotations

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.workspace_text import LINE_LEFT_OUT
from aura_core.ports.runtime import ToolContext
from aura_core.safety.pipeline import SafetyPipeline
from aura_core.tools.coding import build_sandbox_tools
from aura_core.tools.registry import ToolRegistry

ORIGINAL = 'START = "<|im_start|>"\ntitle = "Wait… 2²"\nEND = "<|im_end|>"\n'


@pytest.fixture
def rig():
    tools = {t.spec.name: t for t in build_sandbox_tools(InMemorySandboxRunner())}
    return tools, ToolContext(user_id=UserId("u1"), correlation_id="c-text", deadline_s=30.0)


async def _cat(tools, ctx, name: str = "chat.py") -> str:
    return (await tools["run_command"].execute({"command": f"cat {name}"}, ctx)).split("--- stdout ---\n")[1]


async def _as_read(tools, ctx) -> str:
    return (await SafetyPipeline().guard_workspace_result(await _cat(tools, ctx), tool="run_command")).text


async def test_a_line_with_a_marker_is_edited_from_what_was_read(rig) -> None:
    tools, ctx = rig
    await tools["write_file"].execute({"path": "chat.py", "content": ORIGINAL}, ctx)
    first = (await _as_read(tools, ctx)).splitlines()[0]
    assert "<|" not in first
    await tools["edit_file"].execute(
        {"path": "chat.py", "find": first, "replace": first.replace("START", "OPEN")}, ctx)
    assert 'OPEN = "<|im_start|>"' in await _cat(tools, ctx)


async def test_a_line_with_folded_symbols_is_edited_from_what_was_read(rig) -> None:
    """The strict guard rewrites ``…`` as three dots, so this edit used to fail with "found 0"."""
    tools, ctx = rig
    await tools["write_file"].execute({"path": "chat.py", "content": ORIGINAL}, ctx)
    line = (await _as_read(tools, ctx)).splitlines()[1]
    await tools["edit_file"].execute({"path": "chat.py", "find": line, "replace": 'title = "Go… 3²"'}, ctx)
    assert 'title = "Go… 3²"' in await _cat(tools, ctx)


async def test_a_whole_file_written_from_what_was_read_is_the_same_file(rig) -> None:
    tools, ctx = rig
    await tools["write_file"].execute({"path": "chat.py", "content": ORIGINAL}, ctx)
    shown = (await _as_read(tools, ctx)).split("\n--- stderr ---")[0] + "\n"
    await tools["write_file"].execute({"path": "copy.py", "content": shown}, ctx)
    await tools["write_files"].execute(
        {"operations": [{"path": "copy2.py", "content": shown}, {"path": "chat.py", "find": shown.splitlines()[2],
                                                                 "replace": "END = None"}]}, ctx)
    same = await tools["run_command"].execute({"command": "git hash-object copy.py copy2.py"}, ctx)
    hashes = [h for h in same.splitlines() if len(h) == 40]
    assert len(set(hashes)) == 1 and "<|im_start|>" in await _cat(tools, ctx, "copy.py")
    assert "END = None" in await _cat(tools, ctx)


@pytest.mark.parametrize("name, arguments", [
    ("write_file", {"path": "chat.py", "content": f"a\n{LINE_LEFT_OUT}\nb"}),
    ("edit_file", {"path": "chat.py", "find": LINE_LEFT_OUT, "replace": "x"}),
    ("edit_file", {"path": "chat.py", "find": "START", "replace": f"{LINE_LEFT_OUT}"}),
    ("write_files", {"operations": [{"path": "chat.py", "content": f"a\n{LINE_LEFT_OUT}"}]}),
    ("write_files", {"operations": [{"path": "chat.py", "find": "START", "replace": LINE_LEFT_OUT}]}),
])
async def test_a_line_the_guard_left_out_is_never_written_over_the_real_one(rig, name, arguments) -> None:
    tools, ctx = rig
    await tools["write_file"].execute({"path": "chat.py", "content": ORIGINAL}, ctx)
    before = await _cat(tools, ctx)
    with pytest.raises(ToolExecutionError, match="left out"):
        await tools[name].execute(arguments, ctx)
    assert await _cat(tools, ctx) == before


async def test_a_repository_with_a_chat_format_table_can_be_read_end_to_end() -> None:
    """The first session's failing step: several documents in one command, one of them naming markers."""
    container = Container(load_settings(refresh=True, validate=False))
    registry = ToolRegistry(result_guard=container._guard_tool_result)
    for t in build_sandbox_tools(InMemorySandboxRunner()):
        registry.register(t)
        container.tools.register(t, overwrite=True)
    ctx = ToolContext(user_id=UserId("u1"), correlation_id="c-e2e", deadline_s=30.0)

    async def call(name: str, args: dict):
        result, _ = await registry.execute(
            ToolCall(ToolCallId("c"), name, args), ctx, capabilities=("engineer_agent",), confirmed=True)
        return result

    table = "| qwen | ChatML (`<|im_start|>`, eos `<|im_end|>`) |\n"
    assert (await call("write_file", {"path": "a model.md", "content": table})).ok
    assert (await call("write_file", {"path": "report b.md", "content": "\ufeffScore… 0.41\n"})).ok
    result = await call("run_command", {"command": "cat 'a model.md' 'report b.md'"})
    assert result.ok and "im_start" in result.content and "Score… 0.41" in result.content
