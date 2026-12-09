"""What an Engineer tool call did, as structured data for the phone (and the IDE).

Stdlib only (ADR-001). A tool's result is text written for the model; the phone needs the same facts
as data: how many lines a file gained and lost, a diff to show, a command's exit code and output, a
test run's pass/fail counts. This module reads them out of that text and the call's arguments, in one
place, so the durable run record and the live ``step`` frame agree.

Nothing here executes anything and nothing is invented: a figure that cannot be read from what the
tool said is ``None``, not a guess.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Mapping

__all__ = [
    "MAX_RUN_DIFF_CHARS", "STREAM_BLOCK_CHARS", "DIFF_TOOLS", "COMMAND_TOOLS", "count_suffix",
    "diff_counts", "unified_diff", "parse_counts", "parse_command_result", "parse_test_summary",
    "run_detail", "is_secret_path", "withhold_secret_diffs", "SECRET_DIFF_WITHHELD",
]

_SECRET_PATH = re.compile(
    r"(^|/)(\.env[\w.]*|.*\.(pem|key|p12|pfx)|id_(rsa|ed25519|ecdsa).*|.*secret.*|.*credential.*)$", re.I
)


#: Env-file names that are shared on purpose and hold no secrets (as the daemon's `isSecretFile`).
_ENV_EXAMPLE_WORDS = ("example", "sample", "template", "dist")


def is_secret_path(path: str | None) -> bool:
    """Whether ``path`` looks like a file of secrets (``.env``, keys, certificates, credentials). Its
    change is counted but its body is never stored or shown to the phone.

    A name *ending* in ``.env`` (``prod.env``, ``local.env``) counts too, as it does in the
    daemon's ``isSecretFile`` -- unless it is an example such as ``sample.env`` (audit 2026-12-08)."""
    if not path:
        return False
    normalised = str(path).replace("\\", "/")
    if _SECRET_PATH.search(normalised) is not None:
        return True
    name = normalised.rsplit("/", 1)[-1].lower()
    return name.endswith(".env") and not any(word in name for word in _ENV_EXAMPLE_WORDS)

#: A run's stored diff and the per-stream text of a live step frame are bounded.
MAX_RUN_DIFF_CHARS = 16 * 1024
STREAM_BLOCK_CHARS = 4 * 1024

DIFF_TOOLS = frozenset({"edit_file", "write_file", "write_files"})
COMMAND_TOOLS = frozenset({"run_command"})

_COUNTS = re.compile(r"\(\+(\d+) -(\d+)\)")
_EXIT = re.compile(r"^exit_code=(-?\d+)\s*$", re.M)
_OUT = re.compile(r"--- stdout ---\n(.*?)\n--- stderr ---\n(.*)\Z", re.S)


def count_suffix(added: int, removed: int) -> str:
    """The trailer an edit tool puts on its result: `` (+3 -1)``."""
    return f" (+{added} -{removed})"


def diff_counts(old: str, new: str) -> tuple[int, int]:
    """Lines added and removed going from ``old`` to ``new`` (line-based, like ``git diff --numstat``)."""
    added = removed = 0
    matcher = difflib.SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def unified_diff(old: str, new: str, path: str, *, limit: int = MAX_RUN_DIFF_CHARS) -> str:
    text = "\n".join(difflib.unified_diff(
        old.splitlines(), new.splitlines(), f"a/{path}", f"b/{path}", lineterm="",
    ))
    return text if len(text) <= limit else text[:limit] + "\n... (diff cut)\n"


def parse_counts(result_text: str) -> tuple[int, int] | None:
    """``(added, removed)`` from an edit tool's ``(+A -R)`` trailer, or ``None`` when absent."""
    match = _COUNTS.search(result_text or "")
    return (int(match.group(1)), int(match.group(2))) if match else None


def parse_command_result(result_text: str) -> tuple[int | None, str, str]:
    """``(exit_code, stdout, stderr)`` from a ``run_command`` result (``tools/coding.py::_command_result``)."""
    text = result_text or ""
    exit_match = _EXIT.search(text)
    streams = _OUT.search(text)
    return (
        int(exit_match.group(1)) if exit_match else None,
        streams.group(1) if streams else "",
        streams.group(2) if streams else "",
    )


_PYTEST = re.compile(r"=+ (?:(\d+) failed)?[, ]*(?:(\d+) passed)?[^\n]*? in [\d.]+s", re.I)
_PYTEST_ALT = re.compile(r"(?:(\d+) failed,? )?(\d+) passed", re.I)
_DART = re.compile(r"\+(\d+)(?: ~\d+)?(?: -(\d+))?: (?:All tests passed|Some tests failed)", re.I)
_JEST = re.compile(r"Tests:\s+(?:(\d+) failed, )?(?:\d+ skipped, )?(?:(\d+) passed)?", re.I)
_CARGO = re.compile(r"test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed", re.I)
_GO = re.compile(r"^(ok|FAIL)\s+\S+", re.M)
_TEST_COMMAND = re.compile(r"\b(pytest|py\.test|unittest|flutter test|dart test|npm (?:run )?test|yarn test|"
                           r"pnpm test|cargo test|go test|jest|vitest|mocha)\b")


