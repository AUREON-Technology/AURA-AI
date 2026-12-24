"""Why a worker disappeared: what the container says about memory, and what a dead worker leaves.

uvicorn's supervisor logs ``Child process [N] died`` and nothing else: no exit code, no signal, no
memory figure. On Railway the worker that dies is usually killed from outside (the container's memory
limit), and a killed process cannot log its own death. So this module records what can be known
without the dying process:

* **What the container reports.** The cgroup's memory use, limit, peak and its ``oom_kill``
  counter. A counter that grew is the platform saying it killed something for memory.
* **What each worker last said.** Every worker writes a small beacon file (``worker-<pid>.json``)
  every few seconds: its memory, the container's memory and which heavy models it holds. A worker
  that stops cleanly removes its file; one that is killed leaves it.
* **What the next worker finds.** On start, a worker looks for beacons whose process is gone and
  logs each one as ``worker gone without a clean exit`` with its last readings, plus any growth in
  the OOM counter. That is the line that tells an out-of-memory kill (the counter grew, memory was
  near the limit) from a crash or a restart (it did not).

Stdlib only (ADR-001). Everything that reads the machine takes its path as an argument so the tests
feed it fixtures. Nothing here raises into the caller: a monitor that can break the gateway is worse
than none.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .logging import get_logger

__all__ = [
    "CgroupMemory", "ProcessHealth", "ProcessMemory", "pid_start_ticks", "process_is_gone",
    "read_cgroup_memory", "read_process_memory",
]

logger = get_logger(__name__)

_MB = 1024 * 1024
#: cgroup v1 reports "no limit" as a number near 2**63; anything past this is that.
_NO_LIMIT_FLOOR = 1 << 60


@dataclass(frozen=True, slots=True)
class CgroupMemory:
    """The container's memory as its cgroup reports it. ``None`` is "not reported", never zero."""

    source: str  # "cgroup2", "cgroup1" or "none"
    current: int | None
    limit: int | None  # None: no limit set
    peak: int | None
    oom_kill: int | None  # processes the kernel killed in this cgroup, since it was made

    def ratio(self) -> float | None:
        if self.current is None or not self.limit:
            return None
        return self.current / self.limit


@dataclass(frozen=True, slots=True)
class ProcessMemory:
    rss: int | None
    peak_rss: int | None


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None


def _int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw.split()[0])
    except (ValueError, IndexError):
        return None


def _field(text: str | None, key: str) -> int | None:
    """``key N`` from a cgroup stat file (``memory.events``, ``memory.oom_control``)."""
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == key:
            return _int(parts[1])
    return None


def read_cgroup_memory(root: str | Path = "/sys/fs/cgroup") -> CgroupMemory:
    """The container's memory, from cgroup v2 when present, else v1, else nothing."""
    base = Path(root)
    if (base / "memory.current").exists():  # cgroup v2
        raw_limit = _read(base / "memory.max")
        return CgroupMemory(
            source="cgroup2",
            current=_int(_read(base / "memory.current")),
            limit=None if raw_limit in (None, "max") else _int(raw_limit),
            peak=_int(_read(base / "memory.peak")),  # kernels from 5.19
            oom_kill=_field(_read(base / "memory.events"), "oom_kill"),
        )
    v1 = base / "memory"
    if (v1 / "memory.usage_in_bytes").exists():  # cgroup v1
        limit = _int(_read(v1 / "memory.limit_in_bytes"))
        return CgroupMemory(
            source="cgroup1",
            current=_int(_read(v1 / "memory.usage_in_bytes")),
            limit=None if limit is None or limit >= _NO_LIMIT_FLOOR else limit,
            peak=_int(_read(v1 / "memory.max_usage_in_bytes")),
            oom_kill=_field(_read(v1 / "memory.oom_control"), "oom_kill"),  # kernels from 4.13
        )
    return CgroupMemory("none", None, None, None, None)


def read_process_memory(status_path: str | Path = "/proc/self/status") -> ProcessMemory:
    """This process's resident set and its peak, from ``/proc/<pid>/status`` (kB there)."""
    text = _read(Path(status_path))
    rss, peak = _field(text, "VmRSS:"), _field(text, "VmHWM:")
    return ProcessMemory(rss * 1024 if rss is not None else None, peak * 1024 if peak is not None else None)


