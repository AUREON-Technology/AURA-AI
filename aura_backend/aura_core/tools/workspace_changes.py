"""Reading and undoing a cloud workspace's changes with git (ADR-072 decision 5, WP-08).

Everything here runs through the sandbox runner's ``run`` -- plain ``git`` and ``sh`` in the
workspace, exactly like the git tools -- so it behaves the same on the Docker runner, the Railway
runner and the in-memory one the tests use. Nothing here opens a workspace, authenticates anyone or
knows about HTTP: the route (``api/cloud_session_files.py``) and the Undo tool
(``tools/coding.py::undo_file_change``) own those.

**What "changed by the session" means.** Three commits matter, found by one script:

* ``root`` -- where the session's branch left the repository's default branch (the merge base with
  ``origin/HEAD``, else ``origin/main`` / ``origin/master``). Everything that differs from it, in the
  working tree, in the index or in commits, is the session's work; untracked files are too.
* ``upstream`` -- the branch's tracking ref. ``git_push`` records a push there (``update-ref
  refs/remotes/origin/<branch>`` and ``--set-upstream-to``), so it is the push this module can see.
* ``boundary`` -- where Undo restores to: ``upstream`` when the branch has been pushed, else ``root``.
  **The push is the boundary** (ADR-014): a change the remote already has is listed as ``pushed`` and
  Undo refuses it, and a file edited again after a push is restored to what was pushed, never past it.

No remote at all (a repository started in the workspace): ``root`` is ``HEAD`` and there is no
upstream, so the list is what is uncommitted and Undo restores to ``HEAD``. No commit at all: every file
is an addition and Undo removes it.

**Containment.** The path a caller names is only ever looked up among the paths git reported, never
joined onto a directory and opened on trust. Every git call uses ``--literal-pathspecs`` (a path is a
path, not a glob or ``:(magic)``), puts the path after ``--``, and passes it as argv, never spliced into
a script. Reads refuse a symbolic link and anything whose real path leaves the checkout. Deleting goes
through the runner's own ``delete_file``, which resolves the parent, never follows the final
component, and refuses ``.git``.
"""

from __future__ import annotations

import base64
import binascii
import difflib
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..domain.errors import NotFoundError, ToolExecutionError, ValidationError
from ..domain.workspace_changes import (
    MAX_CONTENT_BYTES, MAX_DIFF_CHARS, MAX_FILES, PUSHED, ChangedFile, is_secret_workspace_path,
    looks_binary, normalize_changed_path,
)

__all__ = [
    "ChangeSet", "FileView", "locate_checkout", "list_changes", "view_file", "undo_file", "UndoRefused",
    "read_diffs",
]

_TIMEOUT_S = 30.0
#: Bytes of one git listing. Five listings share one command's stdout, which the Docker runner caps at
#: 200,000 bytes *keeping the end* -- over that the refs line at the start would be the part lost -- so
#: the five stay well under it.
_SECTION_CAP = 30_000
#: What the runners append to stderr when they cut stdout (Docker: "[aura] stdout truncated ...").
_RUNNER_CUT = "truncated"

_G = 'g() { git -c core.fsmonitor=false -c core.quotepath=off --no-pager --literal-pathspecs "$@"; }'

