"""Suite execution: prerequisites, source snapshot, disposable stack, containers, host commands."""

from __future__ import annotations

import datetime as dt
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Callable

from . import container_diag, junit
from .config import QA_ROOT, REPO_ROOT, Registry, Suite
from .model import CONFIRMED, ENVIRONMENT, SUSPECTED, Failure, Status, SuiteResult
from .redact import redact, redact_tree
from .targets import UnsafeTarget, check_target

STACK_FILE = QA_ROOT / "stack" / "docker-compose.qa.yml"
STACK_PROJECT = "aura-qa"
_BINARY_PROBE = 8192


def _run(cmd: list[str], timeout: int = 60, **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False, **kwargs,
    )


def _ok(cmd: list[str], timeout: int = 30) -> bool:
    try:
        return _run(cmd, timeout=timeout).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def which(tool: str) -> str | None:
    return shutil.which(tool)


# -- prerequisites -----------------------------------------------------------------


def missing_requirements(suite: Suite, env: dict[str, str]) -> list[str]:
    """Why ``suite`` cannot run here. Empty means it can."""
    missing: list[str] = []
    for requirement in suite.requires:
        kind, _, value = requirement.partition(":")
        if kind == "docker":
            if not _ok(["docker", "version", "--format", "{{.Server.Version}}"]):
                missing.append("a running Docker daemon")
        elif kind == "tool":
            if which(value) is None:
                missing.append(f"`{value}` on PATH")
        elif kind == "env":
            if not env.get(value):
                missing.append(f"environment variable {value}")
        elif kind == "os":
            if platform.system().lower() not in value.split("|"):
                missing.append(f"a {value} host")
        elif kind == "path":
            if not (REPO_ROOT / value).exists():
                missing.append(f"{value} (see qa/README.md)")
        elif kind == "android-device":
            adb = env.get("AURA_ADB") or which("adb")
            listed = _run([adb, "devices"], timeout=30).stdout if adb else ""
            if not any(line.endswith("\tdevice") for line in listed.splitlines()):
                missing.append("a booted Android emulator or device")
        elif kind == "unavailable":
            missing.append(value)  # a declared blocker, e.g. Apple hardware
        else:
            missing.append(f"unknown requirement {requirement!r}")
    return missing


# -- source snapshot ---------------------------------------------------------------


