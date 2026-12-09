"""``AIKernel._record_engineer_runs``: durable history for engineer-agent tool outcomes.

Exercised directly against the method rather than a full turn, since the interesting behavior --
which reports get recorded, what fields get extracted, that failures don't fail the turn -- lives
entirely in that one method and does not need a real planner/router/generation pipeline to prove.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters import InMemoryEngineerRunStore
from aura_core.domain.engineering import EngineerRunStatus
from aura_core.domain.identifiers import CorrelationId, PlanId, StepId, TurnId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.domain.tools import ToolCategory, ToolSensitivity, ToolSpec
from aura_core.execution.engine import ExecutionOutcome
from aura_core.kernel.kernel import AIKernel, KernelDependencies, TurnRequest

pytestmark = pytest.mark.asyncio


class _ToolReport:
    def __init__(self, *, call_id, tool, ok, needs_confirmation=False, arguments=None):
        self.call_id = call_id
        self.tool = tool
        self.ok = ok
        self.needs_confirmation = needs_confirmation
        self.arguments = arguments or {}


class _FakeTools:
    """Only the two engineer-agent tools this test cares about are "registered"; anything else
    looks like an unknown tool, matching how a real registry raises for an unregistered name."""

    _SPECS = {
        "github_create_draft_pull_request": ToolSpec(
            name="github_create_draft_pull_request", description="d",
            category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.CONFIDENTIAL,
            side_effecting=True, required_capability="engineer_agent",
        ),
        "github_create_branch": ToolSpec(
            name="github_create_branch", description="d",
            category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.CONFIDENTIAL,
            side_effecting=True, required_capability="engineer_agent",
        ),
        "run_command": ToolSpec(
            name="run_command", description="d",
            category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.CONFIDENTIAL,
            side_effecting=True, required_capability="engineer_agent",
        ),
        "git_diff": ToolSpec(
            name="git_diff", description="d",
            category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.CONFIDENTIAL,
            required_capability="engineer_agent",
        ),
        "calculator": ToolSpec(
            name="calculator", description="d", category=ToolCategory.UTILITY,
        ),
    }

    def spec(self, name: str) -> ToolSpec:
        if name not in self._SPECS:
            raise KeyError(name)
        return self._SPECS[name]


def _kernel(engineer_runs) -> AIKernel:
    return AIKernel(KernelDependencies(
        router=None, prompts=None, context=None, tools=_FakeTools(), engineer_runs=engineer_runs,
    ))


def _outcome(steps: tuple[PlanStep, ...], reports: list[_ToolReport]) -> ExecutionOutcome:
    plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)
    return ExecutionOutcome(plan=plan, results={}, tool_reports=reports, succeeded=True)


class TestRecordEngineerRuns:
    async def test_records_a_successful_pr_with_url_extracted(self) -> None:
        store = InMemoryEngineerRunStore()
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="github_create_draft_pull_request",
            description="open PR",
        ).started().succeeded("Opened draft PR #7: https://github.com/o/r/pull/7", 5.0)
        outcome = _outcome(
            (step,),
            [_ToolReport(call_id="step_s1", tool="github_create_draft_pull_request", ok=True)],
        )
        kernel = _kernel(store)

        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

        runs = await store.list_for_user(UserId("u1"))
        assert len(runs) == 1
        assert runs[0].status == EngineerRunStatus.SUCCEEDED
        assert runs[0].pr_url == "https://github.com/o/r/pull/7"
        assert runs[0].persona == "engineer"
        assert runs[0].tool == "github_create_draft_pull_request"

    async def test_records_branch_from_arguments_not_result_text(self) -> None:
        store = InMemoryEngineerRunStore()
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="github_create_branch",
            description="branch", arguments={"branch": "feature/x", "from_ref": "main"},
        ).started().succeeded("Created branch 'feature/x' on o/r from 'main' (abc1234)", 5.0)
        outcome = _outcome(
            (step,),
            [_ToolReport(
                call_id="step_s1", tool="github_create_branch", ok=True,
                arguments={"branch": "feature/x", "from_ref": "main"},
            )],
        )
        kernel = _kernel(store)

        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

        runs = await store.list_for_user(UserId("u1"))
        assert runs[0].branch == "feature/x"
        assert runs[0].commit_sha == "abc1234"

    @pytest.mark.parametrize(("exit_code", "expected"), [
        (0, EngineerRunStatus.SUCCEEDED),
        (2, EngineerRunStatus.FAILED),
        (-9, EngineerRunStatus.FAILED),
    ])
    async def test_a_command_is_recorded_by_its_exit_code(self, exit_code, expected) -> None:
        """``run_command`` returns its exit code in the result text rather than raising, so the
        tool call itself "succeeds" for any exit. The history must still say the command failed
        (audit 2026-12-08, ENG-B04): a red build shown as a green row is a false success."""
        store = InMemoryEngineerRunStore()
        args = {"command": "pytest -q"}
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="run_command", description="test",
            arguments=args,
        ).started().succeeded(
            f"exit_code={exit_code}\n--- stdout ---\n\n--- stderr ---\nboom", 5.0,
        )
        outcome = _outcome(
            (step,), [_ToolReport(call_id="step_s1", tool="run_command", ok=True, arguments=args)],
        )

        await _kernel(store)._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

        runs = await store.list_for_user(UserId("u1"))
        assert runs[0].status == expected
        assert runs[0].blocks[0]["exit_code"] == exit_code

    async def test_a_git_diff_row_never_stores_a_secret_file_s_body(self) -> None:
        """ENG-B06 (audit 2026-12-08): neither the stored diff, its blocks nor the transcript
        keeps a ``.env``'s hunks; the other files of the same diff are kept."""
        store = InMemoryEngineerRunStore()
        diff = (
            "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n"
            "diff --git a/.env b/.env\n--- a/.env\n+++ b/.env\n@@ -1 +1 @@\n"
            "-TOKEN=old-not-real\n+TOKEN=new-not-real"
        )
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="git_diff", description="diff",
        ).started().succeeded(diff, 5.0)
        outcome = _outcome((step,), [_ToolReport(call_id="step_s1", tool="git_diff", ok=True)])

        await _kernel(store)._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

        run = (await store.list_for_user(UserId("u1")))[0]
        stored = " ".join([run.diff or "", run.sandbox_transcript or ""]
                          + [str(b.get("diff") or "") for b in run.blocks])
        assert "new-not-real" not in stored and "old-not-real" not in stored
        assert "+b" in (run.diff or "")

    async def test_a_pending_confirmation_records_as_pending_not_failed(self) -> None:
        store = InMemoryEngineerRunStore()
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="github_create_draft_pull_request",
            description="open PR",
        ).started().failed("confirmation_required", 1.0)
        outcome = _outcome(
            (step,),
            [_ToolReport(
                call_id="step_s1", tool="github_create_draft_pull_request", ok=False,
                needs_confirmation=True,
            )],
        )
        kernel = _kernel(store)

        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

        runs = await store.list_for_user(UserId("u1"))
        assert runs[0].status == EngineerRunStatus.PENDING

    async def test_non_engineer_tools_are_not_recorded(self) -> None:
        store = InMemoryEngineerRunStore()
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="calculator", description="add",
        ).started().succeeded("4", 1.0)
        outcome = _outcome((step,), [_ToolReport(call_id="step_s1", tool="calculator", ok=True)])
        kernel = _kernel(store)

        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "orchestrator", outcome,
        )

        assert await store.list_for_user(UserId("u1")) == []

    async def test_no_store_configured_is_a_silent_no_op(self) -> None:
        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="github_create_draft_pull_request",
            description="open PR",
        ).started().succeeded("Opened draft PR #1: https://github.com/o/r/pull/1", 1.0)
        outcome = _outcome(
            (step,),
            [_ToolReport(call_id="step_s1", tool="github_create_draft_pull_request", ok=True)],
        )
        kernel = _kernel(engineer_runs=None)

        # Must not raise -- absence of the store means this feature is simply off.
        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )

    async def test_a_store_write_failure_does_not_raise(self) -> None:
        class _BoomStore:
            async def record(self, run):
                raise RuntimeError("boom")

        step = PlanStep(
            id=StepId("s1"), kind=StepKind.TOOL, tool="github_create_draft_pull_request",
            description="open PR",
        ).started().succeeded("Opened draft PR #1: https://github.com/o/r/pull/1", 1.0)
        outcome = _outcome(
            (step,),
            [_ToolReport(call_id="step_s1", tool="github_create_draft_pull_request", ok=True)],
        )
        kernel = _kernel(_BoomStore())

        await kernel._record_engineer_runs(
            TurnRequest(message="m", user_id=UserId("u1")),
            TurnId("t1"), CorrelationId("c1"), "engineer", outcome,
        )
