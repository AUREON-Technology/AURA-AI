"""In-memory/local fakes for the engineer agent's three adapters.

Same convention as ``adapters/memory_stores.py``: a real, working implementation of each port
that needs no external process, network, or daemon, so ``tests/conftest.py``'s default ``pytest``
run (and any deployment that has not opted into Docker/GitHub/MCP) never needs one. These are not
mocks of AURA's own code -- ``InMemorySandboxRunner`` really runs commands (via
``asyncio.create_subprocess_exec`` in a real temp directory, just without container isolation),
and ``InMemoryGitHubClient``/``InMemoryMcpClient`` really hold state across calls, so tests
exercise the same tool-layer code production runs.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..domain.files import strip_absolute_prefix
from ..ports.coding import (
    BranchExport,
    FileWriteOp,
    McpToolDescriptor,
    RepoBranch,
    RepoFile,
    RepoSummary,
    RepoTree,
    SandboxHandle,
    SandboxResult,
)
from .sandbox_fs import delete_entry, rename_entry

__all__ = [
    "InMemorySandboxRunner",
    "InMemoryTransferSandboxRunner",
    "InMemoryGitHubClient",
    "InMemoryMcpClient",
]

#: Same ceilings as ``DockerSandboxRunner`` (the fake mirrors the adapter's contract, not just its
#: happy path), so a test of an oversized file means the same thing against either.
_MAX_EDIT_BYTES = 10 * 1024 * 1024
_MAX_READ_BYTES = 100 * 1024 * 1024


class InMemorySandboxRunner:
    """Runs commands for real, in a real (unsandboxed) temp directory per task.

    Correct for tests -- ``git``, ``sh``, arbitrary commands all behave exactly as
    :class:`~aura_core.adapters.docker_sandbox.DockerSandboxRunner` would from the tool layer's
    point of view -- but provides none of that adapter's container isolation, so it must never be
    wired into a production container.
    """

    def __init__(self) -> None:
        self._scratch_dirs: dict[str, Path] = {}
        self._paused: set[str] = set()
        self._opened_at: dict[str, str] = {}

    async def create_task(
        self, *, user_id: Any | None = None, session_id: str | None = None, isolate: bool = False,
        workspace_root: str | None = None, origin: str | None = None, place: str | None = None,
        host_device_id: str | None = None,
    ) -> SandboxHandle:
        # `origin` (WP8) is only meaningful to a paired desktop; accepted and ignored here, like
        # `workspace_root`, so a remote-origin turn does not fail with a TypeError on this runner.
        # `workspace_root` (FSA-006) is a path on the user's machine; this fake's workspace is its
        # own scratch directory, so it is accepted and ignored.
        # `user_id`/`session_id`/`isolate` accepted for `SandboxRunner` protocol conformance,
        # ignored -- this fake has no concept of per-caller routing or per-task git worktrees.
        task_id = uuid.uuid4().hex
        scratch = await asyncio.to_thread(tempfile.mkdtemp, prefix=f"aura-fake-sandbox-{task_id}-")
        self._scratch_dirs[task_id] = Path(scratch)
        return SandboxHandle(task_id=task_id)

    def _scratch(self, handle: SandboxHandle) -> Path:
        scratch = self._scratch_dirs.get(handle.task_id)
        if scratch is None:
            raise RuntimeError(f"unknown sandbox task {handle.task_id!r}; call create_task first")
        return scratch

    def _resolve_within(self, handle: SandboxHandle, relative: str) -> Path:
        root = self._scratch(handle).resolve()
        if "\x00" in relative:
            raise RuntimeError("path contains a null byte")
        candidate = (root / strip_absolute_prefix(relative)).resolve()
        if candidate != root and root not in candidate.parents:
            raise RuntimeError(f"path {relative!r} escapes the sandbox workspace")
        return candidate

    async def run(
        self, handle: SandboxHandle, command: Sequence[str], *, timeout_s: float
    ) -> SandboxResult:
        root = self._scratch(handle)
        env = dict(os.environ)
        py_bin = str(Path(sys.executable).absolute().parent)
        path_parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
        if not path_parts or path_parts[0] != py_bin:
            env["PATH"] = os.pathsep.join([py_bin, *path_parts])
        try:
            process = await asyncio.create_subprocess_exec(
                *command, cwd=str(root), env=env,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout_s)
            return SandboxResult(
                stdout=stdout.decode("utf-8", errors="replace"),
                stderr=stderr.decode("utf-8", errors="replace"),
                exit_code=process.returncode or 0,
            )
        except asyncio.TimeoutError:
            return SandboxResult(
                stdout="", stderr=f"command timed out after {timeout_s:.0f}s", exit_code=124
            )
        except FileNotFoundError as exc:
            return SandboxResult(stdout="", stderr=str(exc), exit_code=127)

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        from .docker_sandbox import apply_write_plan

        target = self._resolve_within(handle, path)
        root = self._scratch(handle).resolve()
        await asyncio.to_thread(apply_write_plan, [(target, content.encode("utf-8"))], root)

    def _read_target_bytes(self, handle: SandboxHandle, path: str, limit: int) -> bytes:
        target = self._resolve_within(handle, path)
        if not target.is_file():
            raise RuntimeError(f"{path} is not a file in the sandbox workspace")
        size = target.stat().st_size
        if size > limit:
            raise RuntimeError(f"{path} is too large to read here ({size} bytes; limit {limit})")
        return target.read_bytes()

    async def read_file(self, handle: SandboxHandle, path: str) -> str:
        from .docker_sandbox import decode_workspace_text

        data = await asyncio.to_thread(self._read_target_bytes, handle, path, _MAX_EDIT_BYTES)
        return decode_workspace_text(data, path)

    async def read_file_bytes(self, handle: SandboxHandle, path: str) -> bytes:
        """The file's exact bytes, for callers that must not assume text (a PDF)."""
        return await asyncio.to_thread(self._read_target_bytes, handle, path, _MAX_READ_BYTES)

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        await asyncio.to_thread(delete_entry, self._scratch(handle), path, RuntimeError)

    async def rename_file(self, handle: SandboxHandle, path: str, new_path: str) -> None:
        await asyncio.to_thread(rename_entry, self._scratch(handle), path, new_path, RuntimeError)

    async def write_files(self, handle: SandboxHandle, operations: Sequence[FileWriteOp]) -> None:
        """D6: pre-validate every operation, then write all of them -- mirrors
        `DockerSandboxRunner.write_files` exactly, so tests exercise the same contract."""
        from .docker_sandbox import apply_write_plan, decode_workspace_text

        root = self._scratch(handle).resolve()
        plan: list[tuple[Path, bytes]] = []
        for op in operations:
            target = self._resolve_within(handle, op.path)
            if op.content is not None:
                plan.append((target, op.content.encode("utf-8")))
            elif op.find is not None and op.replace is not None:
                if not target.is_file():
                    raise RuntimeError(f"{op.path} does not exist")
                current = decode_workspace_text(target.read_bytes(), op.path)
                occurrences = current.count(op.find)
                if occurrences != 1:
                    raise RuntimeError(
                        f"expected exactly one occurrence of the given text in {op.path}, "
                        f"found {occurrences}"
                    )
                plan.append((target, current.replace(op.find, op.replace, 1).encode("utf-8")))
            else:
                raise RuntimeError(f"operation for {op.path} must set either content, or both find and replace")
        await asyncio.to_thread(apply_write_plan, plan, root)

    async def destroy(self, handle: SandboxHandle) -> None:
        scratch = self._scratch_dirs.pop(handle.task_id, None)
        self._paused.discard(handle.task_id)
        if scratch is not None:
            await asyncio.to_thread(shutil.rmtree, scratch, True)

    # -- durable workspaces ------------------------------------------------------------------
    #
    # Real, not simulated: a workspace key maps to a real directory that really persists across
    # `open_workspace` calls, so a test that asserts "same repo, later turn, files still there"
    # is exercising the property rather than a stub agreeing with it. What is *not* modelled is
    # the container -- there is none here -- so "paused" is tracked as a flag. That is honest:
    # this fake can prove the bookkeeping, and only `tests/load/test_docker_sandbox_live.py`
    # against a real daemon can prove a paused workspace actually releases memory.

    async def workspace_stats(self, handle: SandboxHandle) -> dict[str, Any] | None:
        """When the workspace was last (re)opened. A fake process has no CPU or memory worth
        reporting, so those are ``None`` -- the manager then says why instead of showing zeros."""
        started = self._opened_at.get(handle.task_id)
        if started is None or handle.task_id in self._paused:
            return None
        return {"started_at": started, "cpu_percent": None, "memory_mb": None, "memory_limit_mb": None}

    async def open_workspace(self, key: str) -> SandboxHandle:
        handle = SandboxHandle(task_id=key)
        self._paused.discard(key)
        self._opened_at[key] = datetime.now(timezone.utc).isoformat()
        if key not in self._scratch_dirs:
            scratch = await asyncio.to_thread(
                tempfile.mkdtemp, prefix=f"aura-fake-workspace-{key}-"
            )
            self._scratch_dirs[key] = Path(scratch)
        return handle

    async def pause_workspace(self, handle: SandboxHandle) -> None:
        if handle.task_id in self._scratch_dirs:
            self._paused.add(handle.task_id)

    async def destroy_workspace(self, handle: SandboxHandle) -> None:
        await self.destroy(handle)

    async def workspace_keys(self) -> list[str]:
        return sorted(self._scratch_dirs)

    async def workspace_disk_usage_mb(self, handle: SandboxHandle) -> float:
        scratch = self._scratch_dirs.get(handle.task_id)
        if scratch is None:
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

    async def workspace_path(self, handle: SandboxHandle) -> str:
        return str(self._scratch(handle))

    def is_paused(self, key: str) -> bool:
        """Test-only view of the flag above; no production caller."""
        return key in self._paused


