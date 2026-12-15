"""A finished task keeps the Personal-OS proposals its turn made (audit AG-013).

``POST /chat`` has returned ``actions`` since T-12; a task's result body listed everything else
(citations, tools used, plan) but not them, so a proposal the person was meant to approve vanished.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from aura_core.domain.identifiers import UserId
from aura_core.kernel.kernel import TurnRequest
from aura_core.tasks import AgentTask, TaskStatus
from aura_core.tasks.runner import KernelTaskRunner, turn_to_spec

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
PROPOSAL = {"type": "propose_task", "params": {"title": "Call the bank", "due": "2026-12-09"}}


def _result(actions) -> SimpleNamespace:
    telemetry = SimpleNamespace(
        turn_id=SimpleNamespace(value="turn-1"), outcome=SimpleNamespace(value="success"),
        error_kind=None, prompt_tokens=1, completion_tokens=1, cost_usd=0.0, provider="echo", model="echo")
    return SimpleNamespace(
        telemetry=telemetry, text="Proposed one task.", pending_tool_calls=(), citations=(), tool_calls=("propose_task",),
        needs_confirmation=(), plan_summary=(), degraded=False, resolved_agent="orchestrator",
        resolved_base_agent="orchestrator", agent_run_id=None, agent_loop=None, actions=actions)


class _Kernel:
    def __init__(self, result) -> None:
        self.result = result

    async def run(self, request):
        return self.result


async def _run(result) -> dict:
    task = AgentTask(id="t1", owner="alice", goal="g", persona="orchestrator", status=TaskStatus.QUEUED,
                     priority="normal", created_at=NOW, updated_at=NOW, heartbeat_at=NOW, correlation_id="c1")
    spec = turn_to_spec(TurnRequest(message="remind me to call the bank", user_id=UserId("alice")))
    outcome = await KernelTaskRunner(_Kernel(result))(task, spec)
    assert outcome.status is TaskStatus.SUCCEEDED
    return outcome.result


async def test_the_proposals_a_turn_made_are_in_the_task_result() -> None:
    body = await _run(_result((PROPOSAL,)))
    assert body["actions"] == [PROPOSAL]


async def test_a_turn_that_proposed_nothing_has_an_empty_list() -> None:
    assert (await _run(_result(())))["actions"] == []
