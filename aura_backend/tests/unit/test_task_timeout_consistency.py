"""The queue's task timeout stays above the Engineer loop's own deadline.

A task is cut off by ``AURA_AGENT_TASKS_TIMEOUT_S``; the Engineer loop stops itself at
``AURA_REASONING_ENGINEER_LOOP_DEADLINE_S``. With the old 900 s / 960 s pair the queue always
won, so the loop never stopped on its own. Compose and settings must agree on the default.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from aura_core.config import load_settings

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
MESSAGE = "AURA_AGENT_TASKS_TIMEOUT_S"


def _warnings(caplog):
    return [r for r in caplog.records if MESSAGE in r.getMessage()]


def test_default_task_timeout_clears_the_engineer_loop_deadline():
    s = load_settings(refresh=True, validate=False)
    assert s.agent_tasks.task_timeout_s >= s.reasoning.engineer_loop_deadline_s + 60


def test_compose_defaults_match_settings():
    expected = int(load_settings(refresh=True, validate=False).agent_tasks.task_timeout_s)
    for name in ("docker-compose.prod.yml", "docker-compose.dev.yml"):
        text = (DEPLOY / name).read_text(encoding="utf-8")
        found = re.findall(r"AURA_AGENT_TASKS_TIMEOUT_S: \$\{AURA_AGENT_TASKS_TIMEOUT_S:-(\d+)\}", text)
        assert found == [str(expected)], name


def test_validate_warns_when_the_timeout_is_below_the_loop(monkeypatch, caplog):
    monkeypatch.setenv("AURA_AGENT_TASKS_TIMEOUT_S", "900")
    with caplog.at_level(logging.WARNING, logger="aura_core.config"):
        load_settings(refresh=True, validate=True)
    assert _warnings(caplog)


def test_validate_is_quiet_with_the_default(monkeypatch, caplog):
    monkeypatch.delenv("AURA_AGENT_TASKS_TIMEOUT_S", raising=False)
    with caplog.at_level(logging.WARNING, logger="aura_core.config"):
        load_settings(refresh=True, validate=True)
    assert not _warnings(caplog)
