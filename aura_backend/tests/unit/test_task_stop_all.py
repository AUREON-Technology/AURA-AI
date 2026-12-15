"""A task the kill switch stopped is cancelled, not failed-and-retried (AG-024).

``AIKernel.run`` reports a stopped turn as a failed result with ``error_kind="turn_stopped"``. The
task runner used to read that as any other failure -- ``failed``, ``retryable`` -- so the queue
re-queued a task the person had just stopped.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from aura_core.domain.identifiers import UserId
from aura_core.kernel.kernel import TurnRequest
from aura_core.tasks.models import AgentTask, TaskStatus
from aura_core.tasks.runner import KernelTaskRunner, turn_to_spec


def _task() -> AgentTask:
    now = datetime.now(timezone.utc)
    return AgentTask(id="t1", owner="u1", goal="g", persona="orchestrator", status=TaskStatus.RUNNING,
                     priority="normal", created_at=now, updated_at=now)


class _StoppedKernel:
    async def run(self, turn):
        telemetry = SimpleNamespace(
            turn_id=SimpleNamespace(value="turn-1"), outcome=SimpleNamespace(value="error"),
            error_kind="turn_stopped")
        return SimpleNamespace(telemetry=telemetry, error_details=None, retry_after_s=None)


async def test_a_stopped_turn_is_a_cancelled_task_not_a_retryable_failure() -> None:
    spec = turn_to_spec(TurnRequest(message="hi", user_id=UserId("u1")))
    outcome = await KernelTaskRunner(_StoppedKernel())(_task(), spec)
    assert outcome.status == TaskStatus.CANCELLED
    assert outcome.error is None
    assert outcome.release_reservation is True
    assert outcome.turn_id == "turn-1"