#: One round trip for everything the list needs. Output is NUL framed (``NAME\0 record\0 record\0 \0``)
#: because a path can hold any byte but NUL; an empty token ends a section.
_CHANGES = _G + r"""
cd "$1" || exit 2
E=$(git hash-object -t tree /dev/null)
H=$(git rev-parse --verify --quiet 'HEAD^{commit}' 2>/dev/null)
U=$(git rev-parse --verify --quiet '@{upstream}' 2>/dev/null)
D=""
for r in refs/remotes/origin/HEAD refs/remotes/origin/main refs/remotes/origin/master; do
  c=$(git rev-parse --verify --quiet "$r^{commit}" 2>/dev/null) && { D=$c; break; }
done
R=""
if [ -n "$H" ] && [ -n "$D" ]; then R=$(git merge-base "$H" "$D" 2>/dev/null); fi
[ -n "$R" ] || R=$H
BASE=${R:-$E}
BOUND=${U:-$BASE}
CAP=$(($2 + 1))
printf 'refs\0head=%s\0upstream=%s\0root=%s\0base=%s\0bound=%s\0\0' "$H" "$U" "$R" "$BASE" "$BOUND"
printf 'raw\0'; g diff --raw -z --no-renames --no-abbrev "$BASE" -- | head -c "$CAP"; printf '\0'
printf 'num\0'; g diff --numstat -z --no-renames "$BASE" -- | head -c "$CAP"; printf '\0'
printf 'head\0'; [ -n "$H" ] && g diff --name-only -z --no-renames "$H" -- | head -c "$CAP"; printf '\0'
printf 'up\0'; [ -n "$U" ] && g diff --name-only -z --no-renames "$U" -- | head -c "$CAP"; printf '\0'
printf 'new\0'; g ls-files --others --exclude-standard -z | head -c "$CAP"; printf '\0'
"""

#: Kind and line count of the untracked files, one record of three tokens each.
_UNTRACKED = r"""
cd "$1" || exit 2
shift
for f in "$@"; do
  if [ -L "$f" ]; then k=l; n=0
  elif [ -f "$f" ]; then
    n=$(grep -c '' -- "$f" 2>/dev/null); [ -n "$n" ] || n=0
    if [ -s "$f" ] && ! grep -Iq '' -- "$f" 2>/dev/null; then k=b; else k=f; fi
  else k=o; n=0; fi
  printf '%s\0%s\0%s\0' "$f" "$k" "$n"
done
"""

#: What the working-tree entry is and whether the boundary has the file. Prints two words.
_KIND = _G + r"""
cd "$1" || exit 2
f=$2
if [ -L "$f" ]; then k=symlink; elif [ -f "$f" ]; then k=file; elif [ -e "$f" ]; then k=other; else k=missing; fi
if g cat-file -e "$3:$f" 2>/dev/null; then o=old; else o=none; fi
printf '%s %s' "$k" "$o"
"""

#: Both file reads print base64 on ONE line: the Docker runner keeps only the last 5,000 *lines* of a
#: command's output as well as the last 200,000 bytes, so a many-line file read as text would come back
#: cut. One line of 4/3 the bytes is under both limits for ``MAX_CONTENT_BYTES``, and is binary-safe.
#: The working-tree file's first ``$3`` bytes, refused when it is a link or its real path leaves the
#: checkout (belt and braces: git never lists a path under a symlinked directory).
_READ_NEW = r"""
cd "$1" || exit 2
f=$2
[ -L "$f" ] && exit 3
[ -f "$f" ] || exit 4
top=$(realpath -- . 2>/dev/null) || exit 5
real=$(realpath -- "$f" 2>/dev/null) || exit 5
case "$real" in "$top"/*) ;; *) exit 3 ;; esac
head -c "$3" -- "$f" | base64 -w0
"""

_READ_OLD = _G + r"""
cd "$1" || exit 2
g show "$3:$2" | head -c "$4" | base64 -w0
"""


def _fail(message: str, **details: Any) -> ToolExecutionError:
    return ToolExecutionError(message, tool="workspace_changes", details=details or None)


class UndoRefused(ToolExecutionError):
    """Undo cannot be done, and why, as a stable ``code`` the client explains in words."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message, tool="undo_file_change", details={"code": code, **details}, retryable=False)
        self.code = code


@dataclass(frozen=True, slots=True)
class ChangeSet:
    """The session's changed files plus the facts the answer needs."""

    checkout: str
    files: tuple[ChangedFile, ...]
    head: str
    upstream: str
    root: str
    base: str
    boundary: str
    #: The checkout's refs, so a later call can compare without asking again.
    truncated: bool = False
    #: Files beyond ``MAX_FILES`` that were counted and not listed.
    omitted: int = 0
    pushed: bool = False

    def find(self, path: str) -> ChangedFile | None:
        for f in self.files:
            if f.path == path:
                return f
        return None


