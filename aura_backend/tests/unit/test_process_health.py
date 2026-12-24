"""KAN-365: what a dead worker leaves behind, and how the next one reads it.

Nothing is mocked: the cgroup and ``/proc`` files are real files under ``tmp_path``, and the "dead"
worker is a real pid that has exited.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys

import pytest

from aura_core.observability.process_health import (
    ProcessHealth, pid_start_ticks, process_is_gone, read_cgroup_memory, read_process_memory,
)

MB = 1024 * 1024


def _cgroup2(root, *, current, limit="max", peak=None, oom=0):
    root.mkdir(parents=True, exist_ok=True)
    (root / "memory.current").write_text(f"{current}\n")
    (root / "memory.max").write_text(f"{limit}\n")
    if peak is not None:
        (root / "memory.peak").write_text(f"{peak}\n")
    (root / "memory.events").write_text(f"low 0\nhigh 0\nmax 0\noom 0\noom_kill {oom}\n")
    return root


def _health(tmp_path, cg, **kw):
    status = tmp_path / "status"
    status.write_text("Name:\tx\nVmHWM:\t 204800 kB\nVmRSS:\t 102400 kB\n")
    return ProcessHealth(tmp_path / "beacons", cgroup_root=cg, status_path=status, **kw)


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_cgroup_v2_is_read_with_its_limit_and_oom_counter(tmp_path):
    cg = _cgroup2(tmp_path / "cg", current=6000 * MB, limit=str(8000 * MB), peak=7000 * MB, oom=3)
    mem = read_cgroup_memory(cg)
    assert (mem.source, mem.current, mem.limit, mem.peak, mem.oom_kill) == (
        "cgroup2", 6000 * MB, 8000 * MB, 7000 * MB, 3)
    assert mem.ratio() == pytest.approx(0.75)


def test_no_limit_and_no_cgroup_are_not_zero(tmp_path):
    assert read_cgroup_memory(_cgroup2(tmp_path / "cg", current=1)).limit is None
    none = read_cgroup_memory(tmp_path / "missing")
    assert none.source == "none" and none.current is None and none.ratio() is None


def test_cgroup_v1_treats_the_huge_default_as_no_limit(tmp_path):
    v1 = tmp_path / "cg" / "memory"
    v1.mkdir(parents=True)
    (v1 / "memory.usage_in_bytes").write_text(f"{2000 * MB}\n")
    (v1 / "memory.limit_in_bytes").write_text("9223372036854771712\n")
    (v1 / "memory.max_usage_in_bytes").write_text(f"{2500 * MB}\n")
    mem = read_cgroup_memory(tmp_path / "cg")
    assert (mem.source, mem.limit, mem.peak) == ("cgroup1", None, 2500 * MB)


def test_process_memory_reads_kilobytes_as_bytes(tmp_path):
    f = tmp_path / "status"
    f.write_text("VmHWM:\t 204800 kB\nVmRSS:\t 102400 kB\n")
    mem = read_process_memory(f)
    assert (mem.rss, mem.peak_rss) == (100 * MB, 200 * MB)
    assert read_process_memory(tmp_path / "nope").rss is None


def test_a_running_process_is_not_gone_and_an_exited_one_is():
    me = os.getpid()
    assert process_is_gone(me, pid_start_ticks(me)) is False
    assert process_is_gone(_dead_pid(), None) is True


def test_a_reused_pid_is_still_a_dead_worker():
    me = os.getpid()
    assert process_is_gone(me, (pid_start_ticks(me) or 0) + 12345) is True


def test_a_worker_killed_without_a_clean_exit_is_reported_by_the_next_one(tmp_path, caplog):
    cg = _cgroup2(tmp_path / "cg", current=7900 * MB, limit=str(8000 * MB), oom=0)
    first = _health(tmp_path, cg, pid=_dead_pid())
    first.start()
    first.sample()  # its last reading is on disk; it never stops cleanly
    (cg / "memory.events").write_text("oom_kill 1\n")  # the platform killed something

    second = _health(tmp_path, cg)
    with caplog.at_level(logging.INFO):
        gone = second.start()

    assert [g["pid"] for g in gone] == [first._pid]
    assert gone[0]["container_mb"] == pytest.approx(7900.0)
    assert gone[0]["container_limit_mb"] == pytest.approx(8000.0)
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "is gone without a clean exit" in text
    assert "limit killed 1 process" in text
    assert not (tmp_path / "beacons" / f"worker-{first._pid}.json").exists()  # reported once


def test_a_clean_stop_removes_its_beacon_so_nobody_is_reported(tmp_path):
    import asyncio

    cg = _cgroup2(tmp_path / "cg", current=1 * MB)
    one = _health(tmp_path, cg, pid=_dead_pid())
    one.start()
    asyncio.run(one.stop("shutdown"))
    assert _health(tmp_path, cg).start() == []


def test_no_oom_growth_is_not_reported(tmp_path, caplog):
    cg = _cgroup2(tmp_path / "cg", current=1 * MB, oom=2)
    _health(tmp_path, cg).start()
    with caplog.at_level(logging.WARNING):
        _health(tmp_path, cg).start()
    assert "limit killed" not in caplog.text


def test_it_warns_near_the_limit_but_not_every_sample(tmp_path, caplog):
    now = [1000.0]
    cg = _cgroup2(tmp_path / "cg", current=7000 * MB, limit=str(8000 * MB))
    h = _health(tmp_path, cg, clock=lambda: now[0], warn_every_s=60.0)
    h.start()
    with caplog.at_level(logging.WARNING):
        h.sample()
        now[0] += 10
        h.sample()
        now[0] += 60
        h.sample()
    assert caplog.text.count("of its limit") == 2


def test_the_beacon_carries_what_the_extra_probe_says_and_a_broken_probe_changes_nothing(tmp_path):
    cg = _cgroup2(tmp_path / "cg", current=1 * MB)
    ok = _health(tmp_path, cg, extra=lambda: {"models": {"embedder_loaded": True}})
    ok.start()
    beacon = json.loads((tmp_path / "beacons" / f"worker-{ok._pid}.json").read_text())
    assert beacon["models"] == {"embedder_loaded": True}

    def boom():
        raise RuntimeError("probe broke")

    assert _health(tmp_path, cg, extra=boom, pid=_dead_pid()).snapshot()["rss_mb"] == 100.0


def test_an_unwritable_directory_never_raises(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    h = ProcessHealth(blocker / "sub", cgroup_root=tmp_path / "missing")
    assert h.start() == []
    assert h.sample() == {} or isinstance(h.sample(), dict)
