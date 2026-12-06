"""scripts/adr032_migration_report.py: dry runs gate the writing pass; the report records both (KAN-81)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "adr032_migration_report.py"
_SPEC = importlib.util.spec_from_file_location("adr032_migration_report", SCRIPT)
mod = importlib.util.module_from_spec(_SPEC)
sys.modules["adr032_migration_report"] = mod
_SPEC.loader.exec_module(mod)


def _fake(tmp_path, monkeypatch, behaviour: dict[str, tuple[int, int]]):
    """Replace the three scripts with stubs: name -> (dry-run exit, apply exit)."""
    for name, (dry, real) in behaviour.items():
        (tmp_path / name).write_text(
            "import sys\n"
            f"code = {dry} if '--dry-run' in sys.argv else {real}\n"
            "print('mode', 'dry' if '--dry-run' in sys.argv else 'apply', 'rows 3')\n"
            "sys.exit(code)\n"
        )
    monkeypatch.setattr(mod, "HERE", tmp_path)


OK = {"reencrypt_fields.py": (0, 0), "move_personal_os_records.py": (0, 0), "rebuild_index.py": (0, 0)}


def test_without_apply_only_dry_runs_happen(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch, OK)
    result = mod.run_all(apply=False)
    assert [r.phase for r in result.runs] == ["dry-run"] * 3
    assert result.stopped_at is None
    assert "DRY RUN ONLY" in mod.render(result, apply=False, when="t")


def test_apply_runs_every_step_after_clean_dry_runs(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch, OK)
    result = mod.run_all(apply=True)
    assert [r.phase for r in result.runs] == ["dry-run"] * 3 + ["apply"] * 3
    report = mod.render(result, apply=True, when="t")
    assert "APPLIED" in report and "Sign-off (operator)" in report and "mode apply rows 3" in report


def test_a_failing_dry_run_blocks_every_write(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch, {**OK, "move_personal_os_records.py": (1, 0)})
    result = mod.run_all(apply=True)
    assert all(r.phase == "dry-run" for r in result.runs), "nothing was written"
    assert len(result.runs) == 2 and result.stopped_at.startswith("dry run of")
    assert "FAILED" in mod.render(result, apply=True, when="t")


def test_a_failing_apply_stops_the_later_steps(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch, {**OK, "reencrypt_fields.py": (0, 1)})
    result = mod.run_all(apply=True)
    applied = [r for r in result.runs if r.phase == "apply"]
    assert len(applied) == 1 and result.stopped_at.startswith("apply of")


def test_main_exit_codes_and_out_file(tmp_path, monkeypatch, capsys):
    _fake(tmp_path, monkeypatch, {**OK, "rebuild_index.py": (2, 0)})
    out = tmp_path / "r.md"
    assert mod.main(["--out", str(out)]) == 1
    assert "FAILED" in out.read_text()
    _fake(tmp_path, monkeypatch, OK)
    assert mod.main([]) == 0
