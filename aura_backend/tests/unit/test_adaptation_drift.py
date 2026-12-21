"""Adaptation upgrade, tiers 2 and 4: background jobs and the drift watch.

The impact tests run the reference HR pilot's blueprint against the pilot catalogue with the
recorded "add", "drop" and "rename" changes (``scripts/pilot_twin_goldens.py``). The watch and job
tests use the in-memory stores, the real lifecycle store and a twin service stub that serves those
same twins.
"""

from __future__ import annotations

import asyncio
import importlib.util
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from aura_core.adaptation.drift import DriftWatch, blueprint_impact
from aura_core.adaptation.jobs import AdaptationJobs
from aura_core.adaptation.runtime import GeneratedReadTool
from aura_core.adapters.memory_adaptation import InMemoryAdaptationOpsStore, InMemoryBlueprintStore
from aura_core.domain.adaptation_ops import DriftState, JobKind, JobState
from aura_core.domain.blueprint import BlueprintState
from aura_core.domain.compilation import BlueprintRecord
from aura_core.domain.errors import ConflictError, ToolExecutionError, ValidationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.templates import ReadTemplate, SqlColumn, SqlSelect, TemplateKind
from aura_core.domain.tools import ToolSpec
from aura_core.ports.runtime import ToolContext

BACKEND = Path(__file__).resolve().parents[2]


