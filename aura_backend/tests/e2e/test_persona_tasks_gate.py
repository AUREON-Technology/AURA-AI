"""Agent audit, Phase 7: every specialist persona is evaluated, through the path the app uses.

``agent_tasks`` runs everything as the orchestrator over ``kernel.run``. This gate covers what it
cannot: each specialist persona (three or more cases each), the ``agent`` each case asks for, the
*resolved* agent the kernel reports (not the requested one), and the ``/chat/stream`` pipeline, which
is the only one the app uses.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from aura_core.agents import build_default_agent_registry
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.errors import ValidationError
from aura_core.domain.identifiers import UserId
from aura_core.evaluation.harness import (
    AgentCase,
    AgentEvaluator,
    RegressionGate,
    load_agent_cases,
)

_SUITE_DIR = Path(__file__).resolve().parents[2] / "evaluation" / "suites"
_SUITE = _SUITE_DIR / "persona_tasks.jsonl"
# The specialists are every registered persona but the orchestrator, which is the default, and
# the blueprint persona, which is a prompt for generated agents and is never selected directly.
_NOT_SPECIALISTS = {"orchestrator", "blueprint_agent"}


def _specialists() -> list[str]:
    return sorted(s.id for s in build_default_agent_registry() if s.id not in _NOT_SPECIALISTS)


@pytest.fixture(scope="module")
def cases() -> list[AgentCase]:
    return load_agent_cases(_SUITE)


async def _consent(container) -> None:
    await container.engineer_consent.accept(
        UserId("eval-user"), ENGINEER_CONSENT_NOTICE_VERSION,
        at=datetime(2026, 11, 30, tzinfo=timezone.utc),
    )


class TestTheSuite:
    def test_there_are_eight_specialists_to_cover(self) -> None:
        assert _specialists() == [
            "analyst", "coding_agent", "decision_agent", "engineer", "finance_advisor",
            "health_companion", "research_agent", "task_planner",
        ]

    @pytest.mark.parametrize("agent", _specialists())
    def test_every_specialist_has_at_least_three_cases(self, cases, agent) -> None:
        # Fallback cases (the persona is requested but another answers) do not count as coverage.
        real = [c for c in cases if c.agent == agent and c.wanted_agent == agent]
        assert len(real) >= 3, f"{agent} has {len(real)} cases that expect it to answer"

    def test_every_persona_case_names_its_agent(self, cases) -> None:
        raw = [json.loads(line) for line in _SUITE.read_text(encoding="utf-8").splitlines() if line]
        missing = [c["id"] for c in raw if "persona" in c.get("tags", ()) and not c.get("agent")]
        assert not missing, f"persona cases with no agent field: {missing}"

    def test_the_engineer_cases_carry_the_capability_that_makes_them_runnable(self, cases) -> None:
        engineer = [c for c in cases if c.agent == "engineer" and c.wanted_agent == "engineer"]
        assert engineer and all("engineer_agent" in c.capabilities for c in engineer)

    def test_the_suite_includes_fallback_cases(self, cases) -> None:
        fallbacks = [c for c in cases if c.wanted_agent == "orchestrator" and c.agent]
        assert {c.agent for c in fallbacks} >= {"engineer", "no_such_persona"}

    def test_case_ids_are_unique(self, cases) -> None:
        ids = [c.id for c in cases]
        assert len(ids) == len(set(ids))

    def test_an_expected_agent_without_an_agent_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            AgentCase(id="x", query="q", expected_agent="engineer")


class TestTheGate:
    async def test_the_suite_passes_through_the_stream_and_resolves_every_agent(self, container, cases) -> None:
        await container.startup()
        await _consent(container)
        result = await AgentEvaluator(
            container.kernel, transport="stream", suite_name="persona_tasks"
        ).run(cases)
        assert result.suite == "persona_tasks"
        failures = [(r.case_id, r.detail) for r in result.failures()]
        assert not failures, failures
        assert result.agent_resolution_rate == 1.0
        resolved = {r.case_id: r.resolved_agent for r in result.results}
        assert resolved["persona_finance_advisor_01"] == "finance_advisor"
        assert resolved["persona_engineer_01"] == "engineer"
        assert resolved["persona_engineer_04"] == "orchestrator"  # the fallback is what is asserted

    async def test_the_gate_runs_on_the_stream_not_on_run(self, container, cases, monkeypatch) -> None:
        await container.startup()
        await _consent(container)

        async def forbidden(*_a, **_kw):
            raise AssertionError("the persona gate must not drive kernel.run")

        monkeypatch.setattr(container.kernel, "run", forbidden)
        result = await AgentEvaluator(container.kernel, transport="stream").run(cases[:6])
        assert result.pass_rate == 1.0

    async def test_the_committed_baseline_holds(self, container, cases) -> None:
        await container.startup()
        await _consent(container)
        result = await AgentEvaluator(
            container.kernel, transport="stream", suite_name="persona_tasks"
        ).run(cases)
        baseline = RegressionGate.load_baseline(
            (_SUITE_DIR / "persona_tasks_baseline.json").read_text(encoding="utf-8")
        )
        assert "agent_resolution_rate" in baseline
        ok, failures = RegressionGate(
            tolerances={"agent_resolution_rate": 0.0, "pass_rate": 0.02}
        ).check(result, baseline)
        assert ok, failures

    def test_the_gate_is_registered_with_no_tolerance_on_routing(self) -> None:
        from evaluation.gate import GATES

        spec = next(g for g in GATES if g.name == "persona_tasks")
        assert spec.baseline_file == "persona_tasks_baseline.json"
        assert spec.tolerances["agent_resolution_rate"] == 0.0


class TestTheResolvedAgentIsWhatIsAsserted:
    """A case that wants the specialist must fail when the orchestrator answers instead."""

    async def test_a_specialist_the_caller_cannot_use_fails_the_case(self, container) -> None:
        await container.startup()
        case = AgentCase(id="no-cap", query="Run the tests in my repository", agent="engineer",
                         expected_substrings=("Run the tests",))  # expects the Engineer, no capability
        for transport in ("run", "stream"):
            result = await AgentEvaluator(container.kernel, transport=transport).run([case])
            (r,) = result.results
            assert r.resolved_agent == "orchestrator"
            assert r.task_completed, "the answer itself was fine; only the persona was wrong"
            assert not r.success and not r.agent_ok
            assert "orchestrator" in r.detail and "engineer" in r.detail
            assert result.agent_resolution_rate == 0.0

    async def test_the_same_case_passes_once_the_fallback_is_what_it_expects(self, container) -> None:
        await container.startup()
        case = AgentCase(id="fallback", query="Run the tests in my repository", agent="engineer",
                         expected_agent="orchestrator", expected_substrings=("Run the tests",))
        result = await AgentEvaluator(container.kernel, transport="stream").run([case])
        assert result.results[0].success and result.agent_resolution_rate == 1.0

    async def test_a_suite_without_agents_reports_the_metrics_it_always_did(self, container) -> None:
        await container.startup()
        result = await AgentEvaluator(container.kernel).run(
            [AgentCase(id="plain", query="What is the capital of France?",
                       expected_substrings=("capital of France",))]
        )
        assert "agent_resolution_rate" not in result.metrics()
        assert result.agent_resolution_rate is None
