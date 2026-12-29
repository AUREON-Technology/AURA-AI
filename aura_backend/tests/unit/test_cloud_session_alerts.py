"""The end of a cloud session is told to its owner, once, and only when they may not know (phone-alerts
plan, fix 8). On the real runner, log and in-memory store, through the rig of
``test_cloud_session_turn_status.py``."""

from __future__ import annotations

import pytest

from aura_core.domain.cloud_sessions import turn_log_session_key
from aura_core.tools.cloud_session_alerts import AnnouncedTurnStatus
from tests.unit.test_cloud_session_turn_status import Rig


@pytest.fixture
def rig(clock):
    return Rig(clock)


def _announce(rig, on_ended) -> AnnouncedTurnStatus:
    rig.runner._session_status = AnnouncedTurnStatus(rig.runner._session_status, rig.store, on_ended)
    return rig.runner._session_status


async def test_a_finish_and_a_failure_are_told_and_nothing_else_is(rig) -> None:
    told: list[tuple[str, str, str]] = []

    async def on_ended(owner: str, session_id: str, status: str) -> None:
        told.append((owner, session_id, status))

    status = _announce(rig, on_ended)
    done, failed, waiting = await rig.session(), await rig.session(), await rig.session()
    await rig.turn(done)
    await rig.turn(failed, rig.broken)
    await rig.turn(waiting, rig.needs_approval)
    stopped = await rig.session()
    await status.turn_finished("alice", turn_log_session_key("alice", stopped.session_id), "stopped")
    await status.turn_finished("alice", turn_log_session_key("alice", "an-ordinary-chat"), "done")
    await status.turn_finished("alice", None, "done")
    await status.turn_finished("alice", turn_log_session_key("alice", done.session_id), "done")  # already done
    assert told == [("alice", done.session_id, "done"), ("alice", failed.session_id, "failed")]
    await rig.turn(done, rig.ok)
    assert told[-1] == ("alice", done.session_id, "done") and len(told) == 3, "the next turn's end is news again"


async def test_an_announcement_that_fails_does_not_touch_the_turn(rig) -> None:
    async def on_ended(*_args) -> None:
        raise RuntimeError("inbox down")

    _announce(rig, on_ended)
    session = await rig.session()
    assert await rig.turn(session) == "done"
    assert await rig.status(session) == "done"


def test_the_container_wires_it_only_with_cloud_sessions(container) -> None:
    assert container._announced(None) is None
    inner = object()
    assert container._announced(inner)._inner is inner
