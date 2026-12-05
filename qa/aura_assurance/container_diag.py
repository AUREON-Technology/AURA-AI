"""Why a suite container died.

``docker run --rm`` forgets everything the moment a container exits, so a SIGKILL (exit 137) used
to leave one line, "exit 137 with no failing test reported", and nothing to tell an out-of-memory
kill from anything else (api-conformance, release run 81059cf). Two facts are kept instead: what the
daemon recorded (``State.OOMKilled``, read before the container is removed) and how much memory the
container and the host were using while it ran (sampled, peak kept). Both are small and are written
next to the suite's other evidence as ``container-diagnostics.json``.

No model of the kill is guessed here: a verdict is only ever the daemon's own flag, and the figures
are reported as measured.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

_UNITS = {"b": 1, "kb": 10**3, "mb": 10**6, "gb": 10**9, "kib": 1024, "mib": 1024**2, "gib": 1024**3, "tib": 1024**4}
SAMPLE_EVERY_S = 5.0


def parse_size(text: str) -> int | None:
    """``"1.5GiB"`` -> bytes; None when it is not a size."""
    text = text.strip().lower().replace(" ", "")
    digits = ""
    for char in text:
        if char.isdigit() or char == ".":
            digits += char
        else:
            break
    unit = text[len(digits):]
    if not digits or unit not in _UNITS:
        return None
    try:
        return int(float(digits) * _UNITS[unit])
    except ValueError:
        return None


def parse_mem_usage(text: str) -> tuple[int | None, int | None]:
    """docker stats ``MemUsage``: ``"512MiB / 7.6GiB"`` -> (used, limit) in bytes."""
    used, _, limit = text.partition("/")
    return parse_size(used), parse_size(limit)


def host_available_bytes(meminfo: str | None = None) -> int | None:
    """``MemAvailable`` from /proc/meminfo, None where there is none (not Linux)."""
    try:
        text = meminfo if meminfo is not None else Path("/proc/meminfo").read_text(encoding="ascii")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            return int(parts[1]) * 1024 if len(parts) >= 2 and parts[1].isdigit() else None
    return None


def oom_killed(name: str) -> bool | None:
    """The daemon's own record, or None when it cannot be read (the container is gone)."""
    done = subprocess.run(["docker", "inspect", "-f", "{{.State.OOMKilled}}", name],
                          capture_output=True, text=True, timeout=30, check=False)
    value = done.stdout.strip().lower()
    return True if value == "true" else False if value == "false" else None


def remove(name: str) -> None:
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=60, check=False)


class Watcher:
    """Peak memory of one container, and the lowest the host's available memory reached."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.peak_used: int | None = None
        self.limit: int | None = None
        self.host_min_available: int | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "Watcher":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=30)

    def _run(self) -> None:
        while not self._stop.wait(SAMPLE_EVERY_S):
            try:
                self.observe(subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", self.name],
                    capture_output=True, text=True, timeout=30, check=False).stdout, host_available_bytes())
            except Exception:  # noqa: BLE001 -- a failed sample must never fail the suite
                continue

    def observe(self, mem_usage: str, host_available: int | None) -> None:
        used, limit = parse_mem_usage(mem_usage)
        if used is not None and (self.peak_used is None or used > self.peak_used):
            self.peak_used = used
        if limit is not None:
            self.limit = limit
        if host_available is not None and (self.host_min_available is None or host_available < self.host_min_available):
            self.host_min_available = host_available


def _mib(value: int | None) -> str:
    return "unknown" if value is None else f"{value / 1024 ** 2:.0f} MiB"


def describe(exit_code: int | None, was_oom_killed: bool | None, watcher: Watcher) -> dict:
    return {
        "exit_code": exit_code,
        "oom_killed": was_oom_killed,
        "container_peak_memory_bytes": watcher.peak_used,
        "container_memory_limit_bytes": watcher.limit,
        "host_min_available_bytes": watcher.host_min_available,
    }


def summary(facts: dict) -> str:
    """One line for a result's reason."""
    flag = {True: "the daemon recorded OOMKilled=true", False: "the daemon recorded OOMKilled=false",
            None: "OOMKilled could not be read"}[facts["oom_killed"]]
    return (f"{flag}; container peak memory {_mib(facts['container_peak_memory_bytes'])} of "
            f"{_mib(facts['container_memory_limit_bytes'])}; host available memory fell to "
            f"{_mib(facts['host_min_available_bytes'])}")
