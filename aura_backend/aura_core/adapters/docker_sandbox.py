"""Docker sandbox adapter: one ephemeral container per engineer-agent task.

``docker`` is imported lazily inside methods, matching every other adapter's rule that importing
this module must never require the dependency -- let alone a reachable daemon -- to be present.
:func:`docker_available` is the same "import succeeds *and* the thing actually answers" probe as
``tesseract_available()``/``faster_whisper_available()``, so ``Container._build_sandbox_runner``
can return ``None`` for a deployment that opted in but has no reachable Docker daemon, rather than
failing at startup.

**Bind-mount sources are host paths.** When this adapter runs inside a container itself (the
deployed case: the gateway talks to the host daemon through ``docker-socket-proxy``), a
workspace directory it creates in its *own* filesystem is not the directory the daemon mounts
under that name -- the daemon resolves the source on the host and silently creates an empty one
there. The two sides then disagree: ``write_file`` writes here, ``run_command`` reads there, and
nothing errors. ``host_root`` closes that gap by naming a directory bind-mounted into this
process at the same absolute path it has on the host, so one path means one directory. It is
optional precisely because the local and test cases have no such split.

**Commands run in their own container, not via ``docker exec``.** The deployed gateway reaches
the daemon through ``docker-socket-proxy``, whose allowlist is daemon-wide rather than
per-container: turning on ``EXEC`` so a workspace could be entered would equally allow entering
``postgres`` or ``ollama``, so both compose files set ``EXEC: "0"`` and exec is refused with a
403. Starting a container needs only ``CONTAINERS``, which is already allowed. See :meth:`run`.

**The settings below are enforced server-side too (audit F19).** The proxy filters endpoints, not
request bodies, so the deployed gateway's ``DOCKER_HOST`` names ``sandbox-broker``
(``deploy/sandbox-broker/broker.py``) instead, which refuses any create that is not exactly what
:meth:`_container_kwargs` builds and any operation on a container without a sandbox label. A
change to the launch arguments here has to be matched there, or every command is refused;
``tests/unit/test_sandbox_broker_policy.py`` drives this adapter through the broker to catch it.

Network isolation is split between this adapter and the compose stack, and neither half works
alone. This adapter attaches containers to the network name it is given (or disables networking
outright when given none) and sets ``HTTP(S)_PROXY`` when a proxy is configured. The compose file
makes ``sandbox_egress`` ``internal: true`` and puts an allowlisting ``sandbox-proxy`` sidecar on
it, so those variables are not a suggestion a determined command could ignore: there is no other
route out, and a client that skips the proxy simply fails to connect.
"""

from __future__ import annotations

import asyncio
import errno
import os
import shutil
import stat
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from ..domain.files import strip_absolute_prefix
from ..observability.logging import get_logger
from ..ports.coding import FileWriteOp, SandboxHandle, SandboxResult
from .sandbox_fs import ConfinementError, delete_entry, make_dirs_at, open_parent, read_regular, rename_entry

__all__ = ["DockerSandboxRunner", "SandboxError", "SandboxImageMissingError", "docker_available"]

logger = get_logger("adapters.docker_sandbox")

_WORKDIR = "/workspace"

#: Marks a container as a durable engineer-agent workspace and carries its key. The label, not
#: this process's memory, is the source of truth: it survives a gateway restart, which is exactly
#: when in-memory bookkeeping would otherwise start a second container over an existing checkout.
_WORKSPACE_LABEL = "aura.workspace"

#: Marks a throwaway container started to run exactly one command. It is removed as soon as the
#: command finishes; the label exists so one orphaned by this process dying mid-command is
#: findable, and :meth:`DockerSandboxRunner.reap_orphaned_commands` removes it (at startup
#: reconciliation and on every periodic workspace reap).
_ONESHOT_LABEL = "aura.sandbox.oneshot"

#: Seconds to let a workspace's processes finish on pause before the daemon kills them. Short --
#: a paused workspace's value is its files, and nothing in flight is expected to survive.
_STOP_TIMEOUT_S = 10

#: Slack added to a command's own timeout before this process stops waiting on the daemon at all.
#: The inner `container.wait(timeout=...)` is what normally enforces the deadline; this only
#: bounds the case where the daemon itself stops answering, which would otherwise hang the turn.
_WAIT_GRACE_S = 15.0

#: The longest a one-shot command can legitimately run: ``run_command``'s own ceiling
#: (``tools/coding.py::_RUN_COMMAND_MAX_TIMEOUT_S``, pinned equal by
#: ``tests/unit/test_sandbox_orphans_and_disk.py``) plus the grace above.
_ONESHOT_MAX_LIFETIME_S = 600 + _WAIT_GRACE_S

#: A one-shot container older than this was abandoned by whoever started it (a gateway killed
#: mid-command, a removal the daemon refused) and is removed by :meth:`reap_orphaned_commands`.
#: The margin covers clock skew and a slow log read; nothing in flight is ever this old, so the
#: reaper cannot take a container another gateway worker is still waiting on.
_ONESHOT_ORPHAN_AGE_S = _ONESHOT_MAX_LIFETIME_S + 60.0

#: How often a running command's workspace is measured against its disk allowance. A command
#: writing faster than the disk fills between two checks can overshoot by at most one interval's
#: worth of writes before it is killed.
_DISK_POLL_S = 2.0


def _tree_bytes(root: Path, *, stop_after: int | None = None) -> int:
    """Bytes of regular files under ``root``, not following symlinks.

    Stops early once the total passes ``stop_after``: the watchdog only needs to know that the
    limit was crossed, and a runaway command is exactly when a full walk is most expensive.
    """
    total = 0
    for directory, _dirs, files in os.walk(root, followlinks=False, onerror=lambda _e: None):
        for name in files:
            try:
                info = os.lstat(os.path.join(directory, name))
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
        if stop_after is not None and total > stop_after:
            return total
    return total


