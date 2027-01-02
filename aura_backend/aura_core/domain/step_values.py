"""What ``${sN.output}`` stands for, by what the argument it stands in is.

A plan step hands an earlier step's result on by naming it. The whole result used to be pasted in,
wherever the reference stood. For a text argument that is the point. For a file name it made a search's
exit code, headings and error text the name of the file to change (Dec 31), and in a command every
further line of it ran as a command of its own, so a file's text could decide what is run.

So a path, a branch and a command get one checked value or nothing:

* **a path**: the one file the earlier step names, inside the workspace.
* **a command**: that file, or the one line the step printed, always as a single quoted word.
* **a file's text**: what the command printed, or what was read, without AURA's own headings.
* **a connected system's read**: the one value its record holds for that argument, never the record.
* **anything else**: the result as it is.

When there is no such value, or more than one, the step does not run: :class:`NoValue` says why, in
words the next plan can act on. Standard library only.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Callable, Mapping
from typing import Any

from .engineer_output import COMMAND_TOOLS, parse_command_result
from .parts import clean_path

__all__ = [
    "FOUND_PATHS_KEY", "NoValue", "command_ending", "ending_words", "file_names", "fill_command", "is_search", "one_file", "one_line", "one_record_value", "own_text",
    "value_kind",
]

#: ``ToolContext.metadata``: the file names this turn took from an earlier step's output. A tool that would
#: make a new file is told by it that the file has to be there already.
FOUND_PATHS_KEY = "found_paths"

#: The arguments that name a place, for the tools that work on files and repositories.
_PATH_ARGUMENTS = frozenset({
    "path", "new_path", "paths", "under", "repo_path", "file_path", "destination_path", "files",
})
_NAME_ARGUMENTS = frozenset({"branch", "base", "head", "ref", "start_point", "repo"})
_FILE_TEXT_ARGUMENTS = frozenset({"content", "find", "replace"})
#: The tools whose result is about the one file they were given.
_ONE_FILE_TOOLS = frozenset({"read_code", "write_file", "edit_file", "undo_file_change", "github_get_file_contents"})

_MAX_NAME = 300
_MAX_LINE = 500
_SHOWN = 5
#: ``path:12:text`` as grep -n, rg -n and search_code print it, and ``path:text`` of a grep without -n.
_NUMBERED = re.compile(r"^(?P<path>[^:\0]{2,}):\d+[:\-]")
_LISTED = re.compile(r"^(?P<path>[^:\0]*[./][^:\0]*):")
_BINARY = re.compile(r"^(?:grep: |Binary file )(?P<path>.+?):? (?:binary file )?matches$")
#: What search_code and AURA's own cut add under a list; a file may itself be named "[id].tsx".
_REMARK = re.compile(r"^\[(?:aura\]|\d+ more;|There are more;)")
_OMITTED = re.compile(r"^\[aura\] ", re.M)
_READ_HEADER = re.compile(r"^.+, lines \d+ to \d+ of \d+\n")
#: A name that means the same to a shell with or without quotes round it, wherever it stands.
_PLAIN = re.compile(r"[A-Za-z0-9_@%+=:,./-]+")

#: A tool compiled from a connected system (``blueprint.generated_tool_name``).
_CONNECTED = re.compile(r"^bp(?:c_[a-z0-9]{1,8}_v)?\d+_")

_SEARCH = re.compile(r"(?:^|[|;&(]\s*)(?:git\s+)?(?:grep|egrep|fgrep|rg|ag|find|fd|ls)\b")
_GREP = re.compile(r"(?:^|[|;&(]\s*)(?:git\s+)?(?:grep|egrep|fgrep|rg|ag)\b")


class NoValue(Exception):
    """The earlier step has no one value for this argument. ``str()`` is said to the next plan."""


def value_kind(tool: str | None, argument: str) -> str:
    """``command``, ``path``, ``name``, ``text`` (a file's own text), ``record`` or ``whole``."""
    if _CONNECTED.match(tool or ""):
        return "record"
    if tool in COMMAND_TOOLS or tool == "start_background_command":
        return "command" if argument == "command" else "whole"
    if (tool or "").startswith("mcp_"):
        return "whole"  # somebody else's tool: what its arguments mean is not ours to say
    if argument in _FILE_TEXT_ARGUMENTS:
        return "text"
    if argument in _PATH_ARGUMENTS:
        return "path"
    return "name" if argument in _NAME_ARGUMENTS else "whole"


def one_record_value(argument: str, ref: str, result: str) -> str:
    """What the record an earlier read found holds for ``argument``: ``product_id`` takes its
    ``product_id``, or its own ``id``. No record, or several that differ, is no value."""
    try:
        found = json.loads(result)
    except ValueError:
        raise NoValue(f"the output of step {ref} is not a record, so it has no {argument}") from None
    if isinstance(found, dict) and isinstance(found.get("rows"), list):
        found = found["rows"]
    records = [r for r in (found if isinstance(found, list) else [found]) if isinstance(r, dict) and r]
    if not records:
        raise NoValue(f"step {ref} found no record, so there is no {argument}. Nothing there has that name; "
                      "try one word of it, or say it was not found")
    keys = (argument, "id") if argument.endswith("_id") else (argument,)
    key = next((k for k in keys if k in records[0]), None)
    if key is None:
        raise NoValue(f"the record of step {ref} has no {argument}")
    values = list(dict.fromkeys(str(r[key]) for r in records if isinstance(r.get(key), (str, int, float))))
    if len(values) == 1 and len(values[0]) <= _MAX_NAME:
        return values[0]
    shown = ", ".join(v for v in values[:_SHOWN] if _PLAIN.fullmatch(v))
    raise NoValue(f"step {ref} found {len(records)} records, so {argument} is not one value"
                  + (f" ({shown}). Plan one step for each, with the value written out" if shown else ""))


def is_search(command: str) -> bool:
    """Whether ``command`` looks for something, so that printing nothing means "not found"."""
    return bool(_SEARCH.search(command or ""))


def command_ending(command: str, result: str) -> str:
    """How a command really ended: ``ok``, ``nothing`` (a search that found nothing) or ``failed``.

    The tool answers whenever the command ran at all, so a search in a folder that is not there read as
    done. A pipe hides the search's own exit code (``grep ... | head`` ends with 0), so a search that
    printed only an error failed too."""
    code, stdout, stderr = parse_command_result(result)
    if code is None:
        return "ok"
    printed, complained = bool(stdout.strip()), bool(stderr.strip())
    if is_search(command) and not printed:
        if complained or code not in (0, 1):
            return "failed"
        return "nothing"
    return "ok" if code == 0 else "failed"


_ENDING_WORDS = {
    "en": ("Found nothing", "It ended with an error", "exit code {code}"),
    "ar": ("ملقاش حاجة", "انتهى بخطأ", "كود الخروج {code}"),
}


def ending_words(ending: str, result: str, language: str | None = None) -> str:
    """One line for the person about a command that found nothing or failed; empty when it went well."""
    nothing, failed, exit_code = _ENDING_WORDS.get(language or "en", _ENDING_WORDS["en"])
    if ending == "nothing":
        return nothing
    if ending != "failed":
        return ""
    code, _, stderr = parse_command_result(result)
    said = next((line.strip() for line in stderr.splitlines() if line.strip()), "")
    return f"{failed}: {said[:160]}" if said else f"{failed} ({exit_code.format(code=code)})"


def _in_workspace(name: str) -> str | None:
    cleaned = clean_path(name)
    if cleaned is None or len(cleaned) > _MAX_NAME:
        return None
    # A leading dash would be read as an option by whatever is given the name.
    return f"./{cleaned}" if cleaned.startswith("-") else cleaned


def file_names(tool: str | None, arguments: Mapping[str, Any], result: str) -> tuple[str, ...]:
    """The files the result names, in order, each once. A line that names none is left out only when it
    is a tool's own remark; any other makes the whole result "not a list of files": empty."""
    command = str(arguments.get("command") or "") if tool in COMMAND_TOOLS else ""
    if tool in COMMAND_TOOLS:
        _, text, _ = parse_command_result(result)
    else:
        text = "" if result.strip() == "Nothing found." else result
    listed = _GREP.search(command) is not None
    names: dict[str, None] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "--" or _REMARK.match(line):
            continue
        match = _NUMBERED.match(line) or _BINARY.match(line) or (_LISTED.match(line) if listed else None)
        name = _in_workspace(match.group("path") if match else line)
        if name is None:
            return ()
        names.setdefault(name)
    return tuple(names)


def _found(step: str, tool: str | None, result: str) -> NoValue:
    _, stdout, stderr = parse_command_result(result) if tool in COMMAND_TOOLS else (None, result, "")
    if tool in COMMAND_TOOLS and not stdout.strip():
        said = " ".join(stderr.split())[:200]
        return NoValue(f"step {step} found nothing, so there is no file name to use" + (f": {said}" if said else ""))
    if result.strip() == "Nothing found.":
        return NoValue(f"step {step} found nothing, so there is no file name to use")
    return NoValue(f"step {step} did not return a file name")


def one_file(step: str, tool: str | None, arguments: Mapping[str, Any], result: str) -> str:
    """The one file ``result`` names, or :class:`NoValue`."""
    if tool in _ONE_FILE_TOOLS:
        name = _in_workspace(str(arguments.get("path") or ""))
        if name is not None and "${" not in name:
            return name
        raise NoValue(f"step {step} names no file")
    names = file_names(tool, arguments, result)
    if len(names) == 1:
        return names[0]
    if not names:
        raise _found(step, tool, result)
    shown = ", ".join(n[:120] for n in names[:_SHOWN]) + (", ..." if len(names) > _SHOWN else "")
    raise NoValue(f"step {step} found {len(names)} files, not one ({shown}); write the path you mean")


def one_line(step: str, tool: str | None, arguments: Mapping[str, Any], result: str) -> str:
    """The one file ``result`` names or, when it is no list of files, the one short line it is."""
    if tool in _ONE_FILE_TOOLS or file_names(tool, arguments, result):
        return one_file(step, tool, arguments, result)
    text = parse_command_result(result)[1] if tool in COMMAND_TOOLS else result
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise _found(step, tool, result) if not lines else NoValue(
            f"step {step} returned {len(lines)} lines, not one value; write the value itself")
    line = lines[0]
    if line == "Nothing found." or line.startswith("[aura]"):
        raise _found(step, tool, "Nothing found.")
    if len(line) > _MAX_LINE or any(ord(c) < 32 for c in line) or line.startswith(("/", "~", "-")) or ".." in line.split("/"):
        raise NoValue(f"step {step} did not return one plain value inside the workspace")
    return line


def own_text(tool: str | None, result: str) -> str:
    """The text a step produced, without the headings AURA puts round it for the model."""
    if tool in COMMAND_TOOLS:
        code, stdout, _ = parse_command_result(result)
        if code is None:
            return result
        if _OMITTED.search(stdout):
            raise NoValue("the earlier step's output was cut, so it is not the whole text")
        return stdout
    if tool == "read_code":
        return _READ_HEADER.sub("", result, count=1)
    return result


def _quote_at(text: str, end: int) -> str:
    """The quote that is open in ``text`` at ``end``: ``'``, ``"`` or empty."""
    open_quote = ""
    i = 0
    while i < end:
        c = text[i]
        if c == "\\" and open_quote != "'":
            i += 2
            continue
        if c in "'\"":
            open_quote = "" if open_quote == c else open_quote or c
        i += 1
    return open_quote


def fill_command(command: str, token: re.Pattern[str], value_of: Callable[[str], str]) -> str:
    """``command`` with each reference replaced by its value as a single quoted word.

    ``value_of`` gives the value for a step id or raises :class:`NoValue`. Quotes written straight round
    the reference are replaced with it. A name that needs quotes, inside a longer quoted text (a
    ``sh -c "..."``), is refused: there it would be read twice."""
    out: list[str] = []
    at = 0
    for match in token.finditer(command):
        start, end = match.span()
        value = value_of(match.group(1))
        quote = _quote_at(command, start)
        if quote and command[start - 1] == quote and command[end:end + 1] == quote:
            start, end, quote = start - 1, end + 1, ""
        if quote and _PLAIN.fullmatch(value) is None:
            raise NoValue(f"the name {value[:120]!r} cannot be put inside quotes; write the command with it")
        out += [command[at:start], value if quote else shlex.quote(value)]
        at = end
    return "".join([*out, command[at:]])
