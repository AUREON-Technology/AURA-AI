"""Desktop host-agent bridge: routes the engineer agent's sandbox tools to the caller's own
machine instead of a server-side container.

``api/host_agent.py`` holds one live :class:`HostAgentSession` per connected desktop daemon
(``aura_hostd``) in a :class:`HostAgentRegistry`; :class:`HostAgentSandboxRunner` implements the
same :class:`~aura_core.ports.coding.SandboxRunner` protocol
:class:`~aura_core.adapters.docker_sandbox.DockerSandboxRunner` does, but every call is a framed
RPC to the caller's own session instead of a local Docker call. :class:`CompositeSandboxRunner`
is what actually gets wired into ``container.sandbox_runner``: it prefers a connected desktop
session for the calling user and falls back to the server-side sandbox (or refuses) when none is
connected -- see ``Container._build_sandbox_runner``.

None of this weakens ADR-006. Server-side ``ToolPolicy`` evaluates exactly as it does today
before any of this is reached; what changes is only *where* an already-authorized
``run_command``/``write_file`` actually executes. Containment of "which paths and commands are
actually allowed" is enforced by the daemon itself, never trusted from here -- this module has no
opinion on that; it is a transport, not a policy.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import Any, AsyncIterator, Awaitable, Callable, Mapping, Sequence

from ..domain.delivery import SERVER_PLACES
from ..domain.identifiers import UserId
from ..observability.logging import get_logger
from ..ports.coding import (
    TOOL_CALL_CONFIRMED,
    FileWriteOp,
    RepositoryTransferRunner,
    SandboxHandle,
    SandboxOutputEvent,
    SandboxResult,
    StreamingSandboxRunner,
)
from .docker_sandbox import SandboxError

#: What may name an isolated task's worktree directory on the user's machine: one plain path
#: segment. The daemon checks the same shape (aura_hostd task_handler.dart) and contains the
#: resolved path; this side refuses first so a free-form chat id never reaches it (G-04).
_TASK_KEY = re.compile(r"[A-Za-z0-9._-]{1,128}")


def _exit_code(payload: Any) -> int:
    """The command's exit status from a daemon payload, ``-1`` when it is absent or malformed.

    ``int(payload.get("exit_code", -1))`` raised ``TypeError`` for an explicit ``null`` (and
    ``AttributeError`` for a payload that was not an object), turning a finished command into an
    opaque tool failure that hid its output.
    """
    value = payload.get("exit_code") if isinstance(payload, Mapping) else None
    try:
        return int(value) if value is not None and not isinstance(value, bool) else -1
    except (TypeError, ValueError):
        return -1


def _with_confirmation(params: dict[str, Any]) -> dict[str, Any]:
    """Add ``confirmed: true`` when the person approved this call (WP8, D-10c). Sent only when
    true, so a daemon that predates the field sees exactly the frame it always did. The daemon
    ignores it for a desktop task -- it never lets this side waive the desk's own consent."""
    if TOOL_CALL_CONFIRMED.get():
        params["confirmed"] = True
    return params

__all__ = ["HostAgentSession", "HostAgentRegistry", "HostAgentSandboxRunner", "CompositeSandboxRunner"]

logger = get_logger("adapters.host_agent")

#: How long a single RPC to a desktop daemon may take before this side gives up and reports a
#: timeout to the tool caller. Generous relative to the analogous sandbox `timeout_s` values in
#: `tools/coding.py` -- a real machine can be slower than a warm container, and the daemon itself
#: enforces the tighter per-command budget the tool call actually asked for.
_DEFAULT_CALL_TIMEOUT_S = 60.0

#: How long making a chat's own copy of the project (``create_task`` with ``isolate``) may take.
_COPY_TIMEOUT_S = 300.0

#: Sentinel pushed onto every open streaming call's queue when the connection drops, so
#: `call_streaming` can distinguish "the daemon disconnected mid-stream" from an ordinary frame
#: that happens to carry no recognizable `type`.
_STREAM_DISCONNECTED = object()


#: How long a call made right after connecting waits for the daemon's ``hello`` frame (audit D5).
_HELLO_WAIT_S = 2.0


