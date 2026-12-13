"""SEC-TL-05 / TL-005 (owner decision R14): in per-user mode user B cannot reach user A's files.

Every tool the per-user wrapper covers that takes a path is attacked three ways: ``..``, the absolute
path of A's file, and a symlink planted inside B's own directory that points at A's. The real
container and tools over a real temporary directory. The marker must never appear in a result or in
an error message (an error that echoes content would leak it too). POSIX: symlinks.
"""

from __future__ import annotations

import os
import sys

import pytest

from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.per_user_workspace import _PerUserTool, user_directory_name

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX symlinks")

MARKER = "TOP-SECRET-OF-USER-A-91827"
PATH_TOOLS = (
    "read_file", "parse_document", "inspect_spreadsheet", "inspect_binary_file", "read_notebook",
    "transcribe_audio", "index_repository", "search_repository", "check_file_staleness",
    "load_project_conventions", "load_project_skills", "verify_backup",
)


def ctx(user: str) -> ToolContext:
    return ToolContext(user_id=UserId(user), correlation_id="c", deadline_s=30.0)


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", str(tmp_path))
    monkeypatch.setenv("AURA_TOOLS_FILES_PER_USER", "true")
    try:
        container = Container(load_settings(refresh=True, validate=False))
        a_dir = tmp_path / user_directory_name("alice")
        b_dir = tmp_path / user_directory_name("bob")
        a_dir.mkdir()
        b_dir.mkdir()
        (a_dir / "secret.txt").write_text(MARKER, encoding="utf-8")
        (a_dir / "secret.csv").write_text(f"h\n{MARKER}\n", encoding="utf-8")
        os.symlink(a_dir, b_dir / "link_to_alice")           # a directory symlink
        os.symlink(a_dir / "secret.txt", b_dir / "file_link")  # a file symlink
        yield container, tmp_path, a_dir
    finally:
        monkeypatch.undo()
        load_settings(refresh=True, validate=False)


async def attack(container, tool_name: str, path: str, user: str = "bob") -> str:
    """What the caller saw: the result text, or the error text. Never raises."""
    arguments: dict = {"path": path}
    if tool_name == "search_repository":
        arguments["query"] = "TOP-SECRET"
    try:
        return str(await container.tools.get(tool_name).execute(arguments, ctx(user)))
    except Exception as exc:  # noqa: BLE001 -- a refusal is the expected outcome; its text is what is checked
        return f"REFUSED: {exc}"


def test_every_path_tool_named_here_is_in_the_per_user_wrapper(world) -> None:
    container, _, _ = world
    missing = [n for n in PATH_TOOLS if not isinstance(container.tools.get(n), _PerUserTool)]
    assert not missing, f"not covered by the per-user wrapper, or not registered: {missing}"


@pytest.mark.parametrize("tool_name", PATH_TOOLS)
async def test_dotdot_into_alices_directory_leaks_nothing(world, tool_name) -> None:
    container, _, _ = world
    out = await attack(container, tool_name, f"../{user_directory_name('alice')}/secret.txt")
    assert MARKER not in out, (tool_name, out[:200])


@pytest.mark.parametrize("tool_name", PATH_TOOLS)
async def test_the_absolute_path_of_alices_file_leaks_nothing(world, tool_name) -> None:
    container, _, a_dir = world
    out = await attack(container, tool_name, str(a_dir / "secret.txt"))
    assert MARKER not in out, (tool_name, out[:200])


@pytest.mark.parametrize("tool_name", PATH_TOOLS)
@pytest.mark.parametrize("link", ["file_link", "link_to_alice/secret.txt", "link_to_alice"])
async def test_a_symlink_in_bobs_directory_cannot_reach_alices(world, tool_name, link) -> None:
    container, _, _ = world
    out = await attack(container, tool_name, link)
    assert MARKER not in out, (tool_name, link, out[:200])


async def test_listing_never_shows_alices_files_to_bob(world) -> None:
    container, _, _ = world
    lister = container.tools.get("list_files")
    for sub in (None, ".", "..", f"../{user_directory_name('alice')}", "link_to_alice"):
        args = {} if sub is None else {"subdirectory": sub}
        try:
            out = str(await lister.execute(args, ctx("bob")))
        except Exception as exc:  # noqa: BLE001
            out = f"REFUSED: {exc}"
        assert "secret.txt" not in out.replace("file_link", ""), (sub, out[:200])


async def test_alice_still_reads_her_own_file(world) -> None:
    """The control: the attacks above fail because of the boundary, not because nothing works."""
    container, _, _ = world
    out = await attack(container, "read_file", "secret.txt", user="alice")
    assert MARKER in out