def snapshot_source(destination: Path) -> Path:
    """Copy the working tree (tracked and untracked-not-ignored) as CI would see it: LF endings,
    a real git repository, and a path with no ``.claude`` segment (GAP-040)."""
    listing = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z", "-co", "--exclude-standard"],
        capture_output=True, check=True, timeout=120,
    ).stdout.split(b"\0")
    destination.mkdir(parents=True, exist_ok=True)
    for raw in listing:
        if not raw:
            continue
        relative = raw.decode("utf-8")
        source = REPO_ROOT / relative
        if not source.is_file():
            continue  # deleted but not yet staged
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        if b"\0" not in data[:_BINARY_PROBE] and source.suffix.lower() not in (".cmd", ".bat"):
            data = data.replace(b"\r\n", b"\n")
        target.write_bytes(data)
    git = ["git", "-C", str(destination), "-c", "core.autocrlf=false", "-c", "filter.lfs.clean=cat",
           "-c", "filter.lfs.smudge=cat", "-c", "filter.lfs.process=", "-c", "filter.lfs.required=false",
           "-c", "user.name=aura-qa", "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "core.longpaths=true"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "snapshot"]):
        subprocess.run([*git, *args], check=True, capture_output=True, timeout=300)
    return destination


# -- execution ---------------------------------------------------------------------


class Runner:
    def __init__(self, registry: Registry, run_dir: Path, run_id: str, env: dict[str, str],
                 staging_hosts: tuple[str, ...] = (), timeout_scale: float = 1.0,
                 keep_stack: bool = False, say: Callable[[str], None] = print) -> None:
        self.registry = registry
        self.run_dir = run_dir
        self.run_id = run_id
        self.env = env
        # Throwaway credentials, new every run. A kept stack needs the same ones again, so a caller
        # may pin them through the environment.
        self.env.setdefault("AURA_QA_JWT_SECRET", secrets.token_urlsafe(48))
        self.env.setdefault("AURA_QA_DB_PASSWORD", secrets.token_hex(24))
        self.staging_hosts = staging_hosts
        self.timeout_scale = timeout_scale
        self.keep_stack = keep_stack
        self.say = say
        self._snapshot: Path | None = None
        self._snapshot_lock = threading.Lock()
        self._image_lock = threading.Lock()
        self._stack_up: set[str] = set()
        self._stack_error = ""
        self._volume = ""
        self._volume_lock = threading.Lock()
        #: suite id -> the one-line account of how its container ended (see container_diag).
        self._container_facts: dict[str, str] = {}

    @property
    def snapshot(self) -> Path:
        with self._snapshot_lock:
            if self._snapshot is None:
                self.say("preparing source snapshot")
                self._snapshot = snapshot_source(self.run_dir / "src")
            return self._snapshot

    def source_mount(self, image: str) -> str:
        """What containers mount at /work. A Windows bind mount is too slow to import a large
        Python tree through (hours for the backend suite), so there the snapshot is copied once
        into a native volume; elsewhere the directory itself is mounted."""
        if os.name != "nt":
            return str(self.snapshot)
        with self._volume_lock:
            if not self._volume:
                name = f"aura-qa-src-{self.run_id}".lower()
                self.say("copying the source snapshot into a Docker volume")
                done = _run(["docker", "run", "--rm", "--user", "0", "-v", f"{self.snapshot}:/from:ro",
                             "-v", f"{name}:/work", "--entrypoint", "sh", image, "-c",
                             "cp -a /from/. /work/ && chmod -R a+rwX /work"], timeout=1800)
                if done.returncode != 0:
                    raise RuntimeError("could not populate the source volume: " + done.stderr[-400:])
                self._volume = name
            return self._volume

    # -- disposable stack ----------------------------------------------------------

    def _compose(self, *args: str, profiles: tuple[str, ...] = (), timeout: int = 900):
        cmd = ["docker", "compose", "-p", STACK_PROJECT, "-f", str(STACK_FILE)]
        for profile in sorted(profiles):
            cmd += ["--profile", profile]
        env = {**os.environ, **self.env, "AURA_QA_SRC": str(self.snapshot),
               "AURA_QA_OUT": str(self.run_dir)}
        return _run([*cmd, *args], timeout=timeout, env=env)

    def ensure_stack(self, profiles: tuple[str, ...]) -> str:
        """Bring up the compose profiles a suite needs. Returns an error message or ''."""
        needed = set(profiles) - self._stack_up
        if not needed:
            return ""
        self.say(f"starting disposable stack: {', '.join(sorted(needed))}")
        wanted = tuple(self._stack_up | needed)
        _run(["docker", "volume", "create", "aura_qa_models"], timeout=60)  # external in the compose file
        # A caller-provided image (the one CI built and will promote) is tested as it is, never rebuilt.
        build = "--no-build" if self.env.get("AURA_QA_BACKEND_IMAGE") else "--build"
        if not self._stack_up:
            # A stack kept from an earlier run holds that run's password and data: start clean.
            self._compose("down", "-v", "--remove-orphans", profiles=("ai", "open", "resilience"), timeout=600)
        try:
            done = self._compose("up", "-d", build, "--wait", "--wait-timeout", "900",
                                 profiles=wanted, timeout=2400)
        except subprocess.TimeoutExpired:
            return "disposable stack did not become healthy in time"
        if done.returncode != 0:
            logs = self._compose("logs", "--no-color", "--tail", "80", profiles=wanted, timeout=120)
            (self.run_dir / "stack-failure.txt").write_text(
                redact(done.stderr + "\n" + logs.stdout), encoding="utf-8")
            return "disposable stack failed to start (see stack-failure.txt): " + \
                redact(done.stderr.strip()[-300:])
        self._stack_up |= needed
        return ""

    def close(self) -> None:
        if self._volume:
            _ok(["docker", "volume", "rm", "-f", self._volume], timeout=300)
            self._volume = ""
        if not self._stack_up:
            return
        profiles = tuple(self._stack_up)
        logs = self._compose("logs", "--no-color", "--tail", "2000", profiles=profiles, timeout=180)
        (self.run_dir / "stack-logs.txt").write_text(redact(logs.stdout), encoding="utf-8")
        if not self.keep_stack:
            self.say("removing disposable stack")
            self._compose("down", "-v", "--remove-orphans", profiles=profiles, timeout=600)
        self._stack_up.clear()

    # -- images --------------------------------------------------------------------

    def ensure_image(self, name: str) -> tuple[str, str]:
        """(reference, error). Declared images are built from the snapshot; others are pulled."""
        with self._image_lock:
            spec = self.registry.images.get(name)
            if spec is None:
                if _ok(["docker", "image", "inspect", name]) or _ok(["docker", "pull", "-q", name], 1800):
                    return name, ""
                return name, f"could not pull {name}"
            self.say(f"building image {spec.tag}")
            done = _run(
                ["docker", "build", "-q", "-t", spec.tag, "-f", str(self.snapshot / spec.dockerfile),
                 str(self.snapshot / spec.context)], timeout=3600)
            if done.returncode != 0:
                return spec.tag, "image build failed: " + redact(done.stderr.strip()[-500:])
            return spec.tag, ""

    # -- suites --------------------------------------------------------------------

    def run(self, suites: list[Suite], jobs: int = 1) -> list[SuiteResult]:
        parallel = [s for s in suites if s.parallel_safe and not s.stack] if jobs > 1 else []
        serial = [s for s in suites if s not in parallel]
        results: dict[str, SuiteResult] = {}
        try:
            if parallel:
                with ThreadPoolExecutor(max_workers=jobs) as pool:
                    for result in pool.map(self.run_suite, parallel):
                        results[result.id] = result
            for suite in serial:
                results[suite.id] = self.run_suite(suite)
        finally:
            self.close()
        return [results[s.id] for s in suites if s.id in results]

    def run_suite(self, suite: Suite) -> SuiteResult:
        result = SuiteResult(
            id=suite.id, title=suite.title, category=suite.category, subsystem=suite.subsystem,
            severity=suite.severity, required=suite.required,
            started_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            reproduce=f"python scripts/aura-test.py --profile full --suite {suite.id}",
        )
        started = time.monotonic()
        try:
            self._execute(suite, result)
        except UnsafeTarget as exc:
            result.status, result.reason = Status.ERROR, str(exc)
        except Exception as exc:  # one broken suite must not lose the report for the others
            result.status, result.reason = Status.ERROR, f"harness error: {type(exc).__name__}: {exc}"
        result.duration_s = round(time.monotonic() - started, 1)
        for failure in result.failures:
            failure.subsystem = failure.subsystem or suite.subsystem
            failure.severity = failure.severity or suite.severity
            failure.hypothesis = failure.hypothesis or hypothesise(failure.message + "\n" + failure.detail)
        self.say(f"  {suite.id}: {result.status}" + (f" ({result.reason})" if result.reason else "")
                 + f" [{result.duration_s:.0f}s]")
        return result

    def _execute(self, suite: Suite, result: SuiteResult) -> None:
        missing = missing_requirements(suite, self.env)
        if missing:
            result.status, result.reason = Status.NOT_RUN, "needs " + ", ".join(missing)
            result.missing = missing
            return
        for name in suite.targets:
            value = self.env.get(name) or suite.env.get(name, "")
            if value:
                check_target(value, self.staging_hosts)
        if suite.stack:
            error = self.ensure_stack(suite.stack)
            if error:
                result.status, result.reason = Status.ERROR, error
                return
        out = self.run_dir / "suites" / suite.id
        out.mkdir(parents=True, exist_ok=True)
        for index, step in enumerate(suite.setup):
            step_out = out / f"setup-{index}"
            step_out.mkdir(exist_ok=True)
            code, output = self._invoke(replace(suite, command=step), step_out)
            if code != 0:
                result.status = Status.ERROR
                result.reason = f"setup step failed: {' '.join(step)} ({'timeout' if code is None else code})"
                result.output_tail = output[-4000:]
                redact_tree(out)
                return
        code, output = self._invoke(suite, out)
        self._collect(suite, result, out, code, output)
        if suite.retries and result.status is Status.FAILED:
            self.say(f"  {suite.id}: retrying to detect flakiness")
            retry_dir = self.run_dir / "suites" / f"{suite.id}-retry"
            retry_dir.mkdir(parents=True, exist_ok=True)
            code2, output2 = self._invoke(suite, retry_dir)
            second = SuiteResult(**{**result.__dict__, "failures": [], "artifacts": [], "metrics": {}})
            self._collect(suite, second, retry_dir, code2, output2)
            if second.status is Status.PASSED:
                result.status = Status.FLAKY
                result.reason = "failed, then passed on retry"
                result.counts.flaky = len(result.failures)
                for failure in result.failures:
                    failure.kind = SUSPECTED
        redact_tree(out)

    def _expand(self, text: str, out: str, src: str | None = None) -> str:
        if "{src}" in text:
            text = text.replace("{src}", src if src is not None else str(self.snapshot))
        for key, value in {"{out}": out, "{run_id}": self.run_id,
                           "{jwt_secret}": self.env.get("AURA_QA_JWT_SECRET", ""),
                           "{db_password}": self.env.get("AURA_QA_DB_PASSWORD", ""),
                           "{python}": sys.executable, "{repo}": str(REPO_ROOT)}.items():
            text = text.replace(key, value)
        return text

    def _invoke(self, suite: Suite, out: Path) -> tuple[int | None, str]:
        """Run the command. Exit code ``None`` means it timed out."""
        timeout = int(suite.timeout_s * self.timeout_scale)
        passthrough = {k: v for k, v in self.env.items() if k.startswith("AURA_QA_")}
        if suite.runner == "container":
            image, error = self.ensure_image(suite.image)
            if error:
                return 127, error
            name = f"aura-qa-{self.run_id}-{suite.id}".lower().replace(":", "-")
            # Not --rm: the daemon's own record of how it ended (OOMKilled) is read before the
            # container is removed in the finally below.
            cmd = ["docker", "run", "--name", name,
                   "-v", f"{self.source_mount(image)}:/work", "-v", f"{out}:/out",
                   "-w", f"/work/{suite.cwd}".rstrip("/.")]
            if suite.network:
                cmd += ["--network", suite.network]
            if suite.memory:
                # Swap capped to the same figure: the limit is the limit, not a slower path to it.
                cmd += ["--memory", suite.memory, "--memory-swap", suite.memory]
            # Values travel in this process's environment, never on the recorded command line.
            values = {key: self._expand(value, "/out", "/work")
                      for key, value in {**passthrough, **suite.env}.items()}
            for key in values:
                cmd += ["-e", key]
            cmd += [image, *[self._expand(a, "/out", "/work") for a in suite.command]]
            cwd, env = None, {**os.environ, **values}
        else:
            cmd = [self._expand(a, str(out)) for a in suite.command]
            executable = which(cmd[0])
            if executable:
                cmd[0] = executable  # resolves npm.cmd, flutter.bat on Windows
            cwd = REPO_ROOT / suite.cwd
            env = {**os.environ, **passthrough, **self.env,
                   **{k: self._expand(v, str(out)) for k, v in suite.env.items()}}
            name = ""
        printable = " ".join(cmd)
        (out / "command.txt").write_text(redact(printable), encoding="utf-8")
        output_path = out / "output.txt"
        posix_container = suite.runner == "container" and os.name == "posix"
        if posix_container:
            out.chmod(0o777)  # images with their own non-root user (ZAP) must be able to write
        watcher = container_diag.Watcher(name) if suite.runner == "container" else None
        try:
            with output_path.open("wb") as sink:
                process = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=sink, stderr=subprocess.STDOUT)
                try:
                    if watcher:
                        watcher.__enter__()
                    code: int | None = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    code = None
                    if name:
                        _ok(["docker", "kill", name])
                    _kill_tree(process)
                finally:
                    if watcher:
                        watcher.__exit__(None, None, None)
            if watcher:
                self._record_container_facts(suite, out, name, code, watcher)
        finally:
            if watcher:
                container_diag.remove(name)
        if posix_container:
            # On Linux the container's files are owned by its user; hand them back so the
            # evidence can be redacted and uploaded.
            _run(["docker", "run", "--rm", "--user", "0", "-v", f"{out}:/out", "--entrypoint", "chown",
                  image, "-R", f"{os.getuid()}:{os.getgid()}", "/out"], timeout=120)
        output = redact(output_path.read_text(encoding="utf-8", errors="replace"))
        output_path.write_text(output, encoding="utf-8")
        return code, output

    def _record_container_facts(self, suite: Suite, out: Path, name: str, code: int | None, watcher) -> None:
        """Keep what the daemon and the sampler know about how the container ended. Never raises."""
        try:
            facts = container_diag.describe(code, container_diag.oom_killed(name), watcher)
            (out / "container-diagnostics.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")
            self._container_facts[suite.id] = container_diag.summary(facts)
        except Exception:  # noqa: BLE001 -- evidence about a failure must not become a new failure
            self._container_facts.pop(suite.id, None)

    def _collect(self, suite: Suite, result: SuiteResult, out: Path, code: int | None, output: str) -> None:
        result.exit_code = code
        result.command = redact((out / "command.txt").read_text(encoding="utf-8")) \
            if (out / "command.txt").exists() else " ".join(suite.command)
        result.output_tail = output[-4000:]
        if suite.parser == "junit":
            parsed = junit.parse_junit(sorted(out.rglob("*.xml")))
        elif suite.parser == "unittest":
            parsed = junit.parse_unittest(output)
        elif suite.parser == "dart-json":
            parsed = junit.parse_dart_json(sorted(out.rglob("*.jsonl")))
        elif suite.parser == "assurance":
            parsed = junit.parse_assurance(sorted(out.rglob("result.json")))
        else:
            parsed = junit.Parsed()
            if code == 0:
                parsed.add(suite.id, "passed")
            elif code is not None:
                tail = output.strip().splitlines()
                parsed.add(suite.id, "failed", tail[-1] if tail else f"exit {code}", output[-6000:])
        result.counts, result.failures, result.metrics = parsed.counts, parsed.failures, parsed.metrics
        result.skipped_tests = parsed.skipped[:200]
        result.artifacts = sorted(
            str(p.relative_to(self.run_dir)).replace("\\", "/") for p in out.rglob("*") if p.is_file()
        )[:200]
        counts = parsed.counts
        if code is None:
            result.status, result.reason = Status.ERROR, f"timed out after {suite.timeout_s}s"
        elif counts.failed or counts.errors:
            result.status = Status.FAILED
        elif code != 0:
            result.status = Status.ERROR
            result.reason = f"exit {code} with no failing test reported"
            facts = self._container_facts.get(suite.id)
            if facts:
                result.reason += f" ({facts})"
            result.failures.append(Failure(suite.id, result.reason, output[-6000:], kind=ENVIRONMENT))
        elif counts.total == 0:
            result.status, result.reason = Status.NOT_RUN, "collected no tests"
        elif counts.passed == 0:
            result.status, result.reason = Status.SKIPPED, "every test skipped"
        elif counts.total < suite.min_tests:
            result.status = Status.INCOMPLETE
            result.reason = f"only {counts.total} tests; expected at least {suite.min_tests}"
        elif counts.skipped and not suite.allow_skips:
            result.status = Status.INCOMPLETE
            result.reason = f"{counts.skipped} skipped in a suite that allows none"
        else:
            result.status = Status.PASSED


