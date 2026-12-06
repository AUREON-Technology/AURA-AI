"""deploy/scripts/restore_drill_report.py: restore-drill.sh's record line becomes the drill report (KAN-85)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "deploy" / "scripts" / "restore_drill_report.py"
_SPEC = importlib.util.spec_from_file_location("restore_drill_report", SCRIPT)
mod = importlib.util.module_from_spec(_SPEC)
sys.modules["restore_drill_report"] = mod
_SPEC.loader.exec_module(mod)

GOOD = "2026-12-06T10:00:00Z\taura-20261206\tage\t1048576\t3.2\t11.5\t20.1\t42\t1200\tOK\n"   # restore-drill.sh writes OK or FAIL


def test_a_passing_line_renders_a_passed_report_with_the_manual_checklist():
    report = mod.render(mod.parse(GOOD), operator="op", target="B2 copy, key A")
    assert "**PASSED** (1 of 1 drills)" in report
    assert "| 2026-12-06T10:00:00Z | aura-20261206 | age | 1048576 | 3.2 | 11.5 | 20.1 | 42 | 1200 | OK |" in report
    assert "Second drill with the other age key" in report and "B2 copy, key A" in report


def test_a_failed_or_empty_restore_is_never_reported_as_passed():
    for line in (GOOD.replace("OK", "FAIL"), GOOD.replace("\t42\t1200\t", "\t0\t0\t")):
        assert "**FAILED**" in mod.render(mod.parse(line), operator="", target="")


def test_malformed_input_is_rejected_with_the_line_number():
    for bad in ("only\tthree\tfields\n", GOOD.replace("1048576", "lots"), ""):
        try:
            mod.parse(bad)
        except ValueError as exc:
            assert str(exc)
        else:
            raise AssertionError("accepted bad input")


def test_main_exit_codes(tmp_path, capsys):
    good = tmp_path / "ok.tsv"
    good.write_text(GOOD)
    bad = tmp_path / "bad.tsv"
    bad.write_text(GOOD.replace("OK", "FAIL"))
    assert mod.main([str(good)]) == 0
    assert mod.main([str(bad)]) == 1
    assert mod.main([str(tmp_path / "missing.tsv")]) == 2
