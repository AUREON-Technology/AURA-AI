"""Domain types for server-run turn logs (ADR-072 WP-02)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from aura_core.domain.turn_runs import RUN_STATUSES, TERMINAL_STATUSES, RunFrame, status_for_done_frame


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
