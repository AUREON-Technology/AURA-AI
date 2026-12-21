"""The latency baseline refuses a run that is not a latency (KAN-140).

``scripts/latency_baseline.py`` sits on the load-test harness. What it adds is judgement: a run that
saw a revision change, a refusal (``plan_limit`` is a fast 4xx, not a latency), or "planned" turns that
planned nothing must not be recorded as a baseline. These tests pin that on the pure functions; the
whole path is exercised by running it with ``--in-process``.
"""

from __future__ import annotations

from scripts.latency_baseline import problems, render, revision_of


def _scenario(name: str, *, requests: int = 10, ok: int = 10, errors: dict | None = None, details=()):
    return {name: {
        "requests": requests, "ok_iterations": ok,
        "ttft_ms": {"p50": 120.0, "p95": 300.0}, "e2e_ms": {"p50": 900.0, "p95": 2000.0, "max": 2500.0},
        "errors": errors or {"4xx": 0, "5xx": 0, "timeout": 0}, "top_error_details": list(details),
    }}


def _result(by_scenario: dict, counters: dict | None = None) -> dict:
    return {"runs": [{"steps": [{"by_scenario": by_scenario, "counters": counters or {}}]}]}


CLEAN = _result({**_scenario("chat"), **_scenario("agent")})


class TestRevision:
    def test_reads_the_sha_the_target_reports(self) -> None:
        assert revision_of({"release": {"git_sha": "c43d4eb75b59"}}) == "c43d4eb75b59"

    def test_a_target_that_does_not_identify_itself_has_none(self) -> None:
        assert revision_of({}) is None
        assert revision_of({"release": {"identified": False}}) is None
        assert revision_of("not a mapping") is None  # type: ignore[arg-type]


class TestWhatMakesARunInvalid:
    def test_a_clean_run_on_one_revision_is_valid(self) -> None:
        assert problems(CLEAN, "abc", "abc", check_revision=True) == []

    def test_a_revision_change_mid_run_is_invalid(self) -> None:
        found = problems(CLEAN, "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb", check_revision=True)
        assert len(found) == 1 and "changed during the run" in found[0]

    def test_a_target_that_never_reported_a_revision_is_invalid(self) -> None:
        assert problems(CLEAN, None, None, check_revision=True)

    def test_the_revision_is_not_required_in_process(self) -> None:
        assert problems(CLEAN, None, None, check_revision=False) == []

    def test_a_plan_limit_refusal_is_invalid_not_a_fast_latency(self) -> None:
        refused = _result({**_scenario("chat", ok=6, errors={"4xx": 4}, details=[("chat_stream: 4xx (plan_limit)", 4)]),
                           **_scenario("agent")})
        found = problems(refused, "abc", "abc", check_revision=True)
        assert len(found) == 1 and "plan_limit" in found[0] and "4 turn(s)" in found[0]

    def test_planned_turns_that_planned_nothing_are_invalid(self) -> None:
        unplanned = _result({**_scenario("chat"), **_scenario("agent")}, counters={"agent.turns_without_steps": 3})
        found = problems(unplanned, "abc", "abc", check_revision=True)
        assert len(found) == 1 and "ran no planning steps" in found[0]


class TestTheReport:
    def test_a_valid_run_names_its_revision_and_both_turn_kinds(self) -> None:
        text = render(CLEAN, revision="c43d4eb75b59", target="https://api.example.test", issues=[])
        assert "Revision: c43d4eb75b59" in text and "Run: VALID" in text
        assert "unplanned" in text and "planned (`agent`" in text
        assert "| 10 | 120 | 300 | 900 | 2,000 | 2,500 |" in text

    def test_an_invalid_run_says_so_and_lists_why(self) -> None:
        text = render(CLEAN, revision=None, target="t", issues=["the revision changed"])
        assert "INVALID" in text and "* the revision changed" in text and "Revision: not reported" in text
