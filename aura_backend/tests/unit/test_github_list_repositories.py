"""Tests for listing repositories of a linked GitHub account across adapter, agent tool, and open tool."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient
from aura_core.adapters.github_client import GitHubApiError, GitHubClient
from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_github_tools
from aura_core.tools.open.github_account_repositories_viewer import GitHubAccountRepositoriesViewer
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry


def _run(coro):
    return asyncio.run(coro)


def _ctx() -> ToolContext:
    return ToolContext(user_id=UserId("user-gh-1"), correlation_id="corr-gh-1", deadline_s=15.0)


class TestGitHubClientListAccountRepositories:
    def test_paginates_and_maps_repository_metadata(self) -> None:
        pages = {
            "1": [
                {
                    "id": 1,
                    "name": "aura-core",
                    "full_name": "aureon/aura-core",
                    "owner": {"login": "aureon"},
                    "private": True,
                    "description": "Core engine",
                    "default_branch": "main",
                    "language": "Python",
                    "html_url": "https://github.com/aureon/aura-core",
                    "archived": False,
                    "fork": False,
                    "updated_at": "2026-12-06T12:00:00Z",
                }
            ],
            "2": [],
        }
        seen_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            page = request.url.params.get("page", "1")
            return httpx.Response(200, json=pages.get(page, []))

        async def check():
            client = GitHubClient(token="gho_test_secret", transport=httpx.MockTransport(handler))
            repos = await client.list_account_repositories(visibility="private", sort="updated", limit=10)
            await client.close()
            return repos

        repos = _run(check())
        assert len(repos) == 1
        assert repos[0].full_name == "aureon/aura-core"
        assert repos[0].private is True
        assert repos[0].language == "Python"
        assert "visibility=private" in seen_urls[0]

    def test_respects_configured_allowed_repos_boundary(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[
                    {"full_name": "aureon/allowed-repo", "name": "allowed-repo", "owner": {"login": "aureon"}},
                    {"full_name": "aureon/secret-repo", "name": "secret-repo", "owner": {"login": "aureon"}},
                ],
            )

        async def check():
            client = GitHubClient(
                token="gho_test",
                allowed_repos=("aureon/allowed-repo",),
                transport=httpx.MockTransport(handler),
            )
            repos = await client.list_account_repositories()
            await client.close()
            return repos

        repos = _run(check())
        assert [r.full_name for r in repos] == ["aureon/allowed-repo"]

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"visibility": "internal"},
            {"sort": "stars"},
            {"affiliation": "admin"},
        ],
    )
    def test_rejects_invalid_filter_arguments(self, kwargs) -> None:
        client = GitHubClient(token="gho_test")
        with pytest.raises(GitHubApiError):
            _run(client.list_account_repositories(**kwargs))


class TestEngineerGitHubListRepositoriesTool:
    def _seeded(self) -> InMemoryGitHubClient:
        gh = InMemoryGitHubClient()
        gh.seed_repository(
            "princess/aura-ai",
            private=True,
            description="Autonomous cognitive platform",
            language="Python",
            updated_at="2026-12-06T10:00:00Z",
        )
        gh.seed_repository(
            "princess/flutter-ui",
            private=False,
            description="Mobile and desktop client",
            language="Dart",
            fork=True,
            updated_at="2026-12-05T10:00:00Z",
        )
        gh.seed_repository(
            "princess/legacy-proto",
            private=False,
            description="Old prototype",
            language="JavaScript",
            archived=True,
            updated_at="2025-01-01T00:00:00Z",
        )
        return gh

    def test_lists_and_filters_connected_account_repositories(self) -> None:
        gh = self._seeded()

        async def resolver(_uid):
            return gh

        tools = {t.spec.name: t for t in build_github_tools(resolver)}
        assert "github_list_repositories" in tools

        all_out = _run(tools["github_list_repositories"].execute({}, _ctx()))
        assert "Found 3 repository(ies):" in all_out
        assert "princess/aura-ai [private, Python, default:main]" in all_out
        assert "princess/flutter-ui" in all_out
        assert "princess/legacy-proto" in all_out

        filtered_out = _run(
            tools["github_list_repositories"].execute(
                {"include_forks": False, "include_archived": False, "query": "cognitive"},
                _ctx(),
            )
        )
        assert "Found 1 repository(ies):" in filtered_out
        assert "princess/aura-ai" in filtered_out
        assert "princess/flutter-ui" not in filtered_out

    def test_read_needs_no_confirmation_and_requires_engineer_capability(self) -> None:
        gh = self._seeded()

        async def resolver(_uid):
            return gh

        registry = ToolRegistry(policy=ToolPolicy())
        registry.register_all(build_github_tools(resolver))

        denied, denied_report = _run(
            registry.execute(
                ToolCall(id=ToolCallId("1"), name="github_list_repositories", arguments={}),
                _ctx(),
                capabilities=(),
            )
        )
        assert not denied.ok and "missing_capability" in denied_report.policy_reason

        ok_res, ok_report = _run(
            registry.execute(
                ToolCall(id=ToolCallId("2"), name="github_list_repositories", arguments={}),
                _ctx(),
                capabilities=("engineer_agent",),
            )
        )
        assert ok_res.ok and not ok_report.needs_confirmation
        assert "princess/aura-ai" in ok_res.content

    def test_unconnected_user_gets_actionable_connect_message(self) -> None:
        async def no_client(_uid):
            return None

        tools = {t.spec.name: t for t in build_github_tools(no_client)}
        with pytest.raises(ToolExecutionError, match="/api/v3/integrations/github/connect"):
            _run(tools["github_list_repositories"].execute({}, _ctx()))

    def test_engineer_persona_grant_includes_github_list_repositories(self) -> None:
        engineer = build_default_agent_registry().get("engineer")
        assert engineer is not None
        assert engineer.permits_tool("github_list_repositories")


class TestOpenGitHubAccountRepositoriesViewer:
    def test_ssrf_guard_blocks_non_github_hosts_without_leaking_token(self) -> None:
        secret = "gho_super_secret_token_999"
        res = GitHubAccountRepositoriesViewer.fetch_account_repositories(
            secret,
            api_base_url="https://attacker.example.com",
        )
        assert res["success"] is False
        assert secret not in str(res)

    def test_async_fetch_filter_summarize_and_markdown_report(self) -> None:
        sample_payload = [
            {
                "id": 101,
                "name": "aura-backend",
                "full_name": "aureon/aura-backend",
                "owner": {"login": "aureon"},
                "private": True,
                "description": "FastAPI + cognitive kernel",
                "html_url": "https://github.com/aureon/aura-backend",
                "default_branch": "princess",
                "language": "Python",
                "stargazers_count": 12,
                "fork": False,
                "archived": False,
            },
            {
                "id": 102,
                "name": "docs-fork",
                "full_name": "aureon/docs-fork",
                "owner": {"login": "aureon"},
                "private": False,
                "description": "Community docs",
                "html_url": "https://github.com/aureon/docs-fork",
                "default_branch": "main",
                "language": "Markdown",
                "stargazers_count": 3,
                "fork": True,
                "archived": False,
            },
        ]

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/user":
                return httpx.Response(
                    200,
                    json={"id": 7, "login": "aureon", "public_repos": 1, "total_private_repos": 1},
                )
            return httpx.Response(200, json=sample_payload)

        async def run_both():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
                acct = await GitHubAccountRepositoriesViewer.fetch_authenticated_account_info_async(
                    "gho_tok", client=mock_http
                )
                repos = await GitHubAccountRepositoriesViewer.fetch_account_repositories_async(
                    "gho_tok", client=mock_http
                )
                return acct, repos

        acct, res = _run(run_both())
        assert acct["success"] is True
        assert acct["account"]["login"] == "aureon"
        assert res["success"] is True
        assert res["total_count"] == 2

        non_forks = GitHubAccountRepositoriesViewer.filter_repositories(
            res["repositories"], include_forks=False, language="Python"
        )
        assert len(non_forks) == 1
        assert non_forks[0]["full_name"] == "aureon/aura-backend"

        summary = GitHubAccountRepositoriesViewer.summarize_repositories(res["repositories"])
        assert summary["total_repositories"] == 2
        assert summary["private_count"] == 1
        assert summary["public_count"] == 1
        assert summary["by_language"]["Python"] == 1

        md = GitHubAccountRepositoriesViewer.format_markdown_report(
            res["repositories"], account_login="aureon"
        )
        assert "`@aureon`" in md
        assert "aureon/aura-backend" in md
        assert "`princess`" in md
