"""The kernel's own first look at a cloud turn's repository (``domain/repository_look.py``).

One read of the checkout: its folders, where the words of the request occur, and the project's own notes.
A workspace that has no copy yet gets one first, as the read-only git tools already do. It is offered to no
model; ``kernel/repository_turns.py`` calls it, so it is checked, guarded and audited like any tool.

A file of passwords or keys is never read and never named as a place where a word occurs.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable

from ..domain.errors import ToolExecutionError
from ..domain.folder import is_secret_file
from ..domain.repository_look import (
    LOOK_REPOSITORY_TIMEOUT_S, LOOK_REPOSITORY_TOOL, MAX_WORDS, PROJECT_NOTES, heading, word_pattern,
)
from ..domain.tools import WORKSPACE_OUTPUT_TAG, ToolCategory, ToolSensitivity
from ..ports.runtime import Tool, ToolContext
from .base import param, tool

__all__ = ["build_repository_look_tool"]

_FOLDERS_CHARS, _PLACES_CHARS, _NOTES_CHARS, _NOTE_CHARS = 4_500, 4_000, 5_000, 2_500
_SHOWN = 6
#: One pass over the checkout: folders three levels deep with how many files each holds, then for every
#: word the paths that carry it and the files whose text does. Names only, never a line of a file.
_SCRIPT = r"""
cd "$1" || exit 3
shift
git rev-parse --is-inside-work-tree >/dev/null || exit 4
files() { git -c core.quotePath=false ls-files -co --exclude-standard; }
echo '@@folders'
files | awk -F/ '
  NF == 1 { print "0 " $0; next }
  { k = $1; n = NF - 1; if (n > 3) n = 3; for (i = 2; i <= n; i++) k = k "/" $i; c[k]++ }
  END { for (k in c) print c[k] " " k }' | head -n 4000
for word in "$@"; do
  echo '@@paths'
  files | grep -iE -e "$word" | head -n 300
  echo '@@text'
  git -c core.quotePath=false grep -lIiE --untracked -e "$word" | head -n 300
done
true
"""


def _under(folder: str, path: str) -> str:
    return path if folder == "." else f"{folder}/{path}"


def _folders(rows: list[str], folder: str) -> str:
    counts: dict[str, int] = {}
    top: list[str] = []
    for row in rows:
        number, _, name = row.partition(" ")
        if not number.isdigit() or not name:
            continue
        if number == "0":
            top.append(name)
        else:
            counts[name] = counts.get(name, 0) + int(number)
    text = ""
    for depth in (3, 2, 1):  # the deepest level that fits, so a large repository still shows all its parts
        level: dict[str, int] = {}
        for name, number in counts.items():
            key = "/".join(name.split("/")[:depth])
            level[key] = level.get(key, 0) + number
        text = "\n".join(f"{_under(folder, k)}/ ({n})" for k, n in sorted(level.items()))
        if len(text) <= _FOLDERS_CHARS:
            break
    files = ", ".join(sorted(top)[:40])
    return text[:_FOLDERS_CHARS] + (f"\nFiles at its top: {files[:1200]}" if files else "")


def _place(path: str, pattern: re.Pattern[str]) -> str:
    """The folder that carries the name when a folder does, so one hit stands for all the files in it."""
    parts = path.split("/")
    for i, part in enumerate(parts[:-1]):
        if pattern.search(part):
            return "/".join(parts[:i + 1]) + "/"
    return path


def _listed(places: list[str], folder: str) -> str:
    shown = ", ".join(_under(folder, p) for p in places[:_SHOWN])
    return shown + (f" and {len(places) - _SHOWN} more" if len(places) > _SHOWN else "")


def _where(word: str, paths: list[str], texts: list[str], folder: str) -> str:
    pattern = re.compile(word_pattern(word), re.I)
    places = list(dict.fromkeys(_place(p, pattern) for p in paths))
    texts = [t for t in texts if not is_secret_file(t)]
    said = []
    if places:
        said.append(f"in the names {_listed(places, folder)}")
    if texts:
        many = "300 or more" if len(texts) >= 300 else str(len(texts))
        said.append(f"in the text of {many} file{'s' if len(texts) != 1 else ''}: {_listed(texts, folder)}")
    return f'- "{word}": ' + ("; ".join(said) if said else "in no name and in no text")


def build_repository_look_tool(
    sandbox_runner: Any, sessions: Any, checkout_args: Callable[..., Awaitable[list[str]]],
) -> Tool:
    @tool(
        "look_in_repository",  # LOOK_REPOSITORY_TOOL, spelled out for the test that pins who has the tag below
        "Look at the workspace's repository: its folders, where the given names occur, and the project's notes.",
        param("words", "array", "Names to look for.", required=False, item_type="string"),
        category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.PERSONAL,
        required_capability="engineer_agent", timeout_s=LOOK_REPOSITORY_TIMEOUT_S, max_result_chars=18_000,
        tags=("untrusted_content", WORKSPACE_OUTPUT_TAG),
    )
    async def look_in_repository(context: ToolContext, words: list | None = None) -> str:
        names = [w for w in (words or []) if isinstance(w, str) and re.search(r"[A-Za-z0-9]", w)][:MAX_WORDS]
        handle = await sessions.handle(context)
        where = await checkout_args(context, handle, tool_name=LOOK_REPOSITORY_TOOL)
        folder = where[1] if where else "."
        result = await sandbox_runner.run(
            handle, ["sh", "-c", _SCRIPT, "aura-look", folder, *(word_pattern(n) for n in names)], timeout_s=45.0,
        )
        if result.exit_code != 0:
            raise ToolExecutionError(
                "the workspace has no copy of the repository" if result.exit_code in (3, 4, 128)
                else "the search of the repository did not finish", tool=LOOK_REPOSITORY_TOOL)
        blocks = [b.splitlines() for b in result.stdout.split("@@")[1:]]
        rows = [heading(folder), "Its folders, with how many files each holds:", _folders(blocks[0][1:] if blocks else [], folder)]
        if names:
            found = [_where(n, blocks[1 + 2 * i][1:], blocks[2 + 2 * i][1:], folder)
                     for i, n in enumerate(names) if len(blocks) > 2 + 2 * i]
            rows += ["", "Where the names in the request are:", "\n".join(found)[:_PLACES_CHARS]]
        left = _NOTES_CHARS
        for name in PROJECT_NOTES:
            if left <= 0:
                break
            try:
                body = (await sandbox_runner.read_file(handle, _under(folder, name))).strip()
            except Exception:  # noqa: BLE001 -- most repositories have only one or two of these
                continue
            part = body[:min(_NOTE_CHARS, left)]
            left -= len(part)
            if part:
                rows.append(f"\n{_under(folder, name)}{'' if len(part) == len(body) else ' (only its start)'}:\n{part}")
        return "\n".join(rows)

    return look_in_repository