class InMemoryTransferSandboxRunner(InMemorySandboxRunner):
    """:class:`InMemorySandboxRunner` shaped like a runner whose files are not on this host
    (``RepositoryTransferRunner``): a repository moves in by copy and a branch moves out as a
    bundle, and nothing is offered a path to run git in."""

    async def workspace_path(self, handle: SandboxHandle) -> str:
        raise RuntimeError("this workspace has no path on this server")

    async def import_repository(
        self, handle: SandboxHandle, source: Path, destination: str
    ) -> None:
        from .sandbox_transfer import workspace_relative

        folder = workspace_relative(destination)
        target = self._resolve_within(handle, folder)
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise RuntimeError(f"{folder} already exists and is not empty")
        await asyncio.to_thread(
            shutil.copytree, source, target, symlinks=True, dirs_exist_ok=True
        )

    async def export_branch(
        self, handle: SandboxHandle, directory: str, branch: str, destination: Path
    ) -> BranchExport:
        from .sandbox_transfer import export_branch

        return await export_branch(self, handle, directory, branch, destination)


class InMemoryGitHubClient:
    """Holds repo/branch/file/PR state in memory -- no network, real read-after-write."""

    def __init__(self) -> None:
        self._files: dict[tuple[str, str, str], str] = {}  # (repo, branch, path) -> content
        self._branches: dict[str, set[str]] = {}
        self._issues: dict[tuple[str, int], Mapping[str, Any]] = {}
        self._pulls: dict[tuple[str, int], Mapping[str, Any]] = {}
        self._next_pr_number = 1
        self._default_branches: dict[str, str] = {}
        self._repositories: list[dict[str, Any]] = []
        self._branch_meta: dict[tuple[str, str], tuple[str, bool]] = {}

    async def assert_repo_allowed(self, repo: str) -> None:
        """No allowlist in memory: every repository is permitted."""

    def seed_repository(
        self,
        full_name: str,
        *,
        default_branch: str = "main",
        can_push: bool = True,
        private: bool = False,
        description: str = "",
        language: str = "",
        archived: bool = False,
        fork: bool = False,
        updated_at: str = "2026-01-01T00:00:00Z",
    ) -> None:
        """A repository the account can see; the last seeded counts as the most recently pushed."""
        self._repositories.append({
            "full_name": full_name,
            "default_branch": default_branch,
            "private": private,
            "can_push": can_push,
            "description": description,
            "language": language,
            "archived": archived,
            "fork": fork,
            "updated_at": updated_at,
        })
        self._default_branches.setdefault(full_name, default_branch)

    async def list_repositories(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return [
            {k: r[k] for k in ("full_name", "default_branch", "private")}
            for r in reversed(self._repositories) if r["can_push"]
        ][:limit]

    async def list_account_repositories(
        self,
        *,
        visibility: str = "all",
        affiliation: str = "owner,collaborator,organization_member",
        sort: str = "updated",
        limit: int = 100,
    ) -> Sequence[RepoSummary]:
        del affiliation
        vis = (visibility or "all").strip().lower()
        seen: dict[str, RepoSummary] = {}
        for r in reversed(self._repositories):
            full_name = r["full_name"]
            if full_name in seen:
                continue
            owner, _, name = full_name.partition("/")
            seen[full_name] = RepoSummary(
                full_name=full_name,
                name=name or full_name,
                owner=owner,
                private=bool(r["private"]),
                description=str(r.get("description") or ""),
                default_branch=str(r["default_branch"]),
                language=str(r.get("language") or ""),
                html_url=f"https://github.com/{full_name}",
                archived=bool(r.get("archived")),
                fork=bool(r.get("fork")),
                updated_at=str(r.get("updated_at") or ""),
            )
        for (repo, branch, _path) in self._files:
            if repo not in seen:
                owner, _, name = repo.partition("/")
                seen[repo] = RepoSummary(
                    full_name=repo,
                    name=name or repo,
                    owner=owner,
                    default_branch=self._default_branches.get(repo, branch),
                    html_url=f"https://github.com/{repo}",
                )
        items = list(seen.values())
        if vis == "public":
            items = [x for x in items if not x.private]
        elif vis == "private":
            items = [x for x in items if x.private]
        if sort == "full_name":
            items.sort(key=lambda x: x.full_name.lower())
        else:
            items.sort(key=lambda x: (x.updated_at, x.full_name), reverse=True)
        return tuple(items[: max(1, int(limit))])

    def set_default_branch(self, repo: str, branch: str) -> None:
        self._default_branches[repo] = branch
        self._branches.setdefault(repo, set()).add(branch)

    def seed_branch(
        self, repo: str, branch: str, *, commit_sha: str = "", protected: bool = False,
    ) -> None:
        self._branches.setdefault(repo, set()).add(branch)
        self._branch_meta[(repo, branch)] = (commit_sha, protected)

    async def list_branches(
        self, repo: str, *, protected_only: bool | None = None, limit: int = 100,
    ) -> Sequence[RepoBranch]:
        default_name = self._default_branches.get(repo, "main")
        names = set(self._branches.get(repo, set())) or {default_name}
        items = []
        for name in names:
            sha, prot = self._branch_meta.get((repo, name), ("", False))
            if protected_only is not None and prot != protected_only:
                continue
            items.append(RepoBranch(name, sha, prot, name == default_name))
        items.sort(key=lambda b: (not b.is_default, b.name.lower()))
        return tuple(items[: max(1, int(limit))])

    def seed_file(self, repo: str, branch: str, path: str, content: str) -> None:
        self._files[(repo, branch, path)] = content
        self._branches.setdefault(repo, set()).add(branch)

    def seed_issue(self, repo: str, number: int, *, title: str, body: str, state: str = "open") -> None:
        self._issues[(repo, number)] = {"number": number, "title": title, "body": body, "state": state}

    async def get_file_contents(self, repo: str, path: str, *, ref: str | None = None) -> str:
        branch = ref or "main"
        try:
            return self._files[(repo, branch, path)]
        except KeyError as exc:
            raise RuntimeError(f"{path} not found in {repo}@{branch}") from exc

    async def list_files(self, repo: str, *, ref: str | None = None) -> RepoTree:
        branch = ref or "main"
        files = tuple(
            RepoFile(path=path, size=len(content.encode("utf-8")))
            for (r, b, path), content in sorted(self._files.items())
            if r == repo and b == branch
        )
        return RepoTree(files=files)

    async def get_issue(self, repo: str, number: int) -> str:
        issue = self._issues.get((repo, number))
        if issue is None:
            raise RuntimeError(f"issue #{number} not found in {repo}")
        return f"#{issue['number']} {issue['title']} ({issue['state']})\n{issue['body']}"

    async def get_pull_request(self, repo: str, number: int) -> str:
        pr = self._pulls.get((repo, number))
        if pr is None:
            raise RuntimeError(f"PR #{number} not found in {repo}")
        return f"#{pr['number']} {pr['title']} ({pr['state']}) {pr['branch']} -> {pr['base']}\n{pr['body']}"

    async def create_branch(self, repo: str, *, branch: str, from_ref: str) -> str:
        self._branches.setdefault(repo, {"main"}).add(branch)
        for (r, b, path), content in list(self._files.items()):
            if r == repo and b == from_ref:
                self._files[(repo, branch, path)] = content
        return f"Created branch {branch!r} on {repo} from {from_ref!r}"

    async def default_branch(self, repo: str) -> str:
        return self._default_branches.get(repo, "main")

    async def commit_files(
        self, repo: str, *, branch: str, message: str, files: Mapping[str, str]
    ) -> str:
        self._branches.setdefault(repo, set()).add(branch)
        for path, content in files.items():
            self._files[(repo, branch, path)] = content
        return f"Committed {len(files)} file(s) to {repo}@{branch}: {', '.join(files)}"

    async def create_draft_pull_request(
        self, repo: str, *, branch: str, base: str, title: str, body: str
    ) -> str:
        number = self._next_pr_number
        self._next_pr_number += 1
        self._pulls[(repo, number)] = {
            "number": number, "title": title, "body": body, "state": "open",
            "branch": branch, "base": base, "draft": True,
        }
        return f"Opened draft PR #{number}: https://github.com/{repo}/pull/{number}"

    async def close(self) -> None:
        return None


class InMemoryMcpClient:
    """Scripted MCP client: a fixed tool list, and a caller-supplied handler per tool."""

    def __init__(
        self,
        *,
        tools: Sequence[McpToolDescriptor] = (),
        handlers: Mapping[tuple[str, str], Any] | None = None,
    ) -> None:
        self._tools = list(tools)
        self._handlers = dict(handlers or {})

    async def list_tools(self) -> Sequence[McpToolDescriptor]:
        return list(self._tools)

    async def call_tool(self, server: str, name: str, arguments: Mapping[str, Any]) -> str:
        handler = self._handlers.get((server, name))
        if handler is None:
            raise RuntimeError(f"no handler configured for MCP tool {server}/{name}")
        result = handler(arguments)
        if asyncio.iscoroutine(result):
            result = await result
        return str(result)

    async def close(self) -> None:
        return None
