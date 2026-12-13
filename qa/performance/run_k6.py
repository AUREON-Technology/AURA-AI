"""Run one k6 mode in the stack's network while sampling what the stack itself is using.

    python qa/performance/run_k6.py <load|burst|stress|soak> <output-dir>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

QA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(QA))

from aura_assurance.targets import check_target  # noqa: E402

K6 = "grafana/k6@sha256:3d8e5c7f1d53ec59408c2ffbd9943602a0985ffcbd4a2430ec00f3ffca89796e"
NETWORK = "aura-qa_default"


def run(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False).stdout.strip()


def stack_containers() -> dict[str, str]:
    listing = run("docker", "ps", "--filter", "label=com.docker.compose.project=aura-qa",
                  "--format", '{{.ID}} {{.Label "com.docker.compose.service"}}')
    return {line.split()[1]: line.split()[0] for line in listing.splitlines() if line}


def percent(text: str) -> float:
    return float(text.rstrip("%") or 0)


def sample(containers: dict[str, str], peaks: dict[str, float], stop: threading.Event) -> None:
    def peak(name: str, value: float) -> None:
        peaks[name] = max(peaks.get(name, 0.0), value)

    while not stop.wait(4):
        stats = run("docker", "stats", "--no-stream", "--format", "{{.ID}};{{.CPUPerc}};{{.MemPerc}}",
                    *containers.values())
        for line in stats.splitlines():
            identifier, cpu, memory = line.split(";")
            for service, short in containers.items():
                if identifier.startswith(short) or short.startswith(identifier):
                    peak(f"{service}_cpu_peak_percent", percent(cpu))
                    peak(f"{service}_mem_peak_percent", percent(memory))
        if "postgres" in containers:
            count = run("docker", "exec", containers["postgres"], "psql", "-U", "aura", "-d", "aura", "-tAc",
                        "select count(*) from pg_stat_activity where datname='aura'")
            if count.isdigit():
                peak("postgres_connections_peak", float(count))
        if "redis" in containers:
            for queue in ("realtime", "ingestion", "learning"):
                depth = run("docker", "exec", containers["redis"], "redis-cli", "llen", queue)
                if depth.isdigit():
                    peak(f"queue_{queue}_depth_peak", float(depth))


def container_user() -> str:
    """Who k6 runs as inside its container.

    On a POSIX host it is the invoking user, so ``/out/result.json`` belongs to this process and
    can be rewritten below; the output directory is this user's own, so k6 can write into it. As
    root (the old ``--user 0``) k6 left a root-owned 0644 file, the rewrite raised PermissionError,
    and every k6 suite ended "exit 1 with no failing test reported" with its thresholds passing.
    Docker Desktop on Windows maps bind-mount ownership itself and has no ``getuid``: keep root.
    """
    if os.name == "posix":
        return f"{os.getuid()}:{os.getgid()}"
    return "0"


def k6_command(out: Path) -> list[str]:
    """The ``docker run`` argv. Values travel in the environment (``-e NAME``), never on it."""
    command = ["docker", "run", "--rm", "--network", NETWORK, "--user", container_user(),
               "-v", f"{QA / 'performance'}:/scripts:ro", "-v", f"{out}:/out"]
    for name in ("TARGET", "MODE", "LIMITS", "AURA_QA_JWT_SECRET", "SOAK_DURATION"):
        command += ["-e", name]
    return [*command, K6, "run", "/scripts/scenarios.js"]


def replace_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` through a new file renamed over it.

    A rename needs write access to the directory, not to the old file, so a result left by a
    container user other than this one (root on Windows hosts, or an older image) is still
    replaced rather than failing the suite after k6 itself passed.
    """
    staging = path.with_name(f".{path.name}.tmp")
    staging.write_text(text, encoding="utf-8")
    os.replace(staging, path)


def main(mode: str, out: Path) -> int:
    target = check_target(os.environ.get("AURA_QA_PERF_TARGET", "http://gateway-open:8000"))
    limits = tomllib.loads((QA / "config" / "thresholds.toml").read_text(encoding="utf-8"))["performance"][mode]
    out.mkdir(parents=True, exist_ok=True)
    containers = stack_containers()
    peaks: dict[str, float] = {}
    stop = threading.Event()
    sampler = threading.Thread(target=sample, args=(containers, peaks, stop), daemon=True)
    sampler.start()
    environment = {**os.environ, "TARGET": target, "MODE": mode, "LIMITS": json.dumps(limits)}
    try:
        code = subprocess.run(k6_command(out), env=environment).returncode
    finally:
        stop.set()
        sampler.join(timeout=70)
    result = out / "result.json"
    if result.exists():
        data = json.loads(result.read_text(encoding="utf-8"))
        data["metrics"]["resources"] = peaks
        data["metrics"]["limits"] = limits
        replace_text(result, json.dumps(data, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2]).resolve()))
