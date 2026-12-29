"""Server-run turns (ADR-072 decision 1): the values a turn's frame log is made of.

A server-run turn is consumed by the server in its own task and every frame it yields is appended
to a log; any number of followers (the device that sent it, or another one later) read that log by
sequence number. Stdlib only, as every ``domain`` module.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

__all__ = [
    "RUN_STATUSES", "TERMINAL_STATUSES", "RunFrame", "RunMeta", "status_for_done_frame", "stopped_early_reason",
]

RUN_STATUSES = ("running", "waiting_approval", "done", "failed", "stopped", "interrupted")
#: Every status except ``running``: once a run is in one it never leaves it.
TERMINAL_STATUSES = tuple(s for s in RUN_STATUSES if s != "running")


@dataclass(frozen=True, slots=True)
class RunFrame:
    seq: int
    at: datetime
    type: str
    data: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class RunMeta:
    run_id: str
    owner_id: str
    session_key: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    last_seq: int
    #: The oldest retained frame (1 when nothing was dropped by the cap).
    first_seq: int


def status_for_done_frame(frame: Mapping[str, Any]) -> str:
    """A turn that ends holding calls for approval ends the *run* as ``waiting_approval``;
    resuming is a new request carrying ``approval_ids``, exactly as without server-run."""
    return "waiting_approval" if frame.get("needs_confirmation") else "done"


#: The agent loop's stop reasons (``execution/state_graph.py``) that mean a limit ran out.
_LIMIT_STOPS = frozenset({
    "time_budget_exhausted", "token_budget_exhausted", "iteration_budget_exhausted", "deadline_exceeded",
    "step_budget_exceeded", "budget_exceeded", "tool_budget_exceeded", "risk_budget_exceeded",
})


def stopped_early_reason(
    stop_reason: str | None, *, waiting: bool = False, unplanned: bool = False, cut: bool = False,
) -> str | None:
    """Why a turn that ended by itself left work undone, or ``None`` when it did not.

    The run still ends as ``done`` -- nothing crashed and there is an answer -- but "finished" is not what
    a person should read when the plan was given up. Five words, because a client can say no more than
    these: ``task_limit`` (a task divided between agents reached what one task may use, and asks; ADR-090), ``withheld`` (a safety guard kept a result back), ``limit`` (time, tokens or tries ran out),
    ``unfinished`` (it was stuck, refused, could not be repaired, or could not be planned) and ``cut``
    (the steps are over; only the answer's text stops short). A cloud session adds a sixth, ``allowance``,
    for a turn refused because the person's daily allowance is used up (``cloud_transcript``). A turn ``waiting`` for an approval is none of them, and an unknown reason claims nothing."""
    if waiting:
        return None
    reason = stop_reason or ""
    if reason.startswith("unrecoverable:"):
        return "withheld"
    if reason == "task_limit_reached":
        return "task_limit"
    if reason in _LIMIT_STOPS:
        return "limit"
    if unplanned or reason in ("stuck", "replan_failed") or reason.startswith(("escalated:", "not_retried:")):
        return "unfinished"
    return "cut" if cut else None