class HostAgentSession:
    """One live connection to a single user's ``aura_hostd`` daemon.

    Owns request/response correlation for the duplex RPC channel `api/host_agent.py` runs over
    the websocket. Two calling conventions share the same wire shape:

    * :meth:`call` sends a framed request and awaits exactly one ``result``/``error`` frame back
      -- used by `create_task`/`write_file`/`read_file`, which only ever have one outcome.
    * :meth:`call_streaming` sends the same kind of request but yields every ``stream`` frame the
      daemon sends for that call *as it arrives*, then yields the terminal ``result`` frame and
      stops (or raises on ``error``) -- used by `run_streaming` (`tools/coding.py::run_command`),
      where the whole point is not waiting for the command to finish before seeing anything.

    :meth:`resolve` is fed every inbound frame by the route's receive loop and routes each one to
    whichever of the two bookkeeping structures (`_pending`/`_streams`) is waiting on that id.
    """

    def __init__(
        self,
        user_id: UserId,
        send: Callable[[Mapping[str, Any]], Awaitable[None]],
        *,
        close: Callable[[], Awaitable[None]] | None = None,
        device_id: str | None = None,
        require_hello: bool = False,
    ) -> None:
        self.user_id = user_id
        #: What the daemon said it speaks (its ``hello`` frame, audit D5): a protocol number and
        #: the features it enforces. ``None`` until it says; a daemon older than the frame never
        #: does. With ``require_hello`` (the live socket route), a remote task is refused unless
        #: the daemon declared ``confirmed`` -- an older daemon ignores the flag and would run a
        #: phone's command under desktop rules.
        self.protocol: int | None = None
        self.capabilities: frozenset[str] = frozenset()
        #: The daemon's release version and CI build number from its ``hello`` frame (``None`` for
        #: a source build or a daemon too old to send them). Informational only: nothing is
        #: allowed or refused by version.
        self.version: str | None = None
        self.build: int | None = None
        self._require_hello = require_hello
        self._hello = asyncio.Event()
        #: The paired computer this socket is (its device token's ``device_id``); ``None`` for a
        #: token that names none. Sessions are keyed by (user, device): see HostAgentRegistry.
        self.device_id = device_id or None
        self._send = send
        #: Closes the underlying socket (``None`` for a session with no socket to close).
        self._close = close
        self._pending: dict[str, "asyncio.Future[Any]"] = {}
        self._streams: dict[str, "asyncio.Queue[Any]"] = {}

    async def _cancel(self, call_id: str) -> None:
        """Tell the daemon this side has given up on ``call_id`` (audit FSA-041). The daemon
        marks the call's pending approval cancelled, so a human answering later executes
        nothing. Best effort: the socket may already be gone."""
        try:
            await self._send({"type": "cancel", "id": call_id})
        except Exception:  # noqa: BLE001 -- nothing above can act on a failed courtesy frame
            logger.debug("could not send cancel frame", extra={"call_id": call_id})

    def declare(self, protocol: Any, capabilities: Any, version: Any = None, build: Any = None) -> None:
        """Record the daemon's ``hello`` frame (audit D5), and its version/build when sent."""
        self.protocol = protocol if isinstance(protocol, int) and not isinstance(protocol, bool) else None
        self.capabilities = frozenset(str(c) for c in capabilities or () if isinstance(c, str))
        self.version = version[:64] if isinstance(version, str) and version else None
        self.build = build if isinstance(build, int) and not isinstance(build, bool) and build > 0 else None
        self._hello.set()

    async def _require_capability(self, capability: str, purpose: str) -> None:
        """Refuse ``purpose`` unless the daemon declared ``capability``. A call made in the first
        moments of a connection waits briefly for the ``hello`` that follows ``auth``."""
        if not self._require_hello:
            return
        if not self._hello.is_set():
            try:
                await asyncio.wait_for(self._hello.wait(), timeout=_HELLO_WAIT_S)
            except asyncio.TimeoutError:
                pass
        if capability not in self.capabilities:
            raise SandboxError(
                f"the AURA daemon on this computer is too old for {purpose} -- update AURA "
                "Desktop on it and try again"
            )

    async def call(self, method: str, params: Mapping[str, Any], *, timeout_s: float) -> Any:
        if method == "create_task" and params.get("origin") == "remote":
            # Checked here, on the worker holding the socket, so a call relayed from another
            # worker meets the same floor.
            await self._require_capability("confirmed", "control from the phone or the web")
        call_id = uuid.uuid4().hex
        future: "asyncio.Future[Any]" = asyncio.get_event_loop().create_future()
        self._pending[call_id] = future
        try:
            await self._send({"type": "call", "id": call_id, "method": method, "params": dict(params)})
            return await asyncio.wait_for(future, timeout=timeout_s)
        except asyncio.TimeoutError as exc:
            raise SandboxError(
                f"desktop app did not respond to {method!r} within {timeout_s:.0f}s"
            ) from exc
        finally:
            self._pending.pop(call_id, None)
            # No answer arrived -- this side timed out, or the tool registry's own timeout
            # cancelled us -- so the daemon must stop waiting for its human too (FSA-041).
            if future.cancelled() or not future.done():
                await self._cancel(call_id)

    async def call_streaming(
        self, method: str, params: Mapping[str, Any], *, timeout_s: float
    ) -> AsyncIterator[Mapping[str, Any]]:
        """Like :meth:`call`, but yields every ``stream`` frame for this call as it arrives, then
        the terminal ``result`` frame, and stops. Raises :class:`SandboxError` on an ``error``
        frame or if no frame at all (of any kind) arrives within ``timeout_s`` of the last one.

        That last point matters: the timeout here is *idle* time between frames, not a fixed
        overall deadline. A long-running command that is actively streaming output is making
        progress by definition -- the daemon's own per-command timeout (`timeout_s` in the
        `params` sent) is what actually bounds how long the command may run; this side only needs
        to give up if the daemon itself stops talking.
        """
        call_id = uuid.uuid4().hex
        queue: "asyncio.Queue[Any]" = asyncio.Queue()
        self._streams[call_id] = queue
        finished = False
        try:
            await self._send({"type": "call", "id": call_id, "method": method, "params": dict(params)})
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), timeout=timeout_s)
                except asyncio.TimeoutError as exc:
                    raise SandboxError(
                        f"desktop app did not respond to {method!r} within {timeout_s:.0f}s"
                    ) from exc
                if frame is _STREAM_DISCONNECTED:
                    finished = True
                    raise SandboxError("desktop app disconnected mid-stream")
                ftype = frame.get("type")
                if ftype == "error":
                    finished = True
                    raise SandboxError(str(frame.get("message") or "host agent error"))
                if ftype != "stream":
                    finished = True
                yield frame
                if ftype != "stream":
                    return
        finally:
            self._streams.pop(call_id, None)
            if not finished:
                # Idle timeout, cancellation by the tool registry, or the consumer stopped
                # reading: the daemon must not keep waiting on (or run) an approval nobody is
                # listening for (FSA-041).
                await self._cancel(call_id)

    def resolve(self, frame: Mapping[str, Any]) -> None:
        """Feed one inbound `stream`/`result`/`error` frame. Unknown or already-resolved ids are
        ignored -- a slow response to a call this side already gave up on is not an error, just
        late."""
        call_id = str(frame.get("id") or "")
        queue = self._streams.get(call_id)
        if queue is not None:
            queue.put_nowait(dict(frame))
            return
        future = self._pending.get(call_id)
        if future is None or future.done():
            return
        if frame.get("type") == "stream":
            # The daemon streams output for `run` whether or not this side asked for it
            # (aura_hostd/lib/src/rpc_client.dart), then sends the aggregated output in its
            # `result`. A single-shot call waits for that `result`: settling on the first
            # `stream` frame instead resolved the call with that frame's (absent) `result` --
            # empty stdout and exit -1 for every command that printed anything.
            return
        if frame.get("type") == "error":
            future.set_exception(SandboxError(str(frame.get("message") or "host agent error")))
        else:
            future.set_result(frame.get("result"))

    async def stop(self, reason: str) -> None:
        """The kill switch (ADR-041): tell the daemon to drop every call this side is waiting on,
        unblock them here, and close the socket.

        The ``cancel`` frames go first, while the socket is still open: the daemon marks each
        pending approval cancelled, so a human answering afterwards executes nothing. Without
        ``revoke_devices`` the daemon may reconnect; revoking the device is what stops that."""
        for call_id in list(self._pending) + list(self._streams):
            await self._cancel(call_id)
        self.fail_all_pending(reason)
        if self._close is not None:
            try:
                await self._close()
            except Exception:  # noqa: BLE001 -- already gone is the goal
                logger.debug("host agent socket already closed", exc_info=True)

    def fail_all_pending(self, reason: str) -> None:
        """Called when the connection drops -- every in-flight call (single-shot or streaming)
        must be unblocked rather than hanging until its own timeout, which would otherwise stall a
        tool call for up to `_DEFAULT_CALL_TIMEOUT_S` after the user already closed the desktop
        app."""
        for future in self._pending.values():
            if not future.done():
                future.set_exception(SandboxError(reason))
        for queue in self._streams.values():
            queue.put_nowait(_STREAM_DISCONNECTED)