def pid_start_ticks(pid: int, proc_root: str | Path = "/proc") -> int | None:
    """When ``pid`` started (clock ticks since boot, field 22 of ``/proc/<pid>/stat``).

    Told apart from the pid itself because pids are reused: a beacon whose pid now belongs to another
    process still names a dead worker."""
    text = _read(Path(proc_root) / str(pid) / "stat")
    if not text:
        return None
    # The command name is in parentheses and may contain spaces; the fields after it do not.
    try:
        return int(text.rsplit(")", 1)[1].split()[19])
    except (IndexError, ValueError):
        return None


def process_is_gone(pid: int, started_ticks: int | None, proc_root: str | Path = "/proc") -> bool:
    """True when ``pid`` is not running, or is running as a different process than the one recorded."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass  # it exists and is not ours to signal
    except OSError:
        return False
    if started_ticks is None:
        return False
    now = pid_start_ticks(pid, proc_root)
    return now is not None and now != started_ticks


def _mb(value: int | None) -> float | None:
    return None if value is None else round(value / _MB, 1)


class ProcessHealth:
    """One worker's view of its own health, and of the workers that died before it."""

    def __init__(
        self,
        directory: str | Path,
        *,
        interval_s: float = 15.0,
        log_every_s: float = 300.0,
        warn_ratio: float = 0.85,
        warn_every_s: float = 60.0,
        cgroup_root: str | Path = "/sys/fs/cgroup",
        status_path: str | Path = "/proc/self/status",
        proc_root: str | Path = "/proc",
        clock: Callable[[], float] = time.time,
        pid: int | None = None,
        extra: Callable[[], Mapping[str, Any]] | None = None,
    ) -> None:
        self._dir = Path(directory)
        self._interval_s = max(1.0, interval_s)
        self._log_every_s = max(self._interval_s, log_every_s)
        self._warn_ratio = warn_ratio
        self._warn_every_s = warn_every_s
        self._cgroup_root = cgroup_root
        self._status_path = status_path
        self._proc_root = proc_root
        self._clock = clock
        self._pid = pid if pid is not None else os.getpid()
        self._extra = extra
        self._started_at = clock()
        self._started_ticks = pid_start_ticks(self._pid, proc_root)
        self._last_log = 0.0
        self._last_warn = 0.0
        self._task: asyncio.Task | None = None

    # -- one reading -----------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        process = read_process_memory(self._status_path)
        cgroup = read_cgroup_memory(self._cgroup_root)
        now = self._clock()
        extra: Mapping[str, Any] = {}
        if self._extra is not None:
            try:
                extra = dict(self._extra())
            except Exception:  # a probe of ours must never decide whether the beacon is written
                extra = {}
        return {
            "pid": self._pid, "started_at": round(self._started_at, 1), "started_ticks": self._started_ticks,
            "seen_at": round(now, 1), "uptime_s": round(now - self._started_at, 1),
            "rss_mb": _mb(process.rss), "peak_rss_mb": _mb(process.peak_rss),
            "container_mb": _mb(cgroup.current), "container_limit_mb": _mb(cgroup.limit),
            "container_peak_mb": _mb(cgroup.peak), "container_ratio": (
                None if cgroup.ratio() is None else round(cgroup.ratio(), 3)),
            "oom_kill_total": cgroup.oom_kill, "memory_source": cgroup.source, **extra,
        }

    # -- beacons ---------------------------------------------------------------------

    def _beacon(self, pid: int | None = None) -> Path:
        return self._dir / f"worker-{pid if pid is not None else self._pid}.json"

    def _write_text(self, path: Path, text: str) -> None:
        tmp = path.with_name(path.name + f".{self._pid}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)  # a reader never sees half a file

    def _write(self, path: Path, payload: Mapping[str, Any]) -> None:
        self._write_text(path, json.dumps(payload, separators=(",", ":")))

    def _oom_seen_path(self) -> Path:
        return self._dir / "oom_kill_seen"

    def _check_oom(self, oom_kill: int | None, snapshot: Mapping[str, Any]) -> int:
        """Log growth of the container's OOM counter since any worker last looked. Returns the growth."""
        if oom_kill is None:
            return 0
        seen = _int(_read(self._oom_seen_path()))
        if seen is None or oom_kill != seen:
            self._write_text(self._oom_seen_path(), str(oom_kill))
        if seen is not None and oom_kill > seen:
            logger.warning(
                "the container's memory limit killed %d process(es) since the last reading",
                oom_kill - seen,
                extra={"event": "oom_kill", "new_kills": oom_kill - seen, "oom_kill_total": oom_kill,
                       "container_mb": snapshot.get("container_mb"),
                       "container_limit_mb": snapshot.get("container_limit_mb")},
            )
            return oom_kill - seen
        return 0

    def find_gone_workers(self) -> list[dict[str, Any]]:
        """Beacons of workers that are no longer running and did not stop cleanly. Removes them."""
        gone: list[dict[str, Any]] = []
        try:
            files = sorted(self._dir.glob("worker-*.json"))
        except OSError:
            return gone
        for path in files:
            try:
                beacon = json.loads(path.read_text(encoding="utf-8"))
                pid = int(beacon["pid"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if pid == self._pid or not process_is_gone(pid, beacon.get("started_ticks"), self._proc_root):
                continue
            beacon["last_seen_age_s"] = round(self._clock() - float(beacon.get("seen_at") or 0.0), 1)
            gone.append(beacon)
            try:
                path.unlink()
            except OSError:
                pass
        return gone

    # -- lifecycle -------------------------------------------------------------------

    def start(self) -> list[dict[str, Any]]:
        """Log this worker's start, and what is known about the workers that died before it."""
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            snapshot = self.snapshot()
            gone = self.find_gone_workers()
            killed = self._check_oom(snapshot["oom_kill_total"], snapshot)
            for beacon in gone:
                logger.warning(
                    "worker %s is gone without a clean exit; last seen %.0f s before this start",
                    beacon.get("pid"), beacon.get("last_seen_age_s") or 0.0,
                    extra={"event": "worker_gone", "gone_pid": beacon.get("pid"),
                           "container_oom_kills_new": killed, "last_reading": beacon},
                )
            logger.info(
                "worker started", extra={"event": "worker_started", "reading": snapshot,
                                         "workers_gone": len(gone)},
            )
            self._write(self._beacon(), snapshot)
            return gone
        except Exception:
            logger.warning("process health could not start", exc_info=True)
            return []

    def sample(self) -> dict[str, Any]:
        """One reading: refresh this worker's beacon, warn near the limit, log now and then."""
        try:
            snapshot = self.snapshot()
            self._write(self._beacon(), snapshot)
            self._check_oom(snapshot["oom_kill_total"], snapshot)
            now = self._clock()
            ratio = snapshot["container_ratio"]
            if ratio is not None and ratio >= self._warn_ratio and now - self._last_warn >= self._warn_every_s:
                self._last_warn = now
                logger.warning(
                    "container memory is at %.0f%% of its limit", ratio * 100,
                    extra={"event": "memory_near_limit", "reading": snapshot},
                )
            if now - self._last_log >= self._log_every_s:
                self._last_log = now
                logger.info("worker memory", extra={"event": "worker_memory", "reading": snapshot})
            return snapshot
        except Exception:
            logger.debug("process health sample failed", exc_info=True)
            return {}

    async def run(self) -> None:
        """Sample until cancelled."""
        while True:
            await asyncio.sleep(self._interval_s)
            self.sample()

    def start_background(self) -> None:
        """``start()``, then sample in the background on the running loop."""
        self.start()
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self.run())

    async def stop(self, reason: str = "shutdown") -> None:
        """A clean stop: say so, and remove the beacon so the next worker does not report this one dead."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        try:
            logger.info("worker stopping", extra={"event": "worker_stopping", "reason": reason,
                                                  "reading": self.snapshot()})
            self._beacon().unlink(missing_ok=True)
        except Exception:
            logger.debug("process health could not stop cleanly", exc_info=True)
