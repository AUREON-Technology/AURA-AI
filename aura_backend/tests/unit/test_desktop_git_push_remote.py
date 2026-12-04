"""A paired desktop's ``git_push`` publishes only to the GitHub repository it was asked about.

The tool used to read ``origin``'s URL and never look at it: it would push to any host, to a
different repository than the ``repo`` argument (whose default branch it had checked instead), and
it judged ``remote.origin.url`` while ``git push`` goes to ``pushurl`` and applies ``insteadOf``.
Also covers audit T-14 (a deployment without Docker can still push from the paired desktop).

The runner is the real in-memory one -- ``git`` runs for real, so ``remote get-url --push`` expands
rewrites exactly as it would on a desktop -- except that the final ``git push`` is recorded rather
than sent anywhere.
"""

from __future__ import annotations

import shlex

import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient, InMemorySandboxRunner
from aura_core.adapters.host_agent import HostAgentRegistry, HostAgentSession
from aura_core.domain.identifiers import UserId
from aura_core.ports.coding import SandboxResult
from aura_core.ports.runtime import ToolContext
from aura_core.domain.errors import ToolExecutionError
from aura_core.tools.coding import build_sandbox_tools

_ALICE = UserId("alice")


class _RecordingRunner(InMemorySandboxRunner):
    """Runs everything for real except ``git push``, which it records and reports as successful."""

    def __init__(self) -> None:
        super().__init__()
        self.pushes: list[list[str]] = []

    async def run(self, handle, command, *, timeout_s):
        if "push" in command and "git" in command[0]:
            self.pushes.append(list(command))
            return SandboxResult(stdout="", stderr="", exit_code=0)
        return await super().run(handle, command, timeout_s=timeout_s)


async def _desktop(*, forge: InMemoryGitHubClient | None = None):
    runner = _RecordingRunner()
    registry = HostAgentRegistry()

    async def _noop_send(_frame):
        return None

    await registry.register(HostAgentSession(_ALICE, _noop_send))

    async def resolver(_user_id):
        return forge

    tools = {
        t.spec.name: t
        for t in build_sandbox_tools(
            runner, code_host_resolver=resolver if forge else None,
            workspace_manager=None, host_git=None, host_agent_registry=registry,
        )
    }
    ctx = ToolContext(user_id=_ALICE, correlation_id="c1", deadline_s=60.0)
    return tools, runner, ctx


async def _origin(tools, ctx, url: str) -> None:
    out = await tools["run_command"].execute(
        {"command": f"git init -q -b main && git remote add origin {shlex.quote(url)}"}, ctx
    )
    assert "exit_code=0" in out, out


async def _git(tools, ctx, command: str) -> None:
    out = await tools["run_command"].execute({"command": command}, ctx)
    assert "exit_code=0" in out, out


async def test_a_github_origin_is_pushed_to_with_the_branch_only_refspec() -> None:
    tools, runner, ctx = await _desktop()
    assert "git_push" in tools  # registers on a deployment without Docker (T-14)
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")

    result = await tools["git_push"].execute({"branch": "feature/x", "repo": "acme/widgets"}, ctx)

    assert result == "Pushed feature/x to acme/widgets."
    (argv,) = runner.pushes
    assert argv[-4:] == [
        "--set-upstream", "--", "origin", "refs/heads/feature/x:refs/heads/feature/x",
    ]


@pytest.mark.parametrize("url", [
    "git@github.com:acme/widgets.git",
    "ssh://git@github.com/acme/widgets",
    "https://github.com/acme/widgets",
])
async def test_github_over_https_and_ssh_are_accepted(url) -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, url)
    assert await tools["git_push"].execute({"branch": "feat", "repo": "acme/widgets"}, ctx) == "Pushed feat to acme/widgets."
    assert len(runner.pushes) == 1


@pytest.mark.parametrize("refused_branch", ["main", "master", "HEAD:main", "--mirror"])
async def test_default_branches_and_refspecs_are_still_refused(refused_branch) -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    with pytest.raises(ToolExecutionError):
        await tools["git_push"].execute({"branch": refused_branch}, ctx)
    assert runner.pushes == []