def _goldens():
    spec = importlib.util.spec_from_file_location("pilot_twin_goldens", BACKEND / "scripts" / "pilot_twin_goldens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GOLDENS = _goldens()
HR = GOLDENS.compile_pilot("hr")
BASE = GOLDENS.twin_for("hr")


def _changed(change: str, version: int = 2):
    return GOLDENS.twin_for("hr", version=version, cat=GOLDENS.CHANGES[change](GOLDENS.catalog("hr")))


def _effects(impact) -> dict[str, str]:
    return {t["tool"]: t["effect"] for t in impact["affected_tools"]}


# ------------------------------------------------------------------------------- impact


class TestImpact:
    def test_an_unchanged_system_has_no_impact(self) -> None:
        impact = blueprint_impact(HR.blueprint, BASE, GOLDENS.twin_for("hr", version=2))
        assert impact["changes"] == [] and impact["affected_tools"] == [] and impact["documents"] == []

    def test_an_added_table_pauses_nothing(self) -> None:
        impact = blueprint_impact(HR.blueprint, BASE, _changed("add"))
        assert any(c["change"] == "added" and c["name"] == "trainings" for c in impact["changes"])
        assert not any(c["change"] in ("removed", "renamed") for c in impact["changes"])
        assert "paused" not in _effects(impact).values()

    def test_a_dropped_table_pauses_the_tools_that_read_it(self) -> None:
        impact = blueprint_impact(HR.blueprint, BASE, _changed("drop"))
        paused = {name for name, effect in _effects(impact).items() if effect == "paused"}
        assert paused and all("asset" in name for name in paused)
        assert any(c["change"] == "removed" and c["name"] == "assets" for c in impact["changes"])

    def test_a_renamed_table_and_column_pause_their_tools_and_say_what_they_became(self) -> None:
        impact = blueprint_impact(HR.blueprint, BASE, _changed("rename"))
        paused = {name for name, effect in _effects(impact).items() if effect == "paused"}
        assert any("attendance" in name for name in paused)
        assert any("employees" in name for name in paused)  # full_name is read by the employee tools
        renamed = [c for c in impact["changes"] if c["change"] == "renamed"]
        assert any(c["name"] == "attendance" and c["new_name"] == "time_entries" for c in renamed)
        assert all(name.startswith("bp1_") for name in _effects(impact))


# ------------------------------------------------------------------------------- the watch


class Clock:
    def __init__(self) -> None:
        from datetime import datetime, timezone

        self.at = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    def now(self):
        return self.at


class Twins:
    """Serves the base twin as version 1 and whichever twin the test puts next."""

    def __init__(self) -> None:
        self.twins = {1: BASE}
        self.next = None

    async def snapshot(self, *, by, budget, progress=None, connector_ids=None):
        if progress is not None:
            await progress(step="discover", done=0, total=1)
        if self.next is None:
            latest = max(self.twins)
        else:
            latest = max(self.twins) + 1
            self.twins[latest] = self.next
            self.next = None
        return SimpleNamespace(version=SimpleNamespace(version=latest), created=True)

    async def get(self, version):
        twin = self.twins.get(version)
        return (SimpleNamespace(version=version), twin) if twin is not None else None


class Compiler:
    def __init__(self) -> None:
        self.calls = []

    async def compile(self, twin_version, *, by, role_bindings=None, allow_personal=()):
        self.calls.append((twin_version, by, tuple(allow_personal)))
        return SimpleNamespace(version=2, summary=lambda: {"version": 2})


async def _live_store(compiled=None) -> InMemoryBlueprintStore:
    store = InMemoryBlueprintStore()
    HR_ = compiled or HR
    bp = HR_.blueprint
    record = BlueprintRecord(
        project_id=bp.project.id, version=1, state=BlueprintState.APPROVED, digest=bp.digest,
        gate="ungated", approval_id="approval-1",
        created_at="2026-12-20T00:00:00+00:00", created_by="sa@example.com",
        plan_digest="sha256:" + "1" * 64, registry_digest="sha256:" + "2" * 64,
        blueprint=bp, suites=HR_.suites, dropped=HR_.dropped,
    )
    await store.append(record)
    await store.activate(bp.project.id, 1, by="sa@example.com", at="2026-12-20T00:00:00+00:00")
    return store


@pytest.fixture
async def watch():
    twins, compiler = Twins(), Compiler()
    store = InMemoryAdaptationOpsStore()
    drift = DriftWatch(project_id=HR.blueprint.project.id, twins=twins, blueprints=await _live_store(), store=store,
                       compiler=compiler, clock=Clock())
    return SimpleNamespace(drift=drift, twins=twins, compiler=compiler, store=store)


class TestWatch:
    async def test_no_live_blueprint_means_nothing_to_compare(self) -> None:
        drift = DriftWatch(project_id="p0", twins=Twins(), blueprints=InMemoryBlueprintStore(),
                           store=InMemoryAdaptationOpsStore(), compiler=Compiler(), clock=Clock())
        assert (await drift.check(by="drift-watch"))["state"] == "no_live_blueprint"

    async def test_a_clean_check_records_nothing(self, watch) -> None:
        result = await watch.drift.check(by="drift-watch")
        assert result["state"] == "clean"
        assert await watch.drift.findings() == []

    async def test_drift_opens_a_finding_and_pauses_its_tools(self, watch) -> None:
        watch.twins.next = _changed("drop")
        result = await watch.drift.check(by="drift-watch")
        assert result["state"] == "drift" and result["finding"]["paused_tools"] > 0
        finding = (await watch.drift.findings(state=DriftState.OPEN))[0]
        paused = sorted(finding.paused_tools)
        assert paused and all(watch.drift.is_paused(name) for name in paused)
        assert not watch.drift.is_paused("bp1_lookup_employees")

    async def test_dismissing_resumes_the_tools_and_cannot_be_repeated(self, watch) -> None:
        watch.twins.next = _changed("drop")
        await watch.drift.check(by="drift-watch")
        finding = (await watch.drift.findings(state=DriftState.OPEN))[0]
        dismissed = await watch.drift.dismiss(finding.id, by="sa@example.com")
        assert dismissed.state is DriftState.DISMISSED and dismissed.decided_by == "sa@example.com"
        assert not any(watch.drift.is_paused(name) for name in finding.paused_tools)
        with pytest.raises(ConflictError, match="already decided"):
            await watch.drift.dismiss(finding.id, by="sa@example.com")
        # The same live version and twin is not reopened by the next check.
        assert (await watch.drift.check(by="drift-watch"))["state"] == "already_decided"

    async def test_compiling_from_a_finding_proposes_a_version_and_keeps_tools_paused(self, watch) -> None:
        watch.twins.next = _changed("drop")
        await watch.drift.check(by="drift-watch")
        finding = (await watch.drift.findings(state=DriftState.OPEN))[0]
        compiled, record = await watch.drift.compile(finding.id, by="sa@example.com", allow_personal=["x"])
        assert compiled.state is DriftState.COMPILED and compiled.compiled_version == 2
        assert watch.compiler.calls == [(finding.to_twin, "sa@example.com", ("x",))]
        assert all(watch.drift.is_paused(name) for name in finding.paused_tools)

    async def test_compiling_without_choices_keeps_the_live_versions_choices(self) -> None:
        from aura_core.adaptation.compiler import compile_blueprint
        from aura_core.adaptation.planner import CapabilityRegistry, plan_capabilities
        from aura_core.domain.ausm import ElementKind

        employees = next(e.id for e in BASE.of_kind(ElementKind.ENTITY) if e.properties.get("identifier") == "employees")
        plan = plan_capabilities(BASE, CapabilityRegistry.from_directory())
        allowing = compile_blueprint(BASE, plan, connectors=GOLDENS.connector_refs("hr"), version=1,
                                     name="Reference hr", allow_personal=[employees])
        twins, compiler = Twins(), Compiler()
        drift = DriftWatch(project_id=HR.blueprint.project.id, twins=twins, blueprints=await _live_store(allowing),
                           store=InMemoryAdaptationOpsStore(), compiler=compiler, clock=Clock())
        twins.next = _changed("add")
        await drift.check(by="drift-watch")
        finding = (await drift.findings(state=DriftState.OPEN))[0]
        await drift.compile(finding.id, by="sa@example.com")
        assert compiler.calls == [(finding.to_twin, "sa@example.com", (employees,))]

    async def test_compiling_the_default_hr_version_allows_nothing(self, watch) -> None:
        watch.twins.next = _changed("drop")
        await watch.drift.check(by="drift-watch")
        finding = (await watch.drift.findings(state=DriftState.OPEN))[0]
        await watch.drift.compile(finding.id, by="sa@example.com")
        assert watch.compiler.calls == [(finding.to_twin, "sa@example.com", ())]

    async def test_a_change_that_was_undone_resolves_the_finding(self, watch) -> None:
        watch.twins.next = _changed("drop")
        await watch.drift.check(by="drift-watch")
        watch.twins.next = BASE
        result = await watch.drift.check(by="drift-watch")
        assert result == {"state": "clean", "twin_version": 3, "resolved": 1}
        assert (await watch.drift.findings())[0].state is DriftState.RESOLVED
        assert await watch.drift.refresh() == frozenset()


class TestPausedTool:
    async def test_a_paused_tool_refuses_before_reading(self) -> None:
        reads = []

        async def open_connector(connector_id):
            reads.append(connector_id)
            raise AssertionError("a paused tool must not open its connector")

        template = ReadTemplate("t", "hr-db", TemplateKind.SQL, sql=SqlSelect("public", "assets",
                                                                             columns=(SqlColumn("id", "id"),)))
        tool = GeneratedReadTool(ToolSpec(name="bp1_list_assets", description="d"), template, open_connector,
                                 paused=lambda name: name == "bp1_list_assets")
        context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0,
                              allowed_tools=frozenset({"bp1_list_assets"}))
        with pytest.raises(ToolExecutionError, match="paused"):
            await tool.execute({}, context)
        assert reads == []


