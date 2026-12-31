"""Parts of a coding task that several agents work on at the same time (ADR-090).

The agent that answers the person is also the manager. When a task holds pieces that do not need each
other, its plan gives each piece to a helper agent as a ``delegate`` step: a job, the files that helper
may write, and how hard the piece is. This module is what those steps mean, before anything runs:

* :class:`PartSpec` -- one step's arguments, checked;
* :func:`arrange` -- which steps may overlap in time. Two agents never hold one file at the same moment,
  and the main agent's own steps never run beside a helper: a command that reads a half-written tree
  tells nobody anything;
* :class:`PartModels` -- which models may take a piece of a given difficulty. The manager rates, a table
  the operator wrote chooses, so a model cannot hand work to an expensive one by itself.

Stdlib only, no I/O: planning, execution and the kernel all use it.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Sequence

from .errors import ExecutionError, PlanningError
from .identifiers import StepId

__all__ = [
    "MAX_PARTS", "MAX_PARTS_AT_ONCE", "PART_OWN_TOOLS", "PART_READ_TOOLS",
    "PART_WRITE_TOOLS", "Alone", "Difficulty", "PartFailed", "PartModels", "PartSpec",
    "arrange", "can_overlap", "clean_path", "may_write", "written_paths",
]

#: Parts one task may hold in total, and helpers that work at the same moment.
MAX_PARTS = 6
MAX_PARTS_AT_ONCE = 3
MAX_PART_FILES = 24
_MAX_JOB_CHARS = 4_000
_MAX_WHY_CHARS = 200

#: The only tools that change something a helper may ever hold. Each names every path it writes in its
#: arguments, which is what makes "only its own files" something a check can enforce.
PART_WRITE_TOOLS = frozenset({"write_file", "edit_file", "write_files"})
#: How a helper reads the project, since it runs no commands. The main agent is offered them only in a
#: folder on the person's computer (``kernel/folder_turns.py``), where a command asks.
PART_OWN_TOOLS = frozenset({"read_code", "search_code"})
#: What else it may look at, where the main agent may. Named one by one: nothing about the person's own
#: records, nothing that starts another agent, nothing that asks.
PART_READ_TOOLS = PART_OWN_TOOLS | {
    "web_search", "fetch_url", "github_get_file_contents", "github_get_issue", "github_get_pull_request",
}


class PartFailed(ExecutionError):
    """A helper ended without finishing its part. ``reason`` is the step's ``error_kind``
    (``part_failed``, ``part_stopped``) and the message is what the manager plans the rest with."""

    kind = "part_failed"

    def __init__(self, message: str, *, reason: str = "part_failed") -> None:
        super().__init__(message)
        self.reason = reason


class Alone(str, enum.Enum):
    """Why one agent does all of a task that could have been divided. The planner picks one of these words
    and the person reads AURA's own sentence for it, never the model's: the planner has read the project,
    and what a project says is not to be repeated as AURA's."""

    #: One file, or one small change.
    SMALL = "small"
    #: The pieces need to write the same files.
    SAME_FILES = "same_files"
    #: Each piece needs the one before it.
    IN_ORDER = "in_order"
    #: The planner gave no reason, or its division could not be used.
    NOT_SEPARATE = "not_separate"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def of(cls, value: Any) -> "Alone":
        try:
            return cls(str(value or "").strip().lower())
        except ValueError:
            return cls.NOT_SEPARATE

    def line(self, language: str | None) -> str:
        """The sentence at the end of the answer, in the language of the answer."""
        english, arabic = _ALONE[self]
        return arabic if language == "ar" else english


_ALONE = {
    Alone.SMALL: ("One agent did this, because it is a small change.",
                  "وكيل واحد نفّذ الطلب ده لأنه تعديل صغير."),
    Alone.SAME_FILES: ("One agent did this, because its pieces change the same files.",
                       "وكيل واحد نفّذ الطلب ده لأن أجزاءه بتعدّل نفس الملفات."),
    Alone.IN_ORDER: ("One agent did this, because each piece needs the one before it.",
                     "وكيل واحد نفّذ الطلب ده لأن كل جزء محتاج اللي قبله."),
    Alone.NOT_SEPARATE: ("One agent did this, because it could not be split into separate pieces.",
                         "وكيل واحد نفّذ الطلب ده لأنه ماينفعش يتقسم لأجزاء منفصلة."),
}


