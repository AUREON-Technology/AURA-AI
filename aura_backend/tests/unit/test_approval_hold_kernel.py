"""The kernel's side of the approval hold (ADR-072 WP-06): which turns get the 24 h window, that a
held turn is recorded, and that Approve restores (or refuses) *before* the confirmation is spent.

Real kernel, real confirmation store, in-memory substrate (``tests/conftest.py``'s ``container``);
only the workspace manager is a stand-in, because the cloud runner has its own tests
(``test_approval_hold.py``). The planner is scripted, as in ``test_confirmation_binding.py``.
"""

from __future__ import annotations

import dataclasses
import time
from datetime import datetime, timezone

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import ApprovalHoldSettings
from aura_core.domain.approval_holds import WorkspaceLostError
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.errors import ConfirmationInvalidError
from aura_core.domain.identifiers import UserId
from aura_core.execution.approval_holds import ApprovalHoldRegistry
from aura_core.tools.approval_holds import ApprovalHoldCoordinator

from .test_confirmation_binding import (
    USER,
    _Calls,
    _confirm_tool,
    _plan,
    _register,
    _ScriptedPlanner,
    _step,
    _turn,
    calls,  # noqa: F401 (fixture)
)

DAY = 86_400
CAPS = ("engineer_agent",)  # what makes the "engineer" persona resolve


class FakeManager:
    """What the coordinator asks of ``WorkspaceManager``, recording what it was asked."""

    saves_on_turn_end = True

    def __init__(self) -> None:
        self.saved: list[list[str]] = []
        self.restored: list[str] = []
        self.lost: set[str] = set()

    def turn_workspaces(self, correlation_id):  # every turn used one workspace
        return UserId(USER.value), ("ana/app",)

    async def end_turn(self, user_id, repos):
        self.saved.append(list(repos))
        return {"saved": list(repos), "failed": []}

    def forget_turn(self, correlation_id) -> None:
        pass

    async def checkpoints_of(self, user_id, repos):
        return {r: "ws-checkpoint" for r in repos}

    async def restore(self, user_id, repo, *, require_saved, correlation_id=None):
        if repo in self.lost:
            raise WorkspaceLostError("gone")
        self.restored.append(repo)
        return "restored"


@pytest.fixture
def wired(container):
    manager = FakeManager()
    settings = ApprovalHoldSettings(enabled=True, release_retry_s=0.0)
    clock = FrozenClock()  # the hold's own clock: the confirmation's cache TTL stays on wall time
    registry = ApprovalHoldRegistry(container.cache_backend, clock=clock.now)
    coordinator = ApprovalHoldCoordinator(
        registry, manager, settings=settings, clock=clock.now,
        confirmations=container.tool_confirmations)
    container.kernel._deps.approval_holds = coordinator
    return coordinator, registry, manager, clock


def _record_ttl_s(container, approval_id: str) -> float:
    token = approval_id.split(".")[1]
    expires_at, _ = container.cache_backend._data[f"tool-confirm:pending:v1:{token}"]
    return expires_at - time.time()


def _t(message: str = "please do the thing", *, agent: str, **extra):
    return _turn(message, agent=agent, capabilities=CAPS if agent == "engineer" else (), **extra)


async def _held(container, calls, *, agent: str):
    await container.startup()
    await container.engineer_consent.accept(
        USER, ENGINEER_CONSENT_NOTICE_VERSION, at=datetime(2026, 11, 17, tzinfo=timezone.utc))
    _register(container, calls)
    from aura_core.adapters.coding_fakes import InMemorySandboxRunner

    container.sandbox_runner._fallback = InMemorySandboxRunner()  # as _loop_harness.ready_engineer
    # A confirm-gated tool the Engineer persona is granted (a stand-in: no sandbox here).
    container.tools.register(_confirm_tool(calls, "git_push"), overwrite=True)
    echo = container.router.get("echo")  # as tests/unit/_loop_harness.py: the Engineer's catalogue is large
    echo._capabilities = dataclasses.replace(echo.capabilities, context_window=32_768)
    container.kernel._deps.planner = _ScriptedPlanner(_plan(_step("s1", "git_push", "A")))
    result = await container.kernel.run(_t(agent=agent))
    (pending,) = result.pending_tool_calls
    return result, pending


