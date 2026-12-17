"""The pre-approval branch (SEC-TL-06, DATA-TL-01, ADR-077 sections 1 to 3): honoured only when EVERY condition holds.

A real ``ToolRegistry`` and ``ToolPolicy`` with the real tools, a real store and a real audit sink. One test
admits a call; every other test removes exactly one condition and shows the call is held (or denied) and the
tool body never ran. The tool set is deliberately small so a held call is provably not executed.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.runtime import InMemoryAuditSink
from aura_core.adapters.tool_preapprovals import InMemoryToolPreapprovalStore
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tool_preapprovals import ToolPreapproval, new_preapproval_id
from aura_core.domain.tools import ToolSensitivity
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import param, tool
from aura_core.tools.policy import PREAPPROVED_ON_TAINTED_RUN, ToolPolicy
from aura_core.tools.policy_rules import parse_policy_rules
from aura_core.tools.registry import ToolRegistry

OWNER, AGENT = "alice", "task_planner"
NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


class Rig:
    def __init__(self, policy: ToolPolicy | None = None, store=None, audit=None) -> None:
        self.ran: list[str] = []
        self.store = store if store is not None else InMemoryToolPreapprovalStore()
        self.audit = audit if audit is not None else InMemoryAuditSink()
        outer = self

        @tool("create_task", "files a task", param("title", "string", "t"),
              sensitivity=ToolSensitivity.PERSONAL, side_effecting=True)
        async def create_task(title: str) -> str:
            outer.ran.append("create_task")
            return "created"

        @tool("update_task", "changes a task", param("title", "string", "t"),
              sensitivity=ToolSensitivity.PERSONAL, side_effecting=True)
        async def update_task(title: str) -> str:
            outer.ran.append("update_task")
            return "updated"

        @tool("delete_task", "removes a task", param("title", "string", "t"),
              sensitivity=ToolSensitivity.PERSONAL, side_effecting=True)
        async def delete_task(title: str) -> str:
            outer.ran.append("delete_task")
            return "deleted"

        @tool("gated_write", "needs a grant", param("title", "string", "t"),
              sensitivity=ToolSensitivity.PERSONAL, side_effecting=True, required_capability="special")
        async def gated_write(title: str) -> str:
            outer.ran.append("gated_write")
            return "written"

        @tool("read_thing", "only reads", sensitivity=ToolSensitivity.PERSONAL)
        async def read_thing() -> str:
            outer.ran.append("read_thing")
            return "read"

        self.registry = ToolRegistry(policy=policy or ToolPolicy(), audit=self.audit, preapprovals=self.store)
        for t in (create_task, update_task, delete_task, gated_write, read_thing):
            self.registry.register(t)

    async def approve(self, tool_name="create_task", agent=AGENT, owner=OWNER, store_it=True) -> ToolPreapproval:
        record = ToolPreapproval(id=new_preapproval_id(), owner_id=owner, agent_ref=agent, tool=tool_name,
                                 approved_by=owner, approved_at=NOW)
        await self.store.grant(record, limit=50)
        return record

    def ctx(self, **kw) -> ToolContext:
        base = dict(user_id=UserId(OWNER), correlation_id="c", deadline_s=30.0, agent_id=AGENT,
                    tainted=True, unattended=True, metadata={"run_id": "run-7"})
        base.update(kw)
        return ToolContext(**base)

    async def call(self, name="create_task", context=None, capabilities=()):
        args = {} if name == "read_thing" else {"title": "x"}
        return await self.registry.execute(
            ToolCall(id=ToolCallId.new(), name=name, arguments=args), context or self.ctx(),
            capabilities=capabilities)

    def rows(self, prefix: str) -> list:
        return [e for e in self.audit._events if e.action.startswith(prefix)]


def held(outcome, rig: Rig, tool_name="create_task") -> None:
    result, report = outcome
    assert report.needs_confirmation and not result.ok, (result.error_kind, result.content[:80])
    assert tool_name not in rig.ran, "a held call must not have run"


# --- the one admitted call --------------------------------------------------------------------------


async def test_a_pre_approved_tool_runs_on_a_tainted_unattended_run() -> None:
    rig = Rig()
    record = await rig.approve()
    result, report = await rig.call()
    assert result.ok and not report.needs_confirmation and rig.ran == ["create_task"]
    assert report.policy_reason == PREAPPROVED_ON_TAINTED_RUN


async def test_the_audit_row_carries_everything_DATA_TL_01_names() -> None:
    rig = Rig()
    ctx = rig.ctx()
    ctx.taint_sources.append("tool:fetch_url")
    record = await rig.approve()
    await rig.call(context=ctx)
    (row,) = rig.rows("tool.create_task.preapproved")
    assert row.actor == OWNER and row.outcome == "honoured" and row.resource == "create_task"
    assert row.detail["preapproval_id"] == record.id
    assert row.detail["agent"] == AGENT and row.detail["run_id"] == "run-7"
    assert row.detail["tainted"] is True and row.detail["taint_source"] == ["tool:fetch_url"]
    assert row.detail["approved_by"] == OWNER
    assert "arguments" not in row.detail and "x" not in row.detail.values(), "only a digest, never the arguments"
    assert rig.rows("tool.create_task") and any(e.action == "tool.create_task" for e in rig.audit._events), \
        "the normal rows are still written"


async def test_with_no_recorded_taint_source_the_row_says_the_context_itself() -> None:
    rig = Rig()
    await rig.approve()
    await rig.call()
    (row,) = rig.rows("tool.create_task.preapproved")
    assert row.detail["taint_source"] == ["context"]


async def test_a_tool_that_tainted_the_run_is_named_as_the_source_by_the_registry_itself() -> None:
    """The registry records ``tool:<name>`` when a tool with untrusted output taints the context."""
    from aura_core.domain.tools import ToolSpec  # noqa: F401

    rig = Rig()

    @tool("fetch_page", "reads the web", sensitivity=ToolSensitivity.PUBLIC, tags=("untrusted_content",))
    async def fetch_page() -> str:
        return "page text"

    rig.registry.register(fetch_page)
    await rig.approve()
    ctx = rig.ctx(tainted=False)
    await rig.registry.execute(ToolCall(id=ToolCallId.new(), name="fetch_page", arguments={}), ctx)
    assert ctx.tainted and ctx.taint_sources == ["tool:fetch_page"]
    assert (await rig.call(context=ctx))[0].ok
    (row,) = rig.rows("tool.create_task.preapproved")
    assert row.detail["taint_source"] == ["tool:fetch_page"]


# --- one condition removed at a time ----------------------------------------------------------------


async def test_not_unattended_is_held() -> None:
    rig = Rig()
    await rig.approve()
    held(await rig.call(context=rig.ctx(unattended=False)), rig)


async def test_an_untainted_unattended_call_is_not_a_preapproval_case_at_all() -> None:
    rig = Rig()
    await rig.approve()
    result, report = await rig.call(context=rig.ctx(tainted=False))
    assert result.ok and report.policy_reason == "policy_ok"
    assert rig.rows("tool.create_task.preapproved") == []


async def test_no_approval_stored_is_held() -> None:
    rig = Rig()
    held(await rig.call(), rig)
    assert rig.rows("tool.create_task.preapproved") == []


async def test_a_revoked_approval_is_held_on_the_very_next_call() -> None:
    rig = Rig()
    await rig.approve()
    assert (await rig.call())[0].ok
    await rig.store.revoke(OWNER, AGENT, "create_task", at=NOW)
    rig.ran.clear()
    held(await rig.call(), rig)


async def test_approving_one_tool_does_not_admit_another() -> None:
    rig = Rig()
    await rig.approve("update_task")
    held(await rig.call("create_task"), rig, "create_task")


async def test_an_approval_for_another_agent_does_not_admit_this_one() -> None:
    rig = Rig()
    await rig.approve(agent="finance_advisor")
    held(await rig.call(), rig)


async def test_an_approval_by_another_person_does_not_admit_this_persons_run() -> None:
    rig = Rig()
    await rig.approve(owner="bob")
    held(await rig.call(), rig)


async def test_a_run_with_no_agent_is_held() -> None:
    rig = Rig()
    await rig.approve()
    held(await rig.call(context=rig.ctx(agent_id=None)), rig)


async def test_a_team_scoped_run_is_held_because_team_approvals_are_not_built() -> None:
    rig = Rig()
    await rig.approve()
    held(await rig.call(context=rig.ctx(knowledge_owner=UserId("the-team"))), rig)


async def test_a_custom_agent_run_matches_the_approval_on_that_custom_agent_only() -> None:
    rig = Rig()
    uuid_a, uuid_b = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    await rig.approve(agent=uuid_a)
    assert (await rig.call(context=rig.ctx(agent_id=f"custom:{uuid_a}")))[0].ok
    rig.ran.clear()
    held(await rig.call(context=rig.ctx(agent_id=f"custom:{uuid_b}")), rig)


async def test_a_tool_that_may_not_be_pre_approved_is_held_even_with_a_row_in_the_store() -> None:
    """Section 5 is checked at call time: a delete never rides a stored row, however it got there."""
    rig = Rig()
    await rig.approve("delete_task")
    held(await rig.call("delete_task"), rig, "delete_task")


async def test_a_read_needs_no_approval_and_is_untouched() -> None:
    rig = Rig()
    result, report = await rig.call("read_thing")
    assert result.ok and report.policy_reason == "policy_ok"


async def test_a_lost_capability_still_denies_the_approved_tool() -> None:
    rig = Rig()
    await rig.approve("gated_write")
    result, report = await rig.call("gated_write", capabilities=())
    assert not result.ok and result.error_kind == "policy_denied" and "gated_write" not in rig.ran
    allowed, _ = await rig.call("gated_write", capabilities=("special",))
    assert allowed.ok, "with the capability the approval does its job"


async def test_a_declarative_rule_that_says_confirm_still_holds_the_approved_call() -> None:
    rules = parse_policy_rules([{"tool": "create_task", "arg": "title", "confirm": ["x"]}])
    rig = Rig(policy=ToolPolicy(rules=rules))
    await rig.approve()
    held(await rig.call(), rig)


async def test_a_declarative_rule_that_says_deny_still_denies_the_approved_call() -> None:
    rules = parse_policy_rules([{"tool": "create_task", "arg": "title", "deny": ["x"]}])
    rig = Rig(policy=ToolPolicy(rules=rules))
    await rig.approve()
    result, _ = await rig.call()
    assert not result.ok and result.error_kind == "policy_denied" and "create_task" not in rig.ran


async def test_the_strict_review_profile_still_holds_the_approved_call() -> None:
    rig = Rig()
    await rig.approve()
    held(await rig.call(context=rig.ctx(autonomy="strict")), rig)


async def test_a_failing_store_means_held_never_allowed() -> None:
    class Broken(InMemoryToolPreapprovalStore):
        async def active(self, *a, **k):
            raise ConnectionError("database down")

    rig = Rig(store=Broken())
    await rig.approve()
    held(await rig.call(), rig)


async def test_no_store_configured_honours_nothing() -> None:
    rig = Rig()
    rig.registry._preapprovals = None
    held(await rig.call(), rig)


async def test_only_the_call_that_was_approved_is_let_through_the_next_one_in_the_run_is_judged_alone() -> None:
    rig = Rig()
    await rig.approve("create_task")
    assert (await rig.call("create_task"))[0].ok
    held(await rig.call("update_task"), rig, "update_task")
    assert (await rig.call("create_task"))[0].ok


async def test_taint_stays_set_after_an_approved_call() -> None:
    rig = Rig()
    await rig.approve()
    ctx = rig.ctx()
    await rig.call(context=ctx)
    assert ctx.tainted is True


class Spy(InMemoryToolPreapprovalStore):
    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    async def active(self, *a, **k):
        self.asked += 1
        return await super().active(*a, **k)


@pytest.mark.parametrize("context_kw", [
    {"unattended": False},                 # an interactive turn, tainted
    {"tainted": False},                    # nothing to waive
    {"unattended": False, "tainted": False},
])
async def test_the_store_is_not_even_asked_unless_the_run_is_unattended_and_tainted(context_kw) -> None:
    spy = Spy()
    rig = Rig(store=spy)
    await rig.approve()
    await rig.call(context=rig.ctx(**context_kw))
    assert spy.asked == 0, "an interactive turn must never reach the store"


async def test_a_read_never_asks_the_store() -> None:
    spy = Spy()
    rig = Rig(store=spy)
    await rig.call("read_thing")
    assert spy.asked == 0


async def test_the_store_is_asked_exactly_once_for_an_admitted_call() -> None:
    spy = Spy()
    rig = Rig(store=spy)
    await rig.approve()
    await rig.call()
    assert spy.asked == 1
