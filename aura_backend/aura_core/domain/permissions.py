"""Approve-once permission rules and modes (ADR-085, amends ADR-006 and ADR-077). Stdlib only.

A person can now answer a held call with more than "yes, this once": **allow for this chat** or
**always allow** saves a rule, and the run keeps going without asking again for calls the rule
covers. A chat also has a **permission mode** -- ``ask`` (today), ``plan`` (approve the plan once),
``edits`` (file edits run) or ``auto`` (everything but the always-asks list). The shape follows
Claude Code's permission modes and its ``Bash(npm test:*)`` rules.

What this module owns, and why it is all pure:

* :class:`PermissionRule` -- one saved rule: ``allow``, ``ask`` or ``deny``, for one *kind* of action
  (``command``, ``edit``, ``clone``, ``push``) or one tool by name, with an optional pattern.
* :func:`target_of` -- which argument of a call a rule's pattern is matched against.
* :func:`rule_matches` -- the matcher. Commands are split into their parts (quote-aware) and an
  ``allow`` rule must cover **every** part; a ``deny`` or ``ask`` rule that matches **any** part wins.
* :func:`suggest_pattern` -- the narrowest pattern that still covers the call, for the card.
* :func:`pattern_refusal` -- patterns too broad to save (``*`` for every command, ``**`` for every
  file, cloning from anywhere).
* :func:`is_read_only_command` -- commands that only read (``ls``, ``git log`` ...), allowed in every
  mode, piped into each other too.

Rules only ever come from the person's own tap (a server-issued approval card, or the Settings page):
nothing a tool returns, and nothing the model writes, can create, widen or remove one. That is the
caller's job (``api/permissions.py``, the kernel's claim path); this module just matches.
"""

from __future__ import annotations

import fnmatch
import posixpath
import re
import secrets
import shlex
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from .errors import ValidationError

__all__ = [
    "PERMISSION_MODES",
    "DEFAULT_PERMISSION_MODE",
    "EFFECTS",
    "SCOPES",
    "KINDS",
    "PermissionRule",
    "new_rule_id",
    "kind_of",
    "target_of",
    "split_command",
    "rule_matches",
    "suggest_pattern",
    "pattern_refusal",
    "is_read_only_command",
    "rule_label",
    "MAX_CHAT_RULES_FREE",
    "MAX_RULES_PER_SCOPE",
    "ALWAYS_RULE_TTL_DAYS",
    "CHAT_RULE_TTL_HOURS",
]

#: ``ask`` is today's behaviour and the default for a new chat (owner pick 2, 2026-12-21).
PERMISSION_MODES = ("ask", "plan", "edits", "auto")
DEFAULT_PERMISSION_MODE = "ask"
EFFECTS = ("allow", "ask", "deny")
SCOPES = ("chat", "always")

#: Owner picks 6 and 7: Free keeps chat rules only, ten a chat; Always rules are asked again after 90 days.
MAX_CHAT_RULES_FREE = 10
MAX_RULES_PER_SCOPE = 100
ALWAYS_RULE_TTL_DAYS = 90
CHAT_RULE_TTL_HOURS = 24

#: Action kinds a rule can name instead of one tool. A kind's pattern is matched against one argument.
KINDS: Mapping[str, tuple[str, ...]] = {
    "command": ("run_command", "start_background_command"),
    "edit": ("write_file", "edit_file", "write_files", "rename_file", "undo_file_change", "delete_file"),
    "clone": ("clone_repository",),
    "push": ("git_push",),
}
_KIND_OF_TOOL = {tool: kind for kind, tools in KINDS.items() for tool in tools}

_ID = re.compile(r"^prm_[0-9a-f]{24}$")
_NAME = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
_MAX_PATTERN = 300


def new_rule_id() -> str:
    return "prm_" + secrets.token_hex(12)