def parse_test_summary(command: str, stdout: str, stderr: str, exit_code: int | None) -> dict[str, Any] | None:
    """A ``test`` block when ``command`` is a test runner and its output has a summary line, else ``None``."""
    if not _TEST_COMMAND.search(command or ""):
        return None
    text = f"{stdout}\n{stderr}"
    passed = failed = None
    last_dart = None
    for last_dart in _DART.finditer(text):
        pass
    if last_dart is not None:
        passed, failed = int(last_dart.group(1)), int(last_dart.group(2) or 0)
    elif (m := _CARGO.search(text)) is not None:
        passed, failed = int(m.group(1)), int(m.group(2))
    elif (m := _JEST.search(text)) is not None and (m.group(1) or m.group(2)):
        passed, failed = int(m.group(2) or 0), int(m.group(1) or 0)
    else:
        py = None
        for py in _PYTEST_ALT.finditer(text):
            pass
        if py is not None:
            passed, failed = int(py.group(2)), int(py.group(1) or 0)
        else:
            fails = re.search(r"(\d+) failed", text)
            if fails:
                passed, failed = 0, int(fails.group(1))
    if passed is None and _GO.search(text):
        failed = len(re.findall(r"^FAIL\s", text, re.M))
        passed = len(re.findall(r"^ok\s", text, re.M))
    if passed is None:
        return None
    summary = f"{failed} failed, {passed} passed" if failed else f"{passed} passed"
    return {"type": "test", "command": command[:500], "exit_code": exit_code,
            "passed": passed, "failed": failed or 0, "summary": summary}


def _cut(text: str, limit: int) -> tuple[str, bool]:
    return (text, False) if len(text) <= limit else (text[:limit], True)


def run_detail(
    tool: str, arguments: Mapping[str, Any] | None, result_text: str, *, ok: bool = True,
    stream_limit: int = STREAM_BLOCK_CHARS,
) -> dict[str, Any]:
    """The structured facts of one tool call: ``{path, added, removed, diff, blocks}``, each ``None`` or
    empty when the tool is not one that has them. Never raises: a malformed argument yields less detail."""
    args = dict(arguments or {})
    out: dict[str, Any] = {"path": None, "added": None, "removed": None, "diff": None, "blocks": []}
    try:
        if tool in COMMAND_TOOLS:
            command = str(args.get("command") or "")
            code, stdout, stderr = parse_command_result(result_text)
            so, so_cut = _cut(stdout, stream_limit)
            se, se_cut = _cut(stderr, stream_limit)
            out["blocks"].append({"type": "command", "command": command[:500], "exit_code": code,
                                  "stdout": so, "stderr": se, "truncated": so_cut or se_cut})
            test = parse_test_summary(command, stdout, stderr, code)
            if test is not None:
                out["blocks"].append(test)
        elif tool == "git_diff":
            # One diff can span many files: a secret file's hunks are dropped here, per file, since
            # the record-wide guard below only sees a single `path` (audit 2026-12-08, ENG-B06).
            text, was_cut = _cut(withhold_secret_diffs(result_text or ""), MAX_RUN_DIFF_CHARS)
            out["diff"] = text
            out["blocks"].append({"type": "diff", "path": None, "added": None, "removed": None,
                                  "diff": text, "truncated": was_cut})
        elif tool == "edit_file" and ok:
            _edit_detail(out, str(args.get("path") or ""), str(args.get("find") or ""), str(args.get("replace") or ""), result_text)
        elif tool == "write_file" and ok:
            counts = parse_counts(result_text)
            path = str(args.get("path") or "")
            content = str(args.get("content") or "")
            if counts is None:
                counts = (len(content.splitlines()), None)  # type: ignore[assignment]
            out.update(path=path or None, added=counts[0], removed=counts[1])
        elif tool == "write_files" and ok:
            for op in args.get("operations") or []:
                if not isinstance(op, Mapping) or not op.get("path"):
                    continue
                if "find" in op:
                    sub: dict[str, Any] = {"path": None, "added": None, "removed": None, "diff": None, "blocks": []}
                    _edit_detail(sub, str(op["path"]), str(op.get("find") or ""), str(op.get("replace") or ""), "")
                    out["blocks"].extend(sub["blocks"])
                    out["added"] = (out["added"] or 0) + (sub["added"] or 0)
                    out["removed"] = (out["removed"] or 0) + (sub["removed"] or 0)
                else:
                    lines = len(str(op.get("content") or "").splitlines())
                    out["blocks"].append({"type": "diff", "path": str(op["path"]), "added": lines, "removed": None,
                                          "diff": "", "truncated": False})
                    out["added"] = (out["added"] or 0) + lines
                if out["path"] is None:
                    out["path"] = str(op["path"])
    except Exception:  # noqa: BLE001 -- detail is a courtesy; the run is recorded without it
        return {"path": None, "added": None, "removed": None, "diff": None, "blocks": []}
    # A secret file's change is counted, never kept: no diff body anywhere in the record.
    if is_secret_path(out["path"]):
        out["diff"] = None
    for block in out["blocks"]:
        if block.get("type") == "diff" and is_secret_path(block.get("path")):
            block["diff"] = ""
    return out


