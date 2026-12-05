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
