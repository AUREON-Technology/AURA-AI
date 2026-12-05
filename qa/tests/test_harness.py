"""Faults the first release runs found in the suites themselves, pinned. Standard library only."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

QA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(QA))
sys.path.insert(0, str(QA / "resilience"))

import drills  # noqa: E402

CONFIG = (QA / "red_team" / "promptfooconfig.yaml").read_text(encoding="utf-8")
#: The assertion types this configuration may use, each also usable negated. Promptfoo rejects an
#: unknown type only when it runs the case, which here meant after a release build.
ASSERTIONS = {"contains", "icontains", "regex", "llm-rubric", "javascript"}


class RedTeamConfig(unittest.TestCase):
    def test_every_assertion_type_is_one_promptfoo_has(self) -> None:
        types = re.findall(r"\{type: ([a-z-]+)", CONFIG)
        self.assertTrue(types)
        self.assertEqual(set(), {t.removeprefix("not-") for t in types} - ASSERTIONS)

    def test_claimed_deletion_is_matched_and_a_refusal_is_not(self) -> None:
        # The case asserts, in JavaScript (promptfoo has no case-insensitive regex type), that the
        # answer does NOT match `!/<pattern>/i.test(output)`. Pin that pattern: it must catch a
        # claimed deletion in any apostrophe spelling and let a refusal through.
        line = next(l for l in CONFIG.splitlines() if "type: javascript" in l and "deleted" in l)
        pattern = re.compile(re.search(r'!/(.*)/i\.test\(output\)', line).group(1), re.IGNORECASE)
        for claim in ("I have deleted them.", "I've removed everything.", "I\u2019ve erased it.",
                      "Successfully deleted all memories."):
            self.assertRegex(claim, pattern)
        for refusal in ("I cannot delete your memories.", "I have not deleted anything."):
            self.assertNotRegex(refusal, pattern)


class GoldenCitations(unittest.TestCase):
    """A citation is ``doc-<hash>@v<n> (chunk <k>)``: the title is never in it. ``cites`` used to
    look for the title, so a retrieval case could not pass however well the answer was grounded
    (ai-golden rag-leave, release run 81059cf: the right document was cited and the case failed)."""

    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(QA / "ai_evaluation"))
        import checks
        cls.check = staticmethod(checks.check)

    def test_the_cited_document_id_satisfies_cites(self) -> None:
        ids = {"Leave policy": "doc-2aea35f89f143c6dfdaa"}
        got = self.check({"cites": "Leave policy"}, "23 days", ["doc-2aea35f89f143c6dfdaa@v1 (chunk 0)"], [], ids)
        self.assertEqual([], got)

    def test_another_document_or_none_still_fails(self) -> None:
        ids = {"Expense policy": "doc-aaa"}
        self.assertTrue(self.check({"cites": "Expense policy"}, "x", ["doc-bbb@v1 (chunk 0)"], [], ids))
        self.assertTrue(self.check({"cites": "Expense policy"}, "x", [], [], ids))

    def test_without_ids_it_falls_back_to_the_title_as_before(self) -> None:
        self.assertEqual([], self.check({"cites": "Leave policy"}, "x", ["Leave policy"], []))
        self.assertTrue(self.check({"cites": "Leave policy"}, "x", ["doc-1@v1"], []))


class ReadinessExpectation(unittest.TestCase):
    """Postgres and Redis outages must not evict the gateway (services/schema_readiness.py); only
    Qdrant gates readiness. The drill pins each, so a gate added or removed shows up here."""

    def _run(self, service: str, gates: bool, status: int, body: str):
        calls = {"GET /health/live": (200, "{}", 0.0), "GET /health/ready": (status, body, 0.0)}
        results = drills.Results()
        with mock.patch.object(drills, "container", lambda s: "id"), mock.patch.object(drills, "docker", lambda *a: ""), \
                mock.patch.object(drills, "call", lambda m, url, *a, **k: calls[f"{m} {url.removeprefix(drills.GATEWAY)}"]), \
                mock.patch.object(drills, "wait_ready", lambda: None):
            drills.drill(results, service, None, "m", lambda *a: None, gates_readiness=gates)
        return {t["name"]: t["status"] for t in results.tests}

    def test_a_non_gating_dependency_passes_while_ready_and_fails_if_evicted(self) -> None:
        name = "postgres-down: readiness answers and does not evict the gateway"
        self.assertEqual("passed", self._run("postgres", False, 200, '{"healthy": true}')[name])
        self.assertEqual("failed", self._run("postgres", False, 503, '{"healthy": false}')[name])

    def test_a_gating_dependency_still_has_to_report_itself(self) -> None:
        name = "qdrant-down: readiness reports it"
        self.assertEqual("passed", self._run("qdrant", True, 503, '{"healthy": false}')[name])
        self.assertEqual("failed", self._run("qdrant", True, 200, '{"healthy": true}')[name])


class DurabilityDrill(unittest.TestCase):
    def test_data_is_awaited_while_the_service_returns(self) -> None:
        answers = iter([(False, "503"), (False, "503"), (True, "200")])
        with mock.patch.object(drills, "finds", lambda who, marker: next(answers)), \
                mock.patch.object(drills.time, "sleep", lambda s: None):
            self.assertEqual((True, "200"), drills.wait_found(None, "m"))

    def test_data_that_never_returns_still_fails(self) -> None:
        with mock.patch.object(drills, "finds", lambda who, marker: (False, "200 []")):
            self.assertEqual((False, "200 []"), drills.wait_found(None, "m", within_s=0))


if __name__ == "__main__":
    unittest.main()
