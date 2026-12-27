"""The dependency audit accepts exactly what ``ACCEPTED`` names, and only while nothing fixes it."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "qa" / "security"))

import dependency_audit as audit  # noqa: E402

PIN = "pillow==13.0.0"
ACCEPTED = {PIN: {"CVE-1": "why"}}


def _report(*vulns: dict, version: str = "13.0.0") -> dict:
    return {"dependencies": [{"name": "pillow", "version": version, "vulns": list(vulns)}]}


def _vuln(vuln_id: str = "CVE-1", *, aliases: tuple[str, ...] = (), fixes: tuple[str, ...] = ()) -> dict:
    return {"id": vuln_id, "aliases": list(aliases), "fix_versions": list(fixes)}


def _failed(report: dict, accepted: dict = ACCEPTED) -> list[str]:
    return [t["name"] for t in audit.judge(report, accepted) if t["status"] != "passed"]


class TestAcceptedFindings(unittest.TestCase):
    def test_an_accepted_finding_with_no_fix_passes_by_id_or_alias(self) -> None:
        self.assertEqual(_failed(_report(_vuln())), [])
        self.assertEqual(_failed(_report(_vuln("GHSA-x", aliases=("CVE-1",)))), [])

    def test_it_fails_again_once_a_release_fixes_it(self) -> None:
        self.assertEqual(_failed(_report(_vuln(fixes=("13.0.1",)))), [PIN])

    def test_another_finding_on_the_same_package_still_fails(self) -> None:
        self.assertEqual(_failed(_report(_vuln(), _vuln("CVE-2"))), [PIN])

    def test_an_exception_does_not_follow_the_package_to_another_version(self) -> None:
        self.assertIn("pillow==14.0.0", _failed(_report(_vuln(), version="14.0.0")))

    def test_a_stale_exception_fails(self) -> None:
        self.assertEqual(_failed(_report()), [f"accepted CVE-1 on {PIN}"])

    def test_a_skipped_package_fails(self) -> None:
        report = {"dependencies": [{"name": "torch", "version": "2", "skip_reason": "not on PyPI"}]}
        self.assertEqual(_failed(report, {}), ["torch==2"])


class TestTheRealLists(unittest.TestCase):
    def test_every_accepted_pin_is_the_one_in_the_lock(self) -> None:
        pins = audit.python_pins((REPO / "aura_backend" / "requirements.lock").read_text(encoding="utf-8"))
        self.assertTrue(any(re.fullmatch(r"torch==[0-9.]+", pin) for pin in pins))
        self.assertEqual([pin for pin in audit.ACCEPTED if pin not in pins], [])

    def test_the_backend_never_uses_imagemath(self) -> None:
        """The reason pillow's CVE-2026-137940 is accepted."""
        users = [path.relative_to(REPO).as_posix() for path in (REPO / "aura_backend").rglob("*.py")
                 if ".venv" not in path.parts and "ImageMath" in path.read_text(encoding="utf-8", errors="ignore")]
        self.assertEqual(users, [])


if __name__ == "__main__":
    unittest.main()