def kind_of(tool: str) -> str:
    """The kind a rule names for ``tool``: ``command``/``edit``/``clone``/``push``, else the tool's own name."""
    return _KIND_OF_TOOL.get(tool, tool)


@dataclass(frozen=True, slots=True)
class PermissionRule:
    id: str
    owner_id: str
    effect: str
    #: A kind (``command``, ``edit``, ``clone``, ``push``) or a tool's exact name.
    tool: str
    #: ``None``: every call of that kind or tool. Else a pattern over :func:`target_of`.
    pattern: str | None
    scope: str
    created_at: datetime
    #: The chat a ``chat`` rule belongs to; ``None`` for ``always``.
    session_id: str | None = None
    #: The agent an ``always`` rule belongs to (``engineer``, a custom agent id); ``None``: any of the owner's.
    agent_ref: str | None = None
    #: ``interactive`` (chats), ``scheduled`` (unattended runs, ADR-077) or ``all``.
    runs: str = "interactive"
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    #: ``card`` (an approval card), ``settings`` (the Settings page) or ``preapproval`` (moved from ADR-077).
    source: str = "card"

    def __post_init__(self) -> None:
        if not _ID.match(self.id):
            raise ValidationError("a rule id is prm_ and 24 hex characters")
        if not self.owner_id:
            raise ValidationError("a rule needs an owner")
        if self.effect not in EFFECTS:
            raise ValidationError(f"effect must be one of {', '.join(EFFECTS)}")
        if self.scope not in SCOPES:
            raise ValidationError(f"scope must be one of {', '.join(SCOPES)}")
        if not _NAME.match(self.tool):
            raise ValidationError("a rule names a kind or a tool: 1 to 120 letters, digits or _ . : -")
        if self.pattern is not None and (not self.pattern.strip() or len(self.pattern) > _MAX_PATTERN
                                         or "\x00" in self.pattern or "\n" in self.pattern):
            raise ValidationError(f"a pattern is 1 to {_MAX_PATTERN} characters on one line")
        if self.scope == "chat" and not self.session_id:
            raise ValidationError("a chat rule needs the chat it belongs to")
        if self.runs not in ("interactive", "scheduled", "all"):
            raise ValidationError("runs is interactive, scheduled or all")

    def active_at(self, now: datetime) -> bool:
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or now < self.expires_at


# -- targets ----------------------------------------------------------------------------------------


def _norm_path(value: str) -> str:
    value = value.replace("\\", "/").strip()
    norm = posixpath.normpath(value) if value else value
    return norm[2:] if norm.startswith("./") else norm


