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

_SEPARATORS = {"&&", "||", ";", "|", "&", "\n"}
#: A part that hides another command; no pattern can promise what it runs, so it never matches an allow.
_OPAQUE = re.compile(r"\$\(|`|<\(|>\(")


def split_command(command: str) -> list[list[str]] | None:
    """The command's parts as word lists, split on ``&& || ; | &`` outside quotes.

    ``None`` when the command cannot be read (an unclosed quote, command substitution): such a command
    is never covered by an allow rule, only by the person's per-call approval."""
    if _OPAQUE.search(command):
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        return None
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token in _SEPARATORS or (token and set(token) <= set(";&|")):
            if parts[-1]:
                parts.append([])
            continue
        parts[-1].append(token)
    parts = [p for p in parts if p]
    # Wrapper words that only change how the real command runs are skipped, so the rule judges it.
    cleaned: list[list[str]] = []
    for words in parts:
        while words and (words[0] in ("env", "nohup", "time", "command", "exec", "nice")
                         or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])):
            words = words[1:]
        if words:
            cleaned.append(words)
    return cleaned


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
_READ_ONLY = {
    "ls", "pwd", "cat", "head", "tail", "wc", "grep", "rg", "file", "which", "echo", "stat", "du",
    "df", "tree", "sort", "uniq", "cut", "diff", "basename", "dirname", "realpath", "whoami", "date",
}
_READ_ONLY_GIT = {"status", "log", "diff", "show", "blame", "rev-parse", "ls-files", "describe"}
_UNSAFE_FLAGS = re.compile(r"^(-o|--output.*|--ext-diff|--textconv|--exec.*|-exec|-execdir|-delete|-ok|-fprint.*)$")


def is_read_only_command(command: str) -> bool:
    parts = split_command(command)
    if not parts:
        return False
    if re.search(r"(^|[^<>])>{1,2}|<", command.replace("2>&1", "")):
        return False  # a redirect writes (or reads from a path no rule saw)
    for words in parts:
        head = posixpath.basename(words[0])
        if any(_UNSAFE_FLAGS.match(w) for w in words[1:]):
            return False
        if head in _READ_ONLY:
            continue
        if head == "find" and not any(w in ("-exec", "-execdir", "-delete", "-ok", "-okdir") or w.startswith("-fprint")
                                      for w in words[1:]):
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
        parts = split_command(targets[0])
        if parts is None:
            return False if strict else bool(_command_matches(rule.pattern, shlex_safe_words(targets[0])))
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


def shlex_safe_words(command: str) -> list[str]:
    return command.split()


# -- suggesting and refusing patterns ---------------------------------------------------------------


def suggest_pattern(tool: str, arguments: Mapping[str, Any]) -> str | None:
    """The narrowest pattern that still covers this call, for the approval card. ``None``: no pattern
    (the rule covers the tool by name), or none can be suggested (a command that cannot be read)."""
    kind = kind_of(tool)
    targets = target_of(tool, arguments)
    if kind == "command":
        parts = split_command(targets[0]) if targets else None
        if not parts or len(parts) != 1:
            return None  # a compound command gets per-part rules, not one guessed pattern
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
