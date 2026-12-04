"""One-shot command containers: abandoned ones are reaped, and a command cannot fill the disk.

``DockerSandboxRunner.run`` starts a container per command and removes it when the command ends.
Two things were left unbounded:

* a container whose removal never happened (the gateway killed mid-command, a removal the daemon
  refused) stayed forever, with its writable layer, labelled but never looked for; and
* nothing limited how much a command wrote into its workspace while it ran -- the disk quota was
  only checked before *file-writing tools*, deliberately not before ``run_command`` (which must
  stay able to ``rm -rf node_modules``), so ``run_command`` could grow a workspace without limit.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aura_core.adapters import docker_sandbox
from aura_core.adapters.docker_sandbox import (
    _ONESHOT_LABEL,
    _ONESHOT_MAX_LIFETIME_S,
    _ONESHOT_ORPHAN_AGE_S,
    _WAIT_GRACE_S,
    DockerSandboxRunner,
)

MiB = 1024 * 1024


class _Listed:
    def __init__(self, cid: str, created) -> None:
        self.id, self.attrs, self.removed = cid, {"Created": created}, False

    def remove(self, force=False):
        self.removed = True


class _Daemon:
    def __init__(self, listed) -> None:
        self.listed, self.filters, self.containers = listed, None, self

    def list(self, all=False, filters=None):
        self.filters = filters
        return list(self.listed)


class TestTheReaper:
    def test_nothing_in_flight_can_be_old_enough_to_reap(self) -> None:
        from aura_core.tools.coding import _RUN_COMMAND_MAX_TIMEOUT_S

        assert _ONESHOT_MAX_LIFETIME_S == _RUN_COMMAND_MAX_TIMEOUT_S + _WAIT_GRACE_S
        assert _ONESHOT_ORPHAN_AGE_S > _ONESHOT_MAX_LIFETIME_S

    async def test_old_one_shot_containers_are_removed_and_young_ones_kept(self, tmp_path) -> None:
        now = datetime.now(timezone.utc)
        old_epoch = _Listed("old1", (now - timedelta(hours=2)).timestamp())  # `list` form
        old_iso = _Listed("old2", (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.123456789Z"))
        young = _Listed("young", (now - timedelta(seconds=30)).timestamp())  # another worker's
        unknown = _Listed("unknown", None)
        daemon = _Daemon([old_epoch, old_iso, young, unknown])
        runner = DockerSandboxRunner(image="x", host_root=str(tmp_path))
        runner._client = daemon

        assert await runner.reap_orphaned_commands() == 2
        assert daemon.filters == {"label": _ONESHOT_LABEL}, "only one-shot containers are looked at"
        assert old_epoch.removed and old_iso.removed
        assert not young.removed and not unknown.removed

    async def test_a_container_this_process_is_waiting_on_is_never_taken(self, tmp_path) -> None:
        old = _Listed("mine", (datetime.now(timezone.utc) - timedelta(hours=2)).timestamp())
        runner = DockerSandboxRunner(image="x", host_root=str(tmp_path))
        runner._client = _Daemon([old])
        runner._inflight.add("mine")
        assert await runner.reap_orphaned_commands() == 0
        assert not old.removed

    async def test_reconciliation_reaps_them_too(self, container) -> None:
        from aura_core.tools.workspaces import WorkspaceManager

        class _Runner:
            async def workspace_keys(self):
                return []

            async def reap_orphaned_commands(self):
                return 3

        manager = WorkspaceManager(runner=_Runner(), store=container.workspaces, min_free_memory_mb=0)
        summary = await manager.reconcile()
        assert summary["orphan_commands"] == 3


class _Command:
    """Stands in for a command container: ``wait`` runs ``body`` (which writes into the
    workspace) until it finishes or ``kill`` is called, as the daemon would."""

    def __init__(self, body) -> None:
        self.id = "cmd"
        self._body, self.killed, self.removed = body, threading.Event(), False

    def wait(self, timeout=None):
        self._body(self.killed)
        return {"StatusCode": 137 if self.killed.is_set() else 0}

    def logs(self, **kwargs):
        return b""

    def kill(self):
        self.killed.set()

    def remove(self, force=False):
        self.removed = True


class _Starter:
    def __init__(self, command) -> None:
        self.command, self.containers = command, self

    def run(self, **kwargs):
        return self.command


@pytest.fixture
def fast_watch(monkeypatch):
    monkeypatch.setattr(docker_sandbox, "_DISK_POLL_S", 0.02)


async def _run(tmp_path: Path, body, *, limit_mb: int, prefill: int = 0):
    runner = DockerSandboxRunner(image="x", host_root=str(tmp_path), disk_limit_mb=limit_mb)
    handle = await runner.create_task()
    scratch = runner._scratch(handle)
    if prefill:
        (scratch / "existing.bin").write_bytes(b"\0" * prefill)
    command = _Command(lambda killed: body(scratch, killed))
    runner._client = _Starter(command)
    return await runner.run(handle, ["sh", "-c", "x"], timeout_s=30), command


class TestACommandCannotFillTheDisk:
    async def test_a_command_that_keeps_writing_is_killed_at_the_quota(self, tmp_path, fast_watch) -> None:
        def write_forever(scratch: Path, killed: threading.Event) -> None:
            deadline = time.monotonic() + 10
            n = 0
            while not killed.is_set() and time.monotonic() < deadline:
                (scratch / f"chunk{n}").write_bytes(b"\0" * (256 * 1024))
                n += 1
                time.sleep(0.005)

        result, command = await _run(tmp_path, write_forever, limit_mb=1)
        assert command.killed.is_set(), "the watchdog never stopped the command"
        assert result.exit_code == 137
        assert "disk allowance" in result.stderr and "rm -rf" in result.stderr
        assert command.removed

    async def test_a_workspace_already_over_quota_can_still_be_cleaned_up(self, tmp_path, fast_watch) -> None:
        def clean_up(scratch: Path, killed: threading.Event) -> None:
            time.sleep(0.1)  # several watchdog rounds while still over the quota
            (scratch / "existing.bin").unlink()

        result, command = await _run(tmp_path, clean_up, limit_mb=1, prefill=2 * MiB)
        assert not command.killed.is_set()
        assert result.exit_code == 0

    async def test_but_it_cannot_grow_further(self, tmp_path, fast_watch) -> None:
        def grow(scratch: Path, killed: threading.Event) -> None:
            (scratch / "more.bin").write_bytes(b"\0" * MiB)
            killed.wait(5)

        result, command = await _run(tmp_path, grow, limit_mb=1, prefill=2 * MiB)
        assert command.killed.is_set()
        assert result.exit_code == 137

    async def test_a_command_within_the_quota_is_left_alone(self, tmp_path, fast_watch) -> None:
        def small(scratch: Path, killed: threading.Event) -> None:
            (scratch / "out.txt").write_text("ok")
            time.sleep(0.1)

        result, command = await _run(tmp_path, small, limit_mb=1)
        assert not command.killed.is_set()
        assert result.exit_code == 0

    async def test_no_quota_means_no_watchdog(self, tmp_path, fast_watch) -> None:
        def write(scratch: Path, killed: threading.Event) -> None:
            (scratch / "big.bin").write_bytes(b"\0" * (2 * MiB))
            time.sleep(0.1)

        result, command = await _run(tmp_path, write, limit_mb=0)
        assert not command.killed.is_set()
        assert result.exit_code == 0