def target_of(tool: str, arguments: Mapping[str, Any]) -> list[str] | None:
    """The values a rule pattern is matched against for this call; ``None`` when the tool has none.

    A list because ``write_files`` and ``rename_file`` touch more than one path, and an allow rule must
    cover each one."""
    kind = kind_of(tool)
    args = arguments or {}
    if kind == "command":
        command = args.get("command")
        return [str(command)] if isinstance(command, str) else []
    if kind == "edit":
        paths: list[str] = []
        for key in ("path", "file_path", "source", "destination", "new_path", "old_path"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                paths.append(_norm_path(value))
        files = args.get("files")
        if isinstance(files, list):
            for item in files:
                if isinstance(item, Mapping) and isinstance(item.get("path"), str):
                    paths.append(_norm_path(item["path"]))
        return paths
    if kind == "clone":
        for key in ("url", "repo", "repository"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                return [_norm_repo(value)]
        return []
    if kind == "push":
        branch = args.get("branch")
        return [str(branch)] if isinstance(branch, str) else []
    return None


def _norm_repo(value: str) -> str:
    v = value.strip()
    v = re.sub(r"^(https?://|git@)", "", v)
    v = v.replace("github.com:", "github.com/")
    v = re.sub(r"\.git$", "", v).rstrip("/")
    if not v.startswith("github.com/") and re.match(r"^[\w.-]+/[\w.-]+$", v):
        v = "github.com/" + v
    return v


# -- commands ---------------------------------------------------------------------------------------

#: Characters that end a command. A newline ends one exactly as ``;`` does (KAN-364).
_SEPARATOR_CHARS = frozenset(";&|\n")
#: A part that hides another command; no pattern can promise what it runs, so it never matches an allow.
_OPAQUE = re.compile(r"\$\(|`|<\(|>\(")
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
#: Words that only change how the real command runs; skipped so a rule judges the command itself.
_WRAPPERS = frozenset({"env", "nohup", "time", "command", "exec", "nice"})
#: Words that start a group or a compound command: what follows them is the command, not them.
_RESERVED = frozenset({"if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done", "case", "esac",
                       "select", "function", "{", "}", "(", ")", "!", "[[", "coproc"})
_REDIRECT_HEAD = re.compile(r"^(\d*[<>]|&>)")


def _unquoted_features(command: str) -> tuple[int, bool, bool]:
    """``(separator runs outside quotes, whether the shell would change a word the lexer keeps whole,
    whether a filename glob stands outside quotes)``.

    ``shlex`` drops the quoting, so ``'$X'`` and ``$X`` come out alike. This walks the raw text once and
    reports what the lexer cannot: how many times ``; & | newline`` really separate commands (a quoted ``;``
    is a word), and whether anything outside single quotes expands or comments, which no word-by-word
    reading can follow: ``$VAR`` (it can split into a flag), ``{a,b}``, ``( )`` groups, and ``#`` where a
    word starts (the rest of the line is ignored by the shell and quoted by the lexer). A glob does not make
    a command unreadable (``npm test src/*.js`` is common), but it becomes whatever files are there, which
    can be an extra argument or a file named like a flag, so the read-only list is told about it."""
    runs = 0
    in_run = False
    single = double = escaped = False
    word_start = True
    active = globbed = False
    for ch in command:
        if escaped:
            escaped = in_run = word_start = False
        elif single:
            single = ch != "'"
        elif ch == "\\":
            escaped, in_run, word_start = True, False, False
        elif double:
            if ch == '"':
                double = False
            elif ch == "$":
                active = True
        elif ch == "'":
            single, in_run, word_start = True, False, False
        elif ch == '"':
            double, in_run, word_start = True, False, False
        elif ch in _SEPARATOR_CHARS:
            if not in_run:
                runs += 1
            in_run, word_start = True, True
        else:
            in_run = False
            if ch in " \t":
                word_start = True
                continue
            if ch in "${()" or (ch == "#" and word_start):
                active = True
            elif ch in "*?[":
                globbed = True
            word_start = False
    return runs, active, globbed


def _scan(command: str) -> tuple[list[list[str]], bool] | None:
    """The command's parts, and whether any part set a variable (``NAME=value``, also after ``env``).

    ``None`` when the command cannot be read. The variable flag is reported rather than hidden because
    ``PAGER=sh ls`` is not ``ls``: only a ``deny`` or ``ask`` rule may look past it (it can only make them
    stricter); an ``allow`` rule and the read-only list never may (KAN-364)."""
    if _OPAQUE.search(command):
        return None
    if "\r" in command:
        return None  # the shell keeps a carriage return inside the word; no split on it would be the shell's
    if "\\\n" in command:
        return None  # a line continuation: the shell joins the lines, a word-by-word reading would not
    runs, shell_active, _globbed = _unquoted_features(command)
    if shell_active:
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars="".join(sorted(_SEPARATOR_CHARS)))
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.whitespace = " \t"  # the default also eats newlines, so a second line was never seen
        tokens = list(lexer)
    except ValueError:
        return None
    if sum(1 for t in tokens if t and set(t) <= _SEPARATOR_CHARS) != runs:
        return None  # a quoted or escaped ``;`` is a word to the shell; the lexer cannot tell it from a separator
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token and set(token) <= _SEPARATOR_CHARS:
            if parts[-1]:
                parts.append([])
            continue
        parts[-1].append(token)
    cleaned: list[list[str]] = []
    assigned = False
    for words in parts:
        while words and (words[0] in _WRAPPERS or _ASSIGNMENT.match(words[0])):
            is_assignment = _ASSIGNMENT.match(words[0]) is not None
            assigned = assigned or is_assignment
            words = words[1:]
            if not is_assignment and words and words[0].startswith("-"):
                return None  # a wrapper's own option (``nice -n 5``, ``env -i``): which word is the command?
        if words and (words[0] in _RESERVED or _REDIRECT_HEAD.match(words[0])):
            return None  # a group, a keyword or a leading redirection: the command is not the first word
        if words:
            cleaned.append(words)
    return cleaned, assigned


def split_command(command: str) -> list[list[str]] | None:
    """The command's parts as word lists, split on ``&& || ; | &`` and newlines outside quotes.

    ``None`` when the command cannot be read (an unclosed quote, command substitution, a line
    continuation): such a command is never covered by an allow rule, only by the person's per-call
    approval. Leading wrappers and ``NAME=value`` words are skipped; whether any was a variable is not
    visible here, so allow decisions go through :func:`_scan`."""
    scanned = _scan(command)
    return None if scanned is None else scanned[0]


def _command_matches(pattern: str, words: list[str]) -> bool:
    """``npm test *`` covers ``npm test`` and ``npm test -- auth``; ``npm test`` covers exactly that.

    The pattern is words too: each word is an fnmatch glob against the command word in that place, and a
    trailing ``*`` (or ``:*``, Claude Code's spelling) covers any further words."""
    pat = pattern.strip()
    if pat.endswith(":*"):
        pat = pat[:-2] + " *"
    try:
        want = shlex.split(pat)
    except ValueError:
        return False
    rest = bool(want) and want[-1] == "*"
    if rest:
        want = want[:-1]
    if len(words) < len(want) or (not rest and len(words) != len(want)):
        return False
    return all(fnmatch.fnmatchcase(word, glob) for word, glob in zip(words, want))


# Read-only commands (owner design: they run without asking, piped into each other too). Kept short
# and literal: a command earns a place here only if no flag of it writes, deletes or runs another.
# Only a bare command name counts: ``./ls`` or ``/tmp/x/cat`` is whatever file sits at that path.
_READ_ONLY = {
    "ls", "pwd", "cat", "head", "tail", "wc", "grep", "which", "echo", "stat", "du", "df", "cut", "diff",
    "basename", "dirname", "realpath", "whoami",
}
_READ_ONLY_GIT = {"status", "log", "diff", "show", "blame", "rev-parse", "ls-files", "describe"}
_UNSAFE_FLAGS = re.compile(
    r"^(-o|--output.*|--ext-diff|--textconv|--exec.*|-exec|-execdir|-delete|-ok|-fls|-fprint.*)$")


@dataclass(frozen=True, slots=True)
class _FlagSpec:
    """The only flags and positionals a command may carry and still count as read-only (KAN-364).

    These commands have flags that run a program (``rg --pre``, ``sort --compress-program``), write a file
    (``sort -o``, a second ``uniq`` argument) or change the clock (``date -s``), and a flag a list does not
    name is refused, not guessed at: a refused command simply asks. A short flag that takes a value may
    carry it in the same word (``-A3``) or the next (``-A 3``); a long one as ``--glob=x`` or ``--glob x``."""

    short: str = ""
    short_value: str = ""
    long: frozenset[str] = frozenset()
    long_value: frozenset[str] = frozenset()
    max_positional: int | None = None
    #: When set, a positional argument must match it (``date`` takes only a ``+FORMAT``).
    positional: re.Pattern[str] | None = None

    def accepts(self, args: list[str]) -> bool:
        positionals = 0
        only_positionals = False
        i = 0
        while i < len(args):
            word = args[i]
            i += 1
            if only_positionals or word == "-" or not word.startswith("-"):
                if self.positional is not None and not self.positional.match(word):
                    return False
                positionals += 1
                continue
            if word == "--":
                only_positionals = True
                continue
            if word.startswith("--"):
                name, equals, _value = word.partition("=")
                if name in self.long and not equals:
                    continue
                if name in self.long_value:
                    if not equals:
                        if i >= len(args):
                            return False
                        i += 1
                    continue
                return False
            for position, flag in enumerate(word[1:], start=1):
                if flag in self.short:
                    continue
                if flag in self.short_value:
                    if position == len(word) - 1:
                        if i >= len(args):
                            return False
                        i += 1
                    break
                return False
        return self.max_positional is None or positionals <= self.max_positional


_SAFE_FLAGS: Mapping[str, _FlagSpec] = {
    "rg": _FlagSpec(
        short="nilcwvFsSHIhNLuUaq", short_value="eABCmgtTMd",
        long=frozenset(f"--{n}" for n in (
            "files", "hidden", "no-ignore", "ignore-case", "smart-case", "case-sensitive", "count",
            "files-with-matches", "files-without-match", "line-number", "no-line-number", "word-regexp",
            "fixed-strings", "invert-match", "heading", "no-heading", "with-filename", "no-filename", "column",
            "follow", "text", "multiline", "no-messages")),
        long_value=frozenset(f"--{n}" for n in (
            "glob", "iglob", "type", "type-not", "max-count", "max-depth", "regexp", "after-context",
            "before-context", "context", "max-columns")),
    ),
    "sort": _FlagSpec(
        short="bcCdfghiMmnRrsuVz", short_value="kt",
        long=frozenset(f"--{n}" for n in (
            "reverse", "numeric-sort", "unique", "ignore-case", "human-numeric-sort", "version-sort",
            "ignore-leading-blanks", "dictionary-order", "general-numeric-sort", "month-sort", "stable",
            "check", "merge", "zero-terminated", "ignore-nonprinting")),
        long_value=frozenset({"--key", "--field-separator"}),
    ),
    # One positional at most: the second names the file ``uniq`` writes.
    "uniq": _FlagSpec(
        short="cdDiu", short_value="fsw",
        long=frozenset({"--count", "--repeated", "--unique", "--ignore-case"}),
        long_value=frozenset({"--skip-fields", "--skip-chars", "--check-chars"}),
        max_positional=1,
    ),
    # No operand but a ``+FORMAT``: a bare ``date 0101...`` sets the clock.
    "date": _FlagSpec(short="uR", short_value="d", long=frozenset({"--utc", "--universal"}),
                      long_value=frozenset({"--date"}), max_positional=1, positional=re.compile(r"^\+")),
}


def is_read_only_command(command: str) -> bool:
    scanned = _scan(command)
    if scanned is None:
        return False
    parts, assigned = scanned
    if not parts or assigned:
        return False  # ``PAGER=sh ls`` is not ``ls``: a variable changes what the command runs
    if re.search(r"(^|[^<>])>{1,2}|<", command.replace("2>&1", "")):
        return False  # a redirect writes (or reads from a path no rule saw)
    globbed = _unquoted_features(command)[2]
    for words in parts:
        head = words[0]
        if "/" in head:
            return False  # a path, not a command name: any executable can sit there
        if globbed and (head in _SAFE_FLAGS or head in ("find", "git")):
            return False  # ``uniq *`` may be two files, and the second is written; ``sort *`` may be a flag
        if any(_UNSAFE_FLAGS.match(w) for w in words[1:]):
            return False
        spec = _SAFE_FLAGS.get(head)
        if spec is not None:
            if spec.accepts(words[1:]):
                continue
            return False
        if head in _READ_ONLY:
            continue
        if head == "find" and not any(w in ("-exec", "-execdir", "-delete", "-ok", "-okdir", "-fls")
                                      or w.startswith("-fprint") for w in words[1:]):
            continue
        if head == "git" and len(words) > 1 and words[1] in _READ_ONLY_GIT:
            continue
        if head == "git" and len(words) > 1 and words[1] in ("branch", "remote", "tag") and \
                all(w.startswith("-") and w in ("-a", "-r", "-v", "-vv", "--list", "-l") for w in words[2:]):
            continue
        if words[-1] == "--version" and len(words) == 2:
            continue
        return False
    return True


# -- matching ---------------------------------------------------------------------------------------


def _glob(pattern: str, value: str) -> bool:
    """fnmatch where ``**`` crosses folders and ``*`` does not (``src/*`` is one level, ``src/**`` all)."""
    regex = ""
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**", i):
            regex += ".*"
            i += 2
            if i < len(pattern) and pattern[i] == "/":
                i += 1
                regex = regex[:-2] + "(?:.*/)?"
            continue
        if c == "*":
            regex += "[^/]*"
        elif c == "?":
            regex += "[^/]"
        else:
            regex += re.escape(c)
        i += 1
    return re.fullmatch(regex, value) is not None


def rule_matches(rule: PermissionRule, tool: str, arguments: Mapping[str, Any]) -> bool:
    """Whether ``rule`` applies to this call. An ``allow`` rule must cover every part and every path; a
    ``deny`` or ``ask`` rule applies when it covers any one of them (the stricter reading each way)."""
    if rule.tool not in (tool, kind_of(tool)):
        return False
    if rule.pattern is None:
        return True
    targets = target_of(tool, arguments)
    if targets is None:
        return False  # a pattern on a tool without a target never matches (refused when saved anyway)
    if not targets:
        return False
    kind = kind_of(tool)
    strict = rule.effect == "allow"
    if kind == "command":
        scanned = _scan(targets[0])
        if scanned is None:
            # Unreadable: an allow never covers it. A deny or ask looks inside as best it can, so what it
            # names is not hidden behind ``$( )``, a backtick or a stray quote (KAN-364).
            return False if strict else _crude_match(rule.pattern, targets[0])
        parts, assigned = scanned
        if strict and (assigned or not parts):
            return False  # a variable changes what the command runs; no pattern promised that
        hits = [_command_matches(rule.pattern, words) for words in parts]
        return all(hits) if strict else any(hits)
    if kind == "clone":
        pat = _norm_repo(rule.pattern)
        hits = [_glob(pat, t) for t in targets]
    elif kind == "push":
        hits = [fnmatch.fnmatchcase(t, rule.pattern) for t in targets]
    else:
        pat = _norm_path(rule.pattern)
        hits = [(not t.startswith("../") and not t.startswith("/") and _glob(pat, t)) if strict else _glob(pat, t)
                for t in targets]
    return all(hits) if strict else any(hits)


#: Where a command that cannot be read properly still changes command: a substitution, a group, a separator.
_CRUDE_BREAKS = re.compile(r"\$\(|<\(|>\(|[`(){};&|\n\r]")


def _crude_match(pattern: str, command: str) -> bool:
    """Whether ``pattern`` names any command hiding in text :func:`split_command` could not read.

    Cuts the text at every place a command can start, drops quote and backslash characters (the shell
    does, so ``r""m`` is ``rm``) and tries the pattern on each piece. Only ever used to widen a ``deny`` or
    ``ask`` rule, so a miss falls back to the person's per-call approval, never to a run."""
    for piece in _CRUDE_BREAKS.split(command):
        words = [w for w in (word.replace("'", "").replace('"', "").replace("\\", "") for word in piece.split()) if w]
        wrapped = False
        while words and (words[0] in _WRAPPERS or words[0] in _RESERVED or _ASSIGNMENT.match(words[0])
                         or _REDIRECT_HEAD.match(words[0])
                         or (wrapped and (words[0].startswith("-") or words[0].isdigit()))):
            wrapped = words[0] in _WRAPPERS or (wrapped and not _REDIRECT_HEAD.match(words[0]))
            words = words[1:]
        if words and _command_matches(pattern, words):
            return True
    return False


# -- suggesting and refusing patterns ---------------------------------------------------------------


def suggest_pattern(tool: str, arguments: Mapping[str, Any]) -> str | None:
    """The narrowest pattern that still covers this call, for the approval card. ``None``: no pattern
    (the rule covers the tool by name), or none can be suggested (a command that cannot be read)."""
    kind = kind_of(tool)
    targets = target_of(tool, arguments)
    if kind == "command":
        scanned = _scan(targets[0]) if targets else None
        if scanned is None or scanned[1] or len(scanned[0]) != 1:
            # A compound command gets per-part rules, not one guessed pattern; and no allow rule ever
            # covers a command that sets variables, so none is offered for it.
            return None
        parts = scanned[0]
        words = parts[0]
        keep = [words[0]]
        if len(words) > 1 and not words[1].startswith("-") and "/" not in words[1] and "." not in words[1]:
            keep.append(words[1])
        return " ".join(shlex.quote(w) for w in keep) + " *"
    if kind == "edit":
        if not targets:
            return None
        dirs = {posixpath.dirname(t) for t in targets}
        common = posixpath.commonpath(list(dirs)) if all(dirs) and len(dirs) else ""
        return (common + "/**") if common and common not in (".", "/") else None
    if kind == "clone":
        if not targets:
            return None
        owner = "/".join(targets[0].split("/")[:2])
        return owner + "/*" if owner.count("/") == 1 else None
    if kind == "push":
        return targets[0] if targets else None
    return None


def pattern_refusal(tool: str, pattern: str | None, effect: str) -> str | None:
    """Why this pattern may not be saved, or ``None``. Only ``allow`` rules are narrowed: a broad deny or
    ask only ever asks more."""
    if effect != "allow" or pattern is None:
        if pattern is not None and target_of(tool, {}) is None and kind_of(tool) not in KINDS:
            return "this tool takes no pattern; leave it empty to cover the tool"
        return None
    kind = kind_of(tool)
    if kind not in KINDS:
        return "this tool takes no pattern; leave it empty to cover the tool"
    bare = pattern.strip()
    if kind == "command":
        try:
            words = shlex.split(bare.replace(":*", " *"))
        except ValueError:
            return "the pattern has an unclosed quote"
        if not words or all(w in ("*", "**") for w in words) or any(ch in words[0] for ch in "*?["):
            return "a command rule must start with the command's own name, like npm test *"
        if any(sep in bare for sep in ("&&", "||", ";", "|", "`", "$(")):
            return "a command rule covers one command; save one rule per command"
        return None
    if kind == "edit":
        norm = _norm_path(bare)
        if norm in ("*", "**", "**/*", ".", "") or norm.startswith("/") or norm.startswith("../") or norm.startswith("~"):
            return "an edit rule must name a folder inside the workspace, like src/**"
        return None
    if kind == "clone":
        norm = _norm_repo(bare)
        if norm in ("*", "**", "github.com/*", "github.com/**") or not norm.startswith("github.com/"):
            return "a clone rule must name an owner, like github.com/your-org/*"
        return None
    if kind == "push":
        if bare in ("*", "**") or bare in ("main", "master"):
            return "pushing to every branch, or to main, cannot be allowed by a rule"
        return None
    return None


def rule_label(tool: str, pattern: str | None) -> str:
    """How a rule reads on the card and the Settings page: ``Command(npm test *)``, ``Create task``."""
    names = {"command": "Command", "edit": "Edit", "clone": "Clone", "push": "Push"}
    head = names.get(tool) or tool.replace("_", " ").capitalize()
    return f"{head}({pattern})" if pattern else head
