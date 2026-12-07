"""A record, per running turn, of whether a tool that changes the world has been let through.

A background task that fails part-way cannot tell, from its outcome alone, whether it already
sent the email or opened the PR. Re-running it from the top would do that twice, so the task
queue needs to know (KAN-192). The tool registry calls :func:`mark_side_effect` just before it
runs a side-effecting tool -- the same moment it writes the write-ahead audit row -- and the
queue reads the holder it set with :func:`side_effect_scope` once the run ends, or earlier through
the callback.

Stdlib only (domain layer). With no scope set, :func:`mark_side_effect` does nothing.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import Awaitable, Callable, Iterator

__all__ = ["SideEffectLog", "mark_side_effect", "settle_side_effect", "side_effect_scope"]


class SideEffectLog:
    """The side-effecting tools a run has let through, in order, each name once."""

    def __init__(self, on_first: Callable[[], Awaitable[None]] | None = None) -> None:
        self.tools: list[str] = []
        #: Side-effecting calls that started and have not reported back. If the run is cancelled or
        #: times out while one is here, whether it took effect is unknown (KAN-199).
        self.in_flight: list[str] = []
        self._on_first = on_first

    @property
    def ran(self) -> bool:
        return bool(self.tools)


_LOG: ContextVar[SideEffectLog | None] = ContextVar("aura_side_effect_log", default=None)


@contextlib.contextmanager
def side_effect_scope(log: SideEffectLog) -> Iterator[SideEffectLog]:
    token = _LOG.set(log)
    try:
        yield log
    finally:
        _LOG.reset(token)


async def mark_side_effect(tool: str) -> None:
    """Note that ``tool`` is about to run. Never raises: this is bookkeeping, not a gate."""
    log = _LOG.get()
    if log is None:
        return
    first = not log.tools
    log.in_flight.append(tool)
    if tool not in log.tools:
        log.tools.append(tool)
    if first and log._on_first is not None:
        try:
            await log._on_first()
        except Exception:  # pragma: no cover - the in-memory record still stands
            pass


def settle_side_effect(tool: str) -> None:
    """``tool`` came back with a definite answer (it finished, or it failed cleanly). A call that is
    cancelled or timed out never gets here, which is what leaves it in ``in_flight``."""
    log = _LOG.get()
    if log is not None and tool in log.in_flight:
        log.in_flight.remove(tool)
