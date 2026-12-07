"""A held call resumes under the custom agent it was held under (AG-022).

A custom agent only narrows its base persona. The hold used to remember the base persona alone, and
the resuming request supplied the custom agent afresh, so a resume that omitted it (or named another)
ran the approved call with the narrowing gone. The hold now stores the agent's id and the kernel
reloads it, owner-scoped, at resume; one that no longer exists refuses the resume and spends nothing.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from aura_core.domain.custom_agents import CustomAgent
from aura_core.domain.errors import ConfirmationInvalidError
from aura_core.domain.identifiers import PlanId, SessionId, TurnId, UserId
from aura_core.domain.planning import Goal, Plan
from aura_core.execution.confirmations import PendingCall
from aura_core.kernel import TurnRequest

OWNER = UserId("owner")


def _custom(name: str = "narrow") -> CustomAgent:
    now = datetime.now(timezone.utc)
    return CustomAgent(id=str(uuid.uuid4()), owner_id=OWNER, name=name, base_agent_id="finance_advisor",
                       created_at=now, updated_at=now, allowed_tools=("propose_expense",))


async def _hold(container, custom: CustomAgent | None) -> str:
    call = PendingCall(step_id="s1", call_id="c1", tool="propose_expense", arguments={"amount": 1})
    report = SimpleNamespace(needs_confirmation=True, call_id="c1", tool="propose_expense",
                             arguments={"amount": 1}, diff_preview=None)
    outcome = SimpleNamespace(tool_reports=[report], pending_calls=[call],
                              plan=Plan(id=PlanId.new(), goal=Goal(description="g"), steps=()), tainted=False)
    request = TurnRequest(message="log it", user_id=OWNER, session_id=SessionId("s"),
                          agent="finance_advisor", custom_agent=custom)
    (held,) = await container.kernel._hold_for_confirmation(request, TurnId("t"), outcome)
    return held["approval_id"]


def _resume_request(approval_id: str, custom: CustomAgent | None = None) -> TurnRequest:
    return TurnRequest(message="", user_id=OWNER, session_id=SessionId("s"), agent="finance_advisor",
                       approval_ids=(approval_id,), custom_agent=custom)


async def test_the_resume_runs_under_the_custom_agent_the_call_was_held_under(container) -> None:
    await container.startup()
    agent = _custom()
    await container.custom_agents.create(agent, limit=10)
    approval_id = await _hold(container, agent)

    request = _resume_request(approval_id, custom=None)  # the resuming request says nothing about it
    resume = await container.kernel._claim_confirmation(request)
    assert container.kernel._resumed_request(request, resume).custom_agent == agent


async def test_a_resume_cannot_swap_in_another_custom_agent_or_drop_the_built_in(container) -> None:
    await container.startup()
    other = _custom("other")
    await container.custom_agents.create(other, limit=10)
    approval_id = await _hold(container, None)  # held as the plain built-in persona

    request = _resume_request(approval_id, custom=other)
    resume = await container.kernel._claim_confirmation(request)
    assert container.kernel._resumed_request(request, resume).custom_agent is None


async def test_a_deleted_custom_agent_refuses_the_resume_and_spends_nothing(container) -> None:
    await container.startup()
    agent = _custom()
    await container.custom_agents.create(agent, limit=10)
    approval_id = await _hold(container, agent)
    await container.custom_agents.delete(OWNER, agent.id)

    with pytest.raises(ConfirmationInvalidError):
        await container.kernel._claim_confirmation(_resume_request(approval_id))

    await container.custom_agents.create(agent, limit=10)  # restored: the same approval still works
    resume = await container.kernel._claim_confirmation(_resume_request(approval_id))
    assert resume.approved_call_ids == ("c1",)