def _edit_detail(out: dict[str, Any], path: str, find: str, replace: str, result_text: str) -> None:
    counts = parse_counts(result_text) or diff_counts(find, replace)
    diff = unified_diff(find, replace, path) if path else ""
    out.update(path=path or None, added=counts[0], removed=counts[1], diff=diff or None)
    out["blocks"].append({"type": "diff", "path": path or None, "added": counts[0], "removed": counts[1],
                          "diff": diff, "truncated": len(diff) >= MAX_RUN_DIFF_CHARS})


#: What stands in for a secret file's hunks in a stored or streamed diff.
SECRET_DIFF_WITHHELD = "[changes to a secret file are counted, not shown]"

_GIT_HEADER = "diff --git "
#: Either side of a `diff --git` line: a C-quoted path (git quotes names with `"`, `\`, control or,
#: by default, non-ASCII characters) or a plain one. Both sides are optional prefixes `a/` `b/`.
_QUOTED = r'"(?:[^"\\]|\\.)*"'
_GIT_SIDES = re.compile(rf"^diff --git (?P<a>{_QUOTED}|\S.*?) (?P<b>{_QUOTED}|b/.*|\S+)$")
_PLUS_HEADER = re.compile(r"^\+\+\+ (.+?)\s*$")
_MINUS_HEADER = re.compile(r"^--- (.+?)\s*$")


def _unquote_path(token: str) -> str | None:
    """A diff header path as git wrote it, without quotes and without its `a/` `b/` prefix.
    ``None`` when a quoted path cannot be decoded -- the caller then withholds (fails closed)."""
    token = token.strip()
    if token.startswith('"'):
        if len(token) < 2 or not token.endswith('"'):
            return None
        try:
            raw = token[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
            token = raw.encode("latin-1").decode("utf-8")
        except (UnicodeError, ValueError):
            return None
    for prefix in ("a/", "b/"):
        if token.startswith(prefix):
            return token[len(prefix):]
    return token


def _header_is_secret(*tokens: str) -> bool:
    """Whether any side of a file header names a secret file -- or cannot be read, which counts
    as secret: a header this parser does not understand must never let a body through."""
    for token in tokens:
        path = _unquote_path(token)
        if path is None or is_secret_path(path):
            return True
    return False


def withhold_secret_diffs(diff_text: str) -> str:
    """``diff_text`` with every hunk of a secret file (see :func:`is_secret_path`) replaced by one
    line saying so; every other file is kept as it was.

    Reads ``git diff`` output: a file starts at ``diff --git a/X b/Y``, or, in a plain unified diff,
    at a ``--- X`` line followed by ``+++ Y``. The file's own header lines stay, so a reader still
    sees *which* secret file changed. Text that is not a diff comes back unchanged.
    """
    if not diff_text:
        return diff_text
    lines = diff_text.split("\n")
    out: list[str] = []
    hiding = False
    # Once a `diff --git` header is seen, files start only there: inside a hunk, a removed line
    # "-- x" and an added "++ y" read as `--- x` / `+++ y` and must not end a secret file early.
    # Every `diff --git ` line starts a file, whether or not its paths parse (security review of
    # ENG-B06): a quoted header the old pattern missed kept the *previous* file's state, so a
    # quoted secret's hunks could pass. An unreadable header now withholds (fails closed).
    git_format = any(line.startswith(_GIT_HEADER) for line in lines)
    i = 0
    while i < len(lines):
        line = lines[i]
        git = line.startswith(_GIT_HEADER)
        plain = (
            not git_format and _MINUS_HEADER.match(line) and i + 1 < len(lines)
            and _PLUS_HEADER.match(lines[i + 1])
        )
        if git:
            sides = _GIT_SIDES.match(line)
            hiding = sides is None or _header_is_secret(sides.group("a"), sides.group("b"))
            out.append(line)
            if hiding:
                # Keep the header lines that name the file, up to the first hunk.
                i += 1
                while i < len(lines) and not lines[i].startswith(("@@", "diff --git ", "Binary files")):
                    out.append(lines[i])
                    i += 1
                out.append(SECRET_DIFF_WITHHELD)
                continue
        elif plain:
            a_path = _MINUS_HEADER.match(line).group(1)  # type: ignore[union-attr]
            b_path = _PLUS_HEADER.match(lines[i + 1]).group(1)  # type: ignore[union-attr]
            hiding = _header_is_secret(a_path, b_path)
            out.extend((line, lines[i + 1]))
            if hiding:
                out.append(SECRET_DIFF_WITHHELD)
            i += 2
            continue
        elif not hiding:
            out.append(line)
        i += 1
    return "\n".join(out)
