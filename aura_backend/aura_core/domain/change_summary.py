"""What a file change did, as numbers and a small diff: the phone's "+9 -2" and its Changes view.

The edit tools append `` (+A -R)`` to their result text, the kernel parses it back when it records
the run, and the diff route renders what the run kept. One place owns the format so a tool and its
reader cannot drift apart.

Stdlib only (ADR-001).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any

__all__ = [
    "CUT_MARKER", "MAX_DIFF_BYTES", "FileChange", "argument_diffs", "format_counts", "is_secret_path", "line_counts",
    "parse_changes", "unified_diff",
]

#: A diff is for a phone screen; anything longer is cut and says so.
MAX_DIFF_BYTES = 64 * 1024
#: The last line of a diff that was cut; the route reports it as ``truncated``.
CUT_MARKER = "\\ diff cut: too large to show\n"

_COUNTS = re.compile(r"\(\+(\d+) (?:-(\d+)|-\?)\)")
# One file of a multi-file result: ``path (+A -R)``.
_PER_FILE = re.compile(r"(?P<path>[^,\n]+?) \(\+(?P<a>\d+) (?:-(?P<r>\d+)|-\?)\)")

_SECRET_NAMES = frozenset({
    ".env", ".netrc", ".npmrc", ".pypirc", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "credentials", "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml",
    ".htpasswd", "service-account.json",
})
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks")


@dataclass(frozen=True, slots=True)
class FileChange:
    """One file a tool call changed. ``lines_removed`` is None when the tool could not read the
    previous content: unknown is not zero."""

    path: str
    lines_added: int
    lines_removed: int | None


def line_counts(old: str | None, new: str | None) -> tuple[int, int]:
    """(added, removed) lines going from ``old`` to ``new``; None means the file did not exist
    (or does not any more)."""
    old_lines = (old or "").splitlines()
    new_lines = (new or "").splitlines()
    added = removed = 0
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def format_counts(added: int, removed: int | None) -> str:
    return f"(+{added} -{'?' if removed is None else removed})"


def parse_changes(tool: str, text: str, arguments: dict | None = None) -> list[FileChange]:
    """The files a tool call changed, read back from its result text. Empty when the text carries no
    counts (an older result, or a tool that changes nothing)."""
    args = arguments or {}
    if tool in ("write_file", "edit_file", "delete_file"):
        match = _COUNTS.search(text.splitlines()[0] if text else "")
        path = args.get("path")
        if match and isinstance(path, str):
            removed = match.group(2)
            return [FileChange(path, int(match.group(1)), None if removed is None else int(removed))]
        return []
    if tool == "write_files":
        first = text.splitlines()[0] if text else ""
        _, _, listing = first.partition(": ")
        return [
            FileChange(m.group("path").strip(), int(m.group("a")),
                       None if m.group("r") is None else int(m.group("r")))
            for m in _PER_FILE.finditer(listing)
        ]
    return []


def unified_diff(path: str, old: str, new: str) -> tuple[str, bool]:
    """A unified diff, and whether it was cut at ``MAX_DIFF_BYTES``."""
    lines = difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile=f"a/{path}", tofile=f"b/{path}", n=3,
    )
    out: list[str] = []
    size = 0
    for line in lines:
        encoded = len(line.encode("utf-8"))
        if size + encoded > MAX_DIFF_BYTES:
            return "".join(out), True
        out.append(line if line.endswith("\n") else line + "\n")
        size += encoded
    return "".join(out), False


def is_secret_path(path: str) -> bool:
    """A file whose content must never leave the computer or workspace it lives in."""
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
    return (
        name in _SECRET_NAMES or name.startswith(".env.") or name.endswith(_SECRET_SUFFIXES)
        or "/.ssh/" in "/" + path.replace("\\", "/").lower()
    )


def argument_diffs(tool: str, arguments: dict | None) -> dict[str, str]:
    """Per-file diffs built from what a call was *given*: an edit's find and replace, or a new
    file's content. It is not the file's real diff against disk (the kernel never reads the
    workspace); the Changes view says so. Capped per file."""
    args = arguments or {}
    out: dict[str, str] = {}

    def add(path: Any, old: Any, new: Any) -> None:
        if isinstance(path, str) and isinstance(old, str) and isinstance(new, str):
            text, cut = unified_diff(path, old, new)
            out[path] = text + CUT_MARKER if cut else text

    if tool == "edit_file":
        add(args.get("path"), args.get("find"), args.get("replace"))
    elif tool == "write_file":
        add(args.get("path"), "", args.get("content"))
    elif tool == "write_files":
        for op in args.get("operations") or []:
            if isinstance(op, dict):
                if "content" in op:
                    add(op.get("path"), "", op.get("content"))
                else:
                    add(op.get("path"), op.get("find"), op.get("replace"))
    return out
