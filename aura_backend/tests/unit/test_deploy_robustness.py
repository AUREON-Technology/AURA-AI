"""Deploy and runtime robustness (audit F-25).

Four gaps, each pinned here because none of them is visible to the rest of the suite -- the
default run never starts a container, never deploys, and never kills a worker:

* **The edge waited for readiness.** nginx had ``depends_on: gateway: service_healthy`` and the
  gateway's healthcheck hit ``/health/ready``, which is false whenever no LLM provider is healthy.
  So an Ollama outage plus any nginx recreate (every deploy does one) left nothing on 80/443.
* **The deploy gate could not fail.** ``curl -f https://$domain/health`` passes on nginx's 301
  (there is no ``/health`` route), and readiness was printed but "not fatal".
* **Every deploy SIGKILLed in-flight streams** after Docker's 10 s default.
* **Celery had no time limits, early acks, prefetch 4, and no healthchecks.**

Checks are against both compose files: the two stacks share a host (CLAUDE.md's parity rule).
"""

from __future__ import annotations

import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

_BACKEND = Path(__file__).resolve().parents[2]
_ROOT = _BACKEND.parent
_DEPLOY = _ROOT / "deploy"
_COMPOSE = {
    "prod": _DEPLOY / "docker-compose.prod.yml",
    "dev": _DEPLOY / "docker-compose.dev.yml",
}
_GATEWAY = {"prod": "gateway", "dev": "dev-gateway"}

#: The floors this change argues for (see the gateway comment in docker-compose.prod.yml).
GATEWAY_GRACE_FLOOR_S = 150
WORKER_GRACE_FLOOR_S = 120
#: Time lifespan shutdown (container.shutdown()) gets after uvicorn's drain, before SIGKILL.
LIFESPAN_MARGIN_S = 15


_RAILWAY_RECORD = _DEPLOY / "railway" / "services.json"


def _railway_services() -> dict:
    """The record of the Railway service settings. Railway never reads it (see its _comment)."""
    assert _RAILWAY_RECORD.is_file(), f"{_RAILWAY_RECORD} is missing; these checks would pass vacuously"
    return json.loads(_RAILWAY_RECORD.read_text(encoding="utf-8"))["services"]


def _load(name: str) -> dict:
    path = _COMPOSE[name]
    assert path.is_file(), f"{path} is missing; these checks would pass vacuously"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module", params=sorted(_COMPOSE))
def compose(request) -> tuple[str, dict]:
    return request.param, _load(request.param)


def _seconds(value: str | int) -> int:
    if isinstance(value, int):
        return value
    match = re.fullmatch(r"(?:(\d+)m)?(?:(\d+)s)?", str(value).strip())
    assert match and any(match.groups()), f"unparseable duration {value!r}"
    minutes, seconds = (int(g) if g else 0 for g in match.groups())
    return minutes * 60 + seconds


def _graceful_shutdown_default(command: str) -> int:
    match = re.search(r"--timeout-graceful-shutdown\s+\$\{AURA_GRACEFUL_SHUTDOWN_S:-(\d+)\}", command)
    assert match, f"no --timeout-graceful-shutdown with a default in {command!r}"
    return int(match.group(1))


def _celery_services(services: dict, role: str) -> dict:
    return {
        name: svc
        for name, svc in services.items()
        if isinstance(svc.get("command"), str)
        and re.match(rf"celery -A \S+ {role}\b", svc["command"])
    }


# ---------------------------------------------------------------------------- the edge