class Difficulty(str, enum.Enum):
    """How hard a part is, as the manager rates it."""

    SIMPLE = "simple"
    #: Easy, but more to read than a small model takes in one request.
    READING = "reading"
    MEDIUM = "medium"
    HARD = "hard"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def of(cls, value: Any) -> "Difficulty":
        """The rating ``value`` names. A word that is none of them is ``medium``: rating too low costs a
        failed try, rating too high costs money, and an unknown word argues for neither."""
        try:
            return cls(str(value or "").strip().lower())
        except ValueError:
            return cls.MEDIUM

    @property
    def stronger(self) -> "Difficulty | None":
        """What a failed part is tried as once more, or ``None`` when it was already the hardest."""
        return {Difficulty.SIMPLE: Difficulty.MEDIUM, Difficulty.READING: Difficulty.MEDIUM,
                Difficulty.MEDIUM: Difficulty.HARD}.get(self)


def clean_path(value: Any) -> str | None:
    """A workspace file's path in one spelling, or ``None`` for what is not one: absolute, leading out of
    the workspace, a directory, or a pattern. A part owns files by name, so a pattern owns nothing."""
    if not isinstance(value, str):
        return None
    text = value.strip().replace("\\", "/")
    if not text or text.startswith(("/", "~")) or text.endswith("/") or ":" in text.split("/", 1)[0]:
        return None
    if any(ord(c) < 32 or c in "*?" for c in text):
        return None
    parts = [p for p in text.split("/") if p not in ("", ".")]
    return "/".join(parts) if parts and ".." not in parts else None


def _key(path: str) -> str:
    """How two paths are compared: a desktop workspace may sit on a disk that ignores case."""
    return path.casefold()


@dataclass(frozen=True, slots=True)
class PartSpec:
    """One ``delegate`` step's arguments."""

    job: str
    files: tuple[str, ...] = ()
    difficulty: Difficulty = Difficulty.MEDIUM
    why: str = ""

    @classmethod
    def of(cls, arguments: Mapping[str, Any] | None) -> "PartSpec":
        """Raises :class:`PlanningError` for a part nobody could work on: no job, or a file that is not a
        file of the workspace. ``files`` empty is a part that only reads and reports."""
        arguments = arguments or {}
        job = str(arguments.get("job") or "").strip()
        if not job:
            raise PlanningError("a part needs a job", details={"reason": "part_without_job"})
        named = arguments.get("files") or ()
        if isinstance(named, str) or not isinstance(named, (list, tuple)):
            named = (named,)
        files: dict[str, str] = {}
        for item in named:
            path = clean_path(item)
            if path is None:
                raise PlanningError(
                    "a part names a file outside the workspace", details={"reason": "part_file_refused"}
                )
            files.setdefault(_key(path), path)
        if len(files) > MAX_PART_FILES:
            raise PlanningError(
                f"a part may write at most {MAX_PART_FILES} files", details={"reason": "part_too_many_files"}
            )
        return cls(
            job=job[:_MAX_JOB_CHARS], files=tuple(files.values()),
            difficulty=Difficulty.of(arguments.get("difficulty")),
            why=" ".join(str(arguments.get("why") or "").split())[:_MAX_WHY_CHARS],
        )


def written_paths(tool: str, arguments: Mapping[str, Any] | None) -> tuple[str, ...] | None:
    """Every path a call of ``tool`` would write, or ``None`` when that cannot be told from the call."""
    arguments = arguments or {}
    if tool in ("write_file", "edit_file"):
        named: Iterable[Any] = (arguments.get("path"),)
    elif tool == "write_files" and isinstance(arguments.get("operations"), (list, tuple)):
        named = [op.get("path") if isinstance(op, Mapping) else None for op in arguments["operations"]]
    else:
        return None
    paths = [clean_path(p) for p in named]
    return tuple(p for p in paths if p) if paths and all(paths) else None


