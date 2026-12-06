"""scripts/run_retention_now.py: the one-shot purge used to prove retention on Railway (KAN-83)."""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from aura_core.ports.runtime import AuditEvent

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_retention_now.py"
_SPEC = importlib.util.spec_from_file_location("run_retention_now", SCRIPT)
mod = importlib.util.module_from_spec(_SPEC)
sys.modules["run_retention_now"] = mod
_SPEC.loader.exec_module(mod)


async def test_it_purges_what_is_past_retention_and_reports_counts_only(container, monkeypatch, capsys) -> None:
    import tasks

    settings = container.settings
    container.settings = replace(settings, observability=replace(
        settings.observability, audit_retention_days=30, telemetry_retention_days=0))
    now = container.clock.now()
    await container.audit.record(AuditEvent(action="x", actor="secret-actor", outcome="ok", at=now - timedelta(days=40)))
    await container.audit.record(AuditEvent(action="x", actor="secret-actor", outcome="ok", at=now - timedelta(days=1)))

    async def cached():
        return container

    monkeypatch.setattr(tasks, "_ensure_worker_container", cached)
    report = await mod.run()

    assert report["audit_retention_days"] == 30
    assert report["retention"]["audit_purged"] == 1 and report["retention"]["telemetry_purged"] == 0
    assert len(await container.audit.query()) == 1
    # a second run finds nothing: the property that shows the nightly job is keeping up
    assert (await mod.run())["retention"]["audit_purged"] == 0
    assert "secret-actor" not in json.dumps(report)


def test_a_failure_is_reported_and_exits_1(monkeypatch, capsys) -> None:
    async def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(mod, "run", boom)
    assert mod.main() == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