class TestTheEdgeDoesNotWaitForReadiness:
    def test_nothing_waits_for_a_healthy_gateway(self, compose) -> None:
        """nginx directly, and console too: nginx depends on console, so a console that waited
        for a healthy gateway held the edge down transitively."""
        name, data = compose
        gateway = _GATEWAY[name]
        offenders = [
            svc_name
            for svc_name, svc in data["services"].items()
            if isinstance(svc.get("depends_on"), dict)
            and (svc["depends_on"].get(gateway) or {}).get("condition") == "service_healthy"
        ]
        assert not offenders, f"{name}: {offenders} wait for {gateway} to be healthy"

    def test_nginx_depends_on_the_gateway_only_being_started(self) -> None:
        nginx = _load("prod")["services"]["nginx"]
        assert nginx["depends_on"]["gateway"]["condition"] == "service_started"

    def test_the_gateway_healthcheck_is_liveness(self, compose) -> None:
        name, data = compose
        test = " ".join(data["services"][_GATEWAY[name]]["healthcheck"]["test"])
        assert "/health/live" in test
        assert "/health/ready" not in test


# ---------------------------------------------------------------------------- graceful drain


class TestGracefulDrain:
    def test_the_gateway_drains_before_it_is_killed(self, compose) -> None:
        name, data = compose
        svc = data["services"][_GATEWAY[name]]
        grace = _seconds(svc["stop_grace_period"])
        drain = _graceful_shutdown_default(svc["command"])

        assert grace >= GATEWAY_GRACE_FLOOR_S
        assert drain >= 120, "shorter than an ordinary turn on the CPU model"
        assert grace >= drain + LIFESPAN_MARGIN_S, "SIGKILL would land mid-drain"

    def test_the_gateway_command_is_execd_not_wrapped_in_a_shell(self, compose) -> None:
        """A list-free command string is exec'd by the entrypoint (`exec "$@"`), so uvicorn is
        PID 1 and receives SIGTERM. A `sh -c` wrapper without `exec` would swallow it."""
        name, data = compose
        command = data["services"][_GATEWAY[name]]["command"]
        assert command.split()[0] == "uvicorn"
        assert "exec \"$@\"" in (_BACKEND / "docker-entrypoint.sh").read_text(encoding="utf-8")

    def test_every_worker_gets_a_warm_shutdown_window(self, compose) -> None:
        name, data = compose
        workers = _celery_services(data["services"], "worker")
        assert {"worker-realtime", "worker-ingestion", "worker-training"} <= set(workers)
        for svc_name, svc in workers.items():
            assert "stop_grace_period" in svc, f"{name}/{svc_name} is SIGKILLed after 10 s"
            assert _seconds(svc["stop_grace_period"]) >= WORKER_GRACE_FLOOR_S, svc_name

    def test_prod_and_dev_drain_alike(self) -> None:
        prod, dev = _load("prod")["services"], _load("dev")["services"]
        assert prod["gateway"]["stop_grace_period"] == dev["dev-gateway"]["stop_grace_period"]
        assert _graceful_shutdown_default(prod["gateway"]["command"]) == _graceful_shutdown_default(
            dev["dev-gateway"]["command"]
        )
        for svc_name in ("worker-realtime", "worker-ingestion", "worker-training", "beat"):
            assert prod[svc_name]["stop_grace_period"] == dev[svc_name]["stop_grace_period"]
            assert prod[svc_name]["healthcheck"] == dev[svc_name]["healthcheck"], svc_name

    def test_railway_drains_the_same_way(self) -> None:
        config = {"deploy": _railway_services()["AURA-AI"]}
        cmd = next(
            ln for ln in (_BACKEND / "Dockerfile").read_text(encoding="utf-8").splitlines()
            if ln.startswith("CMD")
        )
        drain = _graceful_shutdown_default(cmd)

        assert "exec uvicorn" in cmd, "sh -c without exec leaves the shell as PID 1"
        assert config["deploy"]["drainingSeconds"] >= drain + LIFESPAN_MARGIN_S
        # Railway's gate stays on liveness (test_release_identity.py says why); unchanged here.
        assert config["deploy"]["healthcheckPath"] == "/health/live"


