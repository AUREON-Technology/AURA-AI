"""Settings for server-run turns (ADR-072 WP-02): off by default, bounded, coherent."""

from __future__ import annotations

import pytest

from aura_core.config.settings import AuraSettings, ServerRunTurnSettings
from aura_core.domain.errors import ConfigurationError


def test_defaults_are_off_and_bounded():
    s = ServerRunTurnSettings()
    assert s.enabled is False
    assert s.log_ttl_s == 172_800 and s.max_frames == 5000 and s.max_run_s == 1800
    assert s.heartbeat_s == 10 and s.stale_after_s == 60 and s.follow_max_wait_s == 25
    assert AuraSettings().server_run_turns.enabled is False


def test_env_enables(monkeypatch):
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_MAX_FRAMES", "200")
    s = ServerRunTurnSettings.from_env()
    assert s.enabled is True and s.max_frames == 200


def test_env_out_of_bounds_is_refused(monkeypatch):
    monkeypatch.setenv("AURA_SERVER_RUN_TURNS_FOLLOW_MAX_WAIT_S", "600")
    with pytest.raises(ConfigurationError):
        ServerRunTurnSettings.from_env()


def test_stale_after_must_be_three_heartbeats():
    with pytest.raises(ConfigurationError):
        ServerRunTurnSettings(heartbeat_s=10, stale_after_s=29)
    ServerRunTurnSettings(heartbeat_s=10, stale_after_s=30)
