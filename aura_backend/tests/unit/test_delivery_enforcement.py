"""A project task's GitHub writes keep to its recorded repo, branch and base (Phase 3, ADR-063).

Owner decisions D-1/D-2/D-4: with a repository the work goes to the agents' own branch
``aura/<task-id>-<short-name>`` and becomes a draft PR into the base the person chose; without
one there is nothing to push. The tools enforce that from ``ToolContext.metadata["delivery"]``,
so a model cannot deliver elsewhere -- and a refusal names the expected value, so a replan can
correct itself. A turn with no delivery (ordinary chat) is unchanged.
"""

from __future__ import annotations

import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_github_tools

BRANCH = "aura/3f2a9c1e-todo-api"
PR_DELIVERY = {"repo": "acme/app", "base": "develop", "target": "cloud", "mode": "pull_request",
               "agent_branch": BRANCH}
ZIP_DELIVERY = {"repo": None, "base": None, "target": "cloud", "mode": "zip"}


def _ctx(delivery=None) -> ToolContext:
    return ToolContext(user_id=UserId("u"), correlation_id="c-deliver", deadline_s=30.0,
                       metadata={"task_id": "3f2a9c1e-x", "delivery": delivery})


@pytest.fixture
def forge():
    client = InMemoryGitHubClient()
    for repo in ("acme/app", "acme/other", "acme/default"):
        client.seed_file(repo, "main", "README.md", "# x\n")
        client.seed_file(repo, "develop", "README.md", "# x\n")

    async def resolve(user_id):
        return client

    tools = {t.spec.name: t for t in build_github_tools(resolve, default_repo="acme/default")}
    return client, tools


async def test_a_delivery_task_cannot_push_or_open_a_pr_elsewhere(forge) -> None:
    client, tools = forge
    ctx = _ctx(PR_DELIVERY)
    cases = [
        ("github_create_branch", {"branch": "feature/x", "from_ref": "develop"}, BRANCH),
        ("github_create_branch", {"branch": BRANCH, "from_ref": "develop", "repo": "acme/other"},
         "acme/app"),
        ("github_commit_files", {"branch": "feature/x", "message": "m", "files": {"a.txt": "a"}}, BRANCH),
        ("github_create_draft_pull_request",
         {"branch": BRANCH, "base": "main", "title": "t", "body": "b"}, "develop"),
        ("github_create_draft_pull_request",
         {"branch": "feature/x", "base": "develop", "title": "t", "body": "b"}, BRANCH),
    ]
    for name, args, expected in cases:
        with pytest.raises(ToolExecutionError, match=expected.replace("/", "/")):
            await tools[name].execute(args, ctx)
    assert client._pulls == {}, "nothing was opened"


async def test_the_recorded_branch_and_base_go_through_and_the_repo_is_supplied(forge) -> None:
    client, tools = forge
    ctx = _ctx(PR_DELIVERY)
    # No repo given: the task's repository is used, not the deployment default.
    await tools["github_create_branch"].execute({"branch": BRANCH, "from_ref": "develop"}, ctx)
    await tools["github_commit_files"].execute(
        {"branch": BRANCH, "message": "m", "files": {"app.py": "x = 1\n"}}, ctx)
    opened = await tools["github_create_draft_pull_request"].execute(
        {"branch": BRANCH, "base": "develop", "title": "Todo API", "body": "b"}, ctx)
    assert "acme/app/pull/" in opened
    (pr,) = client._pulls.values()
    assert pr["branch"] == BRANCH and pr["base"] == "develop" and pr["draft"] is True
    assert await client.get_file_contents("acme/app", "app.py", ref=BRANCH) == "x = 1\n"


async def test_without_delivery_nothing_changes(forge) -> None:
    client, tools = forge
    ctx = _ctx(None)
    await tools["github_create_branch"].execute({"branch": "feature/x", "from_ref": "main"}, ctx)
    opened = await tools["github_create_draft_pull_request"].execute(
        {"branch": "feature/x", "base": "main", "title": "t", "body": "b"}, ctx)
    assert "acme/default/pull/" in opened


async def test_a_zip_task_cannot_write_to_github(forge) -> None:
    client, tools = forge
    ctx = _ctx(ZIP_DELIVERY)
    with pytest.raises(ToolExecutionError, match="ZIP"):
        await tools["github_create_branch"].execute({"branch": "x", "from_ref": "main"}, ctx)
    with pytest.raises(ToolExecutionError, match="no repository"):
        await tools["github_create_draft_pull_request"].execute(
            {"branch": "x", "base": "main", "title": "t", "body": "b"}, ctx)