@dataclass(frozen=True, slots=True)
class FileView:
    path: str
    status: str
    state: str
    added: int | None
    removed: int | None
    diff: str | None
    content: str | None
    #: The diff or the content was cut at its cap.
    truncated: bool = False
    #: Why there is no ``content``/``diff``: ``binary`` | ``symlink`` | ``too_large`` | ``deleted`` | ``other``.
    withheld: str | None = None
    secret: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


# -- running things --------------------------------------------------------------------------


async def _sh(runner: Any, handle: Any, script: str, *args: str, timeout_s: float = _TIMEOUT_S) -> Any:
    return await runner.run(handle, ["sh", "-c", script, "aura-changes", *args], timeout_s=timeout_s)


def _sections(stdout: str, cap: int = _SECTION_CAP) -> tuple[dict[str, list[str]], bool]:
    """``(name -> records, truncated)`` from the NUL framing. ``truncated`` when a section had no end or
    held more than ``cap`` bytes (the script reads ``cap + 1`` so an over-long listing shows itself, and
    its last record, which may be half a path, is dropped)."""
    tokens = stdout.split("\0")
    out: dict[str, list[str]] = {}
    i, cut = 0, False
    while i < len(tokens):
        name = tokens[i]
        i += 1
        if not name:
            continue
        records: list[str] = []
        ended = False
        while i < len(tokens):
            token = tokens[i]
            i += 1
            if token == "":
                ended = True
                break
            records.append(token)
        if not ended or sum(len(r.encode("utf-8", "replace")) + 1 for r in records) > cap:
            cut = True
            if records:
                records.pop()  # the last record may be half a path
        out[name] = records
    return out, cut


_STATUS = {"M": "modified", "T": "modified", "A": "added", "D": "deleted", "U": "modified", "X": "modified"}


def _raw(records: Sequence[str]) -> list[tuple[str, str, bool]]:
    """``(path, status, is_symlink)`` from ``--raw -z`` pairs ``:old new sha sha S`` / ``path``."""
    out = []
    for meta, path in zip(records[0::2], records[1::2]):
        if not meta.startswith(":"):
            continue
        fields = meta[1:].split(" ")
        if len(fields) < 5:
            continue
        old_mode, new_mode, letter = fields[0], fields[1], fields[4][:1]
        out.append((path, _STATUS.get(letter, "modified"), "120000" in (old_mode, new_mode)))
    return out


def _numstat(records: Sequence[str]) -> dict[str, tuple[int | None, int | None]]:
    out: dict[str, tuple[int | None, int | None]] = {}
    for record in records:
        parts = record.split("\t", 2)
        if len(parts) != 3:
            continue
        a, r, path = parts
        out[path] = (int(a), int(r)) if a.isdigit() and r.isdigit() else (None, None)
    return out


# -- finding the checkout --------------------------------------------------------------------

_SCAN = r"""
[ -e .git ] && printf '.\0'
for g in */.git */*/.git; do [ -e "$g" ] && printf '%s\0' "${g%/.git}"; done 2>/dev/null; true
"""


async def locate_checkout(runner: Any, handle: Any, repo: str) -> str:
    """The directory (relative to the workspace root) holding ``repo``'s checkout.

    The root when it is a repository; else the one directory named for the repository; else the only
    repository there is. Several and no way to tell is an error: guessing would show one repository's
    files under another's name."""
    result = await _sh(runner, handle, _SCAN)
    found = [p for p in result.stdout.split("\0") if p and not p.startswith("-") and ".." not in p.split("/")]
    if "." in found:
        return "."
    candidates = found
    name = repo.rsplit("/", 1)[-1].lower()
    named = [p for p in candidates if p.rsplit("/", 1)[-1].lower() == name]
    if len(named) == 1:
        return named[0]
    if len(candidates) == 1:
        return candidates[0]
    raise NotFoundError(
        "no checkout of this repository in the workspace yet" if not candidates
        else "the workspace holds several repositories and none is named for this one",
        details={"reason": "no_checkout" if not candidates else "ambiguous_checkout"},
    )


# -- list ------------------------------------------------------------------------------------