class TestRailwayBackgroundServices:
    """The worker and beat services on Railway share the gateway's image and root directory.

    Railway's builder reads a ``railway.json``/``railway.toml`` at a service's root directory (or
    the repository root) even when no config path is set, and that file would then override each
    service's own settings. With ``aura_backend/railway.json`` in place every worker would have
    run the gateway's migration step before starting and failed the ``/health/live`` gate, since
    a worker serves no HTTP. So the file is gone and its values live in the dashboard, recorded in
    ``deploy/railway/services.json``.
    """

    def test_no_config_file_a_background_service_would_inherit(self) -> None:
        roots = {_ROOT} | {_ROOT / svc["rootDirectory"] for svc in _railway_services().values()}
        for root in roots:
            for name in ("railway.json", "railway.toml"):
                assert not (root / name).exists(), f"{root / name} would apply to every service rooted there"

    def test_only_the_gateway_migrates_and_is_health_checked(self) -> None:
        services = _railway_services()
        gateways = [n for n, s in services.items() if s["role"] == "gateway"]
        assert gateways == ["AURA-AI"]
        for name, svc in services.items():
            if svc["role"] == "gateway":
                continue
            assert svc["preDeployCommand"] is None, f"{name} would race the gateway's migration"
            if svc["role"] == "reader":  # its own image and its own health path (ADR-096)
                assert svc["dockerfilePath"] == "Dockerfile.reader"
                assert svc["healthcheckPath"] == "/health"
                assert set(svc["variables"]) == {"PORT"}, "no key but its own secret belongs on the file reader"
                continue
            assert svc["healthcheckPath"] is None, f"{name} serves no HTTP; a path gate never passes"
            assert svc["startCommand"], f"{name} would start uvicorn from the image CMD"
            if svc["role"] == "care":  # a process of its own, outside Celery (ADR-093)
                assert svc["startCommand"] == "python care_service.py"
                continue
            assert re.match(r"celery -A \S+ (worker|beat)\b", svc["startCommand"]), name

    def test_the_realtime_worker_matches_compose(self) -> None:
        compose = _load("prod")["services"]
        assert _railway_services()["aura-worker"]["startCommand"] == compose["worker-realtime"]["command"]

    def test_workers_get_their_warm_shutdown_window(self) -> None:
        for name, svc in _railway_services().items():
            if svc["role"] == "worker":
                assert svc["drainingSeconds"] >= WORKER_GRACE_FLOOR_S, name

    def test_exactly_one_beat_and_it_writes_where_the_image_user_can(self) -> None:
        beats = {n: s for n, s in _railway_services().items() if s["role"] == "beat"}
        assert len(beats) == 1
        (beat,) = beats.values()
        assert beat["replicas"] == 1, "two beats send every task twice"
        schedule = re.search(r"--schedule=(\S+)", beat["startCommand"]).group(1)
        # The image drops to the `aura` user, which owns /var/lib/aura and cannot write /app.
        assert schedule.startswith("/var/lib/aura/"), schedule
        assert "USER aura" in (_BACKEND / "Dockerfile").read_text(encoding="utf-8")

    def test_beat_only_schedules_queues_a_railway_worker_consumes(self) -> None:
        from celery_app import KNOWN_QUEUES

        services = _railway_services()
        consumed: set[str] = set()
        for svc in services.values():
            if svc["role"] == "worker":
                consumed |= set(re.search(r"-Q (\S+)", svc["startCommand"]).group(1).split(","))
        (beat,) = (s for s in services.values() if s["role"] == "beat")
        scheduled = set(beat["variables"]["AURA_BEAT_QUEUES"].split(","))
        assert scheduled <= KNOWN_QUEUES, "an unknown queue name stops beat at startup"
        assert scheduled <= consumed, f"beat would fill Redis with {sorted(scheduled - consumed)} nobody reads"
        # ingest_pdf_task reads a file staged on the gateway's own disk, which no other Railway
        # service can see. Keep `ingestion` off Railway's workers until that staging is shared.
        assert "ingestion" not in consumed

    def test_the_gateway_turns_the_background_alerts_on(self) -> None:
        assert _railway_services()["AURA-AI"]["variables"]["AURA_BACKGROUND_JOBS_EXPECTED"] == "true"


# ---------------------------------------------------------------------------- healthchecks


