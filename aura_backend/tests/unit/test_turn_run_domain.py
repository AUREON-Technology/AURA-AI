"""Domain types for server-run turn logs (ADR-072 WP-02)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from aura_core.domain.turn_runs import RUN_STATUSES, TERMINAL_STATUSES, RunFrame, status_for_done_frame, stopped_early_reason


def test_status_for_done_frame():
    assert status_for_done_frame({"type": "done", "needs_confirmation": True}) == "waiting_approval"
    assert status_for_done_frame({"type": "done"}) == "done"
    assert status_for_done_frame({"type": "done", "needs_confirmation": False}) == "done"


def test_terminal_statuses_are_everything_but_running():
    assert "running" not in TERMINAL_STATUSES
    assert set(RUN_STATUSES) - {"running"} == set(TERMINAL_STATUSES)


def test_run_frame_is_frozen():
    frame = RunFrame(seq=1, at=datetime.now(timezone.utc), type="token", data={"text": "x"})
    with pytest.raises(FrozenInstanceError):
        frame.seq = 2  # type: ignore[misc]


def test_a_turn_that_gave_up_says_so_in_one_of_five_words():
    assert stopped_early_reason("unrecoverable:output_withheld") == "withheld"
    for reason in ("time_budget_exhausted", "token_budget_exhausted", "iteration_budget_exhausted",
                   "deadline_exceeded", "step_budget_exceeded", "budget_exceeded"):
        assert stopped_early_reason(reason) == "limit"
    for reason in ("stuck", "replan_failed", "escalated:odd", "not_retried:policy_denied"):
        assert stopped_early_reason(reason) == "unfinished"
    assert stopped_early_reason(None, allowance=True, unplanned=True) == "allowance"
    assert stopped_early_reason(None, unplanned=True) == "unfinished"
    assert stopped_early_reason("completed", cut=True) == "cut"
    # The plan matters more than the text about it, and an approval more than both.
    assert stopped_early_reason("stuck", cut=True) == "unfinished"
    assert stopped_early_reason("completed", cut=True, waiting=True) is None


def test_a_turn_that_finished_waits_or_says_nothing_known_did_not_stop_early():
    for reason in (None, "", "completed", "run_cancelled", "single_pass", "something_new"):
        assert stopped_early_reason(reason) is None
    assert stopped_early_reason("not_retried:confirmation_required", waiting=True) is None