async def list_changes(runner: Any, handle: Any, checkout: str) -> ChangeSet:
    """Every file the session changed in ``checkout``, secret ones included (marked, never shown)."""
    result = await _sh(runner, handle, _CHANGES, checkout, str(_SECTION_CAP))
    if result.exit_code != 0 and not result.stdout:
        raise _fail("could not read the workspace's changes", detail=result.stderr.strip()[:300])
    sections, cut = _sections(result.stdout)
    if _RUNNER_CUT in (result.stderr or ""):
        cut = True  # the runner itself cut the output: say so rather than show a list that may be short
    refs = dict(r.split("=", 1) for r in sections.get("refs", []) if "=" in r)
    head, upstream, root = refs.get("head", ""), refs.get("upstream", ""), refs.get("root", "")
    base, bound = refs.get("base", ""), refs.get("bound", "")
    if not base:
        raise _fail("this directory is not a git checkout", reason="not_a_checkout")

    uncommitted = set(sections.get("head", ()))
    differs_from_upstream = set(sections.get("up", ()))
    counts = _numstat(sections.get("num", ()))
    items: dict[str, dict[str, Any]] = {}
    for path, status, link in _raw(sections.get("raw", ())):
        items[path] = {"status": status, "symlink": link, "tracked": True}
    untracked = [p for p in sections.get("new", ()) if p not in items]
    # In a repository with no commit the index holds the "added" files; git lists them under raw
    # already (diff against the empty tree), so only genuinely untracked ones are added here.
    meta: dict[str, tuple[str, int]] = {}
    for i in range(0, len(untracked), 100):
        part = untracked[i:i + 100]
        probe = await _sh(runner, handle, _UNTRACKED, checkout, *part)
        tokens = probe.stdout.split("\0")
        for p, k, n in zip(tokens[0::3], tokens[1::3], tokens[2::3]):
            if p:
                meta[p] = (k, int(n) if n.isdigit() else 0)
    for p in untracked:
        kind, lines = meta.get(p, ("f", 0))
        items[p] = {"status": "added", "symlink": kind == "l", "binary": kind == "b", "tracked": False,
                    "count": (None, None) if kind in ("b", "l") else (lines, 0)}

    have_upstream = bool(upstream)
    files: list[ChangedFile] = []
    for path in sorted(items):
        it = items[path]
        if it["tracked"]:
            added, removed = counts.get(path, (None, None))
            binary = (added is None and removed is None and path in counts)
            if it["symlink"]:
                added = removed = None
        else:
            added, removed = it["count"]
            binary = it.get("binary", False)
        if it["tracked"] and have_upstream and path not in differs_from_upstream:
            state = PUSHED
        elif it["tracked"] and path not in uncommitted:
            state = "committed"
        else:
            state = "uncommitted"
        files.append(ChangedFile(
            path=path, status=it["status"], added=added, removed=removed, state=state,
            secret=is_secret_workspace_path(path), binary=binary, symlink=bool(it["symlink"]),
        ))
    omitted = max(0, len(files) - MAX_FILES)
    return ChangeSet(
        checkout=checkout, files=tuple(files[:MAX_FILES]), head=head, upstream=upstream, root=root, base=base,
        boundary=bound, truncated=cut or omitted > 0, omitted=omitted, pushed=have_upstream,
    )


# -- one file --------------------------------------------------------------------------------


def _count(old: str, new: str) -> tuple[int, int]:
    added = removed = 0
    for line in difflib.ndiff(old.splitlines(), new.splitlines()):
        if line.startswith("+ "):
            added += 1
        elif line.startswith("- "):
            removed += 1
    return added, removed


def _unified(path: str, old: str, new: str, status: str) -> tuple[str, bool]:
    a = "/dev/null" if status == "added" else f"a/{path}"
    b = "/dev/null" if status == "deleted" else f"b/{path}"
    text = "".join(difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=a, tofile=b))
    if len(text) > MAX_DIFF_CHARS:
        return text[:MAX_DIFF_CHARS], True
    return text, False


