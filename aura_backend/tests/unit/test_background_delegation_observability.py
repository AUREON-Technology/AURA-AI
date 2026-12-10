"""WP-09 (NFR-002, NFR-003): background delegation is measurable, traceable, and not cut short.

* every submit, terminal status and cap refusal ticks ``agent_background_tasks_total{event}`` once;
* a task record names the turn that asked for it and the child turn that ran it;
* with background delegation on, the task deadline cannot be shorter than the Engineer loop's own
  deadline plus 60 s, or a child is cut off before its loop can stop by itself (G-18).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.agents.tasks import AgentTaskLimitError, AgentTaskManager, TaskResult
from aura_core.config import load_settings
from aura_core.domain.identifiers import UserId
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.metrics import Metrics
from aura_core.ports.runtime import ToolContext
from aura_core.tools.delegation import build_delegation_tools

ALICE = UserId("alice-obs")


def _metrics() -> Metrics:
    metrics = Metrics(enabled=True, namespace="t")  # a private registry per test
    if not metrics.enabled:
        pytest.skip("prometheus_client is not installed")
    return metrics


def event(metrics: Metrics, name: str) -> float:
    return metrics.registry.get_sample_value("t_agent_background_tasks_total", {"event": name}) or 0.0


def _manager(metrics: Metrics, **kw) -> AgentTaskManager:
    cache = InMemoryCache(max_entries=1024, default_ttl_s=3600)
    return AgentTaskManager(cache, metrics=metrics, poll_s=0.01, **kw)


async def _ok() -> TaskResult:
    return TaskResult(ok=True, text="done")


async def _fail() -> TaskResult:
    return TaskResult(ok=False, error="nope")


async def _hold() -> TaskResult:
    await asyncio.sleep(30)
    return TaskResult(ok=True)


class TestMetrics:
    async def test_a_task_that_succeeds_counts_submitted_then_succeeded(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics)
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_ok)
        await manager.drain()
        assert (event(metrics, "submitted"), event(metrics, "succeeded")) == (1, 1)
        assert event(metrics, "failed") == event(metrics, "cancelled") == 0

    async def test_a_task_that_fails_counts_failed(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics)
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_fail)
        await manager.drain()
        assert (event(metrics, "submitted"), event(metrics, "failed")) == (1, 1)

    async def test_a_deadline_counts_failed(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics, deadline_s=1.0)
        manager._deadline_s = 0.05  # the constructor floors the deadline at 1 s; a test must not wait that long
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_hold)
        await manager.drain()
        assert event(metrics, "failed") == 1

    async def test_a_cancel_counts_once(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics)
        task = await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_hold)
        await manager.cancel("a", task.id)
        await manager.drain()
        assert event(metrics, "cancelled") == 1, "the cancel and the runner's own handler must not both count"

    async def test_a_shutdown_counts_interrupted_not_cancelled(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics)
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_hold)
        await manager.shutdown()
        assert (event(metrics, "interrupted"), event(metrics, "cancelled")) == (1, 0)

    async def test_a_refusal_for_the_owners_cap_counts_and_does_not_count_a_submit(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics, per_user=1)
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_hold)
        with pytest.raises(AgentTaskLimitError):
            await manager.submit(owner_id="a", agent_id="research_agent", subtask="y", runner=_hold)
        assert (event(metrics, "submitted"), event(metrics, "refused_user")) == (1, 1)
        await manager.shutdown()

    async def test_a_refusal_for_the_global_cap_counts(self) -> None:
        metrics = _metrics()
        manager = _manager(metrics, global_cap=1, per_user=5)
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_hold)
        with pytest.raises(AgentTaskLimitError):
            await manager.submit(owner_id="b", agent_id="research_agent", subtask="y", runner=_hold)
        assert event(metrics, "refused_global") == 1
        await manager.shutdown()

    async def test_no_metrics_is_a_working_manager(self) -> None:
        manager = AgentTaskManager(InMemoryCache(max_entries=64, default_ttl_s=60))
        await manager.submit(owner_id="a", agent_id="research_agent", subtask="x", runner=_ok)
        await manager.drain()


class TestParentRunLink:
    async def test_the_record_keeps_both_ids_and_survives_a_round_trip(self) -> None:
        manager = _manager(_metrics())
        task = await manager.submit(
            owner_id="a", agent_id="research_agent", subtask="x", runner=_ok,
            parent_run_id="parent-1", run_id="parent-1:ab12cd34",
        )
        await manager.drain()
        read = await manager.get("a", task.id)
        assert (read.parent_run_id, read.run_id) == ("parent-1", "parent-1:ab12cd34")

    async def test_a_record_written_before_the_fields_existed_still_reads(self) -> None:
        from aura_core.agents.tasks import AgentTask

        old = {"id": "at_1", "owner_id": "a", "agent_id": "x", "subtask": "s", "status": "succeeded",
               "created_at": 1.0, "deadline_at": 2.0}
        task = AgentTask.from_dict(old)
        assert (task.parent_run_id, task.run_id) == ("", "")

    async def test_delegate_to_agent_records_the_calling_turn_and_the_child_turn(self) -> None:
        seen: list = []

        class Kernel:
            async def run(self, request):
                seen.append(request)
                return SimpleNamespace(text="ok", needs_confirmation=(), pending_tool_calls=(), tool_calls=(),
                                       plan_summary=())

        manager = _manager(_metrics())
        tools = {t.spec.name: t for t in build_delegation_tools(
            agents=build_default_agent_registry(), kernel=lambda: Kernel(), tasks=manager)}
        context = ToolContext(user_id=ALICE, correlation_id="turn-42", deadline_s=30.0, agent_id="orchestrator",
                              capabilities=(), delegation_depth=0, session_id="s")
        await tools["delegate_to_agent"].execute(
            {"target_agent_id": "research_agent", "subtask": "look", "background": True}, context)
        await manager.drain()
        (task,) = await manager.list(str(ALICE))
        assert task.parent_run_id == "turn-42"
        assert task.run_id.startswith("turn-42:") and task.run_id == str(seen[0].correlation_id)


class TestDeadlineValidator:
    def _load(self, monkeypatch, **env):
        for key in ("AURA_REASONING_BACKGROUND_DELEGATION", "AURA_REASONING_AGENT_TASK_DEADLINE_S",
                    "AURA_REASONING_ENGINEER_LOOP_DEADLINE_S"):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return load_settings(refresh=True, validate=True)

    def test_the_default_clears_the_engineer_loop_deadline(self) -> None:
        s = load_settings(refresh=True, validate=False)
        assert s.reasoning.agent_task_deadline_s >= s.reasoning.engineer_loop_deadline_s + 60

    def test_on_with_the_default_deadline_boots(self, monkeypatch) -> None:
        self._load(monkeypatch, AURA_REASONING_BACKGROUND_DELEGATION="true")

    def test_on_with_a_short_deadline_is_refused(self, monkeypatch) -> None:
        from aura_core.domain.errors import ConfigurationError

        with pytest.raises(ConfigurationError) as caught:
            self._load(monkeypatch, AURA_REASONING_BACKGROUND_DELEGATION="true",
                       AURA_REASONING_AGENT_TASK_DEADLINE_S="900")
        problems = caught.value.details["problems"]
        assert any("AURA_REASONING_AGENT_TASK_DEADLINE_S" in p for p in problems), problems

    def test_off_a_short_deadline_is_not_a_problem(self, monkeypatch) -> None:
        self._load(monkeypatch, AURA_REASONING_AGENT_TASK_DEADLINE_S="900")

    def test_a_shorter_loop_deadline_makes_a_shorter_task_deadline_valid(self, monkeypatch) -> None:
        self._load(monkeypatch, AURA_REASONING_BACKGROUND_DELEGATION="true",
                   AURA_REASONING_AGENT_TASK_DEADLINE_S="900", AURA_REASONING_ENGINEER_LOOP_DEADLINE_S="600")


def test_compose_defaults_match_settings() -> None:
    import re
    from pathlib import Path

    deploy = Path(__file__).resolve().parents[3] / "deploy"
    expected = int(load_settings(refresh=True, validate=False).reasoning.agent_task_deadline_s)
    for name in ("docker-compose.prod.yml", "docker-compose.dev.yml"):
        text = (deploy / name).read_text(encoding="utf-8")
        found = re.findall(
            r"AURA_REASONING_AGENT_TASK_DEADLINE_S: \$\{AURA_REASONING_AGENT_TASK_DEADLINE_S:-(\d+)\}", text)
        assert found == [str(expected)], name