def device_key(device_id: str | None) -> str:
    """The registry's key for a computer: its device id, or ``""`` for a token that names none."""
    return device_id or ""


class HostAgentRegistry:
    """Live host-agent sessions, keyed by (user, device).

    A person may pair several computers (audit D1, 2026-11-30). Each paired daemon is its own
    session, and a reconnect of the *same* computer replaces only that computer's previous socket.
    Callers say which computer they mean:

    * ``resolve(user, device_id=...)`` returns that computer's session or ``None`` -- never
      another computer's. The desktop app sends its own daemon's id with each turn, so its work
      lands on the machine in front of the person, not on whichever connected last.
    * ``resolve(user)`` (no device: phone and web, internal callers, older apps) returns the most
      recently connected computer, which was the only behaviour before devices were keyed.

    A token that names no device keys as ``""``, so a daemon paired before this behaves exactly
    as before: one session per user, the newest replacing the old.

    Sessions are held per process: the daemon's socket lives in exactly one gateway worker. With
    a ``relay`` (``adapters/host_agent_relay.py``), :meth:`resolve` also finds a session another
    worker holds and returns a proxy for it, so a deployment can run several workers (ADR-011,
    "Deployment constraint"). Without one, only the worker holding the socket can see it.

    The relay never makes a local session unreachable. If the bus errors, resolution falls back
    to this process's own sessions.
    """

    def __init__(self, *, relay: Any = None) -> None:
        #: user -> device key -> session, each user's dict in connection order (newest last).
        self._sessions: dict[str, dict[str, HostAgentSession]] = {}
        self._lock = asyncio.Lock()
        self._relay = relay
        if relay is not None:
            relay.bind(local_session=self._local, superseded=self._drop_superseded)

    async def _local(self, user_id: UserId, device_id: str | None = None, *, latest: bool = False) -> HostAgentSession | None:
        """This worker's session for ``user_id`` on ``device_id``; with ``latest``, the most
        recently connected one this worker holds, whichever computer it is."""
        async with self._lock:
            devices = self._sessions.get(user_id.value) or {}
            if latest:
                return next(reversed(devices.values()), None)
            return devices.get(device_key(device_id))

    async def _drop_superseded(self, user_id: UserId, device_id: str | None = None) -> None:
        """Another worker now holds this computer's session: drop ours, failing its in-flight
        calls the same way an in-process replacement does."""
        async with self._lock:
            devices = self._sessions.get(user_id.value) or {}
            previous = devices.pop(device_key(device_id), None)
            if not devices:
                self._sessions.pop(user_id.value, None)
        if previous is not None:
            previous.fail_all_pending("replaced by a new desktop connection")

    async def register(self, session: HostAgentSession) -> None:
        key = device_key(session.device_id)
        async with self._lock:
            devices = self._sessions.setdefault(session.user_id.value, {})
            previous = devices.pop(key, None)  # re-inserted last: the newest connection
            devices[key] = session
        if previous is not None and previous is not session:
            previous.fail_all_pending("replaced by a new desktop connection")
        if self._relay is not None:
            try:
                await self._relay.claim(session.user_id, session.device_id)
            except Exception:
                # Still reachable from this worker; other workers just cannot see it until the
                # heartbeat's refresh succeeds.
                logger.warning("host-agent relay claim failed; session is local-only", exc_info=True)

    async def unregister(self, session: HostAgentSession) -> None:
        key = device_key(session.device_id)
        async with self._lock:
            devices = self._sessions.get(session.user_id.value) or {}
            was_current = devices.get(key) is session
            if was_current:
                del devices[key]
                if not devices:
                    self._sessions.pop(session.user_id.value, None)
        session.fail_all_pending("desktop app disconnected")
        if was_current and self._relay is not None:
            await self._relay.release(session.user_id, session.device_id)

    async def stop_user(self, user_id: UserId, *, reason: str) -> int:
        """Stop and close this worker's sessions for ``user_id``, every computer; how many.

        A session another worker holds is not reachable from here; the device revocation the
        kill switch can also perform reaches it at its next credential re-check."""
        async with self._lock:
            sessions = list((self._sessions.get(user_id.value) or {}).values())
        for session in sessions:
            await session.stop(reason)
        return len(sessions)

    async def local_devices(self, user_id: UserId) -> list[str | None]:
        """The computers this worker holds a session for, oldest connection first."""
        async with self._lock:
            return [s.device_id for s in (self._sessions.get(user_id.value) or {}).values()]

    async def local_counts(self) -> tuple[int, int]:
        """``(people, computers)`` with a daemon connected to *this* worker, for the operator view
        (ENG-A01). Counts only: which person and which folders stay out of it, and other workers'
        sessions are not included (the relay names devices per user, not a fleet total)."""
        async with self._lock:
            live = {uid: devices for uid, devices in self._sessions.items() if devices}
            return len(live), sum(len(devices) for devices in live.values())

    async def resolve(self, user_id: UserId, device_id: str | None = None) -> Any:
        """The session for ``user_id`` on ``device_id`` -- this worker's, a relay proxy to
        another worker's, or ``None``. Without ``device_id``, the most recently connected
        computer. A named computer that is not connected is ``None``: never another computer.

        Returns an object with ``user_id``, ``device_id``, ``call`` and ``call_streaming``."""
        if device_id is not None:
            return await self._resolve_device(user_id, device_id)
        local = await self._local(user_id, latest=True)
        if self._relay is None:
            return local
        try:
            latest = await self._relay.latest_device(user_id)
        except Exception:
            logger.warning("host-agent relay lookup failed; resolving locally", exc_info=True)
            return local
        if latest is None:
            return local
        session = await self._resolve_device(user_id, latest or None)
        # The newest computer has gone since; another one this worker holds still serves.
        return session if session is not None else local

    async def _resolve_device(self, user_id: UserId, device_id: str | None) -> Any:
        """One computer's session (``None`` device: a token that names none)."""
        local = await self._local(user_id, device_id)
        if self._relay is None:
            return local
        try:
            owner = await self._relay.owner(user_id, device_id)
        except Exception:
            logger.warning("host-agent relay lookup failed; resolving locally", exc_info=True)
            return local
        if owner is None or owner == self._relay.worker_id:
            return local
        # Another worker holds the newest connection of this computer. A local session here is a
        # stale one the superseded notice has not reached yet; the owner is authoritative.
        return self._relay.remote_session(user_id, owner, device_id)

    @property
    def relay(self) -> Any:
        """The cross-worker relay, or ``None`` when this registry is single-process."""
        return self._relay