def _decode(stdout: str) -> bytes | None:
    """The bytes of a base64 read, or ``None`` when it is not valid base64 (a cut or garbled output)."""
    try:
        return base64.b64decode("".join(stdout.split()), validate=True)
    except (binascii.Error, ValueError):
        return None


async def view_file(runner: Any, handle: Any, changes: ChangeSet, path: str) -> FileView:
    """One changed file's diff and content. ``NotFoundError`` unless git listed the file as changed;
    a secret file returns no body (the route turns that into 403 before it gets here)."""
    clean = normalize_changed_path(path)
    entry = changes.find(clean)
    if entry is None:
        raise NotFoundError("this file was not changed in the session", details={"path": clean})
    if entry.secret:
        return FileView(clean, entry.status, entry.state, entry.added, entry.removed, None, None,
                        withheld="secret", secret=True)
    if entry.symlink:
        return FileView(clean, entry.status, entry.state, None, None, None, None, withheld="symlink")
    probe = await _sh(runner, handle, _KIND, changes.checkout, clean, changes.base)
    kind, _, old_state = probe.stdout.strip().partition(" ")
    new_bytes = old_bytes = b""
    new_cut = False
    if kind == "file":
        got = await _sh(runner, handle, _READ_NEW, changes.checkout, clean, str(MAX_CONTENT_BYTES + 1))
        decoded = _decode(got.stdout) if got.exit_code == 0 else None
        if decoded is None:
            if _RUNNER_CUT in (got.stderr or ""):
                new_cut = True
            else:
                raise _fail(f"could not read {clean}", reason="unreadable")
        else:
            new_bytes = decoded
            new_cut = len(decoded) > MAX_CONTENT_BYTES or _RUNNER_CUT in (got.stderr or "")
    elif kind in ("symlink", "other"):
        return FileView(clean, entry.status, entry.state, None, None, None, None, withheld=kind)
    if old_state == "old":
        got = await _sh(runner, handle, _READ_OLD, changes.checkout, clean, changes.base, str(MAX_CONTENT_BYTES + 1))
        decoded = _decode(got.stdout) if got.exit_code == 0 else None
        if decoded is None or len(decoded) > MAX_CONTENT_BYTES or _RUNNER_CUT in (got.stderr or ""):
            return FileView(clean, entry.status, entry.state, entry.added, entry.removed, None, None,
                            withheld="too_large", truncated=True)
        old_bytes = decoded
    if looks_binary(new_bytes) or looks_binary(old_bytes):
        return FileView(clean, entry.status, entry.state, None, None, None, None, withheld="binary")
    if new_cut:
        # Too big for a body; a diff of a cut file would lie about the tail.
        return FileView(clean, entry.status, entry.state, entry.added, entry.removed, None, None,
                        withheld="too_large", truncated=True)
    new_text, old_text = new_bytes.decode("utf-8", "replace"), old_bytes.decode("utf-8", "replace")
    diff, diff_cut = _unified(clean, old_text, new_text, entry.status)
    added, removed = _count(old_text, new_text)
    return FileView(
        path=clean, status=entry.status, state=entry.state, added=added, removed=removed, diff=diff,
        content=None if kind == "missing" else new_text, truncated=diff_cut,
        withheld="deleted" if kind == "missing" else None,
    )


#: Many files' diffs in one round trip: ``path\0diff\0`` each. git prints no NUL in a diff: a file that
#: holds one is "binary" to it.
_DIFFS = _G + r"""
cd "$1" || exit 2
base=$2; cap=$3
shift 3
for f in "$@"; do
  printf '%s\0' "$f"
  if g ls-files --error-unmatch -- "$f" >/dev/null 2>&1 || g cat-file -e "$base:$f" 2>/dev/null; then
    g diff --no-color --no-ext-diff --no-textconv --no-renames "$base" -- "$f" | head -c "$cap"
  elif [ -f "$f" ] && [ ! -L "$f" ]; then
    git --no-pager diff --no-color --no-ext-diff --no-textconv --no-index -- /dev/null "$f" | head -c "$cap"
  fi
  printf '\0'
done
"""