class TestCeleryHealthchecks:
    def test_every_worker_pings_itself(self, compose) -> None:
        name, data = compose
        for svc_name, svc in _celery_services(data["services"], "worker").items():
            test = svc.get("healthcheck", {}).get("test", [])
            assert test[-2:] == ["/app/scripts/celery_healthcheck.py", "worker"], f"{name}/{svc_name}"

    def test_beat_is_checked_against_the_file_it_writes(self, compose) -> None:
        name, data = compose
        beat = data["services"]["beat"]
        assert beat["healthcheck"]["test"][-1] == "beat"
        schedule = re.search(r"--schedule=(\S+)", beat["command"]).group(1)

        import scripts.celery_healthcheck as hc

        # The shelve backend may add a suffix (.db, .dat/.dir), hence the glob.
        assert hc.BEAT_SCHEDULE_GLOB == schedule + "*"

    def test_the_script_ships_in_the_image(self) -> None:
        """`COPY . .` with no .dockerignore rule excluding scripts/."""
        assert (_BACKEND / "scripts" / "celery_healthcheck.py").is_file()
        ignore = (_BACKEND / ".dockerignore").read_text(encoding="utf-8").split()
        assert not any(rule.strip("/").startswith("scripts") for rule in ignore)


class _FakeControl:
    def __init__(self, replies=None, exc=None):
        self.replies, self.exc, self.calls = replies or [], exc, []

    def ping(self, destination, timeout):
        self.calls.append(destination)
        if self.exc:
            raise self.exc
        return self.replies


class _FakeConnection:
    def __init__(self, exc=None):
        self.exc = exc

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ensure_connection(self, **kwargs):
        if self.exc:
            raise self.exc


class _FakeApp:
    def __init__(self, control=None, conn_exc=None):
        self.control = control or _FakeControl()
        self._conn_exc = conn_exc

    def connection_for_write(self):
        return _FakeConnection(self._conn_exc)


class TestCeleryHealthcheckScript:
    def test_a_worker_is_healthy_only_when_its_own_node_answers(self) -> None:
        import scripts.celery_healthcheck as hc

        mine = _FakeApp(_FakeControl([{"celery@abc": {"ok": "pong"}}]))
        assert hc.check_worker(mine, "abc") == 0
        assert mine.control.calls == [["celery@abc"]]

        someone_else = _FakeApp(_FakeControl([{"celery@other": {"ok": "pong"}}]))
        assert hc.check_worker(someone_else, "abc") == 1
        assert hc.check_worker(_FakeApp(_FakeControl([])), "abc") == 1
        assert hc.check_worker(_FakeApp(_FakeControl(exc=OSError("refused"))), "abc") == 1

    def test_beat_needs_the_broker_and_a_fresh_schedule(self, tmp_path) -> None:
        import scripts.celery_healthcheck as hc

        schedule = tmp_path / "celerybeat-schedule"
        glob_ = str(tmp_path / "celerybeat-schedule*")
        assert hc.check_beat(_FakeApp(), glob_, 900) == 1, "no file yet"

        schedule.write_bytes(b"x")
        now = time.time()
        assert hc.check_beat(_FakeApp(), glob_, 900, now=now) == 0
        assert hc.check_beat(_FakeApp(), glob_, 900, now=now + 901) == 1, "stale"
        assert hc.check_beat(_FakeApp(conn_exc=OSError("down")), glob_, 900, now=now) == 1


# ---------------------------------------------------------------------------- celery config


