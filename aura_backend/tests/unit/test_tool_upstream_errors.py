"""AG-036: an external service's failure keeps its meaning when it reaches the model.

GitHub's 401/403/404/429 and a missing sandbox image all became ``tool_execution_error`` with the
raw vendor text, so the replanner could not tell "reconnect your account" from "try again in a
minute" from "that repository does not exist". Each now carries a structured kind the recovery
policy already understands, and a message that says what to do.
"""

from __future__ import annotations

import httpx
import pytest

from aura_core.adapters.github_client import GitHubApiError, GitHubClient
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import ToolCategory
from aura_core.execution.recovery import FailureClass, classify_failure
from aura_core.ports.runtime import ToolContext
from aura_core.tools import ToolRegistry, tool


def _client(status: int, headers: dict | None = None) -> GitHubClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers=headers or {}, text='{"message": "nope"}')

    return GitHubClient(token="t", allowed_repos=("acme/app",), transport=httpx.MockTransport(handler))


def _raising(exc: BaseException):
    @tool("gh_read", "reads github", category=ToolCategory.DEVELOPMENT)
    async def gh_read() -> str:
        raise exc

    return gh_read


async def _failure(exc: BaseException) -> ToolExecutionError:
    with pytest.raises(ToolExecutionError) as caught:
        await _raising(exc).execute({}, ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0))
    return caught.value


class TestGitHubClientReportsTheStatus:
    @pytest.mark.parametrize("status", [401, 403, 404, 429])
    async def test_the_error_carries_the_http_status(self, status: int) -> None:
        with pytest.raises(GitHubApiError) as caught:
            await _client(status).get_file_contents("acme/app", "README.md")

        assert caught.value.status == status

    async def test_a_403_with_an_exhausted_limit_is_marked_rate_limited(self) -> None:
        with pytest.raises(GitHubApiError) as caught:
            await _client(403, {"x-ratelimit-remaining": "0", "retry-after": "30"}).get_file_contents(
                "acme/app", "README.md"
            )

        assert caught.value.rate_limited is True


class TestToolsKeepTheMeaning:
    async def test_401_asks_to_reconnect(self) -> None:
        err = await _failure(GitHubApiError("x", status=401))

        assert err.kind == "authentication_error" and err.retryable is False
        assert "reconnect" in err.message.lower()

    async def test_403_says_the_account_lacks_access(self) -> None:
        err = await _failure(GitHubApiError("x", status=403))

        assert err.kind == "authorization_error" and err.retryable is False
        assert "permission" in err.message.lower() or "access" in err.message.lower()

    async def test_404_says_missing_or_not_visible(self) -> None:
        err = await _failure(GitHubApiError("x", status=404))

        assert err.kind == "not_found" and err.retryable is False
        assert "not found" in err.message.lower()

    @pytest.mark.parametrize("status", [403, 429])
    async def test_a_rate_limit_is_transient_and_says_when(self, status: int) -> None:
        err = await _failure(GitHubApiError("x", status=status, rate_limited=True, retry_after="30"))

        assert err.kind == "rate_limited" and err.retryable is True
        assert "30" in err.message

    async def test_an_unrelated_error_is_still_the_generic_failure(self) -> None:
        err = await _failure(RuntimeError("disk full"))

        assert err.kind == "tool_execution_error" and "disk full" in err.message

    async def test_the_kind_reaches_the_registry_result(self) -> None:
        registry = ToolRegistry()
        registry.register(_raising(GitHubApiError("x", status=404)))

        result, _ = await registry.execute(
            ToolCall(ToolCallId("1"), "gh_read", {}),
            ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0),
        )

        assert result.error_kind == "not_found"


class TestRecoveryUnderstandsTheKinds:
    @pytest.mark.parametrize("kind,expected", [
        ("authentication_error", FailureClass.DENIED),
        ("authorization_error", FailureClass.DENIED),
        ("not_found", FailureClass.VALIDATION),
        ("rate_limited", FailureClass.TRANSIENT),
        ("sandbox_image_missing", FailureClass.DENIED),
    ])
    def test_classification(self, kind: str, expected: FailureClass) -> None:
        assert classify_failure(kind) is expected


