"""KAN-228: restore a backup into a clean database and decrypt with only the escrowed keys.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN and the
PostgreSQL client tools (``pg_dump``, ``pg_restore``) are installed. The drill itself is
``scripts/key_escrow_drill.py``; this runs it and requires every check to pass.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


async def test_a_restored_backup_decrypts_with_only_the_escrowed_keys(tmp_path, capsys) -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    if not (shutil.which("pg_dump") and shutil.which("pg_restore")):
        pytest.skip("pg_dump / pg_restore are not installed")
    import key_escrow_drill

    status = await key_escrow_drill.drill(_URL, None, tmp_path / "report.md")

    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert status == 0, report
    assert "clean room decrypts the memory" in report and "FAIL" not in report