async def read_diffs(
    runner: Any, handle: Any, changes: ChangeSet, *, max_chars: int,
) -> dict[str, tuple[str | None, str | None]]:
    """``path -> (diff, withheld)`` for every listed file that may be shown. Never asks for a secret file."""
    wanted = [f for f in changes.files if not f.secret and not f.symlink and not f.binary]
    out: dict[str, tuple[str | None, str | None]] = {
        f.path: (None, "symlink" if f.symlink else "binary") for f in changes.files if f.symlink or f.binary}
    for i in range(0, len(wanted), 40):
        part = [f.path for f in wanted[i:i + 40]]
        got = await _sh(runner, handle, _DIFFS, changes.checkout, changes.base, str(max_chars * 4 + 1), *part)
        tokens = got.stdout.split("\0")
        if _RUNNER_CUT in (got.stderr or ""):
            continue  # which part was cut is not known: the files stay listed without a diff
        for path, text in zip(tokens[0::2], tokens[1::2]):
            path = path.lstrip("\n")
            if path not in part:
                continue
            start = 0 if text.startswith("--- ") else text.find("\n--- ") + 1
            if len(text) > max_chars:
                out[path] = (None, "too_large")
            elif start or text.startswith("--- "):
                out[path] = (text[start:], None)
            else:
                out[path] = ("", "binary" if "Binary files" in text else None)
    return out


# -- undo ------------------------------------------------------------------------------------


async def undo_file(runner: Any, handle: Any, checkout: str, path: str) -> dict[str, Any]:
    """Put one changed file back to the boundary. Raises :class:`UndoRefused` with a code:

    ``not_changed`` (git does not list it, so the session did not change it, or it is already back),
    ``already_pushed`` (the remote has the change), ``secret_file`` (the old content is a secret's),
    ``checkout_failed``/``not_undone`` (git said no, or the file is still changed afterwards).
    Returns ``{"path", "action", "status_before"}`` on success."""
    clean = normalize_changed_path(path)
    if is_secret_workspace_path(clean):
        raise UndoRefused("secret_file", "this file is not shown and is not undone here", path=clean)
    changes = await list_changes(runner, handle, checkout)
    entry = changes.find(clean)
    if entry is None:
        raise UndoRefused("not_changed", "the session did not change this file (or it is already back)", path=clean)
    if entry.state == PUSHED:
        raise UndoRefused(
            "already_pushed", "this change was pushed; the push is the boundary and Undo does not cross it", path=clean)
    probe = await _sh(runner, handle, _KIND, checkout, clean, changes.boundary)
    _kind, _, at_boundary = probe.stdout.strip().partition(" ")
    where = [] if checkout == "." else [checkout + "/"]
    full = (where[0] if where else "") + clean
    git = ["git", "-C", checkout, "-c", "core.fsmonitor=false", "--literal-pathspecs"]
    if at_boundary == "old":
        done = await runner.run(handle, [*git, "checkout", changes.boundary, "--", clean], timeout_s=_TIMEOUT_S)
        if done.exit_code != 0:
            raise UndoRefused("checkout_failed", "git could not restore the file", path=clean,
                              detail=(done.stderr or "").strip()[:200])
        action = "restored"
    else:
        await runner.run(handle, [*git, "rm", "--cached", "-q", "--ignore-unmatch", "--", clean], timeout_s=_TIMEOUT_S)
        try:
            await runner.delete_file(handle, full)
        except Exception as exc:  # the file may simply not be there (an added file the person deleted)
            gone = await _sh(runner, handle, 'cd "$1" || exit 2; [ -e "$2" ] || [ -L "$2" ] && echo present || echo gone',
                             checkout, clean)
            if gone.stdout.strip() != "gone":
                raise UndoRefused("not_undone", "the file could not be removed", path=clean) from exc
        action = "removed"
    after = await list_changes(runner, handle, checkout)
    still = after.find(clean)
    if still is not None and still.state != PUSHED:
        raise UndoRefused("not_undone", "the file still differs after Undo", path=clean)
    return {"path": clean, "action": action, "status_before": entry.status, "state_before": entry.state}