def _container_created(container: Any) -> datetime | None:
    """When the daemon created ``container``. ``GET /containers/json`` (what ``list`` returns)
    gives a Unix timestamp; ``inspect`` gives RFC 3339 with nanoseconds. Either is accepted."""
    created = (getattr(container, "attrs", None) or {}).get("Created")
    if isinstance(created, (int, float)):
        return datetime.fromtimestamp(created, tz=timezone.utc)
    if isinstance(created, str) and len(created) >= 19:
        try:
            return datetime.strptime(created[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


#: Most of one stream (stdout or stderr) a one-shot command may hand back, in bytes. Deliberately
#: the same size as `tools/coding.py::_RUN_COMMAND_STREAM_CAP_CHARS`, which caps the streaming
#: path. The *tail* is kept, because what a test runner or build says last (its summary, its
#: error) is what matters.
_ONESHOT_STREAM_CAP_BYTES = 200_000


#: Lines asked of the daemon for each stream, so the log is cut *before* it reaches this process.
#: The sandbox broker refuses a followed (streamed) log, but it allows ``tail``.
_ONESHOT_TAIL_LINES = 5_000


def _read_tail(container: Any, *, stdout: bool, stderr: bool) -> tuple[bytes, bool]:
    """The end of one of a container's log streams, at most ``_ONESHOT_STREAM_CAP_BYTES`` long.

    ``container.logs()`` with no limit reads the whole log into this process, so a command that
    printed without limit would grow the gateway's memory with it. The daemon is asked for the last
    ``_ONESHOT_TAIL_LINES`` lines only, and the result is then cut to the byte cap (a few very long
    lines can still exceed it). Returns ``(bytes, was_cut)``; ``was_cut`` is also set when the line
    limit was reached, since lines before it may have been dropped.
    """
    data = container.logs(stdout=stdout, stderr=stderr, tail=_ONESHOT_TAIL_LINES) or b""
    cut = data.count(b"\n") >= _ONESHOT_TAIL_LINES
    if len(data) > _ONESHOT_STREAM_CAP_BYTES:
        data = data[-_ONESHOT_STREAM_CAP_BYTES:]
        cut = True
    return data, cut


def _decode_tail(data: bytes, cut: bool, stream: str) -> tuple[str, str]:
    """Decode a tail from ``_read_tail``; the note is empty unless something was cut.

    A cut can land inside a multi-byte character, so leading continuation bytes are dropped
    rather than decoded as replacement characters that would push the result back over the cap.
    """
    if not cut:
        return data.decode("utf-8", errors="replace"), ""
    while data and (data[0] & 0xC0) == 0x80:
        data = data[1:]
    return (
        data.decode("utf-8", errors="replace"),
        f"\n[aura] {stream} truncated: showing only the end of the output",
    )


def _read_streams(container: Any) -> tuple[str, str]:
    """A container's stdout and stderr as bounded text, with any truncation noted on stderr."""
    out, out_note = _decode_tail(*_read_tail(container, stdout=True, stderr=False), "stdout")
    err, err_note = _decode_tail(*_read_tail(container, stdout=False, stderr=True), "stderr")
    return out, err + out_note + err_note


#: Must match the uid/gid created in deploy/sandbox/Dockerfile, because the host workspace
#: directory is chowned to it. Mismatch shows up as permission errors on the first write, not at
#: container start, so the two are deliberately stated in both places rather than inferred.
_SANDBOX_UID_N = 10001
_SANDBOX_GID_N = 10001
_SANDBOX_UID = f"{_SANDBOX_UID_N}:{_SANDBOX_GID_N}"

#: Enough for a real build (a test runner forks freely); far short of exhausting the host.
_PIDS_LIMIT = 512
_NOFILE_LIMIT = 4096
_NPROC_LIMIT = 512


def _ulimit(name: str, value: int) -> Any:
    """Build a docker-py Ulimit lazily, so importing this module still needs no `docker`."""
    from docker.types import Ulimit

    return Ulimit(name=name, soft=value, hard=value)


def _is_read_timeout(exc: BaseException) -> bool:
    """True for the read timeout ``container.wait(timeout=...)`` surfaces when a command overruns.

    Matched on the exception's *name*, walking the ``__cause__``/``__context__`` chain, because
    docker-py raises this from ``requests`` and wraps it inconsistently across versions --
    and because naming the class would mean importing ``requests`` at module scope, which this
    module deliberately does not do (see the module docstring's lazy-import rule). Anything that
    is not a timeout is re-raised by the caller rather than reported as one.
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if "timeout" in type(current).__name__.lower():
            return True
        current = current.__cause__ or current.__context__
    return False


class SandboxError(RuntimeError):
    """Raised for any sandbox lifecycle or containment failure."""


class SandboxImageMissingError(SandboxError):
    """The sandbox image is not on this host and cannot be pulled here.

    ``tool_error_kind`` is read by ``tools/base.py`` so the model and the recovery policy see a
    deployment problem to surface, not a raw Docker error to retry (AG-036).
    """

    tool_error_kind = "sandbox_image_missing"


def _run_container(client: Any, image: str, run_kwargs: dict[str, Any]) -> Any:
    """``client.containers.run``, with a missing image reported as what it is.

    The socket proxy forbids ``docker pull`` (``IMAGES`` is off), so an unbuilt image shows up as
    ``ImageNotFound`` or as the proxy's 403 on ``images/create`` -- either way the fix is to build
    the image, which Docker's own text does not say.
    """
    try:
        return client.containers.run(**run_kwargs)
    except Exception as exc:
        name = type(exc).__name__
        text = str(exc).lower()
        explanation = str(getattr(exc, "explanation", "") or "").lower()
        if name == "ImageNotFound" or "images/create" in text or "images/create" in explanation \
                or "no such image" in text:
            raise SandboxImageMissingError(
                f"the sandbox image {image!r} is not available on this host, so no command can run. "
                "An operator must build it (docker compose --profile sandbox build sandbox-image); "
                "retrying will not help."
            ) from exc
        raise


#: The largest text file ``read_file`` will load for an edit. An edit holds the whole file in
#: memory twice (old and new text); a multi-hundred-megabyte log is not something to patch with a
#: find/replace, and refusing it is better than exhausting the gateway.
_MAX_EDIT_BYTES = 10 * 1024 * 1024
#: The largest file ``read_file_bytes`` will return (the PDF reader's own ceiling).
_MAX_READ_BYTES = 100 * 1024 * 1024
#: Command output kept per stream. ``container.logs()`` has already loaded all of it by the time
#: this applies, so this bounds what is decoded and returned, not what the daemon sent -- a command
#: that prints gigabytes is still the pids/memory limits' problem. Head and tail are both kept
#: because a build's cause is at the top and its verdict at the bottom.
_MAX_LOG_BYTES = 4 * 1024 * 1024
_LOG_HEAD_BYTES = 1 * 1024 * 1024


def _cap_log(data: bytes) -> bytes:
    """``data`` unchanged when it fits, else its head and tail around an explicit marker."""
    if len(data) <= _MAX_LOG_BYTES:
        return data
    tail = _MAX_LOG_BYTES - _LOG_HEAD_BYTES
    omitted = len(data) - _LOG_HEAD_BYTES - tail
    return (
        data[:_LOG_HEAD_BYTES]
        + f"\n[aura] {omitted} bytes of output omitted from the middle\n".encode("utf-8")
        + data[-tail:]
    )


def decode_workspace_text(data: bytes, label: str) -> str:
    """Decode a workspace file as UTF-8 *exactly*: no newline translation, no replacement.

    ``Path.read_text`` turns ``\\r\\n`` into ``\\n`` and ``write_text`` does not turn it back, so an
    edit to a CRLF file silently rewrote every line ending in it. Working in bytes keeps the file as
    it was except where the edit is. A file that is not UTF-8 text is refused by name rather than
    decoded lossily: writing lossy text back would destroy it.
    """
    if data.startswith(b"%PDF-"):
        raise SandboxError(f"{label} is a PDF, not a text file; its text cannot be edited in place")
    if b"\x00" in data[:8192]:
        raise SandboxError(f"{label} is a binary file, not UTF-8 text")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SandboxError(
            f"{label} is not valid UTF-8 text (byte {exc.start}); refusing to treat it as text"
        ) from None


def _grant_path(path: Path, *, directory: bool, fd: int | None = None) -> None:
    """Make a path this process just created usable by the sandbox uid.

    Files and directories created here belong to the gateway's uid, so a command in the container
    (uid 10001) could read them but not modify them in place (``black .``, ``echo >> file``) or add
    to a directory ``write_file`` made for it. Same chown-or-chmod fallback as the workspace root.

    Given ``fd`` it acts on that open descriptor -- the object this call created -- never on
    whatever ``path`` names by now: the workspace is writable by the sandboxed command, which can
    swap a name for a symlink between creation and this call (audit AG-020). Without one it does
    not follow a symlink either.
    """
    mode = 0o777 if directory else 0o666
    try:
        if fd is not None:
            os.fchown(fd, _SANDBOX_UID_N, _SANDBOX_GID_N)
        else:
            os.chown(path, _SANDBOX_UID_N, _SANDBOX_GID_N, follow_symlinks=False)
    except (OSError, AttributeError):
        try:
            if fd is not None:
                os.fchmod(fd, mode)
            elif not path.is_symlink():
                path.chmod(mode)
        except OSError:
            logger.debug("could not grant a new workspace path to the sandbox user",
                         extra={"path": str(path)})


def _make_dirs(root: Path, directory: Path, grant: Callable[..., None] | None) -> list[Path]:
    """``mkdir -p`` that returns the directories it actually created (outermost first).

    Each level is created and entered relative to its parent's descriptor without following a
    symlink, so a directory swapped for a link mid-way cannot lead the creation outside ``root``.
    """
    on_create = (lambda fd, path: grant(path, directory=True, fd=fd)) if grant is not None else None
    return make_dirs_at(root, directory, on_create=on_create)


def _atomic_write(root: Path, target: Path, data: bytes, grant: Callable[..., None] | None) -> None:
    """Replace ``target`` with ``data`` in one step, so a failure never leaves a half-written file.

    The temp file is created ``O_EXCL | O_NOFOLLOW`` in the target's directory, found through
    descriptors that refuse symlinks, and moved into place with ``renameat`` on that same
    descriptor -- so no step re-resolves a path the sandboxed command could have changed.
    """
    with open_parent(root, target) as (dir_fd, name):
        try:
            info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            previous = info if stat.S_ISREG(info.st_mode) else None
        except FileNotFoundError:
            previous = None
        tmp = f".aura-{uuid.uuid4().hex[:10]}.tmp"
        fd = os.open(
            tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o666, dir_fd=dir_fd
        )
        try:
            try:
                with os.fdopen(fd, "wb", closefd=False) as handle:
                    handle.write(data)
                if previous is not None:
                    os.fchmod(fd, stat.S_IMODE(previous.st_mode))
                    try:
                        os.fchown(fd, previous.st_uid, previous.st_gid)
                    except (OSError, AttributeError):
                        pass
                elif grant is not None:
                    grant(target.with_name(tmp), directory=False, fd=fd)
            finally:
                os.close(fd)
            os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=dir_fd)
            except OSError:
                pass
            raise


def _read_previous(root: Path, target: Path) -> bytes | None:
    """The current bytes of ``target`` if it is a regular file, else ``None`` (for rollback)."""
    try:
        return read_regular(root, target)
    except IsADirectoryError:
        return None


def _unlink_at(root: Path, path: Path) -> None:
    with open_parent(root, path) as (dir_fd, name):
        os.unlink(name, dir_fd=dir_fd)


def _rmdir_at(root: Path, directory: Path) -> None:
    """Best-effort rollback ``rmdir`` that cannot be steered through a swapped-in symlink."""
    try:
        with open_parent(root, directory) as (dir_fd, name):
            os.rmdir(name, dir_fd=dir_fd)
    except OSError:
        pass


def apply_write_plan(
    plan: Sequence[tuple[Path, bytes]], root: Path, *, grant: Callable[..., None] | None = None
) -> None:
    """Write every ``(path, bytes)`` in ``plan``; if one fails, put back the ones already written.

    The caller has validated the whole plan, so a failure here is the filesystem's (disk full,
    permissions, a directory where a file should go). "Nothing in this call is written" used to be
    true of validation only; it is now true of the writes too, and when the restore itself cannot
    finish the error names the files that are left in an unknown state.
    """
    for target, _ in plan:
        # Defence in depth under the caller's own containment check: a temp file is created next
        # to its target, so a target that *is* the workspace root would put one outside it.
        if target == root or root not in target.parents:
            raise SandboxError(f"{_label(target, root)!r} is not a file path inside the workspace")
    done: list[tuple[Path, bytes | None, list[Path]]] = []
    for target, data in plan:
        created: list[Path] = []
        try:
            previous = _read_previous(root, target)
            created = _make_dirs(root, target.parent, grant)
            _atomic_write(root, target, data, grant)
        except Exception as exc:
            for directory in reversed(created):
                _rmdir_at(root, directory)
            stuck: list[str] = []
            for path, before, dirs in reversed(done):
                try:
                    if before is None:
                        _unlink_at(root, path)
                    else:
                        _atomic_write(root, path, before, grant)
                    for directory in reversed(dirs):
                        _rmdir_at(root, directory)
                except Exception:
                    stuck.append(_label(path, root))
            if stuck:
                note = f"; could not restore {', '.join(stuck)} -- check them"
            elif done:
                note = f"; the {len(done)} file(s) already written in this call were restored"
            else:
                note = ""
            reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
            raise SandboxError(f"could not write {_label(target, root)[:120]}: {reason}{note}") from exc
        done.append((target, previous, created))


def _label(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def docker_available() -> bool:
    """True iff the ``docker`` package is importable and a daemon actually answers a ping."""
    try:
        import docker
    except ImportError:
        return False
    try:
        client = docker.from_env()
        try:
            return bool(client.ping())
        finally:
            client.close()
    except Exception:
        return False


class DockerSandboxRunner:
    """Isolated containers for agent work, in two lifetimes.

    *Ephemeral*: ``create_task`` provisions a scratch directory and returns a new
    :class:`SandboxHandle`; ``write_file``/``read_file`` act on that directory directly and
    ``run`` starts a throwaway container per command, bind-mounting it at ``/workspace``;
    ``destroy`` removes the directory. Nothing cleans these up on a timer -- the caller owns each
    handle's lifetime.

    Commands never use ``docker exec``; see :meth:`run` for why the socket proxy's ``EXEC: "0"``
    makes a container-per-command the only way to keep that allowlist as narrow as it is.

    *Durable*: ``open_workspace`` keys off a caller-supplied id instead of a fresh one, labels
    the container ``aura.workspace=<key>``, and resumes it on later calls. ``pause_workspace``
    stops it while keeping the checkout, so a workspace between turns holds no memory;
    ``destroy_workspace`` removes container and files together. Since commands run in their own
    containers, this one carries the workspace's *identity* -- the label reconciliation and the
    reaper find it by -- rather than executing anything.

    The label is what makes the durable half survive this process restarting. Every durable
    lookup goes to the daemon, never to ``self._containers``, because after a restart that
    dictionary is empty while the containers are still running -- and a second container over the
    same checkout is both a correctness bug and an invisible resource leak, since the duplicate
    would carry no label for anything to find it by.
    """

    def __init__(
        self,
        *,
        image: str,
        network: str = "",
        memory_limit: str = "512m",
        cpu_limit: float = 1.0,
        host_root: str = "",
        proxy_url: str = "",
        disk_limit_mb: int = 0,
    ) -> None:
        """``disk_limit_mb`` (the workspace disk quota; 0 disables) bounds how far one command
        may grow its workspace while it runs -- see :meth:`run`."""
        self._image = image
        self._disk_limit_bytes = max(0, int(disk_limit_mb)) * 1024 * 1024
        #: One-shot containers this process is waiting on; the reaper never touches them.
        self._inflight: set[str] = set()
        self._inflight_lock = threading.Lock()
        self._network = network
        self._memory_limit = memory_limit
        self._cpu_limit = cpu_limit
        self._host_root = Path(host_root) if host_root else None
        self._proxy_url = proxy_url
        self._client: Any = None
        self._scratch_dirs: dict[str, Path] = {}
        self._containers: dict[str, Any] = {}

    def _get_client(self) -> Any:
        if self._client is None:
            import docker

            self._client = docker.from_env()
        return self._client

    async def close(self) -> None:
        """Release the Docker API client (its HTTP session to the socket proxy).

        Only the client: containers and checkouts are deliberately left alone, because a durable
        workspace outlives this process (startup reconciliation finds it again by its label) and
        an ephemeral handle belongs to its caller. Safe when no client was ever made.
        """
        client, self._client = self._client, None
        if client is not None:
            # docker-py is synchronous; closing its session is quick but is still socket I/O.
            await asyncio.to_thread(client.close)

    def _make_scratch(self, task_id: str) -> Path:
        """Create this task's workspace directory at a path the *daemon* can also resolve.

        ``self._host_root`` is a directory bind-mounted into this process's own container at the
        same absolute path it has on the host, so a path built under it means the same thing on
        both sides of the Docker API. Without it (local runs, tests, any deployment where this
        process and the daemon share a filesystem) a plain temp directory is already such a path.
        """
        if self._host_root is None:
            scratch = Path(tempfile.mkdtemp(prefix=f"aura-sandbox-{task_id}-"))
        else:
            scratch = self._host_root / task_id
            scratch.mkdir(parents=True, exist_ok=True)
        self._grant_to_sandbox_user(scratch)
        return scratch

    @staticmethod
    def _grant_to_sandbox_user(scratch: Path) -> None:
        """Make the workspace writable by the unprivileged uid the container runs as.

        ``bootstrap-host.sh`` chowns the *root*, but these per-workspace directories are created
        here at runtime and inherit this process's ownership -- root, in the deployed gateway. A
        root-owned bind mount under a container running as uid 10001 is readable and not
        writable, which surfaces as permission denied on the first file the agent creates rather
        than as anything at container start.

        Falls back to a permissive mode when this process cannot chown (not root, or a
        filesystem that refuses): the directory is inside the workspace root on a single-tenant
        host, and an unwritable workspace is a broken feature.
        """
        try:
            os.chown(scratch, _SANDBOX_UID_N, _SANDBOX_GID_N)
        except (OSError, AttributeError):
            try:
                scratch.chmod(0o777)
            except OSError:
                logger.warning(
                    "could not make sandbox workspace writable by the container user; "
                    "commands in it will fail to write",
                    extra={"path": str(scratch)},
                )

    async def create_task(
        self, *, user_id: Any | None = None, session_id: str | None = None, isolate: bool = False,
        workspace_root: str | None = None, origin: str | None = None, place: str | None = None,
        host_device_id: str | None = None,
    ) -> SandboxHandle:
        # `origin` (WP8) is only meaningful to a paired desktop; accepted and ignored here, like
        # `workspace_root`, so a remote-origin turn does not fail with a TypeError on this runner.
        # `workspace_root` (FSA-006) is a path on the user's machine; this sandbox's workspace is
        # the checkout on the host, so there is nothing it could sensibly name here: ignored.
        # `user_id`/`session_id`/`isolate` are accepted for `SandboxRunner` protocol conformance
        # and ignored: this server-side sandbox has its own durable-workspace story
        # (`open_workspace`/`pause_workspace`), not D8's per-task git worktrees, which only the
        # desktop host-agent bridge (`adapters/host_agent.py`) implements.
        task_id = uuid.uuid4().hex
        scratch = await asyncio.to_thread(self._make_scratch, task_id)
        self._scratch_dirs[task_id] = scratch
        return SandboxHandle(task_id=task_id)

    def _scratch(self, handle: SandboxHandle) -> Path:
        scratch = self._scratch_dirs.get(handle.task_id)
        if scratch is None:
            raise SandboxError(f"unknown sandbox task {handle.task_id!r}; call create_task first")
        return scratch

    def _container_kwargs(self, scratch: Path) -> dict[str, Any]:
        """Launch arguments shared by ephemeral tasks and durable workspaces.

        One builder rather than two so the isolation settings cannot drift apart: a durable
        workspace lives for days and is the one that least deserves weaker confinement than a
        per-turn sandbox.
        """
        run_kwargs: dict[str, Any] = dict(
            image=self._image,
            command=["sleep", "infinity"],
            working_dir=_WORKDIR,
            volumes={str(scratch): {"bind": _WORKDIR, "mode": "rw"}},
            mem_limit=self._memory_limit,
            # Without this, `mem_limit` bounds RAM but not swap, and a container over its limit
            # swaps instead of failing -- which on this host means competing for disk I/O with
            # Postgres rather than hitting a ceiling.
            memswap_limit=self._memory_limit,
            nano_cpus=int(self._cpu_limit * 1_000_000_000),
            detach=True,
            # A workspace runs commands a model chose, against a repository an attacker may
            # control, and lives for days rather than one turn. Everything below is the same
            # confinement a per-turn sandbox gets or stronger; none of it costs anything a
            # legitimate build needs.
            security_opt=["no-new-privileges"],
            cap_drop=["ALL"],
            # Root in the container is root on the bind-mounted host directory. The image
            # creates this uid and bootstrap-host.sh chowns the workspace root to match.
            user=_SANDBOX_UID,
            # Only /workspace and the tmpfs mounts below are writable, which also means the
            # reaper has exactly one directory to remove to reclaim a workspace.
            read_only=True,
            tmpfs={
                "/tmp": "rw,nosuid,nodev,noexec,size=256m,mode=1777",
                # git refuses to run with nowhere to write its config; pip and npm want a cache.
                # Owned by the sandbox user: a tmpfs is created root:root and, over a mount point
                # that already exists in the image (`/home/aura` does, mode 700), takes that
                # directory's mode -- so without `uid`/`gid` HOME was a directory the unprivileged
                # user could not write, and `git config --global`, pip's and npm's caches all failed
                # with "Permission denied" in the image the Dockerfile builds. (Found by running
                # the real image under a real daemon, tests/e2e/test_docker_sandbox_real.py; the bare
                # python base has no /home/aura, so it never showed.)
                "/home/aura": f"rw,nosuid,nodev,size=64m,uid={_SANDBOX_UID_N},gid={_SANDBOX_GID_N},mode=0700",
            },
            # A fork bomb should hit a limit rather than the host's process table.
            pids_limit=_PIDS_LIMIT,
            ulimits=[
                _ulimit("nofile", _NOFILE_LIMIT),
                _ulimit("nproc", _NPROC_LIMIT),
            ],
        )
        if self._network:
            run_kwargs["network"] = self._network
            # Use Docker's embedded DNS resolver for service name resolution on the network
            run_kwargs["dns"] = ["127.0.0.11"]
        else:
            run_kwargs["network_disabled"] = True
        if self._proxy_url:
            # Egress goes through the allowlisting proxy or not at all -- see the
            # `sandbox-proxy` service and the internal `sandbox_egress` network.
            run_kwargs["environment"] = {
                "HTTP_PROXY": self._proxy_url,
                "HTTPS_PROXY": self._proxy_url,
                "http_proxy": self._proxy_url,
                "https_proxy": self._proxy_url,
                "NO_PROXY": "localhost,127.0.0.1",
                "no_proxy": "localhost,127.0.0.1",
            }
        return run_kwargs

    async def run(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> SandboxResult:
        """Run one command in a container of its own, over this handle's workspace directory.

        **Deliberately not ``docker exec``.** The gateway reaches the daemon through
        ``docker-socket-proxy`` with ``EXEC: "0"`` in both compose files, so
        ``POST /containers/{id}/exec`` is refused with a 403 -- and that flag cannot be narrowed
        to the sandbox, because the proxy's allowlist is daemon-wide: permitting exec so a
        workspace could be entered would equally permit entering ``postgres`` and ``ollama``.
        Starting a container needs only ``CONTAINERS``, which the proxy already allows, so
        command execution works without giving back any of the reduction Unit 4 made.

        Nothing is lost by not reusing a container. A workspace's state is the checkout on the
        bind mount -- that is the same claim the hot/warm design already rests on when it stops a
        workspace between turns -- so a fresh container mounting the same directory sees exactly
        the same files. The cost is container start (~100-300 ms) rather than exec (~30 ms),
        which against this deployment's 5-10 tok/s inference is not where the time goes.

        The container inherits :meth:`_container_kwargs` unchanged, so a one-shot command runs
        under the same confinement a durable workspace does: unprivileged uid, all capabilities
        dropped, read-only rootfs, pid and file limits, and egress only through the proxy.
        """
        scratch = self._scratch(handle)

        def _run_once() -> SandboxResult:
            client = self._get_client()
            run_kwargs = self._container_kwargs(scratch)
            run_kwargs["command"] = list(command)
            run_kwargs["labels"] = {_ONESHOT_LABEL: handle.task_id}
            # Never restart: a command that failed should stay failed and be reported, not be
            # retried by the daemon behind the agent's back.
            run_kwargs["restart_policy"] = {"Name": "no"}
            # Measured before the command starts: the allowance is the quota or what the
            # workspace already holds, whichever is larger. So a command can always *shrink* a
            # workspace that is over quota (`rm -rf node_modules` must keep working) but can
            # never grow one past it.
            disk_ceiling = (
                max(self._disk_limit_bytes, _tree_bytes(scratch)) if self._disk_limit_bytes else 0
            )
            container = _run_container(client, self._image, run_kwargs)
            container_id = str(getattr(container, "id", "") or id(container))
            with self._inflight_lock:
                self._inflight.add(container_id)
            stop_watch = threading.Event()
            over_quota: dict[str, int] = {}
            watchdog: threading.Thread | None = None
            if disk_ceiling:
                def _watch() -> None:
                    while not stop_watch.wait(_DISK_POLL_S):
                        used = _tree_bytes(scratch, stop_after=disk_ceiling)
                        if used > disk_ceiling:
                            over_quota["bytes"] = used
                            try:
                                container.kill()
                            except Exception:
                                logger.debug("over-quota kill failed", extra={"task": handle.task_id})
                            return

                watchdog = threading.Thread(target=_watch, name="sandbox-disk-watch", daemon=True)
                watchdog.start()
            try:
                try:
                    status = container.wait(timeout=timeout_s)
                except Exception as exc:
                    if not _is_read_timeout(exc):
                        raise
                    # Kill rather than leave it running: the caller has already given up on the
                    # result, and a runaway build would otherwise hold its memory and CPU share
                    # until the workspace was reaped.
                    try:
                        container.kill()
                    except Exception:
                        logger.debug("timed-out command kill failed", extra={"task": handle.task_id})
                    # What the command printed before it was killed is the only evidence of how
                    # far it got, so keep it; a log that cannot be read must not hide the timeout.
                    try:
                        partial_out, partial_err = _read_streams(container)
                    except Exception:
                        partial_out, partial_err = "", ""
                    note = f"command timed out after {timeout_s:.0f}s"
                    return SandboxResult(
                        stdout=partial_out,
                        stderr=f"{partial_err}\n{note}" if partial_err else note,
                        exit_code=124,
                    )
                # Read the streams separately rather than demuxed: this container ran one
                # command, so its whole log *is* that command's output. Only the tail of each
                # is asked for and held (see _read_streams).
                stdout, stderr = _read_streams(container)
                stop_watch.set()
                if watchdog is not None:
                    watchdog.join(timeout=_DISK_POLL_S * 2)
                if over_quota:
                    note = (
                        f"command killed: the workspace grew past its "
                        f"{disk_ceiling / (1024 * 1024):.0f} MiB disk allowance "
                        f"({over_quota['bytes'] / (1024 * 1024):.0f} MiB). Remove build artefacts "
                        "(for example `rm -rf node_modules`) before running it again."
                    )
                    return SandboxResult(
                        stdout=stdout,
                        stderr=f"{stderr}\n{note}" if stderr else note,
                        exit_code=137,
                    )
                return SandboxResult(
                    stdout=stdout,
                    stderr=stderr,
                    exit_code=int(status.get("StatusCode", 0) or 0),
                )
            finally:
                stop_watch.set()
                with self._inflight_lock:
                    self._inflight.discard(container_id)
                try:
                    container.remove(force=True)
                except Exception:
                    logger.debug(
                        "one-shot container removal failed", extra={"task": handle.task_id}
                    )

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_run_once), timeout=timeout_s + _WAIT_GRACE_S
            )
        except asyncio.TimeoutError:
            # Only reachable when the daemon itself stopped answering -- `container.wait`'s own
            # timeout handles an overrunning command and returns 124 above.
            return SandboxResult(
                stdout="",
                stderr=f"the Docker daemon did not respond within {timeout_s:.0f}s",
                exit_code=124,
            )

    def _resolve_within(self, handle: SandboxHandle, relative: str) -> Path:
        """Contain every path to the task's scratch directory -- the same symlink-safe
        containment ``tools/builtin.py::build_file_tools`` uses for the (different, read-only)
        user workspace root: resolve, then check containment, so a symlink inside the scratch
        directory cannot point outside it."""
        root = self._scratch(handle).resolve()
        if "\x00" in relative:
            raise SandboxError("path contains a null byte")
        # Inside the container the workspace *is* /workspace, so a model that writes
        # "/workspace/app.py" means the file `run_command` sees at that path -- the scratch
        # directory's own app.py, not a nested workspace/app.py it can never find again.
        if relative == _WORKDIR or relative.startswith(_WORKDIR + "/"):
            relative = relative[len(_WORKDIR):]
        candidate = (root / strip_absolute_prefix(relative)).resolve()
        if candidate != root and root not in candidate.parents:
            raise SandboxError(f"path {relative!r} escapes the sandbox workspace")
        return candidate

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        target = self._resolve_within(handle, path)
        root = self._scratch(handle).resolve()
        data = content.encode("utf-8")

        await asyncio.to_thread(apply_write_plan, [(target, data)], root, grant=_grant_path)

    def _read_target_bytes(self, handle: SandboxHandle, path: str, limit: int) -> bytes:
        target = self._resolve_within(handle, path)
        root = self._scratch(handle).resolve()
        try:
            data = read_regular(root, target, limit=limit)
        except ConfinementError:
            raise SandboxError(f"path {path!r} escapes the sandbox workspace") from None
        except IsADirectoryError:
            raise SandboxError(f"{path} is not a file in the sandbox workspace") from None
        except OSError as exc:
            if exc.errno == errno.EFBIG:
                raise SandboxError(
                    f"{path} is too large to read here (more than {limit} bytes)"
                ) from None
            raise SandboxError(f"could not read {path}: {exc.strerror or exc}") from exc
        if data is None:
            raise SandboxError(f"{path} is not a file in the sandbox workspace")
        return data

    async def read_file(self, handle: SandboxHandle, path: str) -> str:
        data = await asyncio.to_thread(self._read_target_bytes, handle, path, _MAX_EDIT_BYTES)
        return decode_workspace_text(data, path)

    async def read_file_bytes(self, handle: SandboxHandle, path: str) -> bytes:
        """The file's exact bytes, for callers that must not assume text (a PDF)."""
        return await asyncio.to_thread(self._read_target_bytes, handle, path, _MAX_READ_BYTES)

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        await asyncio.to_thread(delete_entry, self._scratch(handle), path, SandboxError)

    async def rename_file(self, handle: SandboxHandle, path: str, new_path: str) -> None:
        await asyncio.to_thread(rename_entry, self._scratch(handle), path, new_path, SandboxError)

    async def write_files(self, handle: SandboxHandle, operations: Sequence[FileWriteOp]) -> None:
        """D6: pre-validate every operation, then write all of them -- see the port's own
        docstring for why nothing is written until every operation has already passed. A write
        that fails part-way (disk full, a permission) restores the files already written."""
        root = self._scratch(handle).resolve()

        def _validate_and_plan() -> list[tuple[Path, bytes]]:
            plan: list[tuple[Path, bytes]] = []
            for op in operations:
                target = self._resolve_within(handle, op.path)
                if op.content is not None:
                    plan.append((target, op.content.encode("utf-8")))
                elif op.find is not None and op.replace is not None:
                    try:
                        existing = read_regular(root, target)
                    except ConfinementError:
                        raise SandboxError(f"path {op.path!r} escapes the sandbox workspace") from None
                    except OSError:
                        existing = None
                    if existing is None:
                        raise SandboxError(f"{op.path} does not exist")
                    current = decode_workspace_text(existing, op.path)
                    occurrences = current.count(op.find)
                    if occurrences != 1:
                        raise SandboxError(
                            f"expected exactly one occurrence of the given text in {op.path}, "
                            f"found {occurrences}"
                        )
                    plan.append((target, current.replace(op.find, op.replace, 1).encode("utf-8")))
                else:
                    raise SandboxError(f"operation for {op.path} must set either content, or both find and replace")
            return plan

        def _write_all() -> None:
            apply_write_plan(_validate_and_plan(), root, grant=_grant_path)

        await asyncio.to_thread(_write_all)

    # -- durable workspaces ------------------------------------------------------------------
    #
    # Everything below keys off a Docker *label* rather than this object's dictionaries. That is
    # the whole point: after a gateway restart the dictionaries are empty while the containers
    # and their checkouts are still there, and a runner that trusted its own memory would start a
    # second container over the same files instead of resuming the first.

    async def open_workspace(self, key: str) -> SandboxHandle:
        handle = SandboxHandle(task_id=key)
        scratch = self._scratch_dirs.get(key)
        if scratch is None:
            scratch = await asyncio.to_thread(self._make_scratch, key)
            self._scratch_dirs[key] = scratch

        def _open() -> Any:
            client = self._get_client()
            existing = client.containers.list(
                all=True, filters={"label": f"{_WORKSPACE_LABEL}={key}"}
            )
            if existing:
                container = existing[0]
                container.reload()
                if container.status != "running":
                    container.start()
                return container
            run_kwargs = self._container_kwargs(scratch)
            run_kwargs["labels"] = {_WORKSPACE_LABEL: key}
            # Never `unless-stopped`: a host reboot must not bring every workspace back up
            # unprompted, which would spend the memory budget before anyone asked for it.
            run_kwargs["restart_policy"] = {"Name": "no"}
            return _run_container(client, self._image, run_kwargs)

        container = await asyncio.to_thread(_open)
        self._containers[key] = container
        return handle

    async def pause_workspace(self, handle: SandboxHandle) -> None:
        def _pause() -> None:
            client = self._get_client()
            for container in client.containers.list(
                all=True, filters={"label": f"{_WORKSPACE_LABEL}={handle.task_id}"}
            ):
                try:
                    container.stop(timeout=_STOP_TIMEOUT_S)
                except Exception:
                    logger.debug("workspace stop failed", extra={"workspace": handle.task_id})

        await asyncio.to_thread(_pause)
        self._containers.pop(handle.task_id, None)

    async def destroy_workspace(self, handle: SandboxHandle) -> None:
        def _remove() -> None:
            client = self._get_client()
            for container in client.containers.list(
                all=True, filters={"label": f"{_WORKSPACE_LABEL}={handle.task_id}"}
            ):
                try:
                    container.remove(force=True)
                except Exception:
                    logger.debug("workspace removal failed", extra={"workspace": handle.task_id})

        await asyncio.to_thread(_remove)
        self._containers.pop(handle.task_id, None)
        scratch = self._scratch_dirs.pop(handle.task_id, None)
        if scratch is None and self._host_root is not None:
            # Reaping a workspace this process never opened (the usual case after a restart):
            # the directory is still derivable from the key.
            scratch = self._host_root / handle.task_id
        if scratch is not None:
            await asyncio.to_thread(shutil.rmtree, scratch, True)

    async def reap_orphaned_commands(self, *, older_than_s: float = _ONESHOT_ORPHAN_AGE_S) -> int:
        """Remove one-shot command containers nobody is waiting on any more. Returns how many.

        :meth:`run` removes its container itself, but not if this process dies mid-command or the
        daemon refuses the removal; such a container (and its writable layer) would otherwise stay
        until someone ran ``docker ps -a --filter label=aura.sandbox.oneshot`` by hand. A container
        is taken only when it is older than any command can run, so one that another gateway
        worker is still waiting on is never touched, and never one this process has in flight.
        """

        def _reap() -> int:
            client = self._get_client()
            now = datetime.now(timezone.utc)
            with self._inflight_lock:
                inflight = set(self._inflight)
            removed = 0
            for container in client.containers.list(all=True, filters={"label": _ONESHOT_LABEL}):
                if str(getattr(container, "id", "")) in inflight:
                    continue
                created = _container_created(container)
                if created is None or (now - created).total_seconds() < older_than_s:
                    continue
                try:
                    container.remove(force=True)
                    removed += 1
                except Exception:
                    logger.warning(
                        "could not remove an orphaned one-shot container",
                        extra={"container": str(getattr(container, "id", ""))[:12]},
                    )
            return removed

        return await asyncio.to_thread(_reap)

    async def workspace_keys(self) -> Sequence[str]:
        def _keys() -> list[str]:
            client = self._get_client()
            found: list[str] = []
            for container in client.containers.list(all=True, filters={"label": _WORKSPACE_LABEL}):
                key = (container.labels or {}).get(_WORKSPACE_LABEL)
                if key:
                    found.append(key)
            return found

        return await asyncio.to_thread(_keys)

    async def workspace_disk_usage_mb(self, handle: SandboxHandle) -> float:
        scratch = self._scratch_dirs.get(handle.task_id)
        if scratch is None and self._host_root is not None:
            scratch = self._host_root / handle.task_id
        if scratch is None or not scratch.exists():
            return 0.0

        def _size() -> float:
            total = 0
            for path in scratch.rglob("*"):
                try:
                    if path.is_file() and not path.is_symlink():
                        total += path.stat().st_size
                except OSError:
                    continue
            return total / (1024 * 1024)

        return await asyncio.to_thread(_size)

    async def workspace_stats(self, handle: SandboxHandle) -> dict[str, Any] | None:
        """The running container's start time, CPU and memory, from the daemon; ``None`` when there
        is no running container for this key or the daemon would not say.

        Read-only and never starts anything: it lists by label and reads ``State`` and one
        ``stats`` sample (``GET /containers/<id>/stats?stream=false``, which the socket proxy's
        ``CONTAINERS`` allowance already covers -- no allowlist is widened for this). Memory is
        usage minus reclaimable page cache, the figure ``docker stats`` itself shows, so a
        workspace that merely read many files does not look as if it were near its limit."""

        def _read() -> dict[str, Any] | None:
            client = self._get_client()
            found = client.containers.list(
                all=True, filters={"label": f"{_WORKSPACE_LABEL}={handle.task_id}"}
            )
            if not found:
                return None
            container = found[0]
            container.reload()
            state = (container.attrs or {}).get("State") or {}
            if not state.get("Running"):
                return None
            out: dict[str, Any] = {
                "started_at": state.get("StartedAt"), "cpu_percent": None,
                "memory_mb": None, "memory_limit_mb": None,
            }
            sample = container.stats(stream=False) or {}
            cpu = sample.get("cpu_stats") or {}
            before = sample.get("precpu_stats") or {}
            cpu_delta = (cpu.get("cpu_usage") or {}).get("total_usage", 0) - (
                (before.get("cpu_usage") or {}).get("total_usage", 0)
            )
            system_delta = (cpu.get("system_cpu_usage") or 0) - (before.get("system_cpu_usage") or 0)
            cpus = cpu.get("online_cpus") or len((cpu.get("cpu_usage") or {}).get("percpu_usage") or []) or 1
            if system_delta > 0 and cpu_delta >= 0:
                out["cpu_percent"] = 100.0 * cpu_delta / system_delta * cpus
            memory = sample.get("memory_stats") or {}
            if memory.get("usage") is not None:
                detail = memory.get("stats") or {}
                reclaimable = detail.get("inactive_file", detail.get("cache", 0)) or 0
                out["memory_mb"] = max(0, memory["usage"] - reclaimable) / (1024 * 1024)
            if memory.get("limit"):
                out["memory_limit_mb"] = memory["limit"] / (1024 * 1024)
            return out

        return await asyncio.to_thread(_read)

    async def workspace_path(self, handle: SandboxHandle) -> str:
        scratch = self._scratch_dirs.get(handle.task_id)
        if scratch is None and self._host_root is not None:
            scratch = self._host_root / handle.task_id
        if scratch is None:
            raise SandboxError(f"unknown workspace {handle.task_id!r}")
        return str(scratch)

    async def destroy(self, handle: SandboxHandle) -> None:
        container = self._containers.pop(handle.task_id, None)
        if container is not None:
            def _remove() -> None:
                try:
                    container.remove(force=True)
                except Exception:
                    logger.debug(
                        "sandbox container removal failed", extra={"task": handle.task_id}
                    )

            await asyncio.to_thread(_remove)
        scratch = self._scratch_dirs.pop(handle.task_id, None)
        if scratch is not None:
            await asyncio.to_thread(shutil.rmtree, scratch, True)
