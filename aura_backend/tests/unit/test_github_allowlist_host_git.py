"""AG-008: ``AURA_GITHUB_ALLOWED_REPOS`` also bounds the clones that never touch the REST client.

``GitHubClient`` enforces the allowlist on every API call, but ``clone_repository`` and the git
tools' own auto-clone hand the slug to host-side git (``HostGitService``), which talks to GitHub
directly. A repository outside the list used to be cloned anyway. These tests drive the real tool
closures with a recording ``host_git`` so "no clone happened" is an observed fact, not an inference.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient, InMemorySandboxRunner
from aura_core.adapters.github_client import GitHubClient
from aura_core.adapters.memory_stores import InMemoryWorkspaceStore
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_sandbox_tools
from aura_core.tools.workspaces import WorkspaceManager

_ALICE = UserId("alice")


class _Clock:
    def now(self):
        from datetime import datetime, timezone
        return datetime(2026, 9, 8, tzinfo=timezone.utc)


class _RecordingGit:
    """Stands in for HostGitService: records clones, creates a fake empty checkout."""

    def __init__(self) -> None:
        self.cloned: list[str] = []

    async def clone(self, repo, *, dest: Path, token=None, ref=None, **_):
        self.cloned.append(repo)
        dest.mkdir(parents=True, exist_ok=True)

    async def log(self, *_a, **_k):
        return "abc123 init"

    async def current_branch(self, *_a, **_k):
        return "main"

    async def _checked(self, *_a, **_k):  # pragma: no cover - only reached if a clone happened
        raise AssertionError("git must not run")


class _AllowlistedClient(InMemoryGitHubClient):
    def __init__(self, allowed: tuple[str, ...]) -> None:
        super().__init__()
        self._allowed = allowed

    async def assert_repo_allowed(self, repo: str) -> None:
        if repo not in self._allowed:
            raise RuntimeError(f"repo {repo!r} is not in the configured allowlist")


def _ctx(cid: str = "t1") -> ToolContext:
    return ToolContext(user_id=_ALICE, correlation_id=cid, deadline_s=60.0)


def _tools(allowed: tuple[str, ...]):
    runner = InMemorySandboxRunner()
    git = _RecordingGit()
    manager = WorkspaceManager(
        runner=runner, store=InMemoryWorkspaceStore(), clock=_Clock(), min_free_memory_mb=0
    )

    async def resolver(_user):
        return _AllowlistedClient(allowed)

    built = build_sandbox_tools(
        runner, code_host_resolver=resolver, workspace_manager=manager, host_git=git
    )
    return {t.spec.name: t for t in built}, git


class TestCloneRepositoryHonoursTheAllowlist:
    async def test_a_repo_outside_the_list_errors_without_cloning(self) -> None:
        tools, git = _tools(("acme/allowed",))

        with pytest.raises(ToolExecutionError, match="allowlist"):
            await tools["clone_repository"].execute({"repo": "evil/other"}, _ctx())

        assert git.cloned == []

    async def test_a_repo_inside_the_list_still_clones(self) -> None:
        tools, git = _tools(("acme/allowed",))

        await tools["clone_repository"].execute({"repo": "acme/allowed"}, _ctx())

        assert git.cloned == ["acme/allowed"]


class TestAutoCloneHonoursTheAllowlist:
    async def test_a_bound_repo_outside_the_list_is_not_auto_cloned(self) -> None:
        tools, git = _tools(("acme/allowed",))
        ctx = _ctx()
        await tools["open_workspace"].execute({"repo": "evil/other"}, ctx)

        with pytest.raises(ToolExecutionError, match="allowlist"):
            await tools["git_status"].execute({}, ctx)

        assert git.cloned == []


class TestGitHubClientExposesTheCheck:
    async def test_public_assert_repo_allowed_rejects_outside_the_list(self) -> None:
        client = GitHubClient(token="t", allowed_repos=("acme/allowed",))

        await client.assert_repo_allowed("acme/allowed")
        with pytest.raises(Exception, match="allowlist"):
            await client.assert_repo_allowed("evil/other")
