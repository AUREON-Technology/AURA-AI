"""ADR-072 WP-11 (NFR-004): cloud-session logs, metrics and the orphan signal.

Real substrate throughout: the in-process broker stand-in, the in-memory stores and the real
metrics registry. Nothing here proves the signals on a live run; it proves they are emitted, bounded,
free of personal data, and silent when the cloud flags are off.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta

import pytest

from aura_core.domain.errors import CloudRefusedError
from aura_core.domain.identifiers import UserId
from aura_core.observability.cloud import (
    EVENTS, REFUSAL_CODES, CloudTelemetry, owner_ref,
)
from aura_core.observability.metrics import PROMETHEUS_AVAILABLE, Metrics
from aura_core.ports.cloud_gate import CloudSubject
from aura_core.ports.cloud_limits import SandboxScope
from aura_core.tools.cloud_gate import CloudGate
from aura_core.tools.cloud_limits import CloudLimits
from aura_core.tools.cloud_orphans import CloudOrphanMonitor

from ._fake_sandbox_broker import BROKER_TOKEN, FakeSandboxBroker
from .test_cloud_capacity import START, Rig
from .test_turn_runner import Harness

pytestmark = pytest.mark.skipif(not PROMETHEUS_AVAILABLE, reason="prometheus_client not installed")

EMAIL = "pat.private@example.com"
PERSON = UserId(EMAIL)
SECRET_REPO = "secret-org/secret-repo"


def sample(metrics: Metrics, name: str, **labels) -> float:
    return metrics.registry.get_sample_value(f"aura_{name}", labels) or 0.0


def series(metrics: Metrics, prefix: str) -> list[tuple[str, dict]]:
    return [
        (s.name, dict(s.labels))
        for family in metrics.registry.collect() if family.name.startswith(prefix)
        for s in family.samples
    ]


@pytest.fixture
def metrics() -> Metrics:
    return Metrics(enabled=True)


@pytest.fixture
def telemetry(metrics) -> CloudTelemetry:
    return CloudTelemetry(metrics)


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def rig(broker, telemetry):
    built = Rig(broker, limits=CloudLimits(), scopes={EMAIL: SandboxScope("ws-pat", 1, True)})
    built.runner._telemetry = telemetry
    built.allowance._telemetry = telemetry
    await built.agree(PERSON)
    yield built
    await built.runner.close()


def records(caplog, event: str | None = None):
    found = [r for r in caplog.records if getattr(r, "event", "").startswith("cloud.")]
    return [r for r in found if event is None or r.event == event]


# -- metrics: bounded labels -----------------------------------------------------------------


class TestBoundedLabels:
    def test_unknown_values_fold_into_other(self, metrics, telemetry) -> None:
        telemetry.refusal("made_up_code", source="somewhere", owner_id=EMAIL)
        telemetry.sandbox_op("explode", "kaboom")
        telemetry.turn_finished(run_id="r", owner_id=EMAIL, session_key=None, outcome="weird", seconds=1)
        telemetry.session_event("nonsense", session_id="s", owner_id=EMAIL)
        assert sample(metrics, "cloud_refusals_total", code="other", source="other") == 1
        assert sample(metrics, "cloud_sandbox_operations_total", op="other", outcome="other") == 1
        assert sample(metrics, "turn_runs_total", outcome="other") == 1
        assert sample(metrics, "cloud_session_events_total", event="other") == 1

    def test_many_people_and_runs_mint_no_new_series(self, metrics, telemetry) -> None:
        for n in range(200):
            telemetry.refusal("sandbox_capacity", source="gate", owner_id=f"user-{n}")
            telemetry.turn_finished(
                run_id=f"run-{n}", owner_id=f"user-{n}", session_key=f"user-{n}:s{n}", outcome="done", seconds=n)
            telemetry.sandbox_op("checkpoint", "ok", seconds=n / 10, key=f"ws-{n}", sandbox_id=f"sb-{n}")
        keys = {tuple(sorted(lbl)) for _n, lbl in series(metrics, "aura_cloud") + series(metrics, "aura_turn_run")}
        assert keys <= {(), ("code", "source"), ("op", "outcome"), ("op",), ("outcome",), ("le", "outcome"),
                        ("le", "op")}
        assert len(series(metrics, "aura_cloud_refusals")) <= 2  # total + created, for one label set
        forbidden = {"owner", "user", "user_id", "session", "run_id", "key", "sandbox_id"}
        for _name, labels in series(metrics, "aura_cloud") + series(metrics, "aura_turn_run"):
            assert not forbidden & set(labels)

    def test_every_refusal_code_is_a_known_code(self) -> None:
        from aura_core.domain.errors import CLOUD_REFUSAL_CODES

        assert set(REFUSAL_CODES) == set(CLOUD_REFUSAL_CODES)  # a new code must be added here too

    def test_a_telemetry_with_no_metrics_still_logs_and_never_raises(self, caplog) -> None:
        quiet = CloudTelemetry(None)
        with caplog.at_level(logging.INFO):
            quiet.refusal("sandbox_capacity", source="gate", owner_id=EMAIL)
        assert records(caplog, EVENTS["refusal"])


# -- eligibility refusals ----------------------------------------------------------------------


class TestRefusals:
    async def test_the_gate_counts_a_refusal_by_code_and_not_a_probe(self, metrics, telemetry) -> None:
        gate = CloudGate(
            sandbox_available=lambda: False,
            on_refusal=lambda d, s: telemetry.refusal(d.code or "", source="gate", owner_id=s.user_id.value))
        subject = CloudSubject(PERSON, by_role=True, plan_engineer=False)
        await gate.evaluate(subject)  # a probe (GET /agents): not a refusal
        assert sample(metrics, "cloud_refusals_total", code="cloud_unavailable", source="gate") == 0
        with pytest.raises(CloudRefusedError):
            await gate.require(subject)
        assert sample(metrics, "cloud_refusals_total", code="cloud_unavailable", source="gate") == 1

    async def test_a_broken_hook_never_changes_the_decision(self) -> None:
        def boom(*_a):
            raise RuntimeError("hook down")

        gate = CloudGate(sandbox_available=lambda: False, on_refusal=boom)
        with pytest.raises(CloudRefusedError) as refused:
            await gate.require(CloudSubject(PERSON, by_role=True, plan_engineer=False))
        assert refused.value.code == "cloud_unavailable"

    async def test_admission_refusals_are_counted_by_code(self, rig, metrics) -> None:
        stranger = UserId("no-consent@example.com")
        with pytest.raises(Exception) as refused:
            await rig.allowance.admit(stranger, staff=True)
        assert refused.value.kind == "cloud_consent_required"
        assert sample(metrics, "cloud_refusals_total", code="cloud_consent_required", source="allowance") == 1


# -- turns -------------------------------------------------------------------------------------


@pytest.fixture
def h(clock, telemetry):
    harness = Harness(clock, max_run_s=60, max_frames=100, log_ttl_s=60)
    harness.runner._telemetry = telemetry
    return harness


class TestTurns:
    async def test_done_and_stopped_are_counted_with_duration(self, h, metrics, caplog) -> None:
        with caplog.at_level(logging.INFO):
            first = await h.start(user=EMAIL, session="s1")
            h.release.set()
            assert (await h.wait_terminal(first.run_id)).status == "done"
            await asyncio.sleep(0.05)
        assert sample(metrics, "turn_runs_total", outcome="done") == 1
        assert sample(metrics, "turn_run_duration_seconds_count", outcome="done") == 1
        started = records(caplog, EVENTS["turn_started"])[0]
        assert started.run_id == first.run_id and started.owner_ref == owner_ref(EMAIL)
        finished = records(caplog, EVENTS["turn_finished"])[0]
        assert finished.outcome == "done" and finished.run_id == first.run_id

    async def test_stop_is_logged_and_counted(self, h, metrics, caplog) -> None:
        h.release.clear()
        with caplog.at_level(logging.INFO):
            meta = await h.start(user=EMAIL, session="s2")
            await h.wait_frames(meta.run_id, 1)
            assert await h.runner.stop(EMAIL, meta.run_id) is True
            assert (await h.wait_terminal(meta.run_id)).status == "stopped"
            await asyncio.sleep(0.05)
        assert sample(metrics, "turn_runs_total", outcome="stopped") == 1
        assert records(caplog, EVENTS["turn_stop_requested"])

    async def test_a_dead_worker_is_reported_once_as_interrupted(self, h, clock, metrics, caplog) -> None:
        await h.log.claim_session("s1", "ghost", ttl_s=600)
        await h.log.open("ghost", EMAIL, "s1")
        clock.advance(h.settings.stale_after_s + 1)
        with caplog.at_level(logging.INFO):
            await h.runner.reconcile(EMAIL, "ghost")
            await h.runner.reconcile(EMAIL, "ghost")  # already ended: not counted again
        assert sample(metrics, "turn_runs_total", outcome="interrupted") == 1
        line = records(caplog, EVENTS["turn_interrupted"])[0]
        assert line.run_id == "ghost" and line.reconciled is True and line.levelno == logging.WARNING


# -- sandbox operations ------------------------------------------------------------------------


class TestSandboxOperations:
    async def test_allocate_checkpoint_release_and_restore(self, rig, metrics, caplog) -> None:
        with caplog.at_level(logging.INFO):
            await rig.boot(PERSON, SECRET_REPO)
            assert sample(metrics, "cloud_sandbox_operations_total", op="allocate", outcome="ok") == 1
            await rig.manager.end_turn(PERSON, [SECRET_REPO])
            assert sample(metrics, "cloud_sandbox_operations_total", op="checkpoint", outcome="ok") == 1
            assert sample(metrics, "cloud_sandbox_operations_total", op="release", outcome="ok") == 1
            await rig.boot(PERSON, SECRET_REPO)  # a saved copy exists: this boot is a restore
            assert sample(metrics, "cloud_sandbox_operations_total", op="restore", outcome="ok") == 1
        for op in ("checkpoint", "restore"):
            assert sample(metrics, "cloud_sandbox_operation_seconds_count", op=op) == 1
        assert {r.op for r in records(caplog, EVENTS["sandbox_op"])} == {
            "allocate", "checkpoint", "release", "restore"}

    async def test_a_restore_whose_checkpoint_is_gone_is_a_distinct_outcome(self, rig, metrics) -> None:
        await rig.boot(PERSON, SECRET_REPO)
        await rig.manager.end_turn(PERSON, [SECRET_REPO])
        rig.broker.checkpoints.clear()
        with pytest.raises(Exception):
            await rig.boot(PERSON, SECRET_REPO)
        assert sample(metrics, "cloud_sandbox_operations_total", op="restore", outcome="checkpoint_missing") == 1

    async def test_a_failed_checkpoint_is_counted_failed(self, rig, metrics) -> None:
        await rig.boot(PERSON, SECRET_REPO)
        rig.broker.fail("checkpoint")
        await rig.manager.end_turn(PERSON, [SECRET_REPO])  # a failed save leaves the sandbox running
        assert sample(metrics, "cloud_sandbox_operations_total", op="checkpoint", outcome="failed") == 1
        assert sample(metrics, "cloud_sandbox_operations_total", op="checkpoint", outcome="ok") == 0
        assert sample(metrics, "cloud_sandbox_operations_total", op="release", outcome="ok") == 0


# -- orphans -----------------------------------------------------------------------------------


def _iso(clock, seconds_ago: float) -> str:
    return (clock.now() - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")


class TestOrphans:
    async def _monitor(self, rig, **kw):
        return CloudOrphanMonitor(
            runner=rig.runner, store=rig.metered, clock=rig.clock, grace_s=1800.0, **kw)

    async def test_counts_only_unrecorded_objects_older_than_the_grace(self, rig, broker) -> None:
        await rig.boot(PERSON, SECRET_REPO)  # recorded: never an orphan
        old = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        young = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        broker.stamps[old] = _iso(rig.clock, 7200)
        broker.stamps[young] = _iso(rig.clock, 60)
        broker.checkpoints["ws-" + "e" * 32] = broker.sandboxes[old]
        broker.stamps["ws-" + "e" * 32] = _iso(rig.clock, 3600)
        monitor = await self._monitor(rig)

        report = await monitor.scan()

        assert (report.ok, report.sandboxes, report.checkpoints) == (True, 1, 1)
        assert 3599 < report.oldest_age_s < 7201 + 1

    async def test_it_is_read_only(self, rig, broker) -> None:
        old = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        broker.stamps[old] = _iso(rig.clock, 7200)
        before = (set(broker.sandboxes), set(broker.checkpoints))
        monitor = await self._monitor(rig)
        await monitor.scan(force=True)
        await monitor.scan(force=True)
        assert (set(broker.sandboxes), set(broker.checkpoints)) == before

    async def test_it_agrees_with_what_the_janitor_would_remove(self, rig, broker) -> None:
        from aura_core.tools.cloud_janitor import CloudSandboxJanitor

        old = (await rig.runner._request("POST", "/v1/sandboxes", json={})).json()["id"]
        broker.stamps[old] = _iso(rig.clock, 7200)
        monitor = await self._monitor(rig)
        janitor = CloudSandboxJanitor(
            manager=rig.manager, runner=rig.runner, store=rig.metered, clock=rig.clock, orphan_grace_s=1800.0)
        counted = await monitor.scan()
        swept = await janitor.sweep_orphans()
        assert (counted.sandboxes, counted.checkpoints) == (swept["orphan_sandboxes"], swept["orphan_checkpoints"])
        assert (await monitor.scan(force=True)).sandboxes == 0

    async def test_snapshot_never_calls_the_vendor_and_scan_is_cached(self, rig, broker) -> None:
        monitor = await self._monitor(rig, cache_s=300.0)
        assert monitor.snapshot() is None
        first = await monitor.scan()
        broker_calls = len(broker.requests)
        assert await monitor.scan() is first  # cached
        assert monitor.snapshot() is first
        assert len(broker.requests) == broker_calls
        rig.clock.advance(301)
        assert await monitor.scan() is not first

    async def test_a_failed_scan_is_reported_failed_not_zero(self, rig, broker) -> None:
        broker.fail("list")
        monitor = await self._monitor(rig)
        report = await monitor.scan(force=True)
        assert report.ok is False and report.error == "_Refused"  # a class name, never a message
        assert "secret-detail" not in json.dumps(report.as_dict())


# -- logs carry no personal data or secrets ---------------------------------------------------


class TestLogsAreClean:
    async def test_a_full_scenario_logs_no_pii_or_secrets(self, rig, h, telemetry, caplog) -> None:
        caplog.set_level(logging.DEBUG)
        telemetry.session_event("created", session_id="abc123", owner_id=EMAIL)
        telemetry.refusal("github_not_connected", source="gate", owner_id=EMAIL)
        meta = await h.start(user=EMAIL, session="private-chat")
        h.release.set()
        await h.wait_terminal(meta.run_id)
        await rig.boot(PERSON, SECRET_REPO)
        await rig.manager.end_turn(PERSON, [SECRET_REPO])
        await rig.boot(PERSON, SECRET_REPO)
        await asyncio.sleep(0.05)

        cloud = records(caplog)
        assert len(cloud) >= 8
        blob = "\n".join(
            json.dumps({k: v for k, v in r.__dict__.items() if k not in ("args", "exc_info")}, default=str)
            + r.getMessage()
            for r in cloud)
        for forbidden in (EMAIL, "private-chat", SECRET_REPO, "secret-repo", BROKER_TOKEN, "Bearer"):
            assert forbidden not in blob, forbidden
        assert owner_ref(EMAIL) in blob
        assert "@" not in blob

    def test_owner_ref_is_stable_short_and_not_the_input(self) -> None:
        assert owner_ref(EMAIL) == owner_ref(EMAIL) != owner_ref("someone@else")
        assert EMAIL not in owner_ref(EMAIL) and len(owner_ref(EMAIL)) == 14
        assert owner_ref(None) == ""


# -- readiness and /metrics --------------------------------------------------------------------


def _client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app

    async def authenticator(request):
        return Principal(user_id=UserId("obs-caller"), role="Admin")

    return TestClient(build_app(container, authenticator=authenticator))


class TestReadinessAndMetrics:
    async def test_flags_off_means_no_cloud_block_and_no_cloud_series(self, container) -> None:
        assert container.cloud_sandbox_runner is None and container.cloud_orphans is None
        health = await container.health()
        assert "cloud_sandbox" not in health
        await container.startup()
        with _client(container) as client:
            body = client.get(container.settings.observability.metrics_path).text
            ready = client.get("/health/ready")
        assert "aura_cloud_" not in body and "aura_turn_runs_total{" not in body
        assert "cloud_sandbox" not in ready.json()

    async def test_orphans_are_informational_and_never_make_readiness_unhealthy(self, container) -> None:
        baseline = (await container.health())["healthy"]

        class Monitor:
            def snapshot(self):
                from datetime import datetime, timezone

                from aura_core.tools.cloud_orphans import OrphanReport

                return OrphanReport(True, datetime(2026, 12, 10, tzinfo=timezone.utc), sandboxes=9, checkpoints=4)

        container.cloud_orphans = Monitor()
        health = await container.health()
        assert health["healthy"] == baseline
        assert health["cloud_sandbox"]["orphans"]["sandboxes"] == 9

        class Failing:
            def snapshot(self):
                from datetime import datetime, timezone

                from aura_core.tools.cloud_orphans import OrphanReport

                return OrphanReport(False, datetime(2026, 12, 10, tzinfo=timezone.utc), error="RuntimeError")

        container.cloud_orphans = Failing()
        assert (await container.health())["healthy"] == baseline

    async def test_the_scrape_refresh_publishes_gauges_only_when_the_runner_exists(self, container, rig, metrics) -> None:
        from aura_core.api.cloud_scrape import refresh_cloud_gauges

        container.metrics = metrics
        await refresh_cloud_gauges(container)
        assert not series(metrics, "aura_cloud_sandboxes")  # no runner: nothing published

        await rig.boot(PERSON, SECRET_REPO)
        container.cloud_sandbox_runner = rig.runner
        container.sandbox_usage = rig.usage
        container.cloud_allowance = rig.allowance
        container.cloud_sandbox_records = rig.metered
        container.clock = rig.clock
        container.cloud_orphans = CloudOrphanMonitor(
            runner=rig.runner, store=rig.metered, clock=rig.clock)
        await refresh_cloud_gauges(container)
        assert sample(metrics, "cloud_sandboxes", state="running") == 1
        assert sample(metrics, "cloud_sandbox_limit", kind="max_running") == rig.allowance.limits.platform_max_running
        assert sample(metrics, "cloud_sandbox_hours", kind="cap") == rig.allowance.limits.platform_hours
        assert sample(metrics, "cloud_orphan_scan_ok", source="broker") == 1
        assert sample(metrics, "cloud_orphans", kind="sandbox") == 0
        container.cloud_sandbox_runner = None

    async def test_metrics_stays_behind_its_token_with_cloud_series_present(self, container, metrics) -> None:
        """The gate of tests/unit/test_security_headers.py, now with cloud series registered."""
        import dataclasses

        container.metrics = metrics
        CloudTelemetry(metrics).refusal("sandbox_capacity", source="gate", owner_id=EMAIL)
        container.settings = dataclasses.replace(
            container.settings,
            observability=dataclasses.replace(container.settings.observability, metrics_token="s3cret-scrape-token"),
        )
        await container.startup()
        path = container.settings.observability.metrics_path
        with _client(container) as client:
            assert client.get(path).status_code == 404
            assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 404
            ok = client.get(path, headers={"Authorization": "Bearer s3cret-scrape-token"})
            assert ok.status_code == 200
            assert 'aura_cloud_refusals_total{code="sandbox_capacity",source="gate"} 1.0' in ok.text
            assert EMAIL not in ok.text
