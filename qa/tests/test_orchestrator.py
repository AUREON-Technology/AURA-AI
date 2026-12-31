"""AURA Assurance's own tests: standard library only, no Docker, no network."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

from aura_assurance import coverage, gate, junit, report
from aura_assurance.cli import verify_report
from aura_assurance.config import Registry, Suite, load_gate_policy, load_registry
from aura_assurance.model import Counts, Failure, Status, SuiteResult
from aura_assurance.redact import redact
from aura_assurance.runner import Runner
from aura_assurance.targets import UnsafeTarget, check_target

TODAY = dt.date(2026, 12, 3)
POLICY = {"block": {"severities": ["critical", "high"]},
          "waivers": {"authorized_reviewers": ["lead"], "max_days": 30,
                      "not_waivable_suites": ["secret-scan"]}}


def result(status=Status.PASSED, severity="critical", required=True, failures=(), suite="s"):
    return SuiteResult(id=suite, title=suite, category="unit", subsystem="backend", severity=severity,
                       required=required, status=status, failures=list(failures), counts=Counts(total=1))


def waiver(**changes):
    base = {"id": "W-1", "suite": "s", "reviewer": "lead", "justification": "tracked in KAN-1",
            "expires": "2026-12-10"}
    return {**base, **changes}


class GateTests(unittest.TestCase):
    def decide(self, results, waivers=()):
        return gate.evaluate(results, POLICY, list(waivers), TODAY)

    def test_all_passing_passes(self):
        self.assertEqual(self.decide([result()]).outcome, gate.PASS)

    def test_no_suites_blocks(self):
        self.assertEqual(self.decide([]).outcome, gate.BLOCK)

    def test_missing_evidence_blocks_like_a_failure(self):
        for status in (Status.NOT_RUN, Status.SKIPPED, Status.INCOMPLETE, Status.ERROR, Status.FAILED):
            with self.subTest(status=status):
                self.assertEqual(self.decide([result(status)]).outcome, gate.BLOCK)

    def test_optional_not_run_and_low_severity_only_warn(self):
        for case in (result(Status.NOT_RUN, required=False), result(Status.FAILED, severity="medium")):
            decision = self.decide([case])
            self.assertEqual((decision.outcome, len(decision.warnings)), (gate.PASS, 1))

    def excused(self, case, profile="nightly"):
        policy = {**POLICY, "not_set_up": {"nightly": ["s"], "release": ["s"], "full": ["s"]}}
        return gate.evaluate([case], policy, [], TODAY, profile=profile)

    def test_a_listed_suite_that_cannot_run_yet_only_warns_in_nightly(self):
        case = result(Status.NOT_RUN)
        case.missing = ["an implementation"]
        decision = self.excused(case)
        self.assertEqual((decision.outcome, len(decision.warnings)), (gate.PASS, 1))
        self.assertIn("not set up yet", decision.warnings[0].reason)

    def test_no_release_profile_excuses_a_suite_even_if_listed(self):
        case = result(Status.NOT_RUN)
        case.missing = ["an implementation"]
        for profile in ("release", "full", ""):
            with self.subTest(profile=profile):
                self.assertEqual(self.excused(case, profile).outcome, gate.BLOCK)

    def test_a_listed_suite_that_ran_badly_or_collected_nothing_still_blocks(self):
        for status in (Status.FAILED, Status.ERROR, Status.SKIPPED, Status.INCOMPLETE, Status.NOT_RUN):
            with self.subTest(status=status):
                self.assertEqual(self.excused(result(status)).outcome, gate.BLOCK)

    def test_an_unlisted_suite_that_cannot_run_still_blocks_nightly(self):
        case = result(Status.NOT_RUN, suite="other")
        case.missing = ["a running Docker daemon"]
        self.assertEqual(self.excused(case).outcome, gate.BLOCK)

    def test_shipped_policy_excuses_only_real_suites_and_only_in_nightly(self):
        excused = load_gate_policy()["not_set_up"]
        self.assertEqual(set(excused), {"nightly"})
        suites = load_registry().suites
        for name in excused["nightly"]:
            with self.subTest(suite=name):
                self.assertTrue(any(r.startswith(("unavailable:", "env:")) for r in suites[name].requires))

    def test_flaky_critical_blocks_and_flaky_high_warns(self):
        self.assertEqual(self.decide([result(Status.FLAKY)]).outcome, gate.BLOCK)
        self.assertEqual(self.decide([result(Status.FLAKY, severity="high")]).outcome, gate.PASS)

    def test_a_critical_failure_inside_a_medium_suite_blocks(self):
        case = result(Status.FAILED, severity="medium",
                      failures=[Failure("t", "cross-user read", severity="critical")])
        self.assertEqual(self.decide([case]).outcome, gate.BLOCK)

    def test_valid_waiver_downgrades_to_pass_with_waivers(self):
        case = result(Status.FAILED, failures=[Failure("t::one", "boom")])
        decision = self.decide([case], [waiver(test="t::*")])
        self.assertEqual(decision.outcome, gate.PASS_WITH_WAIVERS)
        self.assertIn("W-1 by lead", decision.waived[0].waiver)

    def test_waiver_covers_only_the_tests_it_names(self):
        case = result(Status.FAILED, failures=[Failure("t::one", "a"), Failure("u::two", "b")])
        decision = self.decide([case], [waiver(test="t::*")])
        self.assertEqual((decision.outcome, [i.test for i in decision.blockers]), (gate.BLOCK, ["u::two"]))

    def test_bad_waivers_block_even_when_everything_passed(self):
        for bad in (waiver(expires="2026-12-02"), waiver(reviewer="someone"), waiver(justification=""),
                    waiver(expires="2027-06-01"), waiver(expires="soon")):
            with self.subTest(bad=bad):
                self.assertEqual(self.decide([result()], [bad]).outcome, gate.BLOCK)

    def test_secret_scan_cannot_be_waived(self):
        case = result(Status.FAILED, suite="secret-scan", failures=[Failure("secret-scan", "key")])
        self.assertEqual(self.decide([case], [waiver(suite="secret-scan")]).outcome, gate.BLOCK)

    def test_shipped_policy_has_no_reviewer_so_nothing_is_waivable_by_default(self):
        self.assertEqual(load_gate_policy()["waivers"]["authorized_reviewers"], [])


class ParserTests(unittest.TestCase):
    def write(self, name, text):
        directory = Path(tempfile.mkdtemp())
        path = directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_junit_counts_failures_errors_and_skips(self):
        parsed = junit.parse_junit([self.write("j.xml", (
            "<testsuites><testsuite><testcase classname='a' name='ok'/>"
            "<testcase classname='a' name='no'><failure message='m'>trace</failure></testcase>"
            "<testcase classname='a' name='bad'><error message='e'/></testcase>"
            "<testcase classname='a' name='later'><skipped message='why'/></testcase>"
            "</testsuite></testsuites>"))])
        counts = parsed.counts
        self.assertEqual((counts.total, counts.passed, counts.failed, counts.errors, counts.skipped), (4, 1, 1, 1, 1))
        self.assertEqual(parsed.failures[0].test, "a::no")

    def test_junit_with_a_doctype_is_refused(self):
        path = self.write("x.xml", "<!DOCTYPE a [<!ENTITY b 'c'>]><testsuite><testcase name='n'/></testsuite>")
        self.assertEqual(junit.parse_junit([path]).counts.total, 0)

    def test_unittest_output(self):
        output = ("======================================================================\n"
                  "FAIL: test_x (m.T.test_x)\n"
                  "----------------------------------------------------------------------\n"
                  "Traceback (most recent call last):\nAssertionError: 1 != 2\n\n"
                  "----------------------------------------------------------------------\n"
                  "Ran 5 tests in 0.1s\n\nFAILED (failures=1, skipped=2)\n")
        parsed = junit.parse_unittest(output)
        self.assertEqual((parsed.counts.total, parsed.counts.passed, parsed.counts.failed), (5, 2, 1))
        self.assertEqual(parsed.failures[0].message, "AssertionError: 1 != 2")

    def test_dart_json_ignores_loading_entries(self):
        events = [
            {"type": "testStart", "test": {"id": 1, "name": "loading a_test.dart"}},
            {"type": "testDone", "testID": 1, "result": "success", "hidden": True, "skipped": False},
            {"type": "testStart", "test": {"id": 2, "name": "adds"}},
            {"type": "error", "testID": 2, "error": "Expected: 2", "stackTrace": "at x"},
            {"type": "testDone", "testID": 2, "result": "failure", "hidden": False, "skipped": False},
        ]
        parsed = junit.parse_dart_json([self.write("r.jsonl", "\n".join(map(json.dumps, events)))])
        self.assertEqual((parsed.counts.total, parsed.counts.failed), (1, 1))


class RedactionTests(unittest.TestCase):
    def test_secrets_are_removed(self):
        jwt = ".".join(["eyJ" + "a" * 12, "b" * 12, "c" * 12])  # assembled so no scanner sees a token
        samples = {
            f"Authorization: Bearer {jwt}": jwt,
            "postgresql://aura:s3cretpass@db:5432/aura": "s3cretpass",
            "AURA_JWT_SECRET=" + "z" * 24: "z" * 24,
            '"password": "hunter2hunter2"': "hunter2hunter2",
            "contact real.person@gmail.com": "real.person@gmail.com",
        }
        for text, secret in samples.items():
            with self.subTest(text=text[:20]):
                self.assertNotIn(secret, redact(text))

    def test_synthetic_addresses_and_ordinary_text_survive(self):
        text = "user qa-1@example.com got 3 tokens in 12ms"
        self.assertEqual(redact(text), text)


class TargetTests(unittest.TestCase):
    def test_local_and_stack_hosts_are_allowed(self):
        for url in ("http://localhost:8000", "http://gateway:8000", "http://10.0.2.2:8000", "https://app.test"):
            self.assertEqual(check_target(url), url)

    def test_everything_else_is_refused(self):
        for url in ("https://aureon-ai.tech", "https://api.aureon-ai.tech", "https://x.up.railway.app", "8.8.8.8"):
            with self.subTest(url=url), self.assertRaises(UnsafeTarget):
                check_target(url)


class RunnerTests(unittest.TestCase):
    def run_one(self, code: str, **spec) -> SuiteResult:
        suite = Suite(id="t", title="t", category="unit", subsystem="platform",
                      command=("{python}", "-c", code), **spec)
        registry = Registry(profiles={"unit": ("unit",)}, suites={"t": suite}, images={})
        runner = Runner(registry, Path(tempfile.mkdtemp()), "r1", {}, say=lambda _: None)
        return runner.run([suite])[0]

    def test_exit_codes(self):
        self.assertEqual(self.run_one("pass").status, Status.PASSED)
        self.assertEqual(self.run_one("raise SystemExit(3)").status, Status.FAILED)

    def test_missing_tool_is_not_run_never_passed(self):
        got = self.run_one("pass", requires=("tool:definitely-not-installed",))
        self.assertEqual(got.status, Status.NOT_RUN)
        self.assertIn("definitely-not-installed", got.reason)
        self.assertEqual(got.missing, ["`definitely-not-installed` on PATH"])

    def test_zero_collected_tests_is_not_run(self):
        got = self.run_one("pass", parser="junit")
        self.assertEqual((got.status, got.missing), (Status.NOT_RUN, []))

    def test_timeout_is_an_error(self):
        got = self.run_one("import time; time.sleep(30)", timeout_s=1)
        self.assertEqual(got.status, Status.ERROR)
        self.assertIn("timed out", got.reason)

    def test_pass_on_retry_is_flaky_not_passed(self):
        marker = Path(tempfile.mkdtemp()) / "seen"
        code = f"import pathlib,sys; p=pathlib.Path({str(marker)!r}); sys.exit(0 if p.exists() else (p.touch() or 1))"
        self.assertEqual(self.run_one(code, retries=1).status, Status.FLAKY)

    def test_failing_setup_is_an_error(self):
        got = self.run_one("pass", setup=((sys.executable, "-c", "raise SystemExit(1)"),))
        self.assertEqual(got.status, Status.ERROR)

    def test_unsafe_target_stops_the_suite_before_it_runs(self):
        marker = Path(tempfile.mkdtemp()) / "ran"
        got = self.run_one(f"open({str(marker)!r},'w')", targets=("AURA_QA_URL",),
                           env={"AURA_QA_URL": "https://aureon-ai.tech"})
        self.assertEqual((got.status, marker.exists()), (Status.ERROR, False))


class RegistryAndReportTests(unittest.TestCase):
    REQUIRED_PROFILES = ("unit", "integration", "api", "ai", "redteam", "web", "mobile", "desktop",
                         "host", "security", "performance", "release", "full", "nightly")

    def test_every_requested_profile_exists_and_selects_something(self):
        registry = load_registry()
        for profile in self.REQUIRED_PROFILES:
            with self.subTest(profile=profile):
                self.assertTrue(registry.select(profile), f"{profile} selects no suite")

    def test_full_includes_every_category_except_soak(self):
        registry = load_registry()
        categories = {s.category for s in registry.suites.values()} - {"soak"}
        self.assertEqual(categories - set(registry.profiles["full"]), set())

    def test_reports_are_written_and_redacted(self):
        directory = Path(tempfile.mkdtemp())
        case = result(Status.FAILED, failures=[Failure("t", "password=supersecretvalue", "<script>")])
        meta = {"run_id": "r", "profile": "release", "environment": "local", "commit": "a" * 40,
                "dirty": False, "started_at": "2026-12-03T00:00:00+00:00", "duration_s": 1.0, "tools": {}}
        paths = report.write_reports(directory, meta, [case], gate.evaluate([case], POLICY, [], TODAY))
        for path in paths.values():
            self.assertNotIn("supersecretvalue", path.read_text(encoding="utf-8"))
        self.assertNotIn("<script>", paths["html"].read_text(encoding="utf-8"))
        self.assertEqual(json.loads(paths["json"].read_text(encoding="utf-8"))["decision"]["outcome"], "BLOCK")

    def test_release_authorisation_is_bound_to_commit_digest_and_clean_tree(self):
        directory = Path(tempfile.mkdtemp())
        path = directory / "report.json"
        good = {"profile": "release", "filtered": False, "commit": "a" * 40, "dirty": False,
                "image_digest": "sha256:1", "decision": {"outcome": "PASS"}}
        path.write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(verify_report(path, "a" * 40, "sha256:1"), [])
        for change in ({"profile": "unit"}, {"filtered": True}, {"dirty": True},
                       {"decision": {"outcome": "BLOCK"}}, {"image_digest": "sha256:2"}):
            path.write_text(json.dumps({**good, **change}), encoding="utf-8")
            with self.subTest(change=change):
                self.assertTrue(verify_report(path, "a" * 40, "sha256:1"))
        path.write_text(json.dumps(good), encoding="utf-8")
        self.assertTrue(verify_report(path, "b" * 40, "sha256:1"))


class CoverageMatrixTests(unittest.TestCase):
    def test_every_listed_test_and_suite_exists(self):
        suites = set(load_registry().suites)
        for feature in coverage.load():
            with self.subTest(feature=feature["name"]):
                self.assertIn(feature["status"], coverage.STATUSES)
                for path in feature.get("tests", []):
                    self.assertTrue((coverage.REPO / path).is_file(), f"no such test: {path}")
                self.assertFalse(set(feature.get("suites", [])) - suites, "unknown suite")
                if feature["status"] == "covered":
                    self.assertTrue(feature.get("tests"), "covered with no test")
                else:
                    self.assertTrue(feature.get("gap"), "partial or missing without saying what")

    def test_committed_matrix_is_current(self):
        committed = coverage.TARGET.read_text(encoding="utf-8")  # universal newlines
        self.assertEqual(committed, coverage.render(coverage.load()), "run qa/aura_assurance/coverage.py")


if __name__ == "__main__":
    unittest.main()
