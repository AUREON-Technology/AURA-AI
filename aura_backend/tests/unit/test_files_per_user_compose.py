"""AURA_TOOLS_FILES_PER_USER reaches the gateway in both compose files, off by default.

The setting existed in code (``config/settings.py``) but neither stack passed it, so on a compose
deployment it could not be switched on. Prod and dev stay at parity (CLAUDE.md, deploy section).
"""

from __future__ import annotations

from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
LINE = "AURA_TOOLS_FILES_PER_USER: ${AURA_TOOLS_FILES_PER_USER:-false}"


def test_both_stacks_pass_the_flag_off_by_default():
    for name in ("docker-compose.prod.yml", "docker-compose.dev.yml"):
        text = (DEPLOY / name).read_text(encoding="utf-8")
        assert text.count(LINE) == 1, name


def test_the_flag_sits_with_the_files_root_it_needs():
    for name in ("docker-compose.prod.yml", "docker-compose.dev.yml"):
        lines = (DEPLOY / name).read_text(encoding="utf-8").splitlines()
        root = next(i for i, l in enumerate(lines) if "AURA_TOOLS_FILES_ROOT:" in l)
        assert LINE in lines[root + 1], name


def test_env_example_documents_it():
    assert "AURA_TOOLS_FILES_PER_USER" in (DEPLOY / ".env.example").read_text(encoding="utf-8")
