"""Takes people out of a log line before anything keeps it (ADR-093).

Two steps. Patterns first, for what is made of ordinary characters: mail addresses, links, IP addresses, keys,
numbers, quoted text. Then the vocabulary (``words.py``): a word the code does not use becomes ``…``. What is
left is the shape of the message, which is what a fault is recognised by.

The result is text about a machine. It is still data: nothing may follow what it says.
"""

from __future__ import annotations

import json
import re
import unicodedata

from .words import ALSO_NAMES, Vocabulary

__all__ = ["GAP", "LEVELS", "clean_path", "clean_text", "exception_of", "real_level", "without_prefix"]

GAP = "…"
MAX_CHARS = 240
#: Read at most this much of one line; the rest is never looked at.
_MAX_READ = 8000

_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\S+@\S+",                                      # mail addresses, and user:password@host
    r"\b[a-z][a-z0-9+.\-]*://\S+",                   # links
    r"(?<!\w)[#@]\w\S*",                                # channels, tags and handles
    r"\S+\.(?:pdf|docx?|xlsx?|pptx?|csv|txt|md|html?|png|jpe?g|gif|webp|heic|mp[34]|wav|m4a|zip)\b",  # people's files
    r"\b(?:bearer|basic|token|key|password|secret|cookie|authorization)\b\s*[:=]?\s*\S+",
    r"\b(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}\b",     # IPv6, and clock times
    r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b",         # IPv4
    r"\b[\w\-]*\d[\w\-]*\b",                         # anything with a digit in it: IDs, keys, amounts, phones
    r"\b[\w\-]{33,}\b",                              # a long run without a digit
))
_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|«[^»]*»|(?<!\w)'[^']*'(?!\w)|`[^`]*`")
_COLOUR = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SPACE = re.compile(r"\s+")
_TOKEN = re.compile(r"[^\W\d_]+(?:_[^\W\d_]+)*")
_GAPS = re.compile(r"…(?:[\s,;:.()\[\]{}=/\\<>|+*#@&%$\"'`~^!?_\-]*…)+")

_FILE_LINE = re.compile(r'File "([^"]+)", line \d+, in (\w+)')
_EXC_LINE = re.compile(r"^((?:[A-Za-z_][\w.]*)?(?:Error|Exception|Timeout|Interrupt|Exit|Warning|Disconnect))\b(?::\s*(.*))?$")

LEVELS = {
    "trace": "debug", "debug": "debug", "info": "info", "notice": "info", "log": "info", "statement": "info",
    "detail": "info", "hint": "info", "warn": "warning", "warning": "warning", "err": "error", "error": "error",
    "fatal": "critical", "panic": "critical", "critical": "critical", "emerg": "critical", "crit": "critical",
}
#: ``2027-01-01 08:00:00.123 UTC [57] LOG:  checkpoint complete`` and ``INFO:     Started server process``
_LEADING_LEVEL = re.compile(
    r"^(?:[\[\d\-/:., TZ]*(?:UTC)?\s*(?:\[\d+\]\s*)?)?\[?(DEBUG|INFO|NOTICE|LOG|STATEMENT|DETAIL|HINT|WARN(?:ING)?|ERROR|"
    r"FATAL|PANIC|CRITICAL)\b\]?\s*[:/|\]\s]", re.IGNORECASE)
#: nginx: ``2027/01/01 08:00:00 [notice] 1#1: start worker process 30``
_BRACKET_LEVEL = re.compile(r"\[(debug|info|notice|warn|error|crit|alert|emerg)\]")
_TRACEBACK = "Traceback (most recent call last)"

#: What programs put before their message. The named group is the program's own name for the part that wrote it.
_PREFIXES: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    # Python: ``2027-01-01 11:35:26,033 ERROR:searx.engines: (PID 589) ``
    r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[,.]\d+ [A-Z]+:(?P<logger>[\w.\-]+): (?:\(PID \d+\) )?",
    # Postgres: ``2027-01-01 02:05:38.830 UTC [528777] ERROR:  ``
    r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)? [A-Z]{3,5} \[\d+\] (?:[\w@\[\]\-]+ )?[A-Z]+:  ?",
    # nginx: ``2027/01/01 08:00:00 [error] 30#30: *71 ``
    r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \[[a-z]+\] \d+#\d+: (?:\*\d+ )?",
    # Celery: ``[2027-01-01 10:00:00,1: INFO/MainProcess] ``
    r"\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[,.]\d+: [A-Z]+/[\w\-]+\] ",
    # uvicorn: ``INFO:     ``
    r"(?:DEBUG|INFO|WARNING|ERROR|CRITICAL):\s+",
))