class TestCeleryConfig:
    @pytest.fixture(scope="class")
    def conf(self):
        from celery_app import celery_app

        return celery_app.conf

    def test_late_acks_and_one_message_per_process(self, conf) -> None:
        assert conf.task_acks_late is True
        assert conf.task_reject_on_worker_lost is True
        assert conf.worker_prefetch_multiplier == 1

    def test_every_task_has_a_soft_and_a_hard_limit(self, conf) -> None:
        import tasks  # noqa: F401 -- registers the tasks
        from celery_app import celery_app

        assert 0 < conf.task_soft_time_limit < conf.task_time_limit
        ours = [n for n in celery_app.tasks if n.startswith("tasks.")]
        assert ours, "no tasks registered"
        for name in ours:
            limits = conf.task_annotations.get(name, {})
            soft = limits.get("soft_time_limit", conf.task_soft_time_limit)
            hard = limits.get("time_limit", conf.task_time_limit)
            assert 0 < soft < hard, name

    def test_annotations_name_real_tasks(self, conf) -> None:
        import tasks  # noqa: F401
        from celery_app import celery_app

        assert set(conf.task_annotations) <= set(celery_app.tasks)

    def test_training_is_never_redelivered(self, conf) -> None:
        """A redelivered training task retrains for hours."""
        for name in ("tasks.finetune_job_task", "tasks.drain_finetune_queue_task"):
            assert conf.task_annotations[name]["acks_late"] is False

    def test_redis_never_redelivers_a_task_that_is_still_running(self, conf) -> None:
        """With late acks on Redis, a message unacked for longer than the visibility timeout is
        handed to another worker -- so it must outlast every acks_late task's hard limit."""
        import tasks  # noqa: F401
        from celery_app import celery_app

        visibility = conf.broker_transport_options["visibility_timeout"]
        for name in (n for n in celery_app.tasks if n.startswith("tasks.")):
            limits = conf.task_annotations.get(name, {})
            if limits.get("acks_late", conf.task_acks_late):
                assert limits.get("time_limit", conf.task_time_limit) < visibility, name

    def test_an_interrupted_run_does_not_leave_its_coroutine_on_the_loop(self) -> None:
        """A soft time limit raises from a signal handler, out of run_until_complete. The worker
        loop is reused, so a coroutine left scheduled would resume inside the *next* task."""
        if not hasattr(signal, "setitimer"):
            pytest.skip("needs SIGALRM")
        import asyncio

        import tasks

        class _Limit(Exception):
            pass

        state = {"cancelled": False, "resumed": False}

        async def slow():
            try:
                await asyncio.sleep(5)
                state["resumed"] = True
            except asyncio.CancelledError:
                state["cancelled"] = True
                raise

        def _raise(*_):
            raise _Limit()

        previous = signal.signal(signal.SIGALRM, _raise)
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.05)
            with pytest.raises(_Limit):
                tasks._run_async(slow())
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

        assert state["cancelled"] is True

        async def quick():
            await asyncio.sleep(0.01)
            return 7

        assert tasks._run_async(quick()) == 7
        assert state["resumed"] is False


class TestOneLimiterBehindATrustedHop:
    """Audit FSA-005: behind Railway's edge every request used to arrive with the proxy's
    address, so the legacy per-IP middleware put every user in one bucket and audit rows
    recorded the proxy. uvicorn must trust the edge's forwarded headers, and only the
    aura_core limiter (keyed on `extract_client_ip`) may be wired."""

    def test_the_image_command_trusts_forwarded_headers(self) -> None:
        cmd = next(
            ln for ln in (_BACKEND / "Dockerfile").read_text(encoding="utf-8").splitlines()
            if ln.startswith("CMD")
        )
        assert "--proxy-headers" in cmd
        assert "--forwarded-allow-ips" in cmd, "without it --proxy-headers trusts 127.0.0.1 only"

    def test_both_compose_gateways_trust_forwarded_headers(self, compose) -> None:
        name, data = compose
        command = data["services"][_GATEWAY[name]]["command"]
        text = command if isinstance(command, str) else " ".join(command)
        assert "--proxy-headers" in text and "--forwarded-allow-ips" in text

    def test_the_legacy_per_ip_middleware_is_not_wired(self) -> None:
        source = (_BACKEND / "aura_service.py").read_text(encoding="utf-8")
        assert "add_middleware(RateLimitMiddleware" not in source
        # The one limiter: SlidingWindowRateLimiter handed to the v3 router.
        assert "SlidingWindowRateLimiter.from_settings" in source