class HostAgentSandboxRunner:
    """`SandboxRunner` over a live per-user `aura_hostd` connection.

    Unlike `DockerSandboxRunner`'s per-turn container, a host task is scoped to the workspace the
    user granted on their own machine, not to one chat turn -- so `destroy` here is deliberately a
    no-op. The user's desktop app owns that lifecycle (closing a workspace), not the kernel.
    """

    def __init__(self, registry: HostAgentRegistry, *, call_timeout_s: float = _DEFAULT_CALL_TIMEOUT_S) -> None:
        self._registry = registry
        self._call_timeout_s = call_timeout_s
        #: task id -> (owner, the computer the task was created on). Every later call on the
        #: handle goes to that same computer (audit D1): another computer connecting meanwhile
        #: must not receive the rest of a task it never started.
        self._handle_owners: dict[str, tuple[UserId, str | None]] = {}

    async def has_session(self, user_id: UserId, device_id: str | None = None) -> bool:
        return await self._registry.resolve(user_id, device_id) is not None

    async def create_task(
        self,
        *,
        user_id: UserId | None = None,
        session_id: str | None = None,
        isolate: bool = False,
        workspace_root: str | None = None,
        origin: str | None = None,
        host_device_id: str | None = None,
    ) -> SandboxHandle:
        if user_id is None:
            raise SandboxError("the host-agent sandbox requires a caller identity")
        # The desktop app names its own computer (audit D1): only that computer may receive the
        # task, never another one this person paired. Without a name, the newest connection.
        session = await self._registry.resolve(user_id, host_device_id)
        if session is None:
            if host_device_id:
                raise SandboxError(
                    "this computer's AURA daemon is not connected -- check the Host panel and "
                    "reconnect it"
                )
            raise SandboxError(
                "no desktop app is connected for this account -- open AURA Desktop and pair it"
            )
        # D8: `isolate`/`task_key` ask the daemon (`task_handler.dart::createTask`) to carve out a
        # dedicated git worktree for this task rather than writing into the user's live checkout.
        # `task_key` is `session_id`, not the `task_id` this call mints below -- the backend mints
        # a fresh `task_id` every turn (`_SandboxSessionCache` keys by `correlation_id`, which is
        # also fresh every turn), so only `session_id` (stable across a chat session's many turns)
        # lets the daemon recognize "this is the same task, reuse the worktree" on turn 2+.
        params: dict[str, Any] = {}
        if isolate and session_id:
            if not _TASK_KEY.fullmatch(session_id) or session_id in (".", ".."):
                raise SandboxError(
                    "this chat's session id cannot name an isolated worktree on the desktop; "
                    "start a new chat"
                )
            params["isolate"] = True
            params["task_key"] = session_id
        # FSA-006: the IDE's active root binds the task on the daemon (`task_handler.dart::
        # createTask`), so every RPC on this handle resolves against it. A key only when the
        # caller named one: the daemon's fallback for an absent key is "the first granted root",
        # and an explicit `null` is a wire shape no daemon version has been exercised against.
        # The daemon resolves and contains the path; this side never interprets it.
        if workspace_root:
            params["cwd"] = workspace_root
        # WP8: the daemon refuses a remote task unless remote control is on at the computer, and
        # runs its writes and commands only when this side says the person approved them.
        if origin in ("desktop", "remote"):
            params["origin"] = origin
        # A chat's own copy is a whole checkout of the project: minutes for a big one on a slow disk. Giving
        # up on it stops nothing at the computer, it only leaves the next call with a copy half made.
        wait_s = max(self._call_timeout_s, _COPY_TIMEOUT_S) if "isolate" in params else self._call_timeout_s
        result = await session.call("create_task", params, timeout_s=wait_s)
        task_id = str((result or {}).get("task_id") or uuid.uuid4().hex)
        self._handle_owners[task_id] = (user_id, getattr(session, "device_id", None))
        return SandboxHandle(task_id=task_id)

    async def _session_for(self, handle: SandboxHandle) -> HostAgentSession:
        owner = self._handle_owners.get(handle.task_id)
        if owner is None:
            raise SandboxError(f"unknown host-agent task {handle.task_id!r}")
        user_id, device_id = owner
        session = await self._registry._resolve_device(user_id, device_id)
        if session is None:
            raise SandboxError("the desktop app disconnected -- reconnect and try again")
        return session

    async def run(self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float) -> SandboxResult:
        session = await self._session_for(handle)
        result = await session.call(
            "run",
            _with_confirmation(
                {"task_id": handle.task_id, "command": list(command), "timeout_s": timeout_s}
            ),
            # A little slack over the tool's own timeout so a daemon-side timeout response
            # (which the daemon is expected to enforce itself) has time to arrive before this
            # side gives up first and reports a less specific transport timeout instead. Also
            # floored at 330s: an untrusted-workspace command can queue for D5 interactive
            # approval on the daemon side (`approval_queue.dart`'s own 5-minute timeout), which
            # can take as long as a human takes to respond -- not just network latency. Sized the
            # same way `write_file`/`write_files` above are.
            timeout_s=max(timeout_s + 5.0, 330.0),
        )
        payload = result if isinstance(result, Mapping) else {}
        return SandboxResult(
            stdout=str(payload.get("stdout") or ""),
            stderr=str(payload.get("stderr") or ""),
            exit_code=_exit_code(payload),
        )

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        session = await self._session_for(handle)
        await session.call(
            "write_file",
            _with_confirmation({"task_id": handle.task_id, "path": path, "content": content}),
            # D6: an untrusted-workspace write now queues for interactive approval on the daemon
            # side (`task_handler.dart`'s gating retrofit), which can take as long as a human
            # takes to respond -- up to the daemon's own 5-minute approval timeout -- not just
            # network latency. Sized the same way `write_files` below is, so a slow human doesn't
            # make this side time out and report failure while the daemon is still legitimately
            # waiting for an answer.
            timeout_s=max(self._call_timeout_s, 330.0),
        )

    async def read_file(self, handle: SandboxHandle, path: str) -> str:
        session = await self._session_for(handle)
        result = await session.call(
            "read_file",
            {"task_id": handle.task_id, "path": path},
            timeout_s=self._call_timeout_s,
        )
        content = result.get("content") if isinstance(result, Mapping) else None
        return "" if content is None else str(content)

    async def search(self, handle: SandboxHandle, under: str, text: str | None) -> tuple[list[str], bool] | None:
        """The files under ``under``, or the lines that hold ``text`` (``path:line:the line``), and whether
        there were more. The daemon reads them itself and runs nothing, so nothing asks.

        ``None`` from a daemon older than the call. It is asked rather than read off its ``hello``: the
        socket may be another worker's (``host_agent_relay.py``), and only the answer crosses over."""
        session = await self._session_for(handle)
        params: dict[str, Any] = {"task_id": handle.task_id, "path": under}
        if text:
            params["text"] = text
        try:
            result = await session.call("search", params, timeout_s=self._call_timeout_s)
        except SandboxError as exc:
            if "unknown method" in str(exc):
                return None
            raise
        payload = result if isinstance(result, Mapping) else {}
        lines = payload.get("lines")
        return [str(line) for line in lines or () if isinstance(line, str)], payload.get("more") is True

    async def folder_changes(self, handle: SandboxHandle, diff_of: Sequence[str] = ()) -> dict[str, str] | None:
        """What git says about the person's own folder (ADR-092): ``status``, ``remotes``, ``earlier`` and, for
        the tracked files in ``diff_of``, their ``diff``. The daemon reads it itself, so nothing asks.
        ``None`` from a daemon older than the call, asked the same way as :meth:`search`."""
        session = await self._session_for(handle)
        params: dict[str, Any] = {"task_id": handle.task_id}
        if diff_of:
            params["diff"] = list(diff_of)
        try:
            result = await session.call("folder_changes", params, timeout_s=self._call_timeout_s)
        except SandboxError as exc:
            if "unknown method" in str(exc):
                return None
            raise
        payload = result if isinstance(result, Mapping) else {}
        return {key: str(payload.get(key) or "") for key in ("status", "remotes", "earlier", "diff")}

    async def commit_changes(self, handle: SandboxHandle, commit: Mapping[str, Any], *, timeout_s: float) -> dict[str, Any]:
        """Commit, and with ``push`` push, exactly what the person approved; the daemon checks once more that
        the folder is as they were shown it. ``{"commit", "pushed", "problem", "skipped_checks"}``. The person may first be
        asked on that computer, so ``timeout_s`` has to leave room for a person."""
        session = await self._session_for(handle)
        result = await session.call(
            "commit_changes", _with_confirmation({**commit, "task_id": handle.task_id}), timeout_s=timeout_s)
        payload = result if isinstance(result, Mapping) else {}
        checks = payload.get("skipped_checks")
        return {
            "commit": payload.get("commit"), "pushed": payload.get("pushed") is True, "problem": payload.get("problem"),
            "skipped_checks": [str(name) for name in checks] if isinstance(checks, list) else [],
        }

    async def write_files(self, handle: SandboxHandle, operations: Sequence[FileWriteOp]) -> None:
        """D6: a single `write_files` RPC to the daemon (`aura_hostd/lib/src/task_handler.dart`),
        which does the pre-validate-all-then-write-all pass itself -- see the port's own docstring
        for why this must be one RPC rather than a loop of single-file calls over this transport.
        Also where an untrusted-workspace write queues for interactive approval on the daemon
        side, so this call may take as long as a human takes to respond (bounded by the daemon's
        own approval timeout), not just network latency -- hence the generous call timeout below,
        matching `run`'s own `timeout_s + 5.0` margin discipline but sized for a human, not a
        command.
        """
        session = await self._session_for(handle)
        payload = []
        for op in operations:
            entry: dict[str, Any] = {"path": op.path}
            if op.content is not None:
                entry["content"] = op.content
            else:
                entry["find"] = op.find
                entry["replace"] = op.replace
            payload.append(entry)
        await session.call(
            "write_files",
            _with_confirmation({"task_id": handle.task_id, "operations": payload}),
            timeout_s=max(self._call_timeout_s, 330.0),  # daemon-side approval can wait up to 5m
        )

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        """One ``delete_file`` RPC. The daemon refuses a directory, anything inside ``.git`` and any
        path outside the granted root itself, and in a folder the person has not marked trusted it
        queues the delete for their approval -- hence the call timeout sized for a human, as for
        ``write_file``."""
        session = await self._session_for(handle)
        await session.call(
            "delete_file",
            _with_confirmation({"task_id": handle.task_id, "path": path}),
            timeout_s=max(self._call_timeout_s, 330.0),
        )

    async def rename_file(self, handle: SandboxHandle, path: str, new_path: str) -> None:
        """One ``rename_file`` RPC, gated by the daemon like :meth:`delete_file`."""
        session = await self._session_for(handle)
        await session.call(
            "rename_file",
            _with_confirmation({"task_id": handle.task_id, "path": path, "new_path": new_path}),
            timeout_s=max(self._call_timeout_s, 330.0),
        )

    async def run_streaming(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> AsyncIterator[SandboxOutputEvent]:
        """`StreamingSandboxRunner` capability -- see that Protocol's docstring. The wire shape a
        `stream` frame carries is ``{"type": "stream", "id": ..., "stream": "stdout"|"stderr",
        "data": "..."}``; the terminal ``result`` frame's ``result`` payload carries
        ``exit_code`` exactly like the non-streaming `run` RPC's does.
        """
        session = await self._session_for(handle)
        streamed = {"stdout": "", "stderr": ""}
        async for frame in session.call_streaming(
            "run",
            _with_confirmation(
                {"task_id": handle.task_id, "command": list(command), "timeout_s": timeout_s}
            ),
            # Idle timeout between frames, not an overall deadline -- see call_streaming's
            # docstring. The daemon is expected to send at least one frame (even just the
            # terminal result) well within this window once it has started the command -- except
            # while queued for D5 interactive approval (`approval_queue.dart`), where the daemon
            # sends zero frames for as long as the human takes to respond, up to its own 5-minute
            # approval timeout. `run_command` (`tools/coding.py`) prefers this streaming path
            # whenever the runner supports it, which `CompositeSandboxRunner` always does
            # structurally, so this is the path D5 approval actually goes through in practice --
            # floored the same way `run`'s non-streaming timeout above is.
            timeout_s=max(timeout_s + 5.0, 330.0),
        ):
            if frame.get("type") == "stream":
                kind = str(frame.get("stream") or "stdout")
                data = str(frame.get("data") or "")
                streamed[kind if kind in streamed else "stdout"] += data
                yield SandboxOutputEvent(kind=kind, data=data)
            else:
                payload = frame.get("result") or {}
                # The daemon appends its own notes to the *aggregated* output in this terminal
                # frame only -- "command killed after Ns timeout", "output truncated after N
                # characters" -- and never streams them. Without this, the one consumer that
                # reads the streaming path (`run_command`) reported `exit_code=-1` and an empty
                # stderr for a timed-out command: the model could not tell a timeout from a crash.
                # Found by driving the real daemon. What was already streamed is a prefix of the
                # aggregate, so only the remainder is new.
                for kind in ("stdout", "stderr"):
                    final = payload.get(kind)
                    if not isinstance(final, str) or not final:
                        continue
                    seen = streamed[kind]
                    extra = final[len(seen):] if final.startswith(seen) else final
                    if extra:
                        yield SandboxOutputEvent(kind=kind, data=extra)
                yield SandboxOutputEvent(kind="done", exit_code=_exit_code(frame.get("result")))

    async def destroy(self, handle: SandboxHandle) -> None:
        # Workspace-scoped on the daemon side -- see class docstring. Just forget the mapping so
        # a reused task_id (unlikely, but not impossible across daemon restarts) can't be routed
        # to a stale owner.
        self._handle_owners.pop(handle.task_id, None)

    async def workspace_path(self, handle: SandboxHandle) -> str:
        # A host-agent task runs on the user's own desktop machine, not this server -- there is no
        # server-side filesystem path for it to report. `git_push`/`clone_repository`
        # (`tools/coding.py`) only ever call this against a durable `WorkspaceManager` handle,
        # which `CompositeSandboxRunner._runner_for` always routes to the Docker fallback (see its
        # docstring), so this runner should never actually be asked -- this exists so the class
        # fails loudly with an actionable message instead of an `AttributeError` if that invariant
        # is ever violated.
        raise SandboxError(
            "this task runs on the user's own desktop machine, not a server-side workspace -- "
            "host-agent tasks have no workspace_path; host-side git operations need a durable "
            "server-side workspace (open_workspace)"
        )


class CompositeSandboxRunner:
    """Prefers the caller's connected desktop session; falls back to a server-side sandbox (or
    refuses) when none is connected.

    For a `create_task` handle, the choice is made once and fixed for that handle's lifetime -- a
    `SandboxHandle` is "opaque identity of one ephemeral per-task sandbox" (ports/coding.py); it
    does not migrate between runners mid-task. A *durable* workspace handle (`tools/coding.py`'s
    `open_workspace`/`run_command`/etc. against a repo, via `WorkspaceManager.open()`) never goes
    through `create_task` at all -- see `_runner_for`.
    """

    def __init__(self, *, host_runner: HostAgentSandboxRunner, fallback: Any | None) -> None:
        self._host = host_runner
        self._fallback = fallback
        self._handle_runner: dict[str, Any] = {}

    async def create_task(
        self,
        *,
        user_id: UserId | None = None,
        session_id: str | None = None,
        isolate: bool = False,
        workspace_root: str | None = None,
        origin: str | None = None,
        host_device_id: str | None = None,
        place: str | None = None,
    ) -> SandboxHandle:
        # ``place`` is where the person chose for the work to run (``domain/delivery.TARGETS``). Not
        # chosen: a connected computer first, as before.
        on_server = place in SERVER_PLACES
        if not on_server and user_id is not None and await self._host.has_session(user_id):
            # `workspace_root` (FSA-006) is a path on the user's machine: meaningful to the paired
            # daemon, never to the server-side fallback below, which does not get it.
            extra: dict[str, Any] = {"workspace_root": workspace_root} if workspace_root else {}
            if origin:
                extra["origin"] = origin
            # Audit D1: the computer the turn came from. Another of this person's computers being
            # connected does not make it a stand-in: the host runner refuses instead.
            if host_device_id:
                extra["host_device_id"] = host_device_id
            handle = await self._host.create_task(
                user_id=user_id, session_id=session_id, isolate=isolate, **extra
            )
            self._handle_runner[handle.task_id] = self._host
            return handle
        if not on_server and (workspace_root or host_device_id or place == "desktop"):
            # The turn names a folder on (or the id of) the person's computer, and no daemon of
            # theirs is connected. A server sandbox is not a stand-in for it (audit 2026-12-08,
            # ENG-B05), any more than another of their computers is (audit D1): it never sees that
            # folder, so its writes would "succeed" while the person's files stay untouched.
            raise SandboxError(
                "this turn works on your computer, but AURA Desktop is not connected "
                "-- open or reconnect the desktop app and try again; nothing was run"
            )
        if self._fallback is None:
            raise SandboxError(
                "no desktop app is connected and no server-side sandbox is configured -- "
                "pair AURA Desktop, or enable sandbox.enabled for the shared sandbox"
            )
        # `isolate` is a Desktop-host-agent-only capability (D8) -- the Docker fallback has its
        # own, unrelated durable-workspace story, so it isn't threaded through here.
        handle = await self._fallback.create_task()
        self._handle_runner[handle.task_id] = self._fallback
        return handle

    def _runner_for(self, handle: SandboxHandle) -> Any:
        runner = self._handle_runner.get(handle.task_id)
        if runner is not None:
            return runner
        # Never registered by `create_task` -- the only other source of a `SandboxHandle` is
        # `WorkspaceManager.open()` (tools/workspaces.py), whose durable per-repo containers are,
        # by `Container._build_workspace_manager`'s own invariant, always backed by exactly
        # `self._fallback` (the Docker runner is the one that can pause/reap them; see that
        # method's docstring). Production incident: `open_workspace`'s tool body opens the
        # workspace through the manager and then calls `sandbox_runner.run(...)` on *this*
        # composite to list its contents -- before this fallback, that unconditionally raised
        # "unknown sandbox task", because only `create_task` ever populated `_handle_runner`. The
        # Docker container was created successfully every time; every durable-workspace tool call
        # still failed 100% of the time, the moment it tried to do anything past opening the
        # workspace -- confirmed live (open_workspace: 0 "ok", 8 "error" outcomes) even though the
        # container it opened was running and healthy the whole time. Caching the fallback here
        # matches `create_task`'s own registration behaviour for later calls on the same handle.
        if self._fallback is not None:
            self._handle_runner[handle.task_id] = self._fallback
            return self._fallback
        raise SandboxError(f"unknown sandbox task {handle.task_id!r}")

    async def run(self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float) -> SandboxResult:
        return await self._runner_for(handle).run(handle, command, timeout_s=timeout_s)

    async def run_streaming(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> AsyncIterator[SandboxOutputEvent]:
        """Always present structurally (so `isinstance(composite, StreamingSandboxRunner)` is
        always true for a `CompositeSandboxRunner`), but the routing decision is per-handle, not
        per-object: whichever runner `create_task` actually chose for this handle may or may not
        itself support streaming. When it does not (the Docker sandbox, the in-memory fake), this
        replays the ordinary `run` result as a single stdout/stderr chunk followed by `done` --
        callers that always use the streaming interface (`tools/coding.py::run_command`) do not
        need two code paths, they just see one chunk instead of many.
        """
        runner = self._runner_for(handle)
        if isinstance(runner, StreamingSandboxRunner):
            async for event in runner.run_streaming(handle, command, timeout_s=timeout_s):
                yield event
            return
        result = await runner.run(handle, command, timeout_s=timeout_s)
        if result.stdout:
            yield SandboxOutputEvent(kind="stdout", data=result.stdout)
        if result.stderr:
            yield SandboxOutputEvent(kind="stderr", data=result.stderr)
        yield SandboxOutputEvent(kind="done", exit_code=result.exit_code)

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        await self._runner_for(handle).write_file(handle, path, content)

    async def read_file(self, handle: SandboxHandle, path: str) -> str:
        return await self._runner_for(handle).read_file(handle, path)

    async def read_file_bytes(self, handle: SandboxHandle, path: str) -> bytes:
        """A file's exact bytes, when the runner serving this handle can give them.

        The server-side sandbox can; a paired desktop's wire protocol returns text only, so for
        that handle this raises and a caller (``cat file.pdf`` in ``run_command``) falls back to
        running the real command.
        """
        reader = getattr(self._runner_for(handle), "read_file_bytes", None)
        if reader is None:
            raise SandboxError("this sandbox cannot return a file's raw bytes")
        return await reader(handle, path)

    async def search(self, handle: SandboxHandle, under: str, text: str | None) -> tuple[list[str], bool] | None:
        """The runner's own search, or ``None`` when it has none and a caller must run a command."""
        search = getattr(self._runner_for(handle), "search", None)
        return None if search is None else await search(handle, under, text)

    async def folder_changes(self, handle: SandboxHandle, diff_of: Sequence[str] = ()) -> dict[str, str] | None:
        """The runner's own reading of the folder, or ``None`` when it has none and a caller must run git."""
        read = getattr(self._runner_for(handle), "folder_changes", None)
        return None if read is None else await read(handle, diff_of)

    async def commit_changes(self, handle: SandboxHandle, commit: Mapping[str, Any], *, timeout_s: float) -> dict[str, Any]:
        return await self._runner_for(handle).commit_changes(handle, commit, timeout_s=timeout_s)

    async def workspace_path(self, handle: SandboxHandle) -> str:
        return await self._runner_for(handle).workspace_path(handle)

    async def wake_workspace(self, handle: SandboxHandle) -> None:
        """Start ``handle``'s sandbox if it sleeps; nothing to do for a runner whose workspaces do not."""
        wake = getattr(self._runner_for(handle), "wake_workspace", None)
        if wake is not None:
            await wake(handle)

    def transfer_for(self, handle: SandboxHandle) -> RepositoryTransferRunner | None:
        """The runner serving ``handle`` when its files are moved rather than worked on in place
        (a cloud sandbox). A capability of one runner, not of this router, so it is answered per
        handle."""
        runner = self._runner_for(handle)
        return runner if isinstance(runner, RepositoryTransferRunner) else None

    async def write_files(self, handle: SandboxHandle, operations: Sequence[FileWriteOp]) -> None:
        await self._runner_for(handle).write_files(handle, operations)

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        await self._runner_for(handle).delete_file(handle, path)

    async def rename_file(self, handle: SandboxHandle, path: str, new_path: str) -> None:
        await self._runner_for(handle).rename_file(handle, path, new_path)

    async def destroy(self, handle: SandboxHandle) -> None:
        runner = self._handle_runner.pop(handle.task_id, None)
        if runner is not None:
            await runner.destroy(handle)
