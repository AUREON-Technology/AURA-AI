"""What a cloud session's conversation looks like once it is written down (ADR-072 decision 1).

A run's frame log is kept for a couple of days so that a device can follow a turn. The session itself
lives for 30, so its conversation is stored with it, as *entries* in ``CloudSessionPayload.events``:

* a ``message`` -- what the person sent, written when the turn starts;
* a ``reply`` -- what came of it, folded from the run's own frames when the turn ends: the answer as
  the person last saw it (a ``revision`` replaces the text; an answer withheld afterwards is gone), the
  steps with their latest state, how it ended, and the messages the run took while it worked.

Stdlib only. Everything here is a pure function of what the server already said: nothing is invented,
and a run whose first frames are no longer kept says so (``partial``).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

__all__ = [
    "MAX_TRANSCRIPT_CHARS", "message_entry", "reply_entry", "put_entry", "trim_entries",
]

#: The most one session's entries may take together. A session's payload is read whole, also by the list
#: of sessions, so this bounds that read.
MAX_TRANSCRIPT_CHARS = 400_000
MAX_ENTRY_TEXT_CHARS = 64 * 1024
MAX_STEPS = 200
_MAX_STEP_TEXT_CHARS = 2_000
#: What a step keeps when room runs out: enough for its row and the changed-files totals.
_STEP_ROW_KEYS = (
    "step_id", "kind", "status", "description", "elapsed_ms", "tool", "outcome", "error_kind", "path",
    "added", "removed", "files", "part",
)


def message_entry(run_id: str, text: str, at: datetime) -> dict[str, Any]:
    """The person's message that started ``run_id``."""
    return {"id": f"{run_id}:message", "kind": "message", "run_id": run_id, "at": at.isoformat(),
            "text": str(text)[:MAX_ENTRY_TEXT_CHARS]}


def _merge_step(steps: list[dict[str, Any]], index: dict[str, int], frame: Mapping[str, Any]) -> None:
    """One row per ``step_id`` with its latest state; a finished frame that does not repeat what its
    running frame named (the command, the file) keeps it."""
    step = {k: v for k, v in frame.items() if k != "type"}
    for key in ("description", "detail"):
        if isinstance(step.get(key), str):
            step[key] = step[key][:_MAX_STEP_TEXT_CHARS]
    step_id = str(step.get("step_id") or "")
    at = index.get(step_id) if step_id else None
    if at is None:
        if len(steps) >= MAX_STEPS:
            return
        if step_id:
            index[step_id] = len(steps)
        steps.append(step)
        return
    steps[at] = {**steps[at], **{k: v for k, v in step.items() if v not in (None, "", [], {})}}


def reply_entry(
    run_id: str, frames: Iterable[tuple[str, Mapping[str, Any]]], *, status: str, started_at: datetime,
    ended_at: datetime, partial: bool = False,
) -> dict[str, Any]:
    """What ``run_id`` answered, from its ``(type, data)`` frames in order."""
    text: list[str] = []
    steps: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    steered: list[str] = []
    entry: dict[str, Any] = {
        "id": f"{run_id}:reply", "kind": "reply", "run_id": run_id, "at": started_at.isoformat(),
        "ended_at": ended_at.isoformat(), "status": status,
    }
    for kind, data in frames:
        if kind == "token":
            if isinstance(data.get("text"), str):
                text.append(data["text"])
        elif kind == "revision":
            if isinstance(data.get("text"), str):
                text = [data["text"]]
        elif kind == "step":
            _merge_step(steps, index, data)
        elif kind == "redirected":
            steered.extend(str(i) for i in (data.get("instructions") or ()) if str(i).strip())
        elif kind == "error":
            if data.get("post_hoc") is True:
                # The answer was withheld after it had streamed: it must not come back with the session.
                text, entry["withheld"] = [], True
            elif data.get("message"):
                entry["error"] = str(data["message"])[:_MAX_STEP_TEXT_CHARS]
                entry["error_kind"] = str(data.get("error") or "")
                if data.get("error") == "user_quota_exhausted":
                    # Nothing broke: the person's day is used up, and it can be said when it comes back.
                    entry["stopped_early"] = "allowance"
                    details = data.get("details")
                    if isinstance(details, Mapping) and details.get("reset_at"):
                        entry["allowance_resets_at"] = str(details["reset_at"])
        elif kind == "done":
            if isinstance(data.get("context"), Mapping):
                entry["context"] = dict(data["context"])
            if isinstance(data.get("parts"), Mapping):
                entry["parts"] = dict(data["parts"])
            if data.get("stopped_early"):
                entry["stopped_early"] = str(data["stopped_early"])
            if data.get("turn_id"):
                entry["turn_id"] = str(data["turn_id"])
    entry["text"] = "".join(text)[:MAX_ENTRY_TEXT_CHARS]
    entry["steps"] = steps
    if steered:
        entry["steered"] = steered
    if partial:
        entry["partial"] = True
    return entry


def _clean(value: Any) -> Any:
    """``value`` as plain JSON without NUL characters, which a command's output can hold and ``jsonb``
    refuses."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, Mapping):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _row(step: Any) -> dict[str, Any]:
    return {k: step[k] for k in _STEP_ROW_KEYS if k in step} if isinstance(step, Mapping) else {}


def _size(entry: Mapping[str, Any]) -> int:
    return len(json.dumps(entry, ensure_ascii=False, default=str))


def trim_entries(
    entries: Sequence[Mapping[str, Any]], *, max_chars: int = MAX_TRANSCRIPT_CHARS, max_entries: int = 2000,
) -> tuple[dict[str, Any], ...]:
    """``entries`` cut to fit, oldest first: first the long output of the oldest replies' steps, then the
    oldest entries whole, then the output of the newest reply's own steps. The newest entry always stays.
    The first kept entry says ``trimmed`` once any
    earlier one is gone, so the page can say that the beginning is not there."""
    kept = [dict(e) for e in entries]
    dropped = bool(kept) and bool(kept[0].get("trimmed"))
    sizes = [_size(e) for e in kept]
    total = sum(sizes)
    for i in range(len(kept) - 1):
        if total <= max_chars:
            break
        steps = kept[i].get("steps")
        if not steps:
            continue
        kept[i]["steps"] = [_row(s) for s in steps]
        smaller = _size(kept[i])
        total += smaller - sizes[i]
        sizes[i] = smaller
    start = 0
    while start < len(kept) - 1 and (total > max_chars or len(kept) - start > max_entries):
        total -= sizes[start]
        start += 1
    kept = kept[start:]
    if total > max_chars and kept and kept[-1].get("steps"):
        # One long turn alone is over the limit: its earliest steps give up their output first.
        steps = list(kept[-1]["steps"])
        for i, step in enumerate(steps):
            if total <= max_chars:
                break
            row = _row(step)
            total -= _size(step) - _size(row)
            steps[i] = row
        kept[-1]["steps"] = steps
    if kept and (start or dropped):
        kept[0]["trimmed"] = True
    return tuple(kept)


def put_entry(entries: Sequence[Mapping[str, Any]], entry: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    """``entries`` with ``entry`` added, or replaced where one with its id already stands: a run that is
    closed twice (its worker died, then came back) leaves one reply."""
    entry = _clean(entry)
    out = [dict(e) for e in entries]
    for i, existing in enumerate(out):
        if existing.get("id") == entry["id"]:
            out[i] = {**entry, **({"trimmed": True} if existing.get("trimmed") else {})}
            break
    else:
        out.append(entry)
    return trim_entries(out)
