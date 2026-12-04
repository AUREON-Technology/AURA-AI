"""Side-effect audit is fail-visible and records the effect that ran, with a target (KAN-204)."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from aura_core.adapters.runtime import InMemoryAuditSink
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import ToolSensitivity, ToolSpec
from aura_core.observability.metrics import Metrics
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import FunctionTool, param
from aura_core.tools.registry import ToolRegistry, audit_target_of


def _ctx() -> ToolContext:
    return ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0)


def _call(name: str, arguments: Any = None) -> ToolCall:
    return ToolCall(ToolCallId("call-1"), name, {} if arguments is None else arguments)


def _writer(handler: Any, **kw: Any) -> FunctionTool:
    return FunctionTool(
        ToolSpec(name="push", description="d", side_effecting=True,
                 sensitivity=ToolSensitivity.PERSONAL, **kw),
        handler,
    )


async def _rows(audit: InMemoryAuditSink) -> list[Any]:
    return list(reversed(await audit.query(limit=50)))


class TestAttemptedAndCompletedRows:
    async def test_a_successful_side_effect_has_an_attempt_and_an_executed_row(self) -> None:
        async def handler() -> str:
            return "ok"

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        registry.register(_writer(handler))
        result, _ = await registry.execute(_call("push"), _ctx())
        assert result.ok
        first, second = await _rows(audit)
        assert (first.outcome, first.detail["effect"]) == ("attempted", "pending")
        assert (second.outcome, second.detail["effect"]) == ("success", "executed")

    async def test_withheld_output_still_records_that_the_effect_ran_with_its_target(self) -> None:
        acted: list[str] = []

        async def handler(repo: str, branch: str) -> str:
            acted.append(branch)
            return "[" * 6000 + "]" * 6000

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        spec_tool = FunctionTool(
            ToolSpec(
                name="push", description="d", side_effecting=True,
                sensitivity=ToolSensitivity.PERSONAL, output_schema={"type": "array"},
                parameters=(param("repo", "string", "r"), param("branch", "string", "b")),
                audit_target=("repo", "branch"),
            ),
            handler,
        )
        registry.register(spec_tool)
        result, _ = await registry.execute(_call("push", {"repo": "o/r", "branch": "feat"}), _ctx())
        assert acted == ["feat"] and not result.ok
        attempted, done = await _rows(audit)
        assert attempted.outcome == "attempted"
        assert attempted.detail["target"] == {"repo": "o/r", "branch": "feat"}
        assert done.outcome == "executed_withheld"
        assert done.detail["effect"] == "executed" and done.detail["reason"] == "invalid_output"
        assert done.detail["target"] == {"repo": "o/r", "branch": "feat"}

    async def test_a_tool_that_reports_failure_is_marked_failed(self) -> None:
        async def handler() -> str:
            raise ToolExecutionError("nope", kind="bad_thing")

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        registry.register(_writer(handler))
        await registry.execute(_call("push"), _ctx())
        _, done = await _rows(audit)
        assert (done.outcome, done.detail["effect"]) == ("error", "failed")

    async def test_a_crash_leaves_the_effect_unknown(self) -> None:
        class Crashing:
            spec = ToolSpec(name="push", description="d", side_effecting=True,
                            sensitivity=ToolSensitivity.PERSONAL)

            async def execute(self, arguments: Any, context: ToolContext) -> str:
                raise RuntimeError("boom")

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        registry.register(Crashing())
        await registry.execute(_call("push"), _ctx())
        _, done = await _rows(audit)
        assert (done.outcome, done.detail["effect"]) == ("error", "unknown")

    async def test_a_read_only_tool_keeps_its_single_unchanged_row(self) -> None:
        async def handler() -> str:
            return "ok"

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        registry.register(FunctionTool(ToolSpec(name="peek", description="d"), handler))
        await registry.execute(_call("peek"), _ctx())
        (row,) = await _rows(audit)
        assert row.outcome == "success" and "effect" not in row.detail and "target" not in row.detail

    async def test_a_denied_call_writes_no_attempt_row(self) -> None:
        async def handler() -> str:
            return "ok"

        audit = InMemoryAuditSink()
        registry = ToolRegistry(audit=audit)
        registry.register(_writer(handler))
        ctx = ToolContext(user_id=UserId("u1"), correlation_id="c1", deadline_s=30.0, tainted=True)
        result, _ = await registry.execute(_call("push"), ctx)
        assert not result.ok
        assert [r.outcome for r in await _rows(audit)] == ["needs_confirmation"]


class TestAuditFailuresAreVisible:
    async def test_a_raising_sink_warns_and_counts_and_the_call_still_runs(self, caplog) -> None:
        class Broken:
            async def record(self, event: Any) -> None:
                raise RuntimeError("audit store down")

        async def handler() -> str:
            return "ok"

        metrics = Metrics()
        registry = ToolRegistry(audit=Broken(), metrics=metrics)
        registry.register(_writer(handler))
        with caplog.at_level(logging.WARNING):
            result, _ = await registry.execute(_call("push"), _ctx())
        assert result.ok
        assert any(r.levelno == logging.WARNING and "audit write failed" in r.getMessage()
                   for r in caplog.records)
        text = metrics.render().decode()
        assert 'tool_audit_failures_total{outcome="attempted",tool="push"} 1.0' in text
        assert 'tool_audit_failures_total{outcome="success",tool="push"} 1.0' in text


class TestTargetExtraction:
    @staticmethod
    def _spec(*names: str) -> ToolSpec:
        return ToolSpec(
            name="t", description="d", side_effecting=True, audit_target=names,
            parameters=tuple(param(n, "string", n) for n in names),
        )

    def test_url_credentials_are_stripped(self) -> None:
        got = audit_target_of(self._spec("repo"), {"repo": "https://user:tok3n@github.com/o/r.git"})
        assert got == {"repo": "https://github.com/o/r.git"}

    def test_a_command_records_only_the_program(self) -> None:
        got = audit_target_of(self._spec("command"),
                              {"command": "TOKEN=abc /usr/bin/curl -H 'Authorization: x' https://e"})
        assert got == {"command": "curl"}

    def test_lists_give_paths_and_never_contents(self) -> None:
        ops = [{"path": f"f{i}.txt", "content": "SECRET"} for i in range(8)]
        got = audit_target_of(self._spec("operations"), {"operations": ops})
        assert got == {"operations": "f0.txt, f1.txt, f2.txt, f3.txt, f4.txt (+3 more)"}
        assert "SECRET" not in repr(got)

    def test_values_are_single_line_and_bounded(self) -> None:
        got = audit_target_of(self._spec("path"), {"path": "a\nb" + "x" * 500})
        assert "\n" not in got["path"] and len(got["path"]) <= 200

    def test_missing_arguments_give_no_target(self) -> None:
        assert audit_target_of(self._spec("path"), {}) is None

    def test_a_target_naming_an_unknown_argument_is_refused_at_definition(self) -> None:
        with pytest.raises(ValueError):
            self._spec("nope_not_a_param").__class__(
                name="t", description="d", audit_target=("ghost",),
                parameters=(param("path", "string", "p"),),
            )


def test_every_declared_target_names_a_real_argument_on_real_tools() -> None:
    """The Engineer, records and desktop tools all construct; a typo would have raised already."""
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    with_target = [n for n in container.tools.names()
                   if container.tools.get(n).spec.audit_target]
    assert {"propose_task"}.isdisjoint(with_target)
    assert {"delete_task", "update_task"} <= set(with_target)


# -- KAN-204 follow-up: which side-effecting tools carry a target, and why the rest do not ---------

#: Side-effecting tools that deliberately have no ``audit_target``. The audit row already names the
#: tool, and every argument of these is content (a note, a title, an amount, a label), not something
#: the call acts *on*, so copying it into the audit log would add personal data and no information.
#: A new side-effecting tool must either declare a target or be added here with its reason.
_NO_TARGET_BECAUSE_CONTENT_ONLY = {
    "remember_fact": "the argument is the fact itself",
    "workspace_snapshot": "the argument is a free-text label",
    "save_session_checkpoint": "the argument is the checkpoint's content",
    "propose_task": "queues an action for the user to approve; arguments are the user's own content",
    "propose_event": "same",
    "propose_expense": "same",
    "propose_income": "same",
    "propose_health_log": "same",
    "profile_python": "the argument is the code to profile; it acts on nothing outside the run",
    "gpu_status": "takes no argument; it reads the host's GPU state",
}


def test_every_side_effecting_tool_has_a_target_or_a_stated_reason_not_to() -> None:
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    untargeted = {
        n for n in container.tools.names()
        if container.tools.get(n).spec.side_effecting and not container.tools.get(n).spec.audit_target
    }
    # `create_<record>` tools take the new record's own fields; the tool name says which kind.
    untargeted = {n for n in untargeted if not n.startswith("create_")}
    assert untargeted <= set(_NO_TARGET_BECAUSE_CONTENT_ONLY), (
        "a side-effecting tool has neither audit_target nor an entry in _NO_TARGET_BECAUSE_CONTENT_ONLY: "
        f"{sorted(untargeted - set(_NO_TARGET_BECAUSE_CONTENT_ONLY))}"
    )


def test_release_and_agent_task_tools_record_what_they_act_on() -> None:
    from aura_core.tools.delegation import build_delegation_tools  # noqa: F401
    from aura_core.tools.ops_deploy import build_deploy_tools, parse_deploy_workflows

    async def resolver(_user_id):
        return None

    tools = {
        t.spec.name: t
        for t in build_deploy_tools(
            resolver, repo="acme/aura", workflows=parse_deploy_workflows(("deploy.yml", "rollback.yml:sha"))
        )
    }
    assert tools["deploy_release"].spec.audit_target == ("workflow", "ref")
    assert tools["rollback_release"].spec.audit_target == ("workflow", "sha")
    got = audit_target_of(tools["rollback_release"].spec, {"workflow": "rollback.yml", "sha": "ab12cd3", "reason": "x"})
    assert got == {"workflow": "rollback.yml", "sha": "ab12cd3"}  # the free-text reason is not copied
