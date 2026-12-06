"""Branch listing and working-branch selection across adapter, agent tool, API and open tool."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient
from aura_core.adapters.github_client import GitHubApiError, GitHubClient
from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_github_tools
from aura_core.tools.open.github_repository_branches_viewer import GitHubRepositoryBranchesViewer
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry


def _run(coro):
    return asyncio.run(coro)


def _ctx() -> ToolContext:
    return ToolContext(user_id=UserId("user-gh-1"), correlation_id="corr-gh-1", deadline_s=15.0)


def _seeded() -> InMemoryGitHubClient:
    gh = InMemoryGitHubClient()
    gh.set_default_branch("aureon/aura-ai", "princess")
    gh.seed_branch("aureon/aura-ai", "princess", commit_sha="f8b3e9270000", protected=True)
    gh.seed_branch("aureon/aura-ai", "feat/github-tools", commit_sha="a1b2c3d40000")
    gh.seed_branch("aureon/aura-ai", "fix/drift-monitor", commit_sha="998877660000")
    return gh


def test_the_adapter_marks_the_default_branch_and_lists_it_first() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/aureon/aura-ai":
            return httpx.Response(200, json={"default_branch": "princess"})
        return httpx.Response(200, json=[
            {"name": "feature/auth", "protected": False, "commit": {"sha": "1111111abcdef"}},
            {"name": "princess", "protected": True, "commit": {"sha": "f8b3e927abcdef"}},
            {"name": "main", "protected": True, "commit": {"sha": "2222222abcdef"}},
        ])

    async def check():
        client = GitHubClient(token="gho_test", transport=httpx.MockTransport(handler))
        try:
            return await client.list_branches("aureon/aura-ai")
        finally:
            await client.close()

    branches = _run(check())
    assert [b.name for b in branches] == ["princess", "feature/auth", "main"]
    assert branches[0].is_default and branches[0].protected
    assert branches[0].commit_sha.startswith("f8b3e927")


def test_the_adapter_refuses_a_repo_outside_the_allowlist_before_any_request() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json=[])

    client = GitHubClient(token="t", allowed_repos=("acme/app",), transport=httpx.MockTransport(handler))
    with pytest.raises(GitHubApiError):
        _run(client.list_branches("victim/secret"))
    assert seen == []


def test_the_engineer_tool_lists_and_filters_branches_without_confirmation() -> None:
    gh = _seeded()

    async def resolver(_uid):
        return gh

    registry = ToolRegistry(policy=ToolPolicy())
    registry.register_all(build_github_tools(resolver))
    assert build_default_agent_registry().get("engineer").permits_tool("github_list_branches")

    res, report = _run(registry.execute(
        ToolCall(id=ToolCallId("b1"), name="github_list_branches",
                 arguments={"repo": "https://github.com/aureon/aura-ai"}),
        _ctx(), capabilities=("engineer_agent",),
    ))
    assert res.ok and not report.needs_confirmation
    assert "Branches in aureon/aura-ai (3):" in res.content
    assert "- princess [default, protected] (f8b3e92)" in res.content

    narrowed, _ = _run(registry.execute(
        ToolCall(id=ToolCallId("b2"), name="github_list_branches",
                 arguments={"repo": "aureon/aura-ai", "query": "feat/"}),
        _ctx(), capabilities=("engineer_agent",),
    ))
    assert narrowed.ok and "feat/github-tools" in narrowed.content
    assert "fix/drift-monitor" not in narrowed.content


def test_the_open_viewer_resolves_a_working_branch_and_guards_the_token() -> None:
    secret = "gho_branch_token_secret"
    blocked = GitHubRepositoryBranchesViewer.fetch_repository_branches(
        secret, "aureon/aura-ai", api_base_url="https://evil.example.org")
    assert blocked["success"] is False and secret not in str(blocked)
    assert GitHubRepositoryBranchesViewer.fetch_repository_branches(
        secret, "aureon/../victim/secret")["success"] is False

    branches = [
        {"name": "main", "protected": True, "is_default": True, "commit_sha": "1234567890"},
        {"name": "princess", "protected": False, "is_default": False, "commit_sha": "abcdef1234"},
    ]
    chosen = GitHubRepositoryBranchesViewer.resolve_working_branch(branches, "princess")
    assert chosen["valid"] and chosen["selected_branch"] == "princess"
    assert chosen["requires_feature_branch_for_writes"] is False
    on_default = GitHubRepositoryBranchesViewer.resolve_working_branch(branches, "main")
    assert on_default["requires_feature_branch_for_writes"] is True
    typo = GitHubRepositoryBranchesViewer.resolve_working_branch(branches, "princes")
    assert typo["valid"] is False and "princess" in typo["suggestions"]
