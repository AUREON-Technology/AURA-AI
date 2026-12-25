"""Where a pre-approval does NOT apply (SEC-TL-06 criterion 5, ADR-077 section 2, SEC-TL-07).

The branch that honours a pre-approval exists (ADR-077 was accepted 2026-12-17). This file pins its edges,
the part that must never move: it applies to an **unattended** run only, and that fact is set by a runner
alone. An interactive turn, a context that merely *claims* to be unattended through metadata, and a policy
asked with ``preapproved=True`` on an interactive turn are all unchanged by a stored approval.
"""

from __future__ import annotations

import dataclasses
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
async def test_a_tainted_side_effect_on_an_interactive_turn_is_still_held(container, metadata) -> None:
    await approve(container)
    spec = container.tools.get(TOOL).spec
    decision = ToolPolicy().evaluate(spec, context=context(tainted=True, metadata=metadata), capabilities=())
    assert decision.requires_confirmation and decision.reason == "side_effect_in_tainted_context"


async def test_the_real_registry_holds_an_interactive_call_and_runs_nothing(container) -> None:
    await approve(container)
    result, report = await container.tools.execute(
        ToolCall(id=ToolCallId.new(), name=TOOL, arguments={"title": "x"}),
        context(tainted=True, metadata={"unattended": True}), capabilities=())
    assert report.needs_confirmation and not result.ok and result.error_kind == "confirmation_required"


async def test_asking_the_policy_for_preapproved_on_an_interactive_turn_changes_nothing(container) -> None:
    """Defence in depth: the policy checks the unattended flag itself, not only the registry."""
    spec = container.tools.get(TOOL).spec
    held = ToolPolicy().evaluate(spec, context=context(tainted=True), capabilities=(), preapproved=True)
    assert held.requires_confirmation and held.reason == "side_effect_in_tainted_context"


async def test_an_untainted_interactive_turn_is_unchanged_by_an_approval(container) -> None:
    spec = container.tools.get(TOOL).spec
    without = ToolPolicy().evaluate(spec, context=context(), capabilities=())
    await approve(container)
    with_approval = ToolPolicy().evaluate(spec, context=context(), capabilities=())
    assert (without.allowed, without.requires_confirmation, without.reason) == \
           (with_approval.allowed, with_approval.requires_confirmation, with_approval.reason)


def test_the_unattended_flag_is_a_constructor_argument_only_a_runner_passes() -> None:
    from aura_core.kernel import TurnRequest

    # KAN-284 (ADR-087 section 1): the turn carries the mark, off unless the task runner derives it. That no
    # client request model has the field is tests/architecture/test_unattended_flag_producers.py.
    assert TurnRequest(message="m", user_id=UserId("u")).unattended is False
    assert context().unattended is False
    assert context(unattended=True).unattended is True
    # Only the real boolean counts: a truthy string or number from anywhere is not "True".
    for truthy in ("true", 1, "yes", object()):
        assert context(unattended=truthy).unattended is False


def test_the_policy_never_names_the_store_and_only_the_registry_reads_it() -> None:
    """The policy receives a boolean. Of the execution path, only the registry asks the store."""
    from pathlib import Path

    core = Path(__file__).resolve().parents[2] / "aura_core"
    for rel in ("tools/policy.py", "execution/engine.py", "execution/confirmations.py", "kernel/kernel.py"):
        text = (core / rel).read_text(encoding="utf-8")
        assert "tool_preapprovals" not in text and "ToolPreapproval" not in text, rel


async def test_a_team_scoped_run_cannot_reach_personal_data_even_with_an_approval_and_the_flag(container) -> None:
    """SEC-TL-08 criterion 1 meets ADR-077: the team-scope deny is the policy's first check, so no pre-approval
    and no unattended flag can lift it. Every tool tagged `personal_data` is denied, not merely held."""
    from aura_core.domain.tools import PERSONAL_DATA_TAG

    team_ctx = context(tainted=True, unattended=True, knowledge_owner=UserId("workspace:team-1"))
    assert team_ctx.team_scoped
    tagged = [n for n in container.tools.names() if PERSONAL_DATA_TAG in container.tools.get(n).spec.tags]
    assert "list_tasks" in tagged and len(tagged) >= 5, "the default container has personal-data tools to test"
    for name in tagged:
        decision = ToolPolicy().evaluate(container.tools.get(name).spec, context=team_ctx, capabilities=(),
                                         preapproved=True)
        assert not decision.allowed and decision.reason == "team_scope_private_data", name
    result, _ = await container.tools.execute(
        ToolCall(id=ToolCallId.new(), name="list_tasks", arguments={}), team_ctx, capabilities=())
    assert not result.ok and result.error_kind == "policy_denied"
