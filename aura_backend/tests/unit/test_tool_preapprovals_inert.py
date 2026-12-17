"""A stored pre-approval changes NO decision today (SEC-TL-07, ADR-077).

The store, the routes and the validation rules exist; the policy branch that would honour a pre-approval on a
tainted unattended run does not, and must not until ADR-077 is Accepted by the product owner. This file pins
that: with an approval stored for exactly the agent and tool in question, a tainted side effect is still held,
on an interactive turn and on a context that claims to be unattended.

**When ADR-077 is Accepted and the branch is written, this file is the one to change deliberately**: the
interactive-turn cases must keep passing as they are (R9c-taint never reaches interactive turns), and the
unattended cases are replaced by the real matrix of SEC-TL-06 (revoked, other agent, other tool, lost
capability, ended membership, a declarative rule that says confirm).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tool_preapprovals import ToolPreapproval, new_preapproval_id
from aura_core.ports.runtime import ToolContext
from aura_core.tools.policy import ToolPolicy

AGENT, TOOL, OWNER = "task_planner", "create_task", "alice"


async def approve(container) -> None:
    await container.tool_preapprovals.grant(
        ToolPreapproval(id=new_preapproval_id(), owner_id=OWNER, agent_ref=AGENT, tool=TOOL,
                        approved_by=OWNER, approved_at=datetime.now(timezone.utc)), limit=5)
    assert await container.tool_preapprovals.active(OWNER, AGENT, TOOL) is not None


def context(**kw) -> ToolContext:
    return ToolContext(user_id=UserId(OWNER), correlation_id="c", deadline_s=30.0, agent_id=AGENT, **kw)


@pytest.mark.parametrize("metadata", [{}, {"unattended": True}, {"origin": "schedule"}, {"run_kind": "triggered"}])
async def test_a_tainted_side_effect_is_still_held_with_an_approval_stored(container, metadata) -> None:
    await approve(container)
    spec = container.tools.get(TOOL).spec
    decision = ToolPolicy().evaluate(spec, context=context(tainted=True, metadata=metadata), capabilities=())
    assert decision.requires_confirmation and decision.reason == "side_effect_in_tainted_context"


async def test_the_registry_still_holds_the_call_and_runs_nothing(container) -> None:
    await approve(container)
    before = await container.personal_os_store.list(UserId(OWNER)) if hasattr(container.personal_os_store, "list") else None
    result, report = await container.tools.execute(
        ToolCall(id=ToolCallId.new(), name=TOOL, arguments={"title": "x"}),
        context(tainted=True, metadata={"unattended": True}), capabilities=())
    assert report.needs_confirmation and not result.ok and result.error_kind == "confirmation_required"
    if before is not None:
        assert await container.personal_os_store.list(UserId(OWNER)) == before, "the held call created nothing"


async def test_an_untainted_interactive_turn_is_unchanged_by_an_approval(container) -> None:
    spec = container.tools.get(TOOL).spec
    without = ToolPolicy().evaluate(spec, context=context(), capabilities=())
    await approve(container)
    with_approval = ToolPolicy().evaluate(spec, context=context(), capabilities=())
    assert (without.allowed, without.requires_confirmation, without.reason) == \
           (with_approval.allowed, with_approval.requires_confirmation, with_approval.reason)


def test_nothing_in_the_policy_or_the_registry_reads_the_store() -> None:
    """The branch does not exist: neither module names the store or the record."""
    from pathlib import Path

    core = Path(__file__).resolve().parents[2] / "aura_core"
    for rel in ("tools/policy.py", "tools/registry.py", "execution/engine.py", "execution/confirmations.py",
                "tasks/runner.py", "kernel/kernel.py"):
        text = (core / rel).read_text(encoding="utf-8")
        assert "tool_preapprovals" not in text and "ToolPreapproval" not in text, (
            f"{rel} reads pre-approvals, but ADR-077 is not Accepted (SEC-TL-07)")
