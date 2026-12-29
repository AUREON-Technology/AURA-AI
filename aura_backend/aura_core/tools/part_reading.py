"""How a helper agent reads the project (ADR-090).

The Engineer reads files with ``run_command``. A helper may not run commands, so it gets these two instead:
read a part of one file, and find files by name or by a line of their text. Both only look. They are built
only where a task may be divided, and the kernel offers them to helpers alone, so every other turn has the
tools it had.

What they return is whatever the repository says, so it is tagged as ``run_command``'s output is.
"""

from __future__ import annotations

from typing import Any

from ..domain.errors import ToolExecutionError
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
        handle = await sessions.handle(context)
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
        handle = await sessions.handle(context)
        result = await sandbox_runner.run(handle, argv, timeout_s=25.0)
        # grep: 1 is "nothing found"; 2 with output is one unreadable file among many.
        if not result.stdout.strip():
            if result.exit_code in (0, 1) and not (result.exit_code == 1 and not text):
                return "Nothing found."
            raise ToolExecutionError(
                f"the search did not work: {result.stderr.strip()[:200] or result.exit_code}", tool="search_code")
        rows = [line.removeprefix("./")[:400] for line in result.stdout.splitlines()]
        shown = rows[:_MAX_HITS] if text else sorted(rows)[:_MAX_HITS]
        more = f"\n[{len(rows) - len(shown)} more; look under one folder or for longer text]" if len(rows) > len(shown) else ""
        return "\n".join(shown) + more

    return [read_code, search_code]