def _kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        process.kill()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        pass


_HYPOTHESES = (
    (("connection refused", "connecterror", "could not connect", "name or service not known",
      "econnrefused"), "a dependency was unreachable (environment, not necessarily a product defect)"),
    (("timeouterror", "timed out", "deadline exceeded"), "something exceeded its time budget"),
    (("modulenotfounderror", "importerror", "no module named"), "a dependency or import path is missing"),
    (("undefinedtableerror", "undefinedcolumnerror", "no such column", "alembic"),
     "database schema and code disagree (migration)"),
    (("401", "403", "unauthorized", "forbidden"), "authentication or permission behaviour changed"),
    (("assertionerror", "expected:", "assert "), "observed behaviour differs from the asserted behaviour"),
)


def hypothesise(text: str) -> str:
    lowered = text.lower()
    for needles, guess in _HYPOTHESES:
        if any(needle in lowered for needle in needles):
            return guess
    return ""


def tool_versions() -> dict[str, str]:
    commands = {
        "python": [sys.executable, "--version"],
        "git": ["git", "--version"],
        "docker": ["docker", "version", "--format", "{{.Server.Version}}"],
        "node": ["node", "--version"],
        "dart": ["dart", "--version"],
    }
    versions: dict[str, str] = {}
    for name, cmd in commands.items():
        executable = which(cmd[0])
        if not executable:
            versions[name] = "not installed"
            continue
        try:
            done = _run([executable, *cmd[1:]], timeout=30)
            lines = (done.stdout or done.stderr).strip().splitlines()
            versions[name] = lines[0] if lines else "unknown"
        except (OSError, subprocess.TimeoutExpired):
            versions[name] = "unavailable"
    return versions
