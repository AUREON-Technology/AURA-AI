"""Run history is kept 90 days (DATA-AG-01, KAN-292)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from aura_core.adapters.memory_stores import InMemoryEngineerRunStore
from aura_core.config.settings import ObservabilitySettings
from aura_core.domain.agent_runs import AgentPhase, AgentRun, AgentRunStatus, AgentStep, AgentStepKind
from aura_core.domain.identifiers import AgentRunId, AgentStepId, UserId

ALICE = UserId("alice")


async def _seed(store, at, *, days_ago: int) -> AgentRun:
    created = at - timedelta(days=days_ago)
    run = AgentRun(id=AgentRunId.new(), user_id=ALICE, agent_id="engineer", turn_id="t", correlation_id="c",
                   status=AgentRunStatus.COMPLETED, created_at=created, updated_at=created)
    await store.save_run(run)
    await store.append_step(AgentStep(
        id=AgentStepId.new(), run_id=run.id, user_id=ALICE, seq=0, iteration=1, phase=AgentPhase.EXECUTE,
        kind=AgentStepKind.TOOL_CALL, created_at=created, status="succeeded", tool="git_status"))
    return run


def test_the_default_is_ninety_days_and_zero_keeps(monkeypatch) -> None:
    monkeypatch.delenv("AURA_AGENT_RUN_RETENTION_DAYS", raising=False)
    assert ObservabilitySettings.from_env().agent_run_retention_days == 90
    monkeypatch.setenv("AURA_AGENT_RUN_RETENTION_DAYS", "0")
    assert ObservabilitySettings.from_env().agent_run_retention_days == 0


async def test_the_store_removes_only_runs_older_than_the_cutoff_with_their_steps(clock) -> None:
    store = InMemoryEngineerRunStore()
    now = clock.now()
    old, recent = await _seed(store, now, days_ago=91), await _seed(store, now, days_ago=89)

    assert await store.purge_runs_before(now - timedelta(days=90)) == 1

    assert await store.get_run(old.id, user_id=ALICE) is None
    assert await store.list_steps(old.id, user_id=ALICE) == []
    assert await store.get_run(recent.id, user_id=ALICE) is not None
    assert len(await store.list_steps(recent.id, user_id=ALICE)) == 1


async def test_the_nightly_task_applies_it_and_zero_keeps_everything(container, monkeypatch) -> None:
    import tasks

    async def cached():
        return container

    monkeypatch.setattr(tasks, "_ensure_worker_container", cached)
    now = container.clock.now()
    old = await _seed(container.agent_runs, now, days_ago=91)

    base = container.settings
    container.settings = replace(base, observability=replace(base.observability, agent_run_retention_days=0))
    assert (await tasks._run_retention_purge())["runs_purged"] == 0
    assert await container.agent_runs.get_run(old.id, user_id=ALICE) is not None

    container.settings = base
    assert (await tasks._run_retention_purge())["runs_purged"] == 1


async def test_erasure_still_removes_every_run_at_once(clock) -> None:
    store = InMemoryEngineerRunStore()
    for days in (1, 200):
        await _seed(store, clock.now(), days_ago=days)

    await store.delete_for_user(ALICE)

    assert await store.list_runs(ALICE) == []