# ------------------------------------------------------------------------------- jobs


def _jobs(handlers, clock=None, store=None) -> AdaptationJobs:
    return AdaptationJobs(project_id="p0", store=store or InMemoryAdaptationOpsStore(), clock=clock or Clock(),
                          handlers=handlers, heartbeat_s=0.01, stale_after_s=60)


class TestJobs:
    async def test_a_job_runs_in_the_background_and_records_progress_and_result(self) -> None:
        async def handler(params, by, progress):
            await progress(step="discover", done=1, total=2)
            return {"version": 3, "by": by, "params": dict(params)}

        jobs = _jobs({JobKind.SNAPSHOT: handler})
        job = await jobs.start(JobKind.SNAPSHOT, by="sa@example.com", params={"connector_ids": ["hr-db"]})
        assert job.state is JobState.QUEUED
        done = await jobs.wait(job.id)
        assert done.state is JobState.SUCCEEDED and done.finished_at is not None
        assert done.result == {"version": 3, "by": "sa@example.com", "params": {"connector_ids": ["hr-db"]}}
        assert done.progress["step"] == "discover" and done.progress["total"] == 2

    async def test_one_active_job_per_kind(self) -> None:
        gate = asyncio.Event()

        async def slow(params, by, progress):
            await gate.wait()
            return {}

        jobs = _jobs({JobKind.SNAPSHOT: slow, JobKind.DRIFT_CHECK: slow})
        first = await jobs.start(JobKind.SNAPSHOT, by="a")
        with pytest.raises(ConflictError, match="already running"):
            await jobs.start(JobKind.SNAPSHOT, by="b")
        other = await jobs.start(JobKind.DRIFT_CHECK, by="c")  # another kind is independent
        gate.set()
        assert (await jobs.wait(first.id)).state is JobState.SUCCEEDED
        assert (await jobs.wait(other.id)).state is JobState.SUCCEEDED
        await jobs.start(JobKind.SNAPSHOT, by="b")  # free again once it finished

    async def test_a_failure_is_recorded_with_a_safe_reason(self) -> None:
        async def broken(params, by, progress):
            raise ValidationError("no active connectors to snapshot")

        async def crashed(params, by, progress):
            raise RuntimeError("password=hunter2 leaked by a vendor")

        jobs = _jobs({JobKind.SNAPSHOT: broken, JobKind.EVALUATE: crashed})
        failed = await jobs.wait((await jobs.start(JobKind.SNAPSHOT, by="a")).id)
        assert failed.state is JobState.FAILED and failed.error == "validation_error: no active connectors to snapshot"
        crashed_job = await jobs.wait((await jobs.start(JobKind.EVALUATE, by="a")).id)
        assert crashed_job.state is JobState.FAILED and crashed_job.error == "internal_error:RuntimeError"
        assert "hunter2" not in str(crashed_job.as_dict())

    async def test_cancel_stops_the_job(self) -> None:
        started = asyncio.Event()

        async def waits(params, by, progress):
            started.set()
            await asyncio.sleep(30)
            return {}

        jobs = _jobs({JobKind.DRIFT_CHECK: waits})
        job = await jobs.start(JobKind.DRIFT_CHECK, by="a")
        await started.wait()
        await jobs.cancel(job.id, by="a")
        assert (await jobs.wait(job.id)).state is JobState.CANCELLED
        with pytest.raises(ConflictError, match="already finished"):
            await jobs.cancel(job.id, by="a")

    async def test_a_job_whose_worker_stopped_reads_back_interrupted(self) -> None:
        store, clock = InMemoryAdaptationOpsStore(), Clock()

        async def never(params, by, progress):
            await asyncio.sleep(30)
            return {}

        other_worker = _jobs({JobKind.SNAPSHOT: never}, clock=clock, store=store)
        job = await other_worker.start(JobKind.SNAPSHOT, by="a")
        await asyncio.sleep(0)
        this_worker = _jobs({JobKind.SNAPSHOT: never}, clock=clock, store=store)
        clock.at += timedelta(minutes=5)
        found = await this_worker.get(job.id)
        assert found.state is JobState.INTERRUPTED and found.error == "worker_stopped"
        await other_worker.shutdown()

    async def test_a_scheduled_start_skips_when_a_recent_job_exists(self) -> None:
        async def quick(params, by, progress):
            return {}

        clock = Clock()
        jobs = _jobs({JobKind.DRIFT_CHECK: quick}, clock=clock)
        first = await jobs.try_start(JobKind.DRIFT_CHECK, by="drift-watch", not_since=clock.now() - timedelta(hours=6))
        assert first is not None
        await jobs.wait(first.id)
        assert await jobs.try_start(JobKind.DRIFT_CHECK, by="drift-watch",
                                    not_since=clock.now() - timedelta(hours=6)) is None
        clock.at += timedelta(hours=7)
        assert await jobs.try_start(JobKind.DRIFT_CHECK, by="drift-watch",
                                    not_since=clock.now() - timedelta(hours=6)) is not None