def without_prefix(line: str) -> tuple[str, str]:
    """``(message, logger)`` of one line: what it says, without its date, level, process and program."""
    for pattern in _PREFIXES:
        found = pattern.match(line)
        if found:
            return line[found.end():], found.groupdict().get("logger") or ""
    return line, ""


def real_level(line: str, label: str = "") -> str:
    """The level the program gave a line: ``debug``, ``info``, ``warning``, ``error`` or ``critical``.

    ``label`` is the platform's, which calls everything on stderr an error. It is used only when the line says
    nothing itself, and then an unmarked line counts as an error only when it looks like one.
    """
    text = line.lstrip()[:400]
    if text.startswith("{"):
        try:
            level = json.loads(line).get("level")
        except (ValueError, AttributeError):
            level = None
        if isinstance(level, str) and level.lower() in LEVELS:
            return LEVELS[level.lower()]
    found = _LEADING_LEVEL.match(text) or _BRACKET_LEVEL.search(text[:80])
    if found:
        return LEVELS.get(found.group(1).lower(), "error")
    if text.startswith(_TRACEBACK) or _EXC_LINE.match(text.splitlines()[0] if text else ""):
        return "error"
    label = LEVELS.get(label.lower(), "info")
    return "warning" if label in ("error", "critical") else label


def _keep(match: re.Match[str], vocabulary: Vocabulary, at_start: int) -> str:
    word = match.group(0)
    if not word.isascii():
        return GAP
    if "_" in word:
        return word if all(vocabulary.knows(part) for part in word.split("_")) else GAP
    if vocabulary.knows_name(word):
        return word
    if word[1:] != word[1:].lower() and not word.isupper():  # MixedCase that the code does not define
        return GAP
    if word[0].isupper() and (match.start() > at_start or word.lower() in ALSO_NAMES):
        return GAP
    return word if vocabulary.knows(word) else GAP


def clean_text(text: str, vocabulary: Vocabulary) -> str:
    """One line, at most 240 characters, with no word the code does not use and no number."""
    text = _COLOUR.sub("", unicodedata.normalize("NFKC", text[:_MAX_READ]))
    text = _SPACE.sub(" ", "".join(c if c.isprintable() else " " for c in text)).strip()
    text = _QUOTED.sub(GAP, text)
    for pattern in _PATTERNS:
        text = pattern.sub(GAP, text)
    first = _TOKEN.search(text)
    text = _TOKEN.sub(lambda m: _keep(m, vocabulary, first.start() if first else 0), text)
    # A character that is neither a letter of the code's words nor plain punctuation says nothing useful.
    text = "".join(c if c.isascii() or c == GAP else GAP for c in text)
    text = _SPACE.sub(" ", _GAPS.sub(GAP, text)).strip()
    return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 1].rstrip() + GAP


def clean_path(path: str, vocabulary: Vocabulary) -> str:
    """``/api/v3/chat/shared/Xy12?k=…`` as ``/api/v3/chat/shared/{…}``: the query goes, and so does any step of
    the address that is not one of the code's own words."""
    steps = []
    for step in path.split("?", 1)[0].split("#", 1)[0].split("/")[:12]:
        if not step:
            continue
        words = re.split(r"[-_.]", step)
        known = step.isascii() and step == step.lower() and all(vocabulary.knows(w) for w in words)
        steps.append(step if known or re.fullmatch(r"v\d", step) else "{" + GAP + "}")
    return "/" + "/".join(steps)


def exception_of(text: str, vocabulary: Vocabulary) -> tuple[str, str] | None:
    """``(type, place)`` of a traceback: its last exception, and the deepest step inside AURA's own code."""
    kind = ""
    for line in reversed(text[-_MAX_READ:].splitlines()):
        found = _EXC_LINE.match(line.strip())
        if found:
            kind = found.group(1).rsplit(".", 1)[-1]
            break
    if not kind:
        return None
    if not all(vocabulary.knows(w) for w in re.findall(r"[A-Z]?[a-z]+", kind)):
        kind = "Exception"
    place = ""
    for file, function in _FILE_LINE.findall(text):
        found = re.search(r"(?:^|/)((?:aura_core|services|infrastructure|api)/[\w/]+\.py)$", file)
        if found and all(vocabulary.knows(w) for w in re.findall(r"[a-z]+", function.lower())):
            place = f"{found.group(1)} in {function}"
    return kind, place
