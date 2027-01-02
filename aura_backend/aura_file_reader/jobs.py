"""The files being read: each in a closed process of its own, stopped when it goes past a limit.

Everything here lives in this process and in one folder. Nothing is kept once it is collected, and a
restart forgets it all: the gateway then says that the file has to be added again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .limits import Limits

__all__ = ["Busy", "Jobs", "Job"]

logger = logging.getLogger("aura_file_reader")

#: The first of the user ids the closed processes run under, one for each place in the queue, so a
#: file's process cannot look at another file's folder or at this service. Only when it may choose.
FIRST_UID = 20_000


class Busy(Exception):
    """Too many files are waiting."""


@dataclass
class Job:
    id: str
    folder: Path
    kind: str  # document | scan | recording
    state: str = "waiting"  # waiting | reading | done | failed
    reason: str = ""
    progress: list[Any] = field(default_factory=list)
    finished_at: float = 0.0
    process: asyncio.subprocess.Process | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None

    def view(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "state": self.state}
        if self.reason:
            out["reason"] = self.reason
        if self.state == "reading":
            try:
                done, total, unit = json.loads((self.folder / "progress").read_text(encoding="utf-8"))
                out["progress"] = {"done": int(done), "total": int(total), "unit": str(unit)}
            except (OSError, ValueError, TypeError):
                pass
        return out


class Jobs:
    def __init__(self, root: Path, limits: Limits) -> None:
        self._root, self._limits = root, limits
        self._jobs: dict[str, Job] = {}
        self._slots: dict[bool, asyncio.Queue[int]] = {}
        self._sweeper: asyncio.Task[None] | None = None

    async def start(self) -> None:
        shutil.rmtree(self._root, ignore_errors=True)  # what an earlier run left behind
        self._root.mkdir(parents=True, mode=0o711)
        documents, recordings = self._limits.documents_at_once, self._limits.recordings_at_once
        for recording, places in ((False, range(documents)), (True, range(documents, documents + recordings))):
            queue: asyncio.Queue[int] = asyncio.Queue()
            for place in places:
                queue.put_nowait(place)
            self._slots[recording] = queue
        self._sweeper = asyncio.create_task(self._sweep())

    async def stop(self) -> None:
        if self._sweeper is not None:
            self._sweeper.cancel()
        for job_id in list(self._jobs):
            await self.forget(job_id)

    def add(self, data: bytes, ask: dict[str, Any], *, kind: str) -> Job:
        if sum(1 for j in self._jobs.values() if j.state == "waiting") >= self._limits.max_waiting:
            raise Busy
        job_id = uuid.uuid4().hex
        folder = self._root / job_id
        folder.mkdir(mode=0o700)
        (folder / "file").write_bytes(data)
        job = Job(id=job_id, folder=folder, kind=kind)
        for_s = self._limits.seconds_for(kind)
        # The process stops itself a little early, so what it has by then is kept.
        (folder / "ask.json").write_text(json.dumps({**ask, "for_s": for_s - 5}), encoding="utf-8")
        self._jobs[job_id] = job
        job.task = asyncio.create_task(self._read(job, for_s))
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def answer(self, job: Job) -> bytes:
        return (job.folder / "answer.json").read_bytes()

    async def forget(self, job_id: str) -> bool:
        job = self._jobs.pop(job_id, None)
        if job is None:
            return False
        if job.task is not None:
            job.task.cancel()
            await asyncio.gather(job.task, return_exceptions=True)
        shutil.rmtree(job.folder, ignore_errors=True)
        return True

    # -- one file ---------------------------------------------------------------------------

    async def _read(self, job: Job, for_s: int) -> None:
        slots = self._slots[job.kind == "recording"]
        place = await slots.get()
        started = time.monotonic()
        try:
            job.state = "reading"
            job.reason = await self._run(job, place, for_s)
            job.state = "failed" if job.reason else "done"
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - one file must never stop the service
            logger.exception("a file could not be read")
            job.state, job.reason = "failed", "crashed"
        finally:
            slots.put_nowait(place)
            job.finished_at = time.monotonic()
            shutil.rmtree(job.folder / "work", ignore_errors=True)
            (job.folder / "file").unlink(missing_ok=True)
            job.done.set()
            # Never the file's name or its words.
            logger.info("read a file: kind=%s state=%s reason=%s seconds=%.1f", job.kind, job.state, job.reason or "-",
                        time.monotonic() - started)

    async def _run(self, job: Job, place: int, for_s: int) -> str:
        who: dict[str, Any] = {}
        if os.geteuid() == 0:
            uid = FIRST_UID + place
            who = {"user": uid, "group": uid, "extra_groups": []}
            for path in (job.folder, *job.folder.iterdir()):
                os.chown(path, uid, uid)
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": str(job.folder), "TMPDIR": str(job.folder),
            "LANG": "C.UTF-8", "PYTHONPATH": os.pathsep.join(p for p in sys.path if p), "OMP_THREAD_LIMIT": "2",
            **{k: v for k, v in os.environ.items() if k.startswith(("HF_HOME", "READER_WHISPER", "TESSDATA"))},
        }
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "aura_file_reader.worker", str(job.folder), env=env, cwd=job.folder,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True, **who,
        )
        job.process = process
        until = time.monotonic() + for_s
        try:
            while True:
                try:
                    await asyncio.wait_for(process.wait(), timeout=0.5)
                    break
                except asyncio.TimeoutError:
                    if time.monotonic() > until:
                        return "time"
                    if await asyncio.to_thread(_memory_of, process.pid) > self._limits.memory_bytes:
                        return "memory"
        finally:
            _stop_all(process.pid)
            if process.returncode is None:
                await process.wait()
        return "" if process.returncode == 0 and (job.folder / "answer.json").is_file() else "crashed"

    async def _sweep(self) -> None:
        while True:
            await asyncio.sleep(60)
            now = time.monotonic()
            for job_id in [j.id for j in self._jobs.values() if j.finished_at and now - j.finished_at > self._limits.keep_s]:
                await self.forget(job_id)


def _session_of(stat: str) -> tuple[int, int]:
    """``(session, resident pages)`` from a ``/proc/<pid>/stat`` line."""
    fields = stat.rsplit(")", 1)[1].split()
    return int(fields[3]), int(fields[21])


def _session(leader: int) -> list[tuple[int, int]]:
    """``(pid, resident bytes)`` of every process in ``leader``'s session: LibreOffice and ffmpeg
    are started by the worker and count with it."""
    out = []
    page = os.sysconf("SC_PAGE_SIZE")
    for entry in os.scandir("/proc"):
        if entry.name.isdigit():
            try:
                session, pages = _session_of(Path(entry.path, "stat").read_text())
            except (OSError, ValueError, IndexError):
                continue
            if session == leader:
                out.append((int(entry.name), pages * page))
    return out


def _memory_of(leader: int) -> int:
    return sum(size for _, size in _session(leader))


def _stop_all(leader: int) -> None:
    for pid, _ in _session(leader):
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
