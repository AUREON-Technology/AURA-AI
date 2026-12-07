"""scripts/check_data_volume.py: the Railway volume check (KAN-79). Runs on a temp directory."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_data_volume", Path(__file__).resolve().parents[2] / "scripts" / "check_data_volume.py"
)
cdv = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cdv)


def test_a_writable_directory_on_its_own_mount_passes(tmp_path):
    report = cdv.check_directory(tmp_path, min_free_mb=1, root_dev=-1)  # pretend / is another device
    assert report["ok"], report
    assert report["separate_mount"] is True
    assert not list(tmp_path.glob(".probe-*")), "the probe file is removed"


def test_a_directory_on_the_root_filesystem_is_not_a_volume(tmp_path):
    report = cdv.check_directory(tmp_path, min_free_mb=1, root_dev=tmp_path.stat().st_dev)
    assert not report["ok"]
    assert any("not a volume" in p for p in report["problems"])


def test_a_missing_directory_fails(tmp_path):
    report = cdv.check_directory(tmp_path / "nope", min_free_mb=1)
    assert not report["ok"] and report["problems"] == ["missing or not a directory"]


def test_too_little_free_space_fails(tmp_path):
    report = cdv.check_directory(tmp_path, min_free_mb=10**9, root_dev=-1)
    assert any("MB free" in p for p in report["problems"])


@pytest.mark.skipif(os.getuid() == 0, reason="root ignores directory permissions")
def test_a_root_owned_read_only_directory_explains_the_fix(tmp_path):
    tmp_path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        report = cdv.check_directory(tmp_path, min_free_mb=1, root_dev=-1)
    finally:
        tmp_path.chmod(stat.S_IRWXU)
    assert not report["ok"]
    assert any("RAILWAY_RUN_UID=0" in p for p in report["problems"])


def test_the_marker_is_only_proof_when_a_different_boot_wrote_it(tmp_path, monkeypatch):
    assert not cdv.expect_marker(tmp_path)["ok"], "no marker yet"
    monkeypatch.setattr(cdv, "_boot_identity", lambda: "boot-1")
    cdv.write_marker(tmp_path)
    assert not cdv.expect_marker(tmp_path)["ok"], "same start: nothing proven"
    monkeypatch.setattr(cdv, "_boot_identity", lambda: "boot-2")
    assert cdv.expect_marker(tmp_path)["ok"], "after a redeploy the marker survives"


def test_main_reports_json_and_exit_code(tmp_path, capsys, monkeypatch):
    real_check = cdv.check_directory
    monkeypatch.setattr(cdv, "check_directory", lambda d, **kw: real_check(d, root_dev=-1, **kw))
    assert cdv.main([str(tmp_path), "--min-free-mb", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert cdv.main([str(tmp_path / "gone")]) == 1