class TestSandboxImageMissing:
    def _runner(self, boom: BaseException):
        from aura_core.adapters.docker_sandbox import DockerSandboxRunner

        class _Containers:
            def run(self, **_kw):
                raise boom

        class _Client:
            containers = _Containers()

        runner = DockerSandboxRunner(image="aura-sandbox:latest")
        runner._get_client = lambda: _Client()  # type: ignore[method-assign]
        return runner

    @pytest.mark.parametrize("boom_factory", [
        lambda docker: docker.errors.ImageNotFound("No such image: aura-sandbox:latest"),
        lambda docker: docker.errors.APIError("403 Client Error: Forbidden", response=None,
                                              explanation="images/create is disabled"),
    ], ids=["image-not-found", "pull-refused-by-socket-proxy"])
    async def test_the_error_names_the_image_and_how_to_build_it(self, boom_factory, tmp_path) -> None:
        import docker

        runner = self._runner(boom_factory(docker))
        handle = await runner.create_task()

        with pytest.raises(Exception) as caught:
            await runner.run(handle, ["true"], timeout_s=5.0)

        message = str(caught.value)
        assert "aura-sandbox:latest" in message and "build" in message.lower()
        assert "Client Error" not in message
        assert getattr(caught.value, "tool_error_kind", None) == "sandbox_image_missing"

    async def test_a_tool_surfaces_it_with_its_own_kind(self) -> None:
        from aura_core.adapters.docker_sandbox import SandboxImageMissingError

        err = await _failure(SandboxImageMissingError("the sandbox image 'x' is not built"))

        assert err.kind == "sandbox_image_missing" and "not built" in err.message


class TestGitCloneFailures:
    """A host-side ``git clone`` fails with git's stderr, not an HTTP status."""

    async def _clone_with(self, stderr: str):
        from aura_core.adapters.coding_fakes import InMemoryGitHubClient, InMemorySandboxRunner
        from aura_core.adapters.host_git import GitCommandError
        from aura_core.adapters.memory_stores import InMemoryWorkspaceStore
        from aura_core.tools.coding import build_sandbox_tools
        from aura_core.tools.workspaces import WorkspaceManager
        from datetime import datetime, timezone

        class _Clock:
            def now(self):
                return datetime(2026, 9, 8, tzinfo=timezone.utc)

        class _Git:
            async def clone(self, *_a, **_k):
                raise GitCommandError(stderr)

        runner = InMemorySandboxRunner()
        manager = WorkspaceManager(runner=runner, store=InMemoryWorkspaceStore(), clock=_Clock(),
                                   min_free_memory_mb=0)

        async def resolver(_u):
            return InMemoryGitHubClient()

        tools = {t.spec.name: t for t in build_sandbox_tools(
            runner, code_host_resolver=resolver, workspace_manager=manager, host_git=_Git())}
        with pytest.raises(ToolExecutionError) as caught:
            await tools["clone_repository"].execute(
                {"repo": "acme/app"}, ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=5.0))
        return caught.value

    async def test_repository_not_found_is_not_found(self) -> None:
        err = await self._clone_with("git clone failed (128): remote: Repository not found.")

        assert err.kind == "not_found" and "acme/app" in err.message

    async def test_bad_credentials_ask_to_reconnect(self) -> None:
        err = await self._clone_with("git clone failed (128): fatal: Authentication failed for 'https://github.com/acme/app'")

        assert err.kind == "authentication_error" and "reconnect" in err.message.lower()

    async def test_any_other_failure_keeps_git_s_own_words(self) -> None:
        err = await self._clone_with("git clone failed (128): fatal: unable to access: Could not resolve host")

        assert "Could not resolve host" in err.message
