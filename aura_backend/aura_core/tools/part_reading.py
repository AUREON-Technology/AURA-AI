"""How a helper agent, and a chat that works in a folder on the person's computer, reads the project.

The Engineer reads files with ``run_command``. A helper may not run commands (ADR-090), and from a phone
every command asks, so these two look without one: read a part of one file, and find files by name or by a
line of their text. The kernel offers them to helpers and to folder turns (``kernel/folder_turns.py``);
every other turn has the tools it had. ``look_in_folder`` is the kernel's own first look at such a folder and
is offered to no model.

None of them reads a file of passwords or keys: that needs a command, which the person approves.

What they return is whatever the repository says, so it is tagged as ``run_command``'s output is.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..domain.errors import ToolExecutionError
from ..domain.folder import LOOK_TIMEOUT_S, NAMED_ONLY, PROJECT_FILES, found_line, is_secret_file
from ..domain.parts import clean_path
from ..domain.tools import WORKSPACE_OUTPUT_TAG, ToolCategory, ToolSensitivity
from ..ports.runtime import Tool, ToolContext
from .base import param, tool

__all__ = ["build_part_reading_tools"]

_CAPABILITY = "engineer_agent"
_TAGS = ("untrusted_content", WORKSPACE_OUTPUT_TAG)
_DEFAULT_LINES = 400
_MAX_LINES = 2_000
_MAX_CHARS = 60_000
_MAX_HITS = 200
#: The first look at a folder: what one file and all of them may take of the planner's prompt, and how many
#: files are asked for at once.
_LOOK_FILE_CHARS = 2_500
_LOOK_CHARS = 8_000
_LOOKS_AT_ONCE = 6
_LOOK_FILES, _LOOK_FILES_CHARS = 150, 5_000
#: Generated or fetched trees nobody means when they search a project.
_SKIPPED = (".git", "node_modules", ".venv", "venv", "__pycache__", ".dart_tool", "build", "dist", ".next")


def _inside(path: str | None, tool_name: str) -> str:
    """``path`` as a workspace directory for a command line; the whole workspace when none is given."""
    if path is None or path.strip() in ("", ".", "./"):
        return "."
    cleaned = clean_path(path.strip().rstrip("/"))
    if cleaned is None:
        raise ToolExecutionError(f"{path!r} is not a folder in the workspace", tool=tool_name)
    # "./" keeps a name that begins with a dash from being read as an option.
    return f"./{cleaned}"


def build_part_reading_tools(sandbox_runner: Any, sessions: Any) -> list[Tool]:
    async def searched(handle: Any, under: str, text: str | None) -> tuple[list[str], bool] | None:
        """The workspace's own search where it has one, which runs no command; else ``None``."""
        search = getattr(sandbox_runner, "search", None)
        return None if search is None else await search(handle, under, text)

    def listed(lines: list[str], cut: bool, text: str | None) -> str:
        rows = [line.removeprefix("./")[:400] for line in lines]
        # The name of a file of passwords may be shown, never a line of it.
        rows = [row for row in rows if not is_secret_file(row.split(":", 1)[0])] if text else sorted(rows)
        if not rows:
            return "Nothing found."
        shown, left = rows[:_MAX_HITS], len(rows) - _MAX_HITS
        if left > 0 or cut:
            shown.append(f"[{left if left > 0 and not cut else 'There are'} more; look under one folder or for longer text]")
        return "\n".join(shown)

    @tool(
        "read_code",
        "Read one text file of the workspace. Takes `path` and, for a long file, `start_line` (from 1) and "
        "`lines` (400 unless you say more, 2000 at most). Returns the text exactly as it is, under one line "
        "saying which lines these are and how many the file has.",
        param("path", "string", "Path relative to the workspace root.", max_length=300),
        param("start_line", "integer", "The first line to return.", required=False, minimum=1),
        param("lines", "integer", "How many lines to return.", required=False, minimum=1, maximum=_MAX_LINES),
        category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.PERSONAL,
        required_capability=_CAPABILITY, timeout_s=15.0, max_result_chars=_MAX_CHARS, tags=_TAGS,
    )
    async def read_code(
        path: str, context: ToolContext, start_line: int | None = None, lines: int | None = None,
    ) -> str:
        cleaned = clean_path(path)
        if cleaned is None:
            raise ToolExecutionError(f"{path!r} is not a file path in the workspace", tool="read_code")
        if is_secret_file(cleaned):
            raise ToolExecutionError(
                f"{cleaned} looks like a file of passwords or keys, so it is not read here. If the goal needs "
                "it, use run_command, which the person approves", tool="read_code")
        handle = await sessions.read_handle(context, sandbox_runner)
        try:
            text = await sandbox_runner.read_file(handle, cleaned)
        except UnicodeDecodeError as exc:
            raise ToolExecutionError(f"{cleaned} is not a text file", tool="read_code") from exc
        found = text.splitlines(keepends=True)
        first = start_line or 1
        if found and first > len(found):
            raise ToolExecutionError(f"{cleaned} has only {len(found)} lines", tool="read_code")
        part = found[first - 1:first - 1 + (lines or _DEFAULT_LINES)]
        return f"{cleaned}, lines {first if found else 0} to {first - 1 + len(part)} of {len(found)}\n{''.join(part)}"

    @tool(
        "search_code",
        "Find where something is in the workspace. With `text`: every line that contains exactly that text, "
        "as path:line:content. Without it: the files, one path a line. `under` limits either to one folder. "
        f"Returns at most {_MAX_HITS} lines and says when there were more.",
        param("text", "string", "Text to look for, taken literally.", required=False, max_length=200),
        param("under", "string", "Folder relative to the workspace root.", required=False, max_length=300),
        category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.PERSONAL,
        required_capability=_CAPABILITY, timeout_s=30.0, max_result_chars=_MAX_CHARS, tags=_TAGS,
    )
    async def search_code(context: ToolContext, text: str | None = None, under: str | None = None) -> str:
        where = _inside(under, "search_code")
        if text is not None and ("\n" in text or "\x00" in text or not text.strip()):
            raise ToolExecutionError("`text` must be part of one line", tool="search_code")
        if text:
            argv = ["grep", "-rnIF", *(f"--exclude-dir={d}" for d in _SKIPPED), "-e", text, "--", where]
        else:
            skipped: list[str] = []
            for name in _SKIPPED:
                skipped += ["-o", "-name", name]
            argv = ["find", where, "-type", "d", "(", *skipped[1:], ")", "-prune", "-o", "-type", "f", "-print"]
        handle = await sessions.read_handle(context, sandbox_runner)
        found = await searched(handle, where, text)
        if found is not None:
            return listed(*found, text)
        result = await sandbox_runner.run(handle, argv, timeout_s=25.0)
        # grep: 1 is "nothing found"; 2 with output is one unreadable file among many.
        if not result.stdout.strip():
            if result.exit_code in (0, 1) and not (result.exit_code == 1 and not text):
                return "Nothing found."
            raise ToolExecutionError(
                f"the search did not work: {result.stderr.strip()[:200] or result.exit_code}", tool="search_code")
        return listed(result.stdout.splitlines(), False, text)

    @tool(
        "look_in_folder",
        "Look at the files that say what a project is (README, package.json and the like) at the top of the "
        "workspace. Returns which are there, then the start of each.",
        category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.PERSONAL,
        required_capability=_CAPABILITY, timeout_s=LOOK_TIMEOUT_S, max_result_chars=_LOOK_FILES_CHARS + _LOOK_CHARS + 2_000, tags=_TAGS,
    )
    async def look_in_folder(context: ToolContext) -> str:
        # The one step that says whether the folder can be opened at all: its error is the answer.
        handle = await sessions.read_handle(context, sandbox_runner)
        slots = asyncio.Semaphore(_LOOKS_AT_ONCE)

        async def text_of(path: str) -> str | None:
            async with slots:
                try:
                    return await sandbox_runner.read_file(handle, path)
                except Exception:  # noqa: BLE001 -- not there, or not text: the look goes on without it
                    return None

        names = (*PROJECT_FILES, *NAMED_ONLY)
        texts = dict(zip(names, await asyncio.gather(*(text_of(n) for n in names))))
        found = tuple(n for n in names if texts[n] is not None)
        try:
            files = await searched(handle, ".", None)
        except Exception:  # noqa: BLE001 -- the look goes on without the list
            files = None
        rows, left = [found_line(found, can_search=files is not None)], _LOOK_CHARS
        if files is not None and files[0]:
            shown = sorted(files[0])[:_LOOK_FILES]
            more = files[1] or len(files[0]) > len(shown)
            rows.append(f"\nFiles{' (some of them)' if more else ''}:\n" + "\n".join(f[:200] for f in shown)[:_LOOK_FILES_CHARS])
        for name in found:
            body = "" if name in NAMED_ONLY else (texts[name] or "").strip()
            if not body or left <= 0:
                continue
            part = body[:min(_LOOK_FILE_CHARS, left)]
            left -= len(part)
            rows.append(f"\n{name}{'' if len(part) == len(body) else ' (only its start)'}:\n{part}")
        return "\n".join(rows)

    return [read_code, search_code, look_in_folder]