# ------------------------------------------------------------------------------- HTTP


def test_jobs_and_the_drift_inbox_through_the_api(monkeypatch) -> None:
    import json
    import time

    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.config.settings import load_settings
    from aura_core.container import Container
    from aura_core.domain.discovery import DiscoveryReport
    from aura_core.domain.serialization import from_data

    monkeypatch.setenv("AURA_ADAPTATION_ENABLED", "true")
    container = Container(load_settings(refresh=True, validate=False))
    reports = {}
    for kind in ("postgres", "openapi"):
        report = from_data(DiscoveryReport, json.loads(
            (BACKEND / "tests" / "fixtures" / "pilots" / "hr" / "golden" / f"discovery_{kind}.json").read_text()))
        reports[report.source_id] = report

    class Discovery:
        async def discover(self, connector_id, *, budget, by):
            return reports[connector_id]

    class Records:
        async def list(self, **_):
            return [SimpleNamespace(id=ref.id, descriptor=ref) for ref in GOLDENS.connector_refs("hr")]

    container.twins._discovery = Discovery()
    container.twins._registry = Records()
    container.blueprint_compiler._connectors = Records()

    async def authenticator(request):
        return Principal(user_id=UserId("op-1"), email="op@example.com", role="SuperAdmin", capabilities=())

    def wait(client, job_id):
        for _ in range(200):
            job = client.get(f"/api/v3/admin/adaptation/jobs/{job_id}").json()["job"]
            if job["state"] not in ("queued", "running"):
                return job
            time.sleep(0.02)
        raise AssertionError("job did not finish")

    with TestClient(build_app(container, authenticator=authenticator)) as client:
        started = client.post("/api/v3/admin/adaptation/jobs",
                              json={"kind": "snapshot", "connector_ids": ["hr-db", "hr-api"]})
        assert started.status_code == 202, started.text
        job = wait(client, started.json()["job"]["id"])
        assert job["state"] == "succeeded" and job["result"]["version"] == 1 and job["result"]["created"]
        # The same system again: a structure that did not move makes no new version.
        again = wait(client, client.post("/api/v3/admin/adaptation/jobs", json={"kind": "snapshot"}).json()["job"]["id"])
        assert again["result"] == {**again["result"], "version": 1, "created": False}

        assert client.post("/api/v3/admin/adaptation/jobs", json={"kind": "evaluate"}).status_code == 422
        assert client.post("/api/v3/admin/adaptation/jobs", json={"kind": "nope"}).status_code == 422
        listed = client.get("/api/v3/admin/adaptation/jobs?kind=snapshot").json()["jobs"]
        assert [j["id"] for j in listed][:2] == [again["id"], job["id"]]

        overview = client.get("/api/v3/admin/adaptation/overview").json()
        assert overview["active"] is None and overview["latest_twin"]["version"] == 1
        assert overview["drift"] == {"interval_s": 0.0, "open": 0, "paused_tools": 0}

        drift_job = wait(client, client.post("/api/v3/admin/adaptation/jobs",
                                             json={"kind": "drift_check"}).json()["job"]["id"])
        assert drift_job["state"] == "succeeded" and drift_job["result"]["state"] == "no_live_blueprint"
        assert client.get("/api/v3/admin/adaptation/drift").json() == {"findings": []}
        assert client.get("/api/v3/admin/adaptation/drift/nope").status_code == 404
        assert client.post("/api/v3/admin/adaptation/drift/nope/dismiss").status_code == 404
        assert client.get("/api/v3/admin/adaptation/jobs/nope").status_code == 404