def may_write(owned: Iterable[str], tool: str, arguments: Mapping[str, Any] | None) -> bool:
    """Whether a call stays inside the files its agent owns. What cannot be told is a no."""
    paths = written_paths(tool, arguments)
    mine = {_key(p) for p in owned}
    return paths is not None and all(_key(p) in mine for p in paths)


# -- which steps may overlap ----------------------------------------------------------------------


def _in_order(steps: Sequence[Any]) -> list[Any]:
    """``steps`` with each after what it depends on, otherwise as written. A circle is left at the end as
    it stands, for ``Plan`` to refuse."""
    left, done, out = list(steps), set(), []
    known = {s.id for s in steps}
    while left:
        ready = next((s for s in left if all(d in done or d not in known for d in s.depends_on)), None)
        if ready is None:
            return out + left
        left.remove(ready)
        done.add(ready.id)
        out.append(ready)
    return out


def _is_part(step: Any) -> bool:
    return str(step.kind) == "delegate"


def _ancestors(steps: Sequence[Any]) -> dict[StepId, set[StepId]]:
    by_id = {s.id: s for s in steps}
    found: dict[StepId, set[StepId]] = {}
    for step in _in_order(steps):
        above: set[StepId] = set()
        for d in step.depends_on:
            if d in by_id:
                above |= {d} | found.get(d, set())
        found[step.id] = above
    return found


def can_overlap(steps: Sequence[Any]) -> bool:
    """Whether at least two parts could run at the same moment. If none could, dividing the task only adds
    reading, and one agent does it better."""
    above = _ancestors(steps)
    parts = [s for s in steps if _is_part(s)]
    return any(
        a.id not in above[b.id] and b.id not in above[a.id]
        for i, a in enumerate(parts) for b in parts[i + 1:]
    )


def arrange(steps: Sequence[Any], *, most: int = MAX_PARTS) -> list[Any]:
    """``steps`` in an order that can run, with the waits that keep agents out of each other's way:

    * a part waits for every step of the main agent before it, and the main agent's next step waits for
      every part before it;
    * a part that writes a file an earlier part writes waits for that one.

    Raises :class:`PlanningError` for more than ``most`` parts or one that cannot be read."""
    ordered = _in_order(steps)
    parts = {s.id: PartSpec.of(s.arguments) for s in ordered if _is_part(s)}
    if len(parts) > most:
        raise PlanningError(f"a task may have at most {most} parts here", details={"reason": "too_many_parts"})
    out: list[Any] = []
    for index, step in enumerate(ordered):
        waits = dict.fromkeys(step.depends_on)
        mine = {_key(f) for f in parts[step.id].files} if step.id in parts else set()
        for earlier in ordered[:index]:
            if (earlier.id in parts) != (step.id in parts):
                waits.setdefault(earlier.id)
            elif step.id in parts and mine & {_key(f) for f in parts[earlier.id].files}:
                waits.setdefault(earlier.id)
        out.append(replace(step, depends_on=tuple(waits)) if tuple(waits) != tuple(step.depends_on) else step)
    return out


# -- who takes which part -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PartModels:
    """Provider names per difficulty, first choice first. The operator's setting, never the model's."""

    by_difficulty: Mapping[Difficulty, tuple[str, ...]] = field(default_factory=dict)

    def names(self, difficulty: Difficulty) -> tuple[str, ...]:
        """The providers for a part this hard. A difficulty nobody was named for goes to the next harder
        one's, then to the easier ones': a missing line must not send work to no one."""
        order = [Difficulty.SIMPLE, Difficulty.READING, Difficulty.MEDIUM, Difficulty.HARD]
        at = order.index(difficulty)
        for level in (*order[at:], *reversed(order[:at])):
            if self.by_difficulty.get(level):
                return tuple(self.by_difficulty[level])
        return ()

    def known(self, providers: Iterable[str]) -> "PartModels":
        """Only the names this deployment has."""
        have = set(providers)
        return PartModels({
            level: tuple(n for n in names if n in have) for level, names in self.by_difficulty.items()
        })

    def missing(self, providers: Iterable[str]) -> tuple[str, ...]:
        have = set(providers)
        return tuple(sorted({n for names in self.by_difficulty.values() for n in names if n not in have}))
