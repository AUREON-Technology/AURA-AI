"""Where a turn's step progress goes, when someone is listening (ADR-066, UX-05).

The executor and the agent loop always took an ``on_event`` callback; the streaming chat path
turns its events into SSE frames. A background task runs the non-streaming path, which passed
nothing, so a running task could only say "running". A caller that wants progress -- the task
queue -- sets a sink around the run with :func:`progress_scope`; the kernel hands it to execution.
With no sink set nothing is emitted and nothing changes.

:class:`StepProgress` folds the events into what a person reads: how many steps are done, how many
there are so far (a replan adds more), and the one running now. Descriptions only -- never a
tool's arguments or output.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

__all__ = ["StepProgress", "progress_scope", "progress_sink"]

_SINK: ContextVar[Callable[[Any], Any] | None] = ContextVar("aura_progress_sink", default=None)

#: Step states that count as finished, whatever their outcome.
_SETTLED = frozenset({"succeeded", "failed", "skipped", "blocked"})


def progress_sink() -> Callable[[Any], Any] | None:
    return _SINK.get()


@contextlib.contextmanager
def progress_scope(sink: Callable[[Any], Any]) -> Iterator[None]:
    token = _SINK.set(sink)
    try:
        yield
    finally:
        _SINK.reset(token)


class StepProgress:
    """Steps seen so far, by id: their latest status and description."""

    def __init__(self) -> None:
        self._steps: dict[str, tuple[str, str]] = {}
        self._current: str | None = None
        self._updated: datetime | None = None

    def note(self, event: Any) -> None:
        step = str(getattr(event, "step_id", "") or "")
        if not step:
            return
        status = str(getattr(event, "status", "") or "")
        description = str(getattr(event, "description", "") or "")[:200]
        self._steps[step] = (status, description)
        if status == "running":
            self._current = description or self._current
        self._updated = datetime.now(timezone.utc)

    def view(self) -> dict[str, Any]:
        done = sum(1 for status, _ in self._steps.values() if status in _SETTLED)
        running = [d for status, d in self._steps.values() if status == "running"]
        return {
            "done": done,
            "total": len(self._steps),
            "current": running[-1] if running else None,
            "updated_at": self._updated.isoformat() if self._updated else None,
        }
