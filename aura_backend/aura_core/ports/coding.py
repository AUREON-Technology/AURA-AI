"""Ports for the engineer agent's adapters: MCP client, code-hosting client, sandbox runner.

Stdlib only, like every other file in ``ports/`` (ADR-001) -- concrete adapters (the ``mcp``
SDK, ``httpx``, ``docker``) are wired in ``container.py`` and imported lazily inside the adapter
modules themselves (``aura_core/adapters/{mcp_client,github_client,docker_sandbox}.py``), never
here.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Mapping, Protocol, Sequence, runtime_checkable

from ..domain.agent_runs import AgentRun, AgentStep
from ..domain.engineering import AgentWorkspace, EngineerConsent, EngineerRun, EngineerRunMeta
from ..domain.identifiers import AgentRunId, UserId, WorkspaceId

__all__ = [
    "TOOL_CALL_CONFIRMED",
    "EngineerConsentStore",
    "McpToolDescriptor",
    "McpClient",
    "RepoSummary",
    "RepoBranch",
    "RepoFile",
    "RepoTree",
    "CodeHostClient",
    "SandboxHandle",
    "SandboxResult",
    "FileWriteOp",
    "SandboxRunner",
    "SandboxOutputEvent",
    "StreamingSandboxRunner",
    "BranchExport",
    "RepositoryTransferRunner",
    "CloudSandbox",
    "CloudSandboxStore",
    "EngineerRunStore",
    "EngineerRunOperatorReads",
    "AgentRunStore",
    "WorkspaceStore",
]


@dataclass(frozen=True, slots=True)
class McpToolDescriptor:
    """One tool as advertised by an MCP server, before it is bridged into the tool registry."""

    server: str
    name: str
    description: str
    input_schema: Mapping[str, Any] = field(default_factory=dict)
    #: The server's ``outputSchema``, when it advertises one (ADR-025).
    output_schema: Mapping[str, Any] | None = None


@runtime_checkable
class McpClient(Protocol):
    """Discovers and invokes tools exposed by configured MCP servers."""

    async def list_tools(self) -> Sequence[McpToolDescriptor]:
        """Every tool every configured server currently advertises."""
        ...

    async def call_tool(self, server: str, name: str, arguments: Mapping[str, Any]) -> str:
        """Invoke one tool and return its textual result."""
        ...


@dataclass(frozen=True, slots=True)
class RepoSummary:
    """Metadata for one repository accessible to the authenticated code-host identity."""

    full_name: str
    name: str
    owner: str
    private: bool = False
    description: str = ""
    default_branch: str = "main"
    language: str = ""
    html_url: str = ""
    archived: bool = False
    fork: bool = False
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class RepoBranch:
    """One branch of a repository."""

    name: str
    commit_sha: str = ""
    protected: bool = False
    is_default: bool = False


@dataclass(frozen=True, slots=True)
class RepoFile:
    """One file (blob) in a repository at a given ref. ``size`` is in bytes, 0 if unreported."""

    path: str
    size: int = 0


@dataclass(frozen=True, slots=True)
class RepoTree:
    """A repository's file listing at one ref.

    ``truncated`` is not cosmetic: a forge that caps how much of a tree it will return in one
    response (GitHub does, at ~100k entries) hands back a *partial* listing with no error, and an
    agent that treats a partial listing as complete will confidently report that a file does not
    exist. Carrying the flag lets the tool layer say so out loud.
    """

    files: tuple[RepoFile, ...] = ()
    truncated: bool = False


@runtime_checkable
class CodeHostClient(Protocol):
    """Read/write access to a git forge.

    Named for the capability, not the vendor -- the one implementation today
    (``adapters/github_client.py``) talks to GitHub's REST API, but nothing above this port
    should need to know that.
    """

    async def assert_repo_allowed(self, repo: str) -> None:
        """Raise unless ``repo`` may be acted on (the deployment's allowlist, AG-008).

        Callers that reach the forge by another route -- host-side ``git clone`` -- must ask this
        first; the client's own methods already apply it.
        """
        ...

    async def get_file_contents(self, repo: str, path: str, *, ref: str | None = None) -> str:
        ...

    async def list_files(self, repo: str, *, ref: str | None = None) -> RepoTree:
        """Every file in the repository at ``ref`` (the default branch when ``None``).

        Directories are not returned -- a caller wanting the shape of the tree derives it from
        the paths. This is what makes "explore/analyse this repository" answerable at all:
        :meth:`get_file_contents` needs a path the caller already knows, which an agent handed
        only a repository URL does not have.
        """
        ...

    async def get_issue(self, repo: str, number: int) -> str:
        ...

    async def get_pull_request(self, repo: str, number: int) -> str:
        ...

    async def create_branch(self, repo: str, *, branch: str, from_ref: str) -> str:
        ...

    async def default_branch(self, repo: str) -> str:
        """The repository's default branch, which ``github_commit_files`` refuses (D-07)."""
        ...

    async def list_repositories(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Repositories the linked account can push to, newest push first (ADR-064):
        ``{full_name, default_branch, private}``."""
        ...

    async def list_branches(
        self, repo: str, *, protected_only: bool | None = None, limit: int = 100,
    ) -> Sequence[RepoBranch]:
        """Branches of ``repo``, the default branch first."""
        ...

    async def list_account_repositories(
        self,
        *,
        visibility: str = "all",
        affiliation: str = "owner,collaborator,organization_member",
        sort: str = "updated",
        limit: int = 100,
    ) -> Sequence[RepoSummary]:
        """All repositories accessible to the linked account (read or write), filtered by ``allowed_repos``."""
        ...

    async def commit_files(
        self, repo: str, *, branch: str, message: str, files: Mapping[str, str]
    ) -> str:
        """Every file in one commit on ``branch``, fast-forward only."""
        ...

    async def create_draft_pull_request(
        self, repo: str, *, branch: str, base: str, title: str, body: str
    ) -> str:
        """Always opens the PR as a draft -- never ready-for-review. Callers that want a
        non-draft PR go through a human, not this port."""
        ...


    async def list_workflow_runs(self, repo: str, workflow: str, *, limit: int = 10) -> list[dict[str, Any]]:
        """Recent runs of a workflow file, newest first (``deploy.yml``, never an id)."""
        ...

    async def dispatch_workflow(
        self, repo: str, workflow: str, *, ref: str, inputs: Mapping[str, str] | None = None
    ) -> str:
        """``workflow_dispatch`` on a workflow file. Nothing else about CI is reachable."""
        ...

    async def commit_is_ancestor(self, repo: str, sha: str, ref: str) -> bool:
        """Is ``sha`` already part of ``ref``'s history (identical to it or behind it)? A commit that only
        exists on a fork or an unmerged branch is not."""
        ...


@dataclass(frozen=True, slots=True)
class SandboxHandle:
    """Opaque identity of one ephemeral per-task sandbox."""

    task_id: str


@dataclass(frozen=True, slots=True)
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int


@dataclass(frozen=True, slots=True)
class FileWriteOp:
    """One file operation in an atomic :meth:`SandboxRunner.write_files` batch (D6 --
    ``docs/architecture/015-desktop-ide.md``): either a full overwrite (``content`` set) or a
    find/replace edit (``find``/``replace`` set), mirroring ``write_file``/``edit_file``'s two
    existing single-file tool shapes. A given instance uses exactly one shape -- constructing one
    with both, or neither, is a caller bug, checked by the runner at validation time (see
    :meth:`SandboxRunner.write_files`'s docstring), not enforced by the type itself.
    """

    path: str
    content: str | None = None
    find: str | None = None
    replace: str | None = None


@runtime_checkable
class SandboxRunner(Protocol):
    """An isolated execution environment for agent work.

    Two lifetimes, deliberately kept apart rather than unified:

    *Ephemeral* (:meth:`create_task` / :meth:`destroy`) is the original per-task shape. The
    handle's lifetime is caller-managed and there is no implicit cleanup, because a runner that
    reaps on a timer cannot tell a slow legitimate task from an abandoned one. The one exception
    is a runner that routes by user (the desktop host-agent bridge, ``adapters/host_agent.py``):
    there, a "task" is scoped to the user's own open workspace rather than one chat turn, and
    :meth:`destroy` is deliberately a no-op -- documented on that adapter, not here, since it does
    not change this protocol's contract for every other implementation.

    ``user_id`` on :meth:`create_task` is ``None`` for every runner that does not need it (the
    server-side Docker sandbox, the in-memory test fake) -- it exists only so a runner that must
    route per-caller (again, the host-agent bridge) can be handed the caller's identity without
    every other implementation having to know why.

    *Durable* (:meth:`open_workspace` / :meth:`pause_workspace` / :meth:`destroy_workspace`) is
    keyed by a caller-supplied, stable ``key`` instead of a fresh id, so the same key resumes the
    same filesystem across turns, restarts of this process, and days. What makes that affordable
    is :meth:`pause_workspace`: the content of a workspace is its checkout on disk, not a running
    process, so between turns the execution environment is stopped and costs no memory at all.
    Peak memory is therefore bounded by how many are *running*, never by how many exist.

    The reason a timer-based reaper is acceptable for the durable half when it was not for tasks
    is that "abandoned" is now observable: a durable workspace records when it was last used, so a
    reaper can distinguish idle-for-days from busy-right-now. Whoever holds that record (see
    :class:`WorkspaceStore`) decides; this port only carries it out.

    The two are complementary rather than competing. The desktop bridge routes a task to the
    user's own machine; the durable half keeps a server-side checkout alive between turns. A
    runner implements whichever half it can serve.
    """

    async def create_task(
        self,
        *,
        user_id: UserId | None = None,
        session_id: str | None = None,
        isolate: bool = False,
        workspace_root: str | None = None,
        host_device_id: str | None = None,
        place: str | None = None,
    ) -> SandboxHandle:
        """``host_device_id`` names the paired computer the desktop app runs on (audit D1): a
        host-agent runner sends the task only to that computer, never to another one the person
        paired. Runners that do not reach a desktop ignore it.

        ``workspace_root`` is the Desktop IDE's active workspace root (audit FSA-006), in the
        *user's machine's* path syntax, and binds the task to that root for every call made on the
        handle -- run, write, read, git -- so a user with several granted roots gets the Engineer
        in the one the IDE shows, not in whichever root was granted first. The host-agent bridge
        sends it to the daemon, which binds the task only if the path lies inside a granted root
        and refuses otherwise; every other runner accepts and ignores it, because a path on the
        user's machine means nothing to a server-side checkout. Callers pass it only when they
        have one, so a runner written before this parameter existed keeps working unchanged.

        ``place`` is where the person chose for the work to run (``domain/delivery.TARGETS``). Only a
        runner that picks between a computer and the server acts on it; it is passed only when chosen.

        ``session_id``/``isolate`` are D8's per-task isolated-workspace request (Desktop IDE
        only): ``isolate=True`` asks the host-agent bridge's daemon to carve out a dedicated git
        worktree for this task rather than writing into the user's live checkout, keyed by
        ``session_id`` (stable across a chat session's many turns, unlike the fresh ``task_id``
        this method mints on every call) so a multi-turn conversation keeps landing in the same
        worktree. Every runner that doesn't implement isolation (the server-side Docker sandbox,
        the in-memory test fake) accepts and ignores both -- they have their own, unrelated
        durable-workspace story (``open_workspace``/``pause_workspace``/``destroy_workspace``
        above), not per-task git worktrees. Defaults keep every existing caller's behavior
        unchanged: only a caller that explicitly asks for isolation gets it.
        """
        ...

    async def run(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> SandboxResult:
        ...

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        ...

    async def read_file(self, handle: SandboxHandle, path: str) -> str:
        ...

    async def write_files(self, handle: SandboxHandle, operations: Sequence[FileWriteOp]) -> None:
        """Atomically write or find/replace-edit multiple files (D6, ``tools/coding.py::write_files``).

        "Atomic" means pre-validate-all-then-write-all: every operation's path must resolve within
        the sandbox and, for a find/replace operation, its ``find`` text must occur in the current
        file exactly once -- all checked *before* any file is touched. If any operation fails
        validation, the whole call raises and nothing in the batch is written. This is what makes
        the guarantee real for a runner whose writes cross a wire (the desktop host-agent bridge):
        looping individual `write_file`/`edit_file` calls could not make this promise, since
        nothing would stop a crash or a concurrent write from landing between two of them.

        Implementations should raise :class:`~aura_core.domain.errors.ToolExecutionError` (or let
        the tool layer wrap whatever they raise) naming the first failing operation, exactly like
        :meth:`write_file`'s existing failure contract.
        """
        ...

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        """Delete one file (or symlink) -- never a directory -- inside the workspace.

        Raises if the path escapes the workspace, does not exist, names a directory, or is inside a
        ``.git`` directory. The desktop daemon enforces the same rules on the user's machine and
        additionally asks the person first in a folder they have not marked trusted.
        """
        ...

    async def rename_file(self, handle: SandboxHandle, path: str, new_path: str) -> None:
        """Move ``path`` to ``new_path`` inside the workspace. Both must resolve inside it and
        neither may be in a ``.git`` directory; the destination must not exist (a rename never
        replaces), and a directory cannot be moved into itself. Parent directories of the
        destination are created."""
        ...

    async def destroy(self, handle: SandboxHandle) -> None:
        ...

    async def open_workspace(self, key: str) -> SandboxHandle:
        """Resume, or first create, the durable workspace named ``key``.

        Idempotent, and must remain so across a restart of this process: a runner that has
        forgotten its in-memory bookkeeping still has to find the existing environment rather
        than silently start a second one over the same files.
        """
        ...

    async def pause_workspace(self, handle: SandboxHandle) -> None:
        """Stop the execution environment, keeping the workspace's files.

        The memory story rests entirely on this being a real stop rather than an idle process:
        a paused workspace must hold no RAM.
        """
        ...

    async def destroy_workspace(self, handle: SandboxHandle) -> None:
        """Remove the environment *and* its files. What the reaper calls at expiry."""
        ...

    async def workspace_keys(self) -> Sequence[str]:
        """Every durable workspace key this runner can currently see.

        Read from the substrate rather than from memory, so it stays true after a restart. This
        is the half of reconciliation that finds environments no record knows about; the other
        half (records whose environment is gone) comes from the store.
        """
        ...

    async def workspace_disk_usage_mb(self, handle: SandboxHandle) -> float:
        """Size of the workspace's files, in MiB. Bounds a checkout that grows without limit."""
        ...

    async def workspace_path(self, handle: SandboxHandle) -> str:
        """Where this workspace's files live *on this host*.

        Asked of the runner rather than derived by the caller, because only the runner knows: a
        deployed runner roots workspaces under a configured host directory, a local one uses a
        temp directory, and a caller that recomputed the path would be right in one case and
        silently wrong in the other. Host-side git (``adapters/host_git.py``) needs the real one.
        """
        ...


@dataclass(frozen=True, slots=True)
class SandboxOutputEvent:
    """One increment of a streamed command's output, or its terminal outcome.

    ``kind`` is ``"stdout"``/``"stderr"`` while the command is still running, in which case
    ``data`` carries the chunk of output produced since the previous event -- or ``"done"``
    exactly once, as the final event in the sequence, in which case ``exit_code`` carries the
    command's exit status and ``data`` is unused. A well-behaved :class:`StreamingSandboxRunner`
    implementation always terminates its sequence with exactly one ``"done"`` event, even on a
    daemon-side timeout or error (mapped to a non-zero synthetic exit code) -- callers rely on
    seeing ``"done"`` to know the command has actually finished, not just that the connection
    went quiet.
    """

    kind: str
    data: str = ""
    exit_code: int = 0


@runtime_checkable
class StreamingSandboxRunner(Protocol):
    """Optional capability: a :class:`SandboxRunner` that can report a command's output as it is
    produced, not only once the command finishes.

    Purely additive over :class:`SandboxRunner` -- a runner implements this *in addition to*
    :meth:`SandboxRunner.run`, never instead of it, so every existing runner that does not
    implement it keeps working exactly as before. Callers check via ``isinstance`` (this is a
    ``@runtime_checkable`` Protocol) before using it, e.g. ``tools/coding.py::run_command``.

    Today only the desktop host-agent bridge (``adapters/host_agent.py::HostAgentSandboxRunner``,
    and ``CompositeSandboxRunner`` when it has routed a handle there) implements this -- the
    server-side Docker sandbox and the in-memory test fake do not, so a deployment with no paired
    desktop app is unaffected either way.
    """

    def run_streaming(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> AsyncIterator[SandboxOutputEvent]:
        ...


@dataclass(frozen=True, slots=True)
class BranchExport:
    """A branch taken out of a workspace: its tip, and the commits the remote does not have yet.

    Both values come from a place model-chosen commands can write to, so whoever receives them
    checks them (``adapters/host_git.py``) before anything is pushed.
    """

    tip: str
    #: A git bundle on this host holding the new commits, or ``None`` when there are none.
    bundle: Path | None = None


@runtime_checkable
class RepositoryTransferRunner(Protocol):
    """Optional capability of a runner whose workspace files are not on this host.

    It stands in for :meth:`SandboxRunner.workspace_path`: instead of running git where the files
    are, the gateway makes a checkout of its own and moves it in, and takes new commits out as a
    bundle. The gateway therefore never runs git in a folder the sandbox can write to, and a
    credential never goes where model-chosen commands run (ADR-013).
    """

    async def import_repository(
        self, handle: SandboxHandle, source: Path, destination: str
    ) -> None:
        """Copy the checkout at ``source`` (on this host) to ``destination`` in the workspace.

        ``destination`` is a folder below the workspace root that does not exist or is empty;
        anything else is refused and left untouched.
        """
        ...

    async def export_branch(
        self, handle: SandboxHandle, directory: str, branch: str, destination: Path
    ) -> BranchExport:
        """``refs/heads/<branch>`` of the checkout in ``directory``, with a bundle written to
        ``destination`` (on this host) when it holds commits no remote-tracking branch has."""
        ...


@dataclass(frozen=True, slots=True)
class CloudSandbox:
    """What the platform remembers about one cloud sandbox key.

    A key is a durable workspace or a single task. It outlives the sandboxes that serve it: at most
    one is attached at a time, and ``checkpoint_name`` is the saved disk the next one boots from.
    """

    key: str
    kind: str  #: ``"workspace"`` or ``"task"``.
    sandbox_id: str | None = None
    booted_at: datetime | None = None
    checkpoint_name: str | None = None
    #: A save in progress: nothing else may use or save the sandbox until it ends or expires.
    saving_name: str | None = None
    saving_until: datetime | None = None
    #: Calls in progress on the attached sandbox; ignored once ``in_use_until`` has passed, so a
    #: worker that died cannot hold a workspace for ever.
    in_use: int = 0
    in_use_until: datetime | None = None
    #: The workspace's size when last measured. Still true while no sandbox is attached.
    used_bytes: int | None = None
    #: A sandbox vanished with unsaved changes and nobody using the key has been told yet.
    lost: bool = False
    #: Whose it is (a ``UserId`` string), so erasure and the per-person running count find it.
    #: ``None`` for rows from before ownership was recorded.
    owner_id: str | None = None


@runtime_checkable
class CloudSandboxStore(Protocol):
    """Which sandbox serves which key, shared by every web worker.

    Every method that changes a row is a single conditional write that reports whether it applied,
    because the callers race: two workers booting one workspace, or one saving it while another
    runs a command in it.
    """

    async def ensure(
        self, key: str, kind: str, *, at: datetime, owner: str | None = None
    ) -> CloudSandbox:
        """The row for ``key``, created empty if there was none. ``owner`` is recorded when the
        row has none yet; a recorded owner is never changed."""
        ...

    async def get(self, key: str) -> CloudSandbox | None:
        ...

    async def list_keys(self, *, kind: str) -> Sequence[str]:
        ...

    async def list_rows(self) -> Sequence[CloudSandbox]:
        """Every row: what the platform believes exists at the vendor (the orphan sweep)."""
        ...

    async def list_for_owner(self, owner: str) -> Sequence[CloudSandbox]:
        ...

    async def attach(
        self, key: str, sandbox_id: str, *, expected_checkpoint: str | None, at: datetime
    ) -> bool:
        """Record a booted sandbox, only if none is attached and the checkpoint it booted from is
        still the key's."""
        ...

    async def detach(self, key: str, sandbox_id: str, *, lost: bool = False) -> bool:
        """Forget ``sandbox_id`` (and every claim on it) if it is still the attached one.
        ``lost`` leaves a report for the key's next user (:meth:`take_loss`)."""
        ...

    async def take_loss(self, key: str) -> bool:
        """Take the pending loss report: ``True`` for exactly one caller per loss."""
        ...

    async def begin_use(
        self, key: str, sandbox_id: str, *, at: datetime, until: datetime
    ) -> bool:
        """Count one more call on the attached sandbox, unless a save is in progress."""
        ...

    async def end_use(self, key: str, sandbox_id: str) -> None:
        ...

    async def begin_save(
        self, key: str, sandbox_id: str, name: str, *, at: datetime, until: datetime
    ) -> bool:
        """Claim the attached sandbox for a save, unless it is in use or already being saved."""
        ...

    async def commit_save(self, key: str, name: str, *, used_bytes: int | None) -> bool:
        """Make ``name`` the key's checkpoint. The claim stays until released or detached."""
        ...

    async def release_save(self, key: str, name: str) -> None:
        """Drop the claim ``name`` made, leaving the checkpoint as it is."""
        ...

    async def record_usage(self, key: str, used_bytes: int) -> None:
        ...

    async def delete(
        self, key: str, *, sandbox_id: str | None, checkpoint_name: str | None
    ) -> bool:
        """Remove the row only if it still names exactly what the caller has cleaned up."""
        ...


#: Whether the tool call now executing was approved by the person in the backend's confirmation
#: flow (WP8, D-10c). Set by ``ToolRegistry`` around each call; read by the desktop runner, which
#: tells the daemon. For a remote turn the daemon runs a write or command only when this is true:
#: the person approved it on their phone, since nobody is at the desk to answer a local prompt.
TOOL_CALL_CONFIRMED: ContextVar[bool] = ContextVar("aura_tool_call_confirmed", default=False)


@runtime_checkable
class EngineerConsentStore(Protocol):
    """Who agreed to the Engineer's Anthropic notice, and when (module readiness D-03, WP1).

    Owner-scoped by construction: every method takes the ``user_id`` it acts on. Read on every
    Engineer turn, so an adapter answers from one indexed row.
    """

    async def get(self, user_id: UserId) -> EngineerConsent | None:
        """The person's latest answer, withdrawn or not; ``None`` if they never answered."""
        ...

    async def accept(self, user_id: UserId, notice_version: str, *, at: datetime) -> EngineerConsent:
        """Record agreement to ``notice_version``, replacing any earlier answer."""
        ...

    async def withdraw(self, user_id: UserId, *, at: datetime) -> EngineerConsent | None:
        """Mark the answer withdrawn (kept on record). ``None`` if there was none."""
        ...

    async def delete_for_owner(self, user_id: UserId) -> int:
        """Erase the row entirely (account erasure). Returns rows removed."""
        ...


@runtime_checkable
class EngineerRunStore(Protocol):
    """Persistence for :class:`~aura_core.domain.engineering.EngineerRun` rows.

    Read-only from the Flutter client's perspective (it pulls via the generic sync cursor, never
    pushes) -- this port has no ``update``/``delete``; :meth:`record` always inserts a new row.
    """

    async def record(self, run: EngineerRun) -> None:
        ...

    async def record_many(self, runs: Sequence[EngineerRun]) -> None:
        """Insert ``runs`` in one write (one transaction on a real database)."""
        ...

    async def list_for_user(
        self, user_id: UserId, *, since: datetime | None = None, limit: int = 200,
    ) -> Sequence[EngineerRun]:
        ...

    async def get_for_user(self, user_id: UserId, run_id: str) -> EngineerRun | None:
        """One of the caller's own runs; another person's id is simply not found."""
        ...

    async def delete_for_user(self, user_id: UserId) -> int:
        """Account erasure: every engineer-run row, agent run and agent step the person owns.
        Not a client operation (the client never deletes runs). Returns rows removed."""
        ...


@runtime_checkable
class EngineerRunOperatorReads(Protocol):
    """The one cross-user read of the run ledger, for the operator console (ENG-A01).

    Kept off :class:`EngineerRunStore` on purpose: every read there is owner-scoped by
    construction, and a caller holding that port should not find an unscoped method beside the
    scoped ones. This returns metadata only (:class:`EngineerRunMeta`), never a transcript, diff
    or path, and only the admin route uses it.
    """

    async def list_recent_across_users(
        self, *, since: datetime, limit: int = 200,
    ) -> Sequence[EngineerRunMeta]:
        """Runs created at or after ``since``, newest first, at most ``limit``."""
        ...


@runtime_checkable
class AgentRunStore(EngineerRunStore, Protocol):
    """:class:`EngineerRunStore`, generalised to every agent's run (GAP-024).

    An extension of the engineer-runs port rather than a parallel one: the same adapter holds
    both ledgers (``aura_engineer_runs`` for per-engineer-tool-call rows, ``aura_agent_runs`` /
    ``aura_agent_steps`` for per-run state of any persona), shares one connection pool, and a deployment that wires one has wired both.

    Every read is owner-scoped by construction -- ``user_id`` is a required argument, not a
    filter a caller may forget -- so a run id guessed or leaked across users reads as absent.
    Runs are upserted by id (live state: iterations and budgets move while the loop runs);
    steps are append-only, like engineer runs.
    """

    async def save_run(self, run: AgentRun) -> None:
        ...

    async def append_step(self, step: AgentStep) -> None:
        ...

    async def append_steps(self, steps: Sequence[AgentStep]) -> None:
        """Append ``steps`` in one write (one transaction on a real database). Order is kept."""
        ...

    async def get_run(self, run_id: AgentRunId, *, user_id: UserId) -> AgentRun | None:
        ...

    async def purge_runs_before(self, cutoff: datetime) -> int:
        """Delete every agent run created before ``cutoff``, with its steps; returns the run count.
        Retention (DATA-AG-01), and so the one call here that is not scoped to an owner."""
        ...

    async def list_runs(
        self,
        user_id: UserId,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        since: datetime | None = None,
        until: datetime | None = None,
        retry_of: str | None = None,
        before: tuple[datetime, str] | None = None,
    ) -> Sequence[AgentRun]:
        """The owner's runs, newest first (``created_at DESC, id DESC``).

        ``since`` / ``until`` bound ``created_at`` (``>=`` / ``<``); ``retry_of`` lists the retries
        of one run; ``before`` is a keyset position ``(created_at, id)`` -- only runs strictly
        after it in that ordering are returned, which is how a page continues.
        """
        ...

    async def list_steps(
        self, run_id: AgentRunId, *, user_id: UserId, limit: int = 500, after_seq: int = -1,
    ) -> Sequence[AgentStep]:
        """The run's steps in ``seq`` order; ``after_seq`` returns only those after that ``seq``,
        so a client following a live run asks for what it has not seen."""
        ...


@runtime_checkable
class WorkspaceStore(Protocol):
    """Persistence for :class:`~aura_core.domain.engineering.AgentWorkspace` rows.

    Deliberately mutable, unlike :class:`EngineerRunStore` next to it. A run is a fact that
    happened and is only ever appended; a workspace is live state whose whole purpose is to be
    updated -- ``touch`` on every tool call is what the idle TTL measures, and without it a
    workspace in continuous use would be reaped on its third day.

    ``touch`` is separated from ``upsert`` rather than folded into it because it is the hot path:
    every single tool call performs one, and it must not require reading, mutating and writing
    back a whole row (which would also race two concurrent calls against each other, with the
    slower one restoring stale fields).
    """

    async def upsert(self, workspace: AgentWorkspace) -> None:
        """Create or replace the row for this workspace id."""
        ...

    async def get(self, user_id: UserId, repo: str) -> AgentWorkspace | None:
        """The workspace for this ``(user, repo)`` pair, or ``None``.

        This pair is the natural key the tool layer resolves on -- an agent asked to work on a
        repository knows the user and the repository, not a workspace id.
        """
        ...

    async def get_by_id(self, workspace_id: WorkspaceId) -> AgentWorkspace | None:
        ...

    async def list_for_user(self, user_id: UserId) -> Sequence[AgentWorkspace]:
        """Every workspace this user owns, most recently active first."""
        ...

    async def list_all(self) -> Sequence[AgentWorkspace]:
        """Every workspace, for the reaper and for startup reconciliation.

        Not scoped to a user because neither caller has one: they are reconciling this host's
        containers against this host's rows.
        """
        ...

    async def list_idle_since(self, cutoff: datetime) -> Sequence[AgentWorkspace]:
        """Workspaces whose ``last_active_at`` is at or before ``cutoff``.

        The reaper's query. Taking a cutoff rather than a TTL keeps the clock in the caller,
        which is what lets a test drive expiry with ``FrozenClock`` instead of sleeping.
        """
        ...

    async def touch(self, workspace_id: WorkspaceId, *, at: datetime, status: str | None = None) -> None:
        """Record activity, optionally moving the workspace's status in the same write."""
        ...

    async def delete(self, workspace_id: WorkspaceId) -> None:
        ...