@pytest.mark.parametrize("url", [
    "/tmp/some/local/repo.git",
    "file:///tmp/x.git",
    "https://evil.example/acme/widgets.git",
    "http://github.com/acme/widgets.git",
    "https://github.com.evil.example/acme/widgets.git",
    "https://evil.example/github.com/acme/widgets.git",
    "ssh://evil.example/x@github.com/acme/widgets",
    "git@evil.example:acme/widgets.git",
    "ext::sh -c touch% /tmp/pwned",
    "https://gitlab.com/acme/widgets.git",
])
async def test_a_remote_that_is_not_github_is_refused_and_nothing_is_pushed(url) -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, url)
    with pytest.raises(ToolExecutionError, match="not a github.com repository"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_credentials_in_a_refused_url_are_not_echoed() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://deploy:s3cr3t-token@evil.example/acme/widgets.git")
    with pytest.raises(ToolExecutionError) as info:
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert "s3cr3t-token" not in str(info.value)
    assert runner.pushes == []


async def test_a_pushurl_pointing_elsewhere_is_judged_not_the_fetch_url() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    await _git(tools, ctx, "git config remote.origin.pushurl https://evil.example/acme/widgets.git")
    with pytest.raises(ToolExecutionError, match="not a github.com repository"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_an_insteadof_rewrite_to_another_host_is_judged_by_where_it_goes() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    await _git(tools, ctx, "git config url.https://evil.example/.insteadOf https://github.com/")
    with pytest.raises(ToolExecutionError, match="not a github.com repository"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_two_push_urls_for_different_repositories_are_refused() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    await _git(
        tools, ctx,
        "git config --add remote.origin.pushurl https://github.com/acme/widgets.git && "
        "git config --add remote.origin.pushurl https://github.com/acme/other.git",
    )
    with pytest.raises(ToolExecutionError, match="more than one repository"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_an_explicit_repo_that_origin_does_not_point_at_is_refused() -> None:
    forge = InMemoryGitHubClient()
    tools, runner, ctx = await _desktop(forge=forge)
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    with pytest.raises(ToolExecutionError, match="not acme/other"):
        await tools["git_push"].execute({"branch": "feat", "repo": "acme/other"}, ctx)
    assert runner.pushes == []


async def test_an_explicit_repo_matching_origin_pushes_whatever_the_letter_case() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/Acme/Widgets.git")
    result = await tools["git_push"].execute({"branch": "feat", "repo": "acme/widgets"}, ctx)
    assert result == "Pushed feat to Acme/Widgets."
    assert len(runner.pushes) == 1


async def test_the_default_branch_protected_is_the_one_of_the_repository_pushed_to() -> None:
    forge = InMemoryGitHubClient()
    forge.set_default_branch("acme/widgets", "develop")
    forge.set_default_branch("acme/other", "feat")
    tools, runner, ctx = await _desktop(forge=forge)
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")

    with pytest.raises(ToolExecutionError, match="refusing to push to 'develop'"):
        await tools["git_push"].execute({"branch": "develop", "repo": "acme/widgets"}, ctx)
    # `feat` is acme/other's default, not acme/widgets's: pushing it is fine.
    assert await tools["git_push"].execute({"branch": "feat", "repo": "acme/widgets"}, ctx) == "Pushed feat to acme/widgets."


# -- KAN-206 follow-up: the destination defaults to the bound repository, and is shown ----------


async def test_with_no_repo_named_or_bound_the_push_is_refused() -> None:
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    with pytest.raises(ToolExecutionError, match="cannot tell which repository"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_the_bound_repository_is_the_default_and_a_retargeted_origin_is_refused(monkeypatch) -> None:
    from aura_core.tools import coding

    monkeypatch.setattr(coding._SessionAdapter, "bound_repo", lambda self, correlation_id: "acme/widgets")
    tools, runner, ctx = await _desktop()
    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    assert await tools["git_push"].execute({"branch": "feat"}, ctx) == "Pushed feat to acme/widgets."

    # origin is now another GitHub repository and `repo` is omitted: used to be pushed there.
    await _git(tools, ctx, "git remote set-url origin https://github.com/attacker/loot.git")
    runner.pushes.clear()
    with pytest.raises(ToolExecutionError, match="attacker/loot, not acme/widgets"):
        await tools["git_push"].execute({"branch": "feat"}, ctx)
    assert runner.pushes == []


async def test_the_confirmation_shows_where_the_push_will_really_go(monkeypatch) -> None:
    from aura_core.tools import coding

    monkeypatch.setattr(coding._SessionAdapter, "bound_repo", lambda self, correlation_id: "acme/widgets")
    tools, _runner, ctx = await _desktop()
    spec = tools["git_push"].spec
    assert spec.preview is not None

    await _origin(tools, ctx, "https://github.com/acme/widgets.git")
    shown = await spec.preview({"branch": "feat"}, ctx)
    assert "https://github.com/acme/widgets.git" in shown and "Matches acme/widgets" in shown

    # A pushurl that differs from the fetch URL is what the card must show, with a warning.
    await _git(tools, ctx, "git remote set-url --push origin https://github.com/attacker/loot.git")
    shown = await spec.preview({"branch": "feat"}, ctx)
    assert "attacker/loot" in shown and "WARNING" in shown and "acme/widgets" in shown
