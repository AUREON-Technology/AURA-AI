"""A request to stop a running task at the next step boundary (KAN-199).

The task queue used to stop a running task one way only: cancel the asyncio task, which lands
wherever the turn happens to be -- including inside a tool that is changing something outside AURA.
A cooperative stop asks first. The queue sets a :class:`StopToken` around the run; the agent loop's
gate looks at it before it admits each step (the same place a run's own cancel is read), so the step
in flight finishes and nothing further is started. Only if the run has not stopped after a grace
period does the queue fall back to the hard cancel.

``honored`` says the run really did stop early because of it, as opposed to a request that arrived
after the last step: the first is a cancelled task, the second a completed one.

Stdlib only (domain layer). With no token set nothing changes.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import Iterator

__all__ = ["StopToken", "current_stop", "stop_scope"]


class StopToken:
    def __init__(self) -> None:
        self.requested = False
        self.honored = False

    def request(self) -> None:
        self.requested = True

    def honor(self) -> None:
        """The run refused work, or ended early, because of the request."""
        if self.requested:
            self.honored = True


_TOKEN: ContextVar[StopToken | None] = ContextVar("aura_cooperative_stop", default=None)


def current_stop() -> StopToken | None:
    return _TOKEN.get()


@contextlib.contextmanager
def stop_scope(token: StopToken) -> Iterator[StopToken]:
    marker = _TOKEN.set(token)
    try:
        yield token
    finally:
        _TOKEN.reset(marker)