class TestWhichHoldsWaitADay:
    async def test_an_engineer_hold_waits_24_hours_and_is_recorded(self, container, calls, wired) -> None:
        _, registry, _, _ = wired

        _, pending = await _held(container, calls, agent="engineer")

        assert 86_300 < _record_ttl_s(container, pending["approval_id"]) <= DAY
        hold = await registry.get(pending["approval_id"].split(".")[1])
        assert hold is not None and (hold.expires_at - hold.created_at).total_seconds() == DAY
        assert hold.session_id == "conv-1" and hold.owner_id == USER.value

    async def test_a_copilot_hold_stays_one_hour_and_is_not_recorded(self, container, calls, wired) -> None:
        _, registry, _, _ = wired

        _, pending = await _held(container, calls, agent="orchestrator")

        assert 3500 < _record_ttl_s(container, pending["approval_id"]) <= 3600
        assert await registry.get(pending["approval_id"].split(".")[1]) is None

    async def test_with_the_flag_off_an_engineer_hold_is_unchanged(self, container, calls) -> None:
        assert container.kernel._deps.approval_holds is None  # the default

        _, pending = await _held(container, calls, agent="engineer")

        assert 3500 < _record_ttl_s(container, pending["approval_id"]) <= 3600


class TestApproveThroughTheKernel:
    async def test_approve_restores_first_and_then_runs_exactly_the_approved_call(
        self, container, calls, wired
    ) -> None:
        _, _, manager, _ = wired
        _, pending = await _held(container, calls, agent="engineer")
        planner = container.kernel._deps.planner
        planner.plan_to_return = _plan(_step("s1", "git_push", "B"))  # the model would now say B

        resumed = await container.kernel.run(
            _t("ok", agent="engineer", approval_ids=(pending["approval_id"],)))

        assert manager.restored == ["ana/app"]
        assert calls.ran == [("git_push", "A")]
        assert planner.asked == 1 and resumed.pending_tool_calls == ()

    async def test_a_lost_workspace_refuses_before_anything_runs_or_is_spent(
        self, container, calls, wired
    ) -> None:
        _, registry, manager, _ = wired
        _, pending = await _held(container, calls, agent="engineer")
        manager.lost.add("ana/app")
        token = pending["approval_id"].split(".")[1]

        refused = await container.kernel.run(
            _t("ok", agent="engineer", approval_ids=(pending["approval_id"],)))

        assert refused.telemetry.error_kind == "confirmation_invalid"
        assert refused.error_details == {"reason": "workspace_lost"}
        assert calls.ran == []
        assert (await registry.get(token)).state == "lost"
        # The confirmation itself was not consumed by the refusal.
        assert await container.cache_backend.get(f"tool-confirm:pending:v1:{token}") is not None

    async def test_an_expired_hold_says_expired_and_runs_nothing(self, container, calls, wired) -> None:
        _, _, _, clock = wired
        _, pending = await _held(container, calls, agent="engineer")
        clock.advance(25 * 3600)

        refused = await container.kernel.run(
            _t("ok", agent="engineer", approval_ids=(pending["approval_id"],)))

        assert refused.telemetry.error_kind == "confirmation_invalid"
        assert refused.error_details["reason"] == "approval_expired"
        assert "expired_at" in refused.error_details
        assert calls.ran == []

    async def test_the_stream_names_the_reason_in_its_error_frame(self, container, calls, wired) -> None:
        _, _, manager, _ = wired
        _, pending = await _held(container, calls, agent="engineer")
        manager.lost.add("ana/app")

        frames = [f async for f in container.kernel.stream(
            _t("ok", agent="engineer", approval_ids=(pending["approval_id"],)))]

        (error,) = [f for f in frames if f.get("type") == "error"]
        assert error["error"] == "confirmation_invalid" and error["details"]["reason"] == "workspace_lost"
        assert calls.ran == []

    async def test_approve_at_23_hours_succeeds(self, container, calls, wired) -> None:
        _, _, _, clock = wired
        _, pending = await _held(container, calls, agent="engineer")
        clock.advance(23 * 3600)

        result = await container.kernel.run(
            _t("ok", agent="engineer", approval_ids=(pending["approval_id"],)))

        assert calls.ran == [("git_push", "A")]
        assert result.telemetry.outcome.value == "success"
