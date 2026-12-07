"""Branch ownership on ``git_push`` for a turn bound to a cloud session (ADR-072 WP-10, G-15, SEC-007).

Everything real but GitHub: the tool bodies, ``HostGitService``, the ``git`` binary, a local bare
repository as the remote, in-memory and cloud (broker) sandboxes. A turn with no ``cloud_session_id``
must behave exactly as before."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from aura_core.adapters.coding_fakes import InMemoryGitHubClient, InMemoryTransferSandboxRunner
from aura_core.adapters.host_agent import CompositeSandboxRunner, HostAgentRegistry, HostAgentSandboxRunner
from aura_core.adapters.memory_stores import InMemoryCloudSandboxStore, InMemoryWorkspaceStore
from aura_core.adapters.railway_sandbox import RailwaySandboxRunner
from aura_core.domain.cloud_clone import session_branch_name
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.coding import build_sandbox_tools
from aura_core.tools.workspaces import WorkspaceManager

from ._fake_sandbox_broker import BROKER_TOKEN, BROKER_URL, FakeSandboxBroker
from .test_cloud_git_transfer import _LocalRemoteGit, _remote_ref

ALICE = UserId("alice")
REPO = "acme/widgets"
SID = "0123456789abcdef0123456789abcdef"
OTHER_SID = "fedcba9876543210fedcba9876543210"
TOKEN = "ghp_not-a-token-used-only-by-this-test"


def _ctx(turn="t1", *, cloud=SID) -> ToolContext:
    ctx = ToolContext(user_id=ALICE, correlation_id=turn, deadline_s=120.0)
    if cloud:
        ctx.metadata["cloud_session_id"] = cloud
    return ctx


@pytest.fixture(params=["memory", "cloud"])
async def rig(request, tmp_path):
    broker = None
    if request.param == "memory":
        runner = InMemoryTransferSandboxRunner()
    else:
        broker = FakeSandboxBroker()
        runner = RailwaySandboxRunner(broker_url=BROKER_URL, token=BROKER_TOKEN, store=InMemoryCloudSandboxStore(),
                                      transport=broker)
    composite = CompositeSandboxRunner(host_runner=HostAgentSandboxRunner(HostAgentRegistry()), fallback=runner)
    manager = WorkspaceManager(runner=runner, store=InMemoryWorkspaceStore(), min_free_memory_mb=0)
    git = _LocalRemoteGit(tmp_path / "remotes", timeout_s=60.0)
    remote = git.make_remote(REPO, {"README.md": "# Widgets\n"})
    github = InMemoryGitHubClient()
    audits: list[tuple] = []

    async def client(_u):
        return github

    async def token(_u):
        return TOKEN

    async def audit(user, action, outcome, resource, detail):
        audits.append((action, outcome, resource, detail))

    def tools_with(limit: int) -> dict:
        return {t.spec.name: t for t in build_sandbox_tools(
            composite, code_host_resolver=client, workspace_manager=manager, host_git=git, token_resolver=token,
            git_audit=audit, push_limit_bytes=limit,
        )}

    yield SimpleNamespace(tools=tools_with(10**9), tiny=tools_with(1), remote=remote, audits=audits, manager=manager)
    for ws in list(await manager.list_for_user(ALICE)):
        await manager.destroy(ws)
    if broker is not None:
        await runner.close()
        broker.cleanup()


async def _commit_on(rig, branch: str, *, cloud=SID, tools=None) -> None:
    tools = tools or rig.tools
    await tools["clone_repository"].execute({"repo": REPO}, _ctx(cloud=cloud))
    await tools["git_checkout_branch"].execute({"branch": branch}, _ctx(cloud=cloud))
    await tools["write_file"].execute({"path": "widgets/a.txt", "content": "a"}, _ctx(cloud=cloud))
    await tools["git_commit"].execute({"message": "a"}, _ctx(cloud=cloud))


def _refusals(rig) -> list[str]:
    return [a[3]["reason_code"] for a in rig.audits if a[0] == "cloud.push" and a[1] == "refused"]


class TestBranchOwnershipMatrix:
    async def test_an_owned_branch_is_pushed(self, rig) -> None:
        branch = session_branch_name(SID, "fix")
        await _commit_on(rig, branch)
        assert await rig.tools["git_push"].execute({"branch": branch}, _ctx()) == f"Pushed {branch} to {REPO}."
        assert _remote_ref(rig.remote, f"refs/heads/{branch}")
        assert rig.audits == []

    async def test_the_default_branch_is_refused_and_audited(self, rig) -> None:
        await _commit_on(rig, session_branch_name(SID, "fix"))
        with pytest.raises(ToolExecutionError, match=r"\[push_default_branch\]"):
            await rig.tools["git_push"].execute({"branch": "main"}, _ctx())
        assert _refusals(rig) == ["push_default_branch"]
        assert _remote_ref(rig.remote, "refs/heads/main")  # untouched

    async def test_another_branch_is_refused(self, rig) -> None:
        await _commit_on(rig, "feature/x")
        with pytest.raises(ToolExecutionError, match=r"\[push_branch_not_owned\]"):
            await rig.tools["git_push"].execute({"branch": "feature/x"}, _ctx())
        assert _refusals(rig) == ["push_branch_not_owned"]
        assert _remote_ref(rig.remote, "refs/heads/feature/x") is None

    async def test_a_branch_of_another_session_is_refused(self, rig) -> None:
        theirs = session_branch_name(OTHER_SID, "fix")
        await _commit_on(rig, theirs)
        with pytest.raises(ToolExecutionError, match=r"\[push_branch_not_owned\]"):
            await rig.tools["git_push"].execute({"branch": theirs}, _ctx())
        assert _remote_ref(rig.remote, f"refs/heads/{theirs}") is None

    @pytest.mark.parametrize("branch", ["+{own}", "--force", "+main", "{own}:main"])
    async def test_force_and_refspec_tricks_are_refused(self, rig, branch) -> None:
        own = session_branch_name(SID, "fix")
        await _commit_on(rig, own)
        with pytest.raises(ToolExecutionError, match=r"\[push_(force_refused|branch_invalid)\]"):
            await rig.tools["git_push"].execute({"branch": branch.format(own=own)}, _ctx())
        assert _remote_ref(rig.remote, f"refs/heads/{own}") is None

    async def test_the_rule_does_not_touch_a_turn_without_a_cloud_session(self, rig) -> None:
        await _commit_on(rig, "feature/x", cloud=None)
        reply = await rig.tools["git_push"].execute({"branch": "feature/x"}, _ctx(cloud=None))
        assert reply == "Pushed feature/x to acme/widgets." and rig.audits == []

    async def test_the_default_branch_stays_refused_without_a_cloud_session(self, rig) -> None:
        await _commit_on(rig, "feature/x", cloud=None)
        with pytest.raises(ToolExecutionError, match="default branch"):
            await rig.tools["git_push"].execute({"branch": "main"}, _ctx(cloud=None))


class TestPushSizeLimit:
    async def test_a_push_over_the_stated_limit_is_refused_with_a_code(self, rig) -> None:
        own = session_branch_name(SID, "big")
        await _commit_on(rig, own, tools=rig.tiny)
        with pytest.raises(ToolExecutionError, match=r"\[push_too_large\]"):
            await rig.tiny["git_push"].execute({"branch": own}, _ctx())
        assert _refusals(rig) == ["push_too_large"]
        assert _remote_ref(rig.remote, f"refs/heads/{own}") is None


class TestNoTokenInRefusals:
    async def test_refusal_messages_and_audits_hold_no_token(self, rig) -> None:
        await _commit_on(rig, "feature/x")
        with pytest.raises(ToolExecutionError) as caught:
            await rig.tools["git_push"].execute({"branch": "feature/x"}, _ctx())
        assert TOKEN not in str(caught.value) and TOKEN not in str(rig.audits)
