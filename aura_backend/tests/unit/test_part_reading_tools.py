"""How a helper agent reads the project (ADR-090): it only looks, and only inside the workspace."""

from __future__ import annotations

from typing import Any

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_sandbox_tools
from aura_core.tools.registry import ToolRegistry
from aura_core.domain.identifiers import ToolCallId
from aura_core.domain.messages import ToolCall

CAPS = ("engineer_agent",)


@pytest.fixture
def context() -> ToolContext:
    return ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30, capabilities=CAPS)


@pytest.fixture
async def call(context: ToolContext):
    registry = ToolRegistry()
    registry.register_all(build_sandbox_tools(InMemorySandboxRunner(), part_reading=True))

    async def run(name: str, **arguments: Any) -> tuple[bool, str]:
        result, _ = await registry.execute(
            ToolCall(id=ToolCallId("x"), name=name, arguments=arguments), context, capabilities=CAPS)
        return result.ok, result.content

    for path, text in {"src/a.py": "one\ntwo needle\nthree\n", "src/b.txt": "needle too\n", "-odd.txt": "needle\n",
                       "node_modules/x/i.js": "needle\n", "empty.txt": "", "عربي.txt": "نص needle\n"}.items():
        assert (await run("write_file", path=path, content=text))[0]
    return run


async def test_a_file_comes_back_word_for_word(call: Any) -> None:
    assert await call("read_code", path="./src/a.py") == (
        True, "src/a.py, lines 1 to 3 of 3\none\ntwo needle\nthree\n")


async def test_part_of_a_long_file(call: Any) -> None:
    ok, text = await call("read_code", path="src/a.py", start_line=2, lines=1)
    assert ok and text == "src/a.py, lines 2 to 2 of 3\ntwo needle\n"
    ok, text = await call("read_code", path="src/a.py", start_line=9)
    assert not ok and "only 3 lines" in text
    assert await call("read_code", path="empty.txt") == (True, "empty.txt, lines 0 to 0 of 0\n")


@pytest.mark.parametrize("path", ["../secret", "/etc/passwd", "~/x", "src/", "missing.py", "C:/x"])
async def test_nothing_outside_the_workspace_and_nothing_made_up(call: Any, path: str) -> None:
    ok, text = await call("read_code", path=path)
    assert not ok and "root:" not in text


async def test_text_is_found_literally_and_generated_folders_are_skipped(call: Any) -> None:
    ok, text = await call("search_code", text="needle")
    assert ok and "src/a.py:2:two needle" in text and "-odd.txt:1:needle" in text and "عربي.txt" in text
    assert "node_modules" not in text
    assert await call("search_code", text="n.*e") == (True, "Nothing found.")
    assert (await call("search_code", text="needle", under="src"))[1].count("\n") == 1


async def test_files_are_listed(call: Any) -> None:
    ok, text = await call("search_code", under="src")
    assert ok and text.splitlines() == ["src/a.py", "src/b.txt"]
    ok, text = await call("search_code")
    assert ok and "-odd.txt" in text and "node_modules" not in text


@pytest.mark.parametrize("arguments", [
    {"text": "a\nb"}, {"text": "  "}, {"under": "../.."}, {"under": "/etc"}, {"under": "nowhere"},
    {"text": "root", "under": "/etc"},
])
async def test_what_it_will_not_look_for(call: Any, arguments: dict[str, str]) -> None:
    ok, text = await call("search_code", **arguments)
    assert not ok, text


async def test_an_option_is_never_read_from_the_arguments(call: Any) -> None:
    ok, text = await call("search_code", text="--version")
    assert ok and text == "Nothing found."


async def test_what_it_reads_taints_like_a_command_would(call: Any, context: ToolContext) -> None:
    await call("read_code", path="src/a.py")
    assert context.tainted


def test_only_where_a_task_may_be_divided() -> None:
    names = {t.spec.name for t in build_sandbox_tools(InMemorySandboxRunner())}
    assert not names & {"read_code", "search_code"}
