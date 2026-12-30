"""Committing what the person changed themselves, in the folder on their computer: what git says about the
folder, which call the person is asked about, and what they may change on the card before they say yes.

A chat works in its own copy of the project, made from the last commit, so the person's uncommitted files are
never in it (Dec 30). ``commit_folder_changes`` (``tools/folder_commit.py``) is the one tool that acts on the
folder itself, and it always asks first. Standard library only (``domain`` layer).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

__all__ = [
    "COMMIT_TOOL", "MAX_COMMIT_FILES", "MAX_MESSAGE", "FolderChanges", "edited_call", "parse_changes",
    "plain_message", "read_message",
]

COMMIT_TOOL = "commit_folder_changes"
#: More than this does not fit a card anyone reads, or a Windows command line.
MAX_COMMIT_FILES = 200
MAX_MESSAGE = 2_000


@dataclass(frozen=True, slots=True)
class FolderChanges:
    """The folder's branch and its uncommitted files, by their paths from the top of the repository."""

    branch: str = ""
    #: The remote branch this one follows ("origin/main"), or empty.
    upstream: str = ""
    #: Commits made here that the remote does not have, and the other way round, as of the last fetch.
    ahead: int = 0
    behind: int = 0
    files: tuple[str, ...] = ()
    #: Which of ``files`` git does not track yet.
    new: frozenset[str] = frozenset()
    conflicts: tuple[str, ...] = ()


def parse_changes(text: str) -> FolderChanges:
    """``git status --porcelain=v2 --branch -z --untracked-files=all``. Paths are git's own, unquoted."""
    branch = upstream = ""
    ahead = behind = 0
    files: dict[str, None] = {}
    new: set[str] = set()
    conflicts: list[str] = []
    entries = iter(text.split("\0"))
    for entry in entries:
        kind = entry[:2]
        if entry.startswith("# branch.head "):
            branch = entry.removeprefix("# branch.head ")
        elif entry.startswith("# branch.upstream "):
            upstream = entry.removeprefix("# branch.upstream ")
        elif entry.startswith("# branch.ab "):
            plus, minus = entry.removeprefix("# branch.ab ").split()
            ahead, behind = int(plus), -int(minus)
        elif kind == "1 ":
            files[entry.split(" ", 8)[8]] = None
        elif kind == "2 ":  # renamed: the new name, then the old one as an entry of its own
            files[entry.split(" ", 9)[9]] = None
            files[next(entries)] = None
        elif kind == "u ":
            conflicts.append(entry.split(" ", 10)[10])
        elif kind == "? ":
            files[entry[2:]] = None
            new.add(entry[2:])
    kept = tuple(f for f in files if not f.startswith(".aura-workspaces/"))
    return FolderChanges(
        branch="" if branch == "(detached)" else branch, upstream=upstream, ahead=ahead, behind=behind,
        files=kept, new=frozenset(new.intersection(kept)), conflicts=tuple(conflicts),
    )


def plain_message(files: Sequence[str]) -> str:
    """A message for when nobody wrote one: which files."""
    names = list(dict.fromkeys(f.rsplit("/", 1)[-1] for f in files))
    if len(names) > 3:
        return f"Update {', '.join(names[:2])} and {len(names) - 2} more files"
    return "Update " + (" and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names))


def read_message(answer: str) -> str:
    """The commit message in a model's answer: its first line, or empty when there is none to use."""
    lines = [line.strip().strip("`\"'").strip() for line in (answer or "").splitlines()]
    line = next((line for line in lines if line and line != "text"), "")
    line = " ".join("".join(c if c.isprintable() else " " for c in line).split())
    return line if 0 < len(line) <= 120 else ""


def edited_call(tool: str, arguments: Mapping[str, Any], edit: Mapping[str, Any]) -> dict[str, Any]:
    """The held call with what the person changed on its card: their own message, or no push after all.

    Only ever the same call or less of it. ``ValueError`` for anything else, so that a change they made is
    never dropped without a word."""
    if tool != COMMIT_TOOL:
        raise ValueError("this action cannot be changed on its card")
    call = dict(arguments)
    if edit.get("message") is not None:
        message = str(edit["message"]).strip()
        if not message or len(message) > MAX_MESSAGE or "\0" in message:
            raise ValueError("the commit message is empty or too long")
        call["message"] = message
    if edit.get("push") is not None and bool(edit["push"]) != bool(call.get("push")):
        if edit["push"]:
            raise ValueError("a push cannot be added on the card")
        if not call.get("files"):
            raise ValueError("there is nothing to commit without the push")
        call.update(push=False, repo="", earlier_commits=0)
    return call
