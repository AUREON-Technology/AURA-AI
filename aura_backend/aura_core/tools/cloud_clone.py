"""Asynchronous, bounded clone for a cloud session (ADR-072 WP-10, closes G-14).

``POST /cloud/sessions/{id}/clone`` returns at once; the clone runs in a background task and its
state (``queued`` -> ``cloning`` -> ``ready`` | ``failed``, with a phase and a percentage where git
reports one) is written to the session record, so a large repository never holds an HTTP request or
a turn open and a client can poll ``GET /cloud/sessions/{id}``.

Guarantees, each pinned by ``tests/unit/test_cloud_clone.py``:

* **Limits are enforced, not advertised.** Repository size (GitHub's figure *before* transferring,
  then the bytes actually on disk while cloning), file count, and wall-clock time. A breach kills git,
  removes everything it wrote, and ends ``failed`` with a stable reason code.
* **A half-checkout never looks ready.** git clones into a staging folder; the checkout is moved into
  the workspace in one step only after every check passed, and ``ready`` is written after that.
* **Retry is a fresh attempt.** ``failed`` -> start again; ``queued``/``cloning`` with a live task ->
  the same job comes back; an in-flight state with no live task (the process restarted) reads as
  ``failed`` / ``clone_interrupted``.
* **The token stays on the host.** It is handed to ``HostGitService`` (``GIT_ASKPASS``, never argv,
  never the checkout) and every message written to a status, an error or a log goes through
  ``scrub_secrets`` first.

Layering: depends on the domain only; the store, git service, runner and workspace opener are injected.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import secrets
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..domain.cloud_clone import (
    CloneLimits, CloneRefused, CloneStatus, GitRefusal, human_bytes, scrub_secrets,
)
from ..domain.errors import NotFoundError
from ..domain.identifiers import UserId
from ..observability.logging import get_logger
from ..ports.runtime import AuditEvent

__all__ = ["CloneService", "parse_progress", "tree_stats"]

logger = get_logger("tools.cloud_clone")

#: git's progress lines -> (phase, overall percent range). Overall = lo + (hi - lo) * git's own percent.
_PHASES: tuple[tuple[str, str, int, int], ...] = (
    ("Enumerating objects", "counting", 0, 8),
    ("Counting objects", "counting", 0, 8),
    ("Compressing objects", "counting", 0, 8),
    ("Receiving objects", "receiving", 8, 70),
    ("Resolving deltas", "resolving", 70, 85),
    ("Updating files", "checkout", 85, 99),
)
_PERCENT = re.compile(r"^(?:remote:\s*)?([A-Za-z ]+?):\s+(\d{1,3})%")


def parse_progress(line: str) -> tuple[str, int] | None:
    """``(phase, overall percent)`` for one git progress line, else ``None``."""
    found = _PERCENT.match(line.strip())
    if not found:
        return None
    for label, phase, lo, hi in _PHASES:
        if found.group(1).strip() == label:
            pct = max(0, min(100, int(found.group(2))))
            return phase, lo + (hi - lo) * pct // 100
    return None


def tree_stats(path: Path) -> tuple[int, int]:
    """``(bytes on disk, files in the working tree)`` below ``path``. Symlinks are counted, never
    followed; ``.git`` counts toward bytes but not toward files.

    This also runs while git is still writing the tree (the in-flight size check), so two things
    git does there are not counted twice:

    * A file with several names is one file on disk. git writes a pack as ``tmp_pack_*``, then
      hard-links it to ``pack-<hash>.pack`` and only afterwards removes the temporary name (the
      same for ``.idx``, ``.rev`` and loose objects); counting both names counted the pack twice,
      and refused a repository that fits.
    * ``*.lock`` and ``*.keep`` inside ``.git`` are git's own short-lived lock and marker files
      (``config.lock`` is a copy of ``config`` while it is rewritten). None is left once git
      exits, so the check after the clone is unchanged. The temporary pack being downloaded is
      not one of them: it is still counted, which is what stops an oversized clone mid-way.
    """
    total = files = 0
    seen: set[tuple[int, int]] = set()
    stack = [path]
    while stack:
        directory = stack.pop()
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            in_git = Path(entry.path).relative_to(path).parts[0] == ".git"
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                    continue
                if in_git and entry.name.endswith((".lock", ".keep")):
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if not in_git:
                files += 1  # a path is a path: the file limit counts every name
            if info.st_nlink > 1:
                inode = (info.st_dev, info.st_ino)
                if inode in seen:
                    continue
                seen.add(inode)
            total += info.st_size
    return total, files


class CloneService:
    def __init__(
        self, *, store: Any, clock: Any, limits: CloneLimits, host_git: Any, runner: Any,
        open_workspace: Callable[[UserId, str], Awaitable[Any]],
        token_resolver: Callable[[UserId], Awaitable[str | None]] | None = None,
        size_probe: Callable[[UserId, str], Awaitable[int | None]] | None = None,
        transfer_for: Callable[[Any, Any], Any] | None = None, audit: Any = None,
        watch_interval_s: float = 2.0,
    ) -> None:
        self._store, self._clock, self._limits = store, clock, limits.validated()
        self._git, self._runner, self._open = host_git, runner, open_workspace
        self._token, self._probe, self._audit = token_resolver, size_probe, audit
        self._transfer_for = transfer_for
        self._interval = watch_interval_s
        self._tasks: dict[tuple[str, str], asyncio.Task] = {}
        self._live: dict[tuple[str, str], CloneStatus] = {}
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    # -- reads -----------------------------------------------------------------------------

    async def _session(self, owner: str, session_id: str) -> Any:
        found = await self._store.get(owner, session_id)
        if found is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return found

    async def status(self, owner: str, session_id: str) -> CloneStatus | None:
        """The clone's state, or ``None`` before one was ever started. Only the owner's sessions."""
        key = (owner, session_id)
        live = self._live.get(key)
        if live is not None and key in self._tasks:
            return live
        stored = CloneStatus.from_mapping((await self._session(owner, session_id)).payload.clone)
        if stored is not None and stored.active and key not in self._tasks:
            # Said to be running, but nothing in this process is running it: the server restarted
            # mid-clone. Reporting it as running forever would hang the client; staging was in a
            # temp folder or a hidden workspace folder that is never the checkout.
            stored = await self._write(owner, session_id, replace(
                stored, state="failed", phase="failed", percent=None, reason_code="clone_interrupted",
                message=CloneRefused("clone_interrupted", repo=(await self._session(owner, session_id)).repo).reason,
                finished_at=self._clock.now(),
            ))
        return stored

    # -- start -----------------------------------------------------------------------------

    async def start(self, owner: str, session_id: str) -> tuple[CloneStatus, bool]:
        """Begin (or retry) the clone. ``(status, started)``: ``started`` is False when an
        in-flight or finished clone was returned instead."""
        key = (owner, session_id)
        async with self._locks.setdefault(key, asyncio.Lock()):
            session = await self._session(owner, session_id)
            current = await self.status(owner, session_id)
            if current is not None and (current.active or current.state == "ready"):
                return current, False
            now = self._clock.now()
            fresh = CloneStatus(
                state="queued", phase="queued", percent=0, attempts=(current.attempts + 1) if current else 1,
                started_at=now, updated_at=now,
            )
            await self._write(owner, session_id, fresh)
            self._live[key] = fresh
            task = asyncio.ensure_future(self._run(owner, session_id, session.repo))
            self._tasks[key] = task
            task.add_done_callback(lambda _t, k=key: self._tasks.pop(k, None))
            return fresh, True

    async def wait(self, owner: str, session_id: str) -> None:
        """Wait for the running clone, if any (tests; shutdown)."""
        task = self._tasks.get((owner, session_id))
        if task is not None:
            with contextlib.suppress(BaseException):
                await asyncio.shield(task)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        for task in list(self._tasks.values()):
            with contextlib.suppress(BaseException):
                await task

    # -- the clone itself -------------------------------------------------------------------

    async def _write(self, owner: str, session_id: str, status: CloneStatus) -> CloneStatus:
        status = replace(status, updated_at=self._clock.now())
        # Only the clone part, under the row's lock: a message sent while the copy runs is stored in the
        # same payload.
        await self._store.edit_payload(
            owner, session_id, lambda payload: replace(payload, clone=status.as_dict()), at=self._clock.now())
        return status

    async def _audit_event(self, owner: str, session_id: str, repo: str, outcome: str, **detail: Any) -> None:
        if self._audit is None:
            return
        try:
            await self._audit.record(AuditEvent(
                action="cloud.clone", actor=owner, outcome=outcome, resource=f"cloud_session:{session_id}",
                at=self._clock.now(), detail={"repo": repo, **detail},
            ))
        except Exception:  # an audit outage must not turn a finished clone into a failed one
            logger.warning("clone audit failed", exc_info=True)

    async def _run(self, owner: str, session_id: str, repo: str) -> None:
        key = (owner, session_id)
        status = self._live[key]
        staging: Path | None = None
        token: str | None = None
        persisted_at, persisting = status.updated_at, False

        async def set_state(**changes: Any) -> None:
            nonlocal status, persisted_at
            status = replace(status, **changes)
            self._live[key] = status
            status = await self._write(owner, session_id, status)
            self._live[key] = status
            persisted_at = status.updated_at

        def on_progress(line: str) -> None:
            nonlocal status, persisting
            parsed = parse_progress(line)
            if parsed is None:
                return
            phase, pct = parsed
            changed = phase != status.phase or pct >= (status.percent or 0) + 5
            status = replace(status, phase=phase, percent=max(pct, status.percent or 0) if phase == status.phase else pct)
            self._live[key] = status
            if changed and not persisting:  # coalesce: one write in flight at a time
                persisting = True

                async def flush() -> None:
                    nonlocal persisting
                    try:
                        await self._write(owner, session_id, status)
                    except Exception:
                        logger.debug("clone progress write failed", exc_info=True)
                    finally:
                        persisting = False

                asyncio.ensure_future(flush())

        try:
            token = await self._token(UserId(owner)) if self._token else None
            await set_state(state="cloning", phase="counting", percent=1)
            limits = self._limits
            if self._probe is not None:
                try:
                    size = await self._probe(UserId(owner), repo)
                except Exception:  # an estimate: GitHub being unreachable must not block, the disk check still runs
                    size = None
                if size is not None and size > limits.max_repo_bytes:
                    raise CloneRefused("clone_repo_too_large", repo=repo, limit=human_bytes(limits.max_repo_bytes),
                                       value=human_bytes(size))
            opened = await self._open(UserId(owner), repo)
            transfer = self._transfer_for(self._runner, opened.handle) if self._transfer_for else None
            subdir = repo.split("/", 1)[1]
            if transfer is None:
                root = Path(await self._runner.workspace_path(opened.handle)).resolve()
                dest_final = root / subdir
                if await self._git.is_repository(dest_final):
                    await set_state(state="ready", phase="done", percent=100, path=subdir, finished_at=self._clock.now())
                    await self._audit_event(owner, session_id, repo, "ok", note="already present")
                    return
                staging = root / f".aura-clone-{secrets.token_hex(6)}"
            else:
                staging = Path(tempfile.mkdtemp(prefix="aura-clone-"))
            checkout = staging / "checkout"
            staging.mkdir(parents=True, exist_ok=True)

            async def watch() -> str | None:
                size, files = await asyncio.to_thread(tree_stats, checkout)
                if size > limits.max_repo_bytes:
                    return "clone_repo_too_large"
                return "clone_too_many_files" if files > limits.max_files else None

            await self._git.clone(
                repo, dest=checkout, token=token, depth=limits.depth, timeout_s=limits.max_clone_s,
                on_progress=on_progress, watch=watch, watch_interval_s=self._interval,
            )
            await set_state(phase="checking", percent=90)
            size, files = await asyncio.to_thread(tree_stats, checkout)
            if size > limits.max_repo_bytes:
                raise CloneRefused("clone_repo_too_large", repo=repo, limit=human_bytes(limits.max_repo_bytes),
                                   value=human_bytes(size))
            if files > limits.max_files:
                raise CloneRefused("clone_too_many_files", repo=repo, limit=limits.max_files, value=files)
            await set_state(phase="placing", percent=95)
            if transfer is None:
                os.replace(checkout, dest_final)  # one step: it is there whole or not at all
            else:
                try:
                    await transfer.import_repository(opened.handle, checkout, subdir)
                except BaseException:
                    with contextlib.suppress(Exception):
                        await self._runner.run(opened.handle, ["rm", "-rf", "--", subdir], timeout_s=60.0)
                    raise
            await set_state(state="ready", phase="done", percent=100, path=subdir,
                            reason_code=None, message=None, finished_at=self._clock.now())
            await self._audit_event(owner, session_id, repo, "ok", files=files, bytes=size)
        except asyncio.CancelledError:
            await self._fail(owner, session_id, repo, status, CloneRefused("clone_interrupted", repo=repo), token)
            raise
        except Exception as exc:
            await self._fail(owner, session_id, repo, status, exc, token)
        finally:
            if staging is not None:
                shutil.rmtree(staging, ignore_errors=True)
            self._live.pop(key, None)

    async def _fail(self, owner: str, session_id: str, repo: str, status: CloneStatus, exc: BaseException,
                    token: str | None) -> None:
        limits = self._limits
        name = type(exc).__name__
        if isinstance(exc, GitRefusal):
            code, message = exc.code, exc.reason
        elif name == "GitAborted":
            code = exc.reason  # type: ignore[attr-defined]
            message = CloneRefused(code, repo=repo, limit=(human_bytes(limits.max_repo_bytes) if code == "clone_repo_too_large"
                                                          else limits.max_files), value="over the limit").reason
        elif name == "GitTimeout":
            code, message = "clone_timeout", CloneRefused("clone_timeout", repo=repo, limit=f"{limits.max_clone_s:.0f}s").reason
        else:
            code = "clone_failed"
            message = CloneRefused("clone_failed", repo=repo, value=scrub_secrets(str(exc), token)[:300]).reason
        message = scrub_secrets(message, token)
        logger.warning("cloud clone failed", extra={"repo": repo, "reason_code": code})
        with contextlib.suppress(Exception):
            await self._write(owner, session_id, replace(
                status, state="failed", phase="failed", percent=None, reason_code=code, message=message,
                finished_at=self._clock.now(), path=None,
            ))
        await self._audit_event(owner, session_id, repo, "refused" if code != "clone_failed" else "error", reason_code=code)
