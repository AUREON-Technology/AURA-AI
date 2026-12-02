"""The New project composer lists the repositories the person can deliver to (UX-09, ADR-064).

``GET /api/v3/integrations/github/repos`` asks the person's own linked GitHub account (the
per-user client the Engineer's tools use) for the repositories it can push to, newest push first,
filtered by ``GITHUB_ALLOWED_REPOS`` where an operator set one. Not linked is a 409 the app turns
into "Connect GitHub".
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.coding_fakes import InMemoryGitHubClient  # noqa: E402
from aura_core.adapters.github_client import GitHubClient  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_A, AUTH_B, _app  # noqa: E402

REPOS = "/api/v3/integrations/github/repos"


def test_the_linked_accounts_repositories_are_listed(container) -> None:
    fake = InMemoryGitHubClient()
    fake.seed_repository("acme/app", default_branch="main", can_push=True)
    fake.seed_repository("acme/docs", default_branch="trunk", can_push=True, private=True)
    fake.seed_repository("someone/readonly", default_branch="main", can_push=False)

    async def resolve(user_id):
        return fake if user_id.value == "alice" else None

    container.github_client_resolver = resolve
    with TestClient(_app(container)) as client:
        listed = client.get(REPOS, headers=AUTH_A)
        assert listed.status_code == 200, listed.text
        repos = listed.json()["repositories"]
        assert [r["full_name"] for r in repos] == ["acme/docs", "acme/app"], "newest first, push-able only"
        assert repos[0] == {"full_name": "acme/docs", "default_branch": "trunk", "private": True}
        refused = client.get(REPOS, headers=AUTH_B)
        assert refused.status_code == 409 and refused.json()["error"] == "github_not_connected"


async def test_the_adapter_reads_user_repos_and_keeps_push_able_allowed_ones() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json=[
            {"full_name": "acme/app", "default_branch": "main", "private": False, "permissions": {"push": True}},
            {"full_name": "acme/secret", "default_branch": "main", "private": True, "permissions": {"push": True}},
            {"full_name": "x/ro", "default_branch": "main", "private": False, "permissions": {"push": False}},
        ])

    client = GitHubClient(token="t", allowed_repos=["acme/app", "x/ro"],
                          transport=httpx.MockTransport(handler))
    repos = await client.list_repositories()
    assert [r["full_name"] for r in repos] == ["acme/app"], "allowlisted and push-able"
    assert "/user/repos" in seen[0] and "sort=pushed" in seen[0]
    await client.close()
