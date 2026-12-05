"""ADR-036 group B: ``generate_and_run_tests`` and ``analyze_test_quality`` run inside ``SandboxRunner``.

Project code never executes in the gateway process: AST test generation, diff parsing and mutant
selection run purely in memory on the gateway, and every ``pytest`` / ``coverage`` execution goes
through ``SandboxRunner`` (with capability, confirmation, taint, inline-text-only, scrubbed child
environment and bounded concurrency fences intact).
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from typing import Any

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.adapters.host_agent import CompositeSandboxRunner, HostAgentRegistry, HostAgentSandboxRunner
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import ToolSensitivity
from aura_core.ports.coding import SandboxHandle, SandboxResult
from aura_core.ports.runtime import ToolContext
from aura_core.tools import open_exec
from aura_core.tools.builtin import default_tools
from aura_core.tools.open_exec import OPEN_EXEC_TOOL_NAMES, build_open_exec_tools
from aura_core.tools.registry import ToolRegistry

_RUNNER = InMemorySandboxRunner()
_TOOLS = {t.spec.name: t for t in build_open_exec_tools(_RUNNER)}

SOURCE = "def is_on():\n    return True\n"
TESTS = "from module_under_test import is_on\n\n\ndef test_on():\n    assert is_on() is True\n"


@pytest.fixture
def ctx(user) -> ToolContext:
    return ToolContext(user_id=user, correlation_id="corr-1", deadline_s=120.0)


class TestFences:
    def test_the_group_is_exactly_these_two(self) -> None:
        assert OPEN_EXEC_TOOL_NAMES == {"generate_and_run_tests", "analyze_test_quality"}

    @pytest.mark.parametrize("name", sorted(OPEN_EXEC_TOOL_NAMES))
    def test_each_tool_is_capability_gated_confirmed_tainting_and_not_workspace_local(self, name) -> None:
        spec = _TOOLS[name].spec
        assert spec.required_capability == "engineer_agent"
        assert spec.side_effecting is True
        assert spec.sensitivity >= ToolSensitivity.CONFIDENTIAL
        assert spec.requires_confirmation is True  # forced by ToolSpec: side-effecting + CONFIDENTIAL
        assert "untrusted_content" in spec.tags
        assert spec.workspace_local is False

    @pytest.mark.parametrize("name", sorted(OPEN_EXEC_TOOL_NAMES))
    def test_no_parameter_is_a_path_or_a_command(self, name) -> None:
        """Inline text only: a caller cannot aim the runner at a file on the gateway."""
        names = {p.name for p in _TOOLS[name].spec.parameters}
        assert not {n for n in names if any(w in n for w in ("path", "file", "dir", "command", "cwd"))} - {
            "module_import_path"  # a dotted module *name*, validated as an identifier
        }

    def test_off_unless_the_operator_enables_it(self) -> None:
        assert not OPEN_EXEC_TOOL_NAMES & {t.spec.name for t in default_tools()}
        assert not OPEN_EXEC_TOOL_NAMES & {t.spec.name for t in default_tools(enable_analysis_tools=True)}
        assert OPEN_EXEC_TOOL_NAMES <= {
            t.spec.name for t in default_tools(sandbox_runner=_RUNNER, enable_open_exec_tools=True)
        }

    def test_not_registered_when_there_is_no_sandbox_even_if_enabled(self) -> None:
        # KAN-201: with nowhere safe to run the code, the tools are absent, not merely failing.
        assert not OPEN_EXEC_TOOL_NAMES & {t.spec.name for t in default_tools(enable_open_exec_tools=True)}

    async def test_the_registry_denies_without_the_capability_and_asks_with_it(self, ctx) -> None:
        registry = ToolRegistry()
        registry.register_all(default_tools(sandbox_runner=_RUNNER, enable_open_exec_tools=True))
        call = ToolCall(id=ToolCallId("c1"), name="generate_and_run_tests", arguments={"source_code": SOURCE})

        denied, _ = await registry.execute(call, ctx)
        assert denied.ok is False and denied.error_kind == "policy_denied"
        assert "missing_capability" in denied.content

        asked, _ = await registry.execute(call, ctx, capabilities=("engineer_agent",))
        assert asked.ok is False and asked.error_kind == "confirmation_required"

    async def test_a_confirmed_call_runs_and_taints_the_turn(self, ctx) -> None:
        registry = ToolRegistry()
        registry.register_all(default_tools(sandbox_runner=_RUNNER, enable_open_exec_tools=True))
        result, _ = await registry.execute(
            ToolCall(id=ToolCallId("c2"), name="generate_and_run_tests", arguments={"source_code": SOURCE}),
            ctx, capabilities=("engineer_agent",), confirmed=True,
        )
        assert result.ok, result.content
        assert json.loads(result.content)["verified"] is True
        assert ctx.tainted is True  # pytest output echoes the code it ran


class _RecordingSandboxRunner:
    """Stub SandboxRunner that answers without touching the OS, to prove the gateway never spawns."""

    def __init__(self, *, fail_run: bool = False) -> None:
        self.events: list[tuple[str, Any]] = []
        self._payloads: dict[str, str] = {}
        self._fail_run = fail_run

    async def create_task(self, *, user_id=None, **kwargs) -> SandboxHandle:
        self.events.append(("create_task", user_id))
        return SandboxHandle(task_id="stub-task-1")

    async def write_file(self, handle: SandboxHandle, path: str, content: str) -> None:
        self.events.append(("write_file", path))
        self._payloads[path] = content

    async def run(self, handle: SandboxHandle, command, *, timeout_s: float) -> SandboxResult:
        argv = list(command)
        self.events.append(("run", argv[0]))
        if self._fail_run:
            raise RuntimeError("simulated sandbox crash")
        spec = json.loads(self._payloads[argv[3]])
        nonce = spec["nonce"]
        if spec["mode"] == "pytest":
            payload = {
                "proc": {
                    "timed_out": False,
                    "returncode": 0,
                    "stdout": "2 passed in 0.01s\n",
                    "stderr": "",
                    "duration_ms": 10.0,
                }
            }
        else:
            payload = {
                "coverage": {
                    "proc": {"timed_out": False, "returncode": 0, "stdout": "1 passed", "stderr": "", "duration_ms": 8.0},
                    "report": {
                        "totals": {"percent_covered": 100.0, "covered_lines": 2, "num_statements": 2},
                        "files": {
                            "module_under_test.py": {
                                "executed_lines": [1, 2],
                                "missing_lines": [],
                                "summary": {"covered_lines": 2, "num_statements": 2, "percent_covered": 100.0},
                            }
                        },
                    },
                },
                "mutation": {"baseline_failed": False, "outcomes": ["killed"]},
            }
        return SandboxResult(stdout=f"AURA_OPEN_EXEC:{nonce} {json.dumps(payload)}\n", stderr="", exit_code=0)

    async def delete_file(self, handle: SandboxHandle, path: str) -> None:
        self.events.append(("delete_file", path))
        self._payloads.pop(path, None)

    async def destroy(self, handle: SandboxHandle) -> None:
        self.events.append(("destroy", handle.task_id))


class TestSandboxIsolation:
    async def test_refuses_when_no_sandbox_runner_is_wired(self, ctx) -> None:
        unwired = {t.spec.name: t for t in build_open_exec_tools(None)}
        with pytest.raises(ToolExecutionError, match="requires a configured sandbox runner"):
            await unwired["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx)
        with pytest.raises(ToolExecutionError, match="requires a configured sandbox runner"):
            await unwired["analyze_test_quality"].execute(
                {"source_code": SOURCE, "test_code": TESTS}, ctx
            )

    async def test_refuses_when_composite_runner_has_no_desktop_and_no_server_sandbox(self, ctx) -> None:
        composite = CompositeSandboxRunner(
            host_runner=HostAgentSandboxRunner(HostAgentRegistry()),
            fallback=None,
        )
        tools = {t.spec.name: t for t in build_open_exec_tools(composite)}
        with pytest.raises(ToolExecutionError, match="no desktop app is connected and no server-side sandbox"):
            await tools["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx)
        with pytest.raises(ToolExecutionError, match="no desktop app is connected and no server-side sandbox"):
            await tools["analyze_test_quality"].execute(
                {"source_code": SOURCE, "test_code": TESTS}, ctx
            )

    async def test_never_spawns_a_gateway_subprocess_and_always_cleans_up(self, ctx, monkeypatch) -> None:
        def forbid_gateway_spawn(*_args, **_kwargs):
            raise AssertionError("open_exec must never spawn a subprocess in the gateway process")

        monkeypatch.setattr(subprocess, "Popen", forbid_gateway_spawn)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", forbid_gateway_spawn)

        runner = _RecordingSandboxRunner()
        tools = {t.spec.name: t for t in build_open_exec_tools(runner)}

        gen_out = json.loads(await tools["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx))
        assert gen_out["verified"] is True
        assert [e[0] for e in runner.events] == ["create_task", "write_file", "run", "delete_file", "destroy"]

        runner.events.clear()
        qual_out = json.loads(
            await tools["analyze_test_quality"].execute({"source_code": SOURCE, "test_code": TESTS}, ctx)
        )
        assert qual_out["coverage"]["passed"] is True
        assert qual_out["mutation"]["mutants_killed"] == 1
        assert [e[0] for e in runner.events] == ["create_task", "write_file", "run", "delete_file", "destroy"]

        failing_runner = _RecordingSandboxRunner(fail_run=True)
        failing_tools = {t.spec.name: t for t in build_open_exec_tools(failing_runner)}
        with pytest.raises(ToolExecutionError, match="simulated sandbox crash"):
            await failing_tools["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx)
        assert [e[0] for e in failing_runner.events] == ["create_task", "write_file", "run", "delete_file", "destroy"]

    async def test_not_registered_at_all_when_the_flag_is_on_but_no_server_sandbox_exists(
        self, monkeypatch
    ) -> None:
        """KAN-201 acceptance: flag on with no sandbox -> the tools are not registered."""
        from aura_core.config.settings import load_settings
        from aura_core.container import Container

        monkeypatch.setenv("AURA_OPEN_EXEC_TOOLS_ENABLED", "true")
        try:
            c = Container(load_settings(refresh=True, validate=False))
            assert c.server_sandbox_runner is None
            registered = set(c.tools.names())
            assert not (OPEN_EXEC_TOOL_NAMES & registered)
        finally:
            monkeypatch.delenv("AURA_OPEN_EXEC_TOOLS_ENABLED", raising=False)
            load_settings(refresh=True, validate=False)

    async def test_registered_with_a_sandbox_and_hidden_from_a_turn_that_cannot_reach_one(
        self, monkeypatch, user
    ) -> None:
        from aura_core.config.settings import load_settings
        from aura_core.container import Container
        from aura_core.kernel import TurnRequest

        monkeypatch.setenv("AURA_OPEN_EXEC_TOOLS_ENABLED", "true")
        monkeypatch.setattr(
            Container, "server_sandbox_runner", property(lambda self: InMemorySandboxRunner())
        )
        try:
            c = Container(load_settings(refresh=True, validate=False))
            assert OPEN_EXEC_TOOL_NAMES <= set(c.tools.names())
            await c.startup()
            req = TurnRequest(message="test", user_id=user, agent="engineer", capabilities=("engineer_agent",))
            # The composite's server fallback is unset here (no Docker), so this turn has no sandbox.
            c.sandbox_runner._fallback = None
            hidden = {d["name"] for d in await c.kernel._tool_declarations(req)}
            assert not (OPEN_EXEC_TOOL_NAMES & hidden)
            c.sandbox_runner._fallback = InMemorySandboxRunner()
            shown = {d["name"] for d in await c.kernel._tool_declarations(req)}
            assert OPEN_EXEC_TOOL_NAMES <= shown
            await c.shutdown()
        finally:
            monkeypatch.delenv("AURA_OPEN_EXEC_TOOLS_ENABLED", raising=False)
            load_settings(refresh=True, validate=False)


class TestGenerateAndRunTests:
    async def test_generated_structural_checks_pass_on_good_source(self, ctx) -> None:
        out = json.loads(await _TOOLS["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx))
        assert out["verified"] is True
        assert out["verification_level"] == "structural"
        assert out["execution"]["counts"]["passed"] >= 2

    async def test_custom_tests_that_fail_are_reported_as_failing(self, ctx) -> None:
        out = json.loads(await _TOOLS["generate_and_run_tests"].execute(
            {"source_code": SOURCE,
             "custom_test_code": "from module_under_test import is_on\n\ndef test_x():\n    assert is_on() is False\n"},
            ctx,
        ))
        assert out["verified"] is False
        assert out["verification_level"] == "custom"
        assert out["execution"]["counts"]["failed"] == 1

    async def test_a_hostile_module_path_is_refused_before_anything_runs(self, ctx) -> None:
        for bad in ("../../etc/passwd", "a b", "x;import os"):
            with pytest.raises(ToolExecutionError, match="dotted Python identifier"):
                await _TOOLS["generate_and_run_tests"].execute(
                    {"source_code": SOURCE, "module_import_path": bad}, ctx
                )

    async def test_the_gateways_secrets_are_not_visible_to_the_code_under_test(self, ctx, monkeypatch) -> None:
        monkeypatch.setenv("AURA_JWT_SECRET", "super-secret-value")
        monkeypatch.setenv("AURA_PROVIDER_HOSTED1_API_KEY", "sk-test-0123456789abcdef")
        leaky_source = "import os\n\nSEEN = sorted(k for k in os.environ if k.startswith('AURA'))\n"
        out = json.loads(await _TOOLS["generate_and_run_tests"].execute(
            {"source_code": leaky_source,
             "custom_test_code": "from module_under_test import SEEN\n\ndef test_none():\n    assert SEEN == []\n"},
            ctx,
        ))
        assert out["verified"] is True, out["execution"]

    async def test_output_is_capped_but_stays_valid_json(self, ctx) -> None:
        noisy = "print('x' * 50000)\n"
        raw = await _TOOLS["generate_and_run_tests"].execute(
            {"source_code": noisy,
             "custom_test_code": "import module_under_test\n\ndef test_ok():\n    assert True\n"},
            ctx,
        )
        json.loads(raw)  # would raise if truncated mid-token
        assert len(raw) < 16_000

    async def test_a_busy_runner_says_so_instead_of_queueing_forever(self, ctx, monkeypatch) -> None:
        monkeypatch.setattr(open_exec, "_SLOT_WAIT_S", 0.1)
        held = [open_exec._SLOTS.acquire(timeout=1), open_exec._SLOTS.acquire(timeout=1)]
        try:
            assert all(held)
            with pytest.raises(ToolExecutionError, match="busy"):
                await _TOOLS["generate_and_run_tests"].execute({"source_code": SOURCE}, ctx)
        finally:
            for ok in held:
                if ok:
                    open_exec._SLOTS.release()

    async def test_slots_are_released_after_a_failure(self, ctx) -> None:
        """Three more calls than there are slots still complete: nothing leaked a slot."""
        for _ in range(4):
            await _TOOLS["generate_and_run_tests"].execute({"source_code": "def (:\n"}, ctx)  # syntax error
        assert threading.active_count() < 50


class TestAnalyzeTestQuality:
    async def test_coverage_and_mutation_on_tests_that_catch_the_mutation(self, ctx) -> None:
        out = json.loads(await _TOOLS["analyze_test_quality"].execute(
            {"source_code": SOURCE, "test_code": TESTS, "timeout_s": 20}, ctx
        ))
        assert out["coverage"]["available"] is True, out["coverage"]
        assert out["coverage"]["tests_passed"] is True
        assert out["coverage"]["coverage_percentage"] == 100.0
        assert out["mutation"]["evaluated"] is True
        assert out["mutation"]["mutants_total"] == 1 and out["mutation"]["mutants_killed"] == 1

    async def test_tests_that_miss_the_mutation_score_zero(self, ctx) -> None:
        weak = "from module_under_test import is_on\n\n\ndef test_runs():\n    is_on()\n"
        out = json.loads(await _TOOLS["analyze_test_quality"].execute(
            {"source_code": SOURCE, "test_code": weak, "operations": "mutation", "timeout_s": 20}, ctx
        ))
        assert out["mutation"]["mutation_score"] == 0.0
        assert "coverage" not in out

    async def test_a_red_baseline_is_refused_with_the_reason(self, ctx) -> None:
        failing = "from module_under_test import is_on\n\n\ndef test_bad():\n    assert is_on() is False\n"
        out = json.loads(await _TOOLS["analyze_test_quality"].execute(
            {"source_code": SOURCE, "test_code": failing, "operations": "mutation", "timeout_s": 20}, ctx
        ))
        assert out["mutation"]["evaluated"] is False
        assert "does not pass" in out["mutation"]["error"]

    @pytest.mark.parametrize("name", ["a.b", "../x", "x y", "1x", ""])
    async def test_module_name_must_be_a_single_identifier(self, ctx, name) -> None:
        with pytest.raises(ToolExecutionError):
            await _TOOLS["analyze_test_quality"].execute(
                {"source_code": SOURCE, "test_code": TESTS, "module_name": name}, ctx
            )


class TestDriverOutputBounds:
    """The sandbox keeps only the last 200,000 bytes of output; the result marker must survive that."""

    async def test_huge_test_output_still_yields_a_readable_result(self, ctx) -> None:
        noisy = (
            "from module_under_test import is_on\n\n\n"
            "def test_on():\n"
            "    print('x' * 600000)\n"
            "    assert is_on() is False\n"  # fails, so pytest prints the captured 600,000 bytes
        )
        class Tail200k(InMemorySandboxRunner):
            """Keeps only the last 200,000 bytes of stdout, as the Docker sandbox does."""

            async def run(self, handle, argv, *, timeout_s):
                result = await super().run(handle, argv, timeout_s=timeout_s)
                kept = result.stdout.encode()[-200_000:].decode(errors="ignore")
                return SandboxResult(exit_code=result.exit_code, stdout=kept, stderr=result.stderr)

        tool = {t.spec.name: t for t in build_open_exec_tools(Tail200k())}["generate_and_run_tests"]
        out = json.loads(await tool.execute(
            {"source_code": SOURCE, "module_import_path": "module_under_test",
             "custom_test_code": noisy, "timeout_s": 60}, ctx))
        # Not "did not complete in the sandbox": the marker survived the 600,000-byte failure output.
        assert out["execution"]["counts"]["failed"] >= 1

    def test_the_driver_line_is_bounded_and_on_its_own_line(self) -> None:
        driver = open_exec._SANDBOX_DRIVER
        assert "_MAX_LINE = 120000" in driver
        assert 'print("\\n" + "AURA_OPEN_EXEC:"' in driver

