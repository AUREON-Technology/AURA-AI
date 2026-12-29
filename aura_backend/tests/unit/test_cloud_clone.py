"""Async, bounded clone for a cloud session (ADR-072 WP-10, G-14): real ``git`` against a local
repository standing in for GitHub, the real in-memory session store, no mocks of the engine."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from aura_core.adapters.cloud_sessions import InMemoryCloudSessionStore
from aura_core.adapters.host_git import GitAborted, GitCommandError, GitTimeout, HostGitService
from aura_core.adapters.runtime import FrozenClock, SystemClock
from aura_core.domain.cloud_clone import CloneLimits, CloneStatus
from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload
from aura_core.domain.errors import NotFoundError
from aura_core.tools.cloud_clone import CloneService

from .test_cloud_git_transfer import _LocalRemoteGit

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
REPO = "acme/widgets"
TOKEN = "ghp_not-a-token-used-only-by-this-test"


class _Runner:
    """Just enough runner for a host-path workspace: where its files are, and a record of commands."""

    def __init__(self, root: Path) -> None:
        self.root, self.ran = root, []

    async def workspace_path(self, handle) -> str:
        return str(self.root)

    async def run(self, handle, argv, *, timeout_s=None):
        self.ran.append(argv)
        return SimpleNamespace(exit_code=0, stdout="", stderr="")


class _Audit:
    def __init__(self) -> None:
        self.events = []

    async def record(self, event) -> None:
        self.events.append(event)


async def _session(store: InMemoryCloudSessionStore, owner: str = "alice", sid: str = "a" * 32) -> str:
    row = CloudSession(session_id=sid, owner_id=owner, repo=REPO, status="running", created_at=T0, updated_at=T0,
                       last_activity_at=T0, payload=CloudSessionPayload())
    await store.create_or_get(row)
    return sid


@pytest.fixture
def rig(tmp_path):
    git = _LocalRemoteGit(tmp_path / "remotes", timeout_s=60.0)
    remote = git.make_remote(REPO, {"README.md": "# Widgets\n", "src/app.py": "print('v1')\n"})
    store, audit = InMemoryCloudSessionStore(), _Audit()
    root = tmp_path / "ws"
    root.mkdir()
    runner = _Runner(root)
    states: list[dict] = []
    real_update = store.update

    async def spy(owner, sid, **kw):
        if kw.get("payload") is not None and kw["payload"].clone:
            states.append(dict(kw["payload"].clone))
        return await real_update(owner, sid, **kw)

    store.update = spy  # type: ignore[method-assign]

    async def open_workspace(user, repo):
        return SimpleNamespace(handle="h", evicted=())

    def build(limits=None, *, git_impl=None, size_probe=None, transfer_for=None, clock=None, **timing):
        return CloneService(
            store=store, clock=clock or FrozenClock(T0), limits=limits or CloneLimits(), host_git=git_impl or git, runner=runner,
            open_workspace=open_workspace, token_resolver=_token, size_probe=size_probe, transfer_for=transfer_for,
            audit=audit, watch_interval_s=0.02, **timing,
        )

    async def _token(_user):
        return TOKEN

    return SimpleNamespace(git=git, remote=remote, store=store, audit=audit, root=root, runner=runner,
                           states=states, build=build, tmp=tmp_path)


async def _run(service, sid, owner="alice") -> CloneStatus:
    await service.start(owner, sid)
    await service.wait(owner, sid)
    return await service.status(owner, sid)


def _leftovers(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir())


class TestProgressStates:
    async def test_a_clone_goes_queued_cloning_ready_and_places_a_whole_checkout(self, rig) -> None:
        sid = await _session(rig.store)
        service = rig.build()

        first, started = await service.start("alice", sid)
        assert started and first.state == "queued"
        await service.wait("alice", sid)
        done = await service.status("alice", sid)

        assert done.state == "ready" and done.percent == 100 and done.path == "widgets" and done.reason_code is None
        assert (rig.root / "widgets" / "src" / "app.py").read_text() == "print('v1')\n"
        assert _leftovers(rig.root) == ["widgets"]  # no staging folder left behind
        seen = [s["state"] for s in rig.states]
        assert seen[0] == "queued" and "cloning" in seen and seen[-1] == "ready"
        assert [e.outcome for e in rig.audit.events] == ["ok"]

    async def test_the_session_record_exposes_the_state(self, rig) -> None:
        sid = await _session(rig.store)
        await _run(rig.build(), sid)
        row = await rig.store.get("alice", sid)
        assert row.as_dict()["clone"]["state"] == "ready" and row.as_dict(with_payload=True)["clone"]["path"] == "widgets"

    async def test_a_session_with_no_clone_reports_none(self, rig) -> None:
        sid = await _session(rig.store)
        assert await rig.build().status("alice", sid) is None
        assert (await rig.store.get("alice", sid)).as_dict()["clone"] is None

    async def test_starting_twice_returns_the_same_job(self, rig) -> None:
        sid = await _session(rig.store)
        service = rig.build()
        a, first = await service.start("alice", sid)
        b, second = await service.start("alice", sid)
        assert first and not second and b.state in ("queued", "cloning")
        await service.wait("alice", sid)
        c, third = await service.start("alice", sid)
        assert not third and c.state == "ready"  # finished: not cloned again

    async def test_progress_is_parsed_from_git_while_it_runs(self, rig) -> None:
        sid = await _session(rig.store)
        seen: list[tuple[str, int | None]] = []

        class Spy(_LocalRemoteGit):
            async def clone(self, repo, **kw):
                inner = kw["on_progress"]

                def tap(line):
                    inner(line)
                    seen.append((line, None))

                kw["on_progress"] = tap
                return await super().clone(repo, **kw)

        spy = Spy(rig.tmp / "remotes", timeout_s=60.0)
        await _run(rig.build(git_impl=spy), sid)
        assert seen, "git reported no progress lines"


class TestLimits:
    async def test_over_the_size_limit_fails_with_a_code_and_leaves_nothing(self, rig) -> None:
        sid = await _session(rig.store)
        service = rig.build(CloneLimits(max_repo_bytes=1))
        status = await _run(service, sid)

        assert status.state == "failed" and status.reason_code == "clone_repo_too_large" and status.path is None
        assert "limit" in status.message
        assert _leftovers(rig.root) == []  # no checkout, no staging
        assert [e.detail["reason_code"] for e in rig.audit.events] == ["clone_repo_too_large"]

    async def test_the_size_estimate_refuses_before_anything_is_transferred(self, rig) -> None:
        sid = await _session(rig.store)
        calls: list[str] = []

        class Counting(_LocalRemoteGit):
            async def clone(self, repo, **kw):
                calls.append(repo)
                return await super().clone(repo, **kw)

        async def probe(_user, _repo):
            return 900 * 1024 * 1024

        service = rig.build(git_impl=Counting(rig.tmp / "remotes"), size_probe=probe)
        status = await _run(service, sid)
        assert status.reason_code == "clone_repo_too_large" and calls == []

    async def test_an_estimate_under_the_limit_does_not_block(self, rig) -> None:
        sid = await _session(rig.store)

        async def probe(_u, _r):
            return 1024

        assert (await _run(rig.build(size_probe=probe), sid)).state == "ready"

    async def test_an_unreachable_estimate_does_not_block_the_clone(self, rig) -> None:
        sid = await _session(rig.store)

        async def probe(_u, _r):
            raise RuntimeError("github down")

        assert (await _run(rig.build(size_probe=probe), sid)).state == "ready"

    async def test_too_many_files_fails_and_cleans_up(self, rig) -> None:
        sid = await _session(rig.store)
        status = await _run(rig.build(CloneLimits(max_files=1)), sid)  # the repo has 2 files
        assert status.reason_code == "clone_too_many_files" and _leftovers(rig.root) == []

    async def test_files_at_exactly_the_limit_pass(self, rig) -> None:
        sid = await _session(rig.store)
        assert (await _run(rig.build(CloneLimits(max_files=2)), sid)).state == "ready"

    async def test_size_at_the_boundary(self, rig) -> None:
        from aura_core.tools.cloud_clone import tree_stats

        sid = await _session(rig.store)
        probe_dir = rig.tmp / "probe"
        await rig.git.clone(REPO, dest=probe_dir, depth=50)
        size, files = tree_stats(probe_dir)
        assert files == 2
        assert (await _run(rig.build(CloneLimits(max_repo_bytes=size)), sid)).state == "ready"
        await rig.store.delete("alice", sid)
        import shutil

        shutil.rmtree(rig.root / "widgets")
        sid = await _session(rig.store)
        assert (await _run(rig.build(CloneLimits(max_repo_bytes=size - 1)), sid)).reason_code == "clone_repo_too_large"

    def test_a_tree_git_is_still_writing_is_not_counted_twice(self, tmp_path) -> None:
        """The in-flight check samples the tree mid-clone. git hard-links ``tmp_pack_*`` to
        ``pack-<hash>.pack`` before removing the temporary name, and keeps ``config.lock`` beside
        ``config`` while rewriting it; a sample in either moment counted bytes twice and refused,
        at the boundary, a repository that fits (the release gate saw it on 2026-12-11)."""
        from aura_core.tools.cloud_clone import tree_stats

        finished = tmp_path / "finished"
        pack_dir = finished / ".git" / "objects" / "pack"
        pack_dir.mkdir(parents=True)
        (pack_dir / "pack-1.pack").write_bytes(b"p" * 4000)
        (finished / ".git" / "config").write_text("[core]\n")
        (finished / "README.md").write_text("# Widgets\n")
        done = tree_stats(finished)

        writing = tmp_path / "writing"
        pack_dir = writing / ".git" / "objects" / "pack"
        pack_dir.mkdir(parents=True)
        (pack_dir / "tmp_pack_abc").write_bytes(b"p" * 4000)
        os.link(pack_dir / "tmp_pack_abc", pack_dir / "pack-1.pack")  # both names, one file
        (pack_dir / "pack-1.keep").write_text("fetch-pack 123 on host\n")
        (writing / ".git" / "config").write_text("[core]\n")
        (writing / ".git" / "config.lock").write_text("[core]\n")
        (writing / "README.md").write_text("# Widgets\n")
        assert tree_stats(writing) == done

    def test_what_still_counts_while_git_writes(self, tmp_path) -> None:
        """Only git's own lock and marker files are left out: the pack being downloaded is the
        thing the in-flight check exists to stop, a ``*.lock`` file a repository ships is content,
        and every name of a hard-linked working-tree file counts toward the file limit."""
        from aura_core.tools.cloud_clone import tree_stats

        pack_dir = tmp_path / ".git" / "objects" / "pack"
        pack_dir.mkdir(parents=True)
        (pack_dir / "tmp_pack_abc").write_bytes(b"p" * 4000)
        (tmp_path / "yarn.lock").write_bytes(b"y" * 300)
        (tmp_path / "a.txt").write_bytes(b"a" * 20)
        os.link(tmp_path / "a.txt", tmp_path / "b.txt")
        assert tree_stats(tmp_path) == (4000 + 300 + 20, 3)

    async def test_a_timeout_fails_with_its_code_and_cleans_up(self, rig) -> None:
        sid = await _session(rig.store)

        class Slow(_LocalRemoteGit):
            async def clone(self, repo, *, dest, **kw):
                dest.mkdir(parents=True)
                (dest / "partial").write_text("half")
                raise GitTimeout("git clone timed out after 1s")

        status = await _run(rig.build(git_impl=Slow(rig.tmp / "remotes")), sid)
        assert status.reason_code == "clone_timeout" and _leftovers(rig.root) == []

    async def test_host_git_really_kills_a_clone_past_its_deadline(self, rig) -> None:
        dest = rig.tmp / "slow"
        with pytest.raises(GitTimeout):
            await rig.git.clone(REPO, dest=dest, timeout_s=0.0001, on_progress=lambda _l: None)
        assert not dest.exists()

    async def test_host_git_really_stops_a_clone_when_the_watcher_says_so(self, rig) -> None:
        dest = rig.tmp / "watched"

        async def watch():
            return "clone_repo_too_large"

        with pytest.raises(GitAborted) as caught:
            await rig.git.clone(REPO, dest=dest, watch=watch, watch_interval_s=0.0)
        assert caught.value.reason == "clone_repo_too_large" and not dest.exists()

    async def test_depth_is_applied(self, rig) -> None:
        sid = await _session(rig.store)
        seed = rig.remote.parent / f"{REPO.replace('/', '__')}.seed"
        for n in range(3):
            (seed / f"f{n}.txt").write_text(str(n))
            from .test_cloud_git_transfer import _setup_git

            _setup_git(seed, "add", "-A")
            _setup_git(seed, "commit", "-q", "-m", f"c{n}")
            _setup_git(seed, "push", "-q", rig.remote.as_uri(), "main")
        await _run(rig.build(CloneLimits(depth=2)), sid)
        log = await rig.git.log(rig.root / "widgets", limit=50)
        assert len(log.splitlines()) == 2


class TestFailureAndRetry:
    async def test_a_failed_clone_leaves_no_half_checkout_that_looks_ready(self, rig) -> None:
        sid = await _session(rig.store)

        class Broken(_LocalRemoteGit):
            async def clone(self, repo, *, dest, **kw):
                dest.mkdir(parents=True)
                (dest / ".git").mkdir()
                raise GitCommandError("fatal: could not read from remote repository")

        service = rig.build(git_impl=Broken(rig.tmp / "remotes"))
        status = await _run(service, sid)
        assert status.state == "failed" and status.reason_code == "clone_failed"
        assert _leftovers(rig.root) == []
        assert not await rig.git.is_repository(rig.root / "widgets")

    async def test_retry_after_failure_is_a_fresh_attempt_that_can_succeed(self, rig) -> None:
        sid = await _session(rig.store)
        flaky = {"fail": True}

        class Flaky(_LocalRemoteGit):
            async def clone(self, repo, **kw):
                if flaky["fail"]:
                    raise GitCommandError("fatal: network unreachable")
                return await super().clone(repo, **kw)

        service = rig.build(git_impl=Flaky(rig.tmp / "remotes", timeout_s=60.0))
        first = await _run(service, sid)
        assert first.state == "failed" and first.attempts == 1

        flaky["fail"] = False
        again, started = await service.start("alice", sid)
        assert started and again.attempts == 2 and again.reason_code is None
        await service.wait("alice", sid)
        final = await service.status("alice", sid)
        assert final.state == "ready" and final.attempts == 2
        assert (rig.root / "widgets" / "README.md").exists()

    async def test_a_clone_left_running_by_a_restart_reads_as_interrupted_and_can_be_retried(self, rig) -> None:
        sid = await _session(rig.store)
        quiet = T0 - timedelta(minutes=2)  # nobody has written it since: the process running it is gone
        stale = CloneStatus(state="cloning", phase="receiving", percent=40, started_at=quiet, updated_at=quiet)
        row = await rig.store.get("alice", sid)
        await rig.store.update("alice", sid, at=T0, payload=CloudSessionPayload(clone=stale.as_dict()))
        service = rig.build()  # a new process: no live task

        got = await service.status("alice", sid)
        assert got.state == "failed" and got.reason_code == "clone_interrupted"
        assert (await _run(service, sid)).state == "ready"

    async def test_a_cancelled_clone_ends_failed_not_stuck_running(self, rig) -> None:
        sid = await _session(rig.store)
        gate = asyncio.Event()

        class Hang(_LocalRemoteGit):
            async def clone(self, repo, *, dest, **kw):
                dest.mkdir(parents=True)
                gate.set()
                await asyncio.sleep(30)

        service = rig.build(git_impl=Hang(rig.tmp / "remotes"))
        await service.start("alice", sid)
        await gate.wait()
        await service.shutdown()
        status = await service.status("alice", sid)
        assert status.state == "failed" and status.reason_code == "clone_interrupted" and _leftovers(rig.root) == []

    async def test_an_existing_checkout_is_reused_not_recloned(self, rig) -> None:
        sid = await _session(rig.store)
        await rig.git.clone(REPO, dest=rig.root / "widgets")
        status = await _run(rig.build(), sid)
        assert status.state == "ready" and _leftovers(rig.root) == ["widgets"]

    async def test_a_transfer_failure_is_cleaned_up_in_the_sandbox(self, rig) -> None:
        sid = await _session(rig.store)

        class Transfer:
            async def import_repository(self, handle, source, destination):
                raise RuntimeError("upload broke")

        service = rig.build(transfer_for=lambda runner, handle: Transfer())
        status = await _run(service, sid)
        assert status.state == "failed" and ["rm", "-rf", "--", "widgets"] in rig.runner.ran


class TestIsolation:
    async def test_another_person_cannot_start_or_read_a_clone(self, rig) -> None:
        sid = await _session(rig.store, owner="alice")
        service = rig.build()
        with pytest.raises(NotFoundError):
            await service.start("bob", sid)
        with pytest.raises(NotFoundError):
            await service.status("bob", sid)
        assert await service.status("alice", sid) is None and _leftovers(rig.root) == []

    async def test_two_people_clone_the_same_repository_independently(self, rig) -> None:
        a, b = await _session(rig.store, "alice", "a" * 32), await _session(rig.store, "bob", "b" * 32)

        def per_user(user_dir: str) -> CloneService:
            root = rig.tmp / user_dir
            root.mkdir()

            async def open_ws(user, repo):
                return SimpleNamespace(handle=user_dir, evicted=())

            return CloneService(store=rig.store, clock=FrozenClock(T0), limits=CloneLimits(), host_git=rig.git,
                                runner=_Runner(root), open_workspace=open_ws, watch_interval_s=0.02)

        alice, bob = per_user("w_alice"), per_user("w_bob")
        await asyncio.gather(alice.start("alice", a), bob.start("bob", b))
        await asyncio.gather(alice.wait("alice", a), bob.wait("bob", b))
        assert (await alice.status("alice", a)).state == "ready" and (await bob.status("bob", b)).state == "ready"
        assert (rig.tmp / "w_alice" / "widgets" / "README.md").exists() and (rig.tmp / "w_bob" / "widgets").exists()


class TestTokenStaysOnTheHost:
    async def test_no_status_log_audit_or_checkout_holds_the_token(self, rig, caplog) -> None:
        sid = await _session(rig.store)

        class Leaky(_LocalRemoteGit):
            async def clone(self, repo, **kw):
                raise GitCommandError(f"fatal: unable to access 'https://x-access-token:{TOKEN}@github.com/{repo}.git/'")

        with caplog.at_level(logging.DEBUG):
            status = await _run(rig.build(git_impl=Leaky(rig.tmp / "remotes")), sid)

        assert status.state == "failed"
        blob = " ".join([
            str(status.as_dict()), str((await rig.store.get("alice", sid)).as_dict(with_payload=True)),
            " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records),
            " ".join(str(e.detail) + e.action + e.resource for e in rig.audit.events),
        ])
        assert TOKEN not in blob and "x-access-token" not in blob

    async def test_a_successful_clone_leaves_the_token_out_of_the_checkout(self, rig) -> None:
        sid = await _session(rig.store)
        await _run(rig.build(), sid)
        needle = TOKEN.encode()
        files = [p for p in (rig.root / "widgets").rglob("*") if p.is_file()]
        assert files and not [p for p in files if needle in p.read_bytes()]


class _HeldGit:
    """The rig's git, except that a clone waits for ``gate`` first; counts the clones asked for."""

    def __init__(self, git) -> None:
        self._git, self.gate, self.clones = git, asyncio.Event(), 0

    def __getattr__(self, name):
        return getattr(self._git, name)

    async def clone(self, *args, **kwargs):
        self.clones += 1
        await self.gate.wait()
        return await self._git.clone(*args, **kwargs)


async def _until(true, timeout_s: float = 10.0) -> None:
    end = time.monotonic() + timeout_s
    while not true():
        assert time.monotonic() < end, "never happened"
        await asyncio.sleep(0.01)


class TestSeveralWorkerProcesses:
    """The gateway runs several processes over one session record, and any of them may be asked. Two
    services over one store are two of them (live, 2026-12-29: a poll that reached the other process
    ended a healthy clone as "interrupted", and Retry started a second one that collided with it)."""

    async def test_the_other_worker_reports_the_running_clone_and_a_retry_there_starts_nothing(self, rig) -> None:
        sid, git, clock = await _session(rig.store), _HeldGit(rig.git), SystemClock()
        one, two = rig.build(git_impl=git, clock=clock), rig.build(git_impl=git, clock=clock)
        await one.start("alice", sid)
        await _until(lambda: git.clones == 1)

        seen = await two.status("alice", sid)
        assert seen.state == "cloning" and seen.reason_code is None
        again, started = await two.start("alice", sid)
        assert not started and again.active and again.attempts == 1

        git.gate.set()
        await one.wait("alice", sid)
        assert (await two.status("alice", sid)).state == "ready" and git.clones == 1
        assert _leftovers(rig.root) == ["widgets"]

    async def test_two_starts_at_the_same_moment_give_one_clone(self, rig) -> None:
        sid, git, clock = await _session(rig.store), _HeldGit(rig.git), SystemClock()
        workers = [rig.build(git_impl=git, clock=clock) for _ in range(4)]
        read, together = rig.store.get, asyncio.Barrier(4)
        waiting = 4

        async def get(owner, session_id):  # every worker reads the record before any of them writes it
            nonlocal waiting
            row = await read(owner, session_id)
            if waiting:
                waiting -= 1
                await together.wait()
            return row

        rig.store.get = get
        results = await asyncio.gather(*(w.start("alice", sid) for w in workers))
        assert [started for _, started in results].count(True) == 1
        assert {status.attempts for status, _ in results} == {1}

        git.gate.set()
        await asyncio.gather(*(w.wait("alice", sid) for w in workers))
        assert git.clones == 1 and (await workers[0].status("alice", sid)).state == "ready"

    async def test_a_long_silent_step_is_not_taken_for_a_dead_worker(self, rig) -> None:
        sid, git, clock = await _session(rig.store), _HeldGit(rig.git), SystemClock()
        timing = {"heartbeat_s": 0.05, "stale_after_s": 1.0}
        one, two = (rig.build(git_impl=git, clock=clock, **timing) for _ in range(2))
        await one.start("alice", sid)
        await asyncio.sleep(1.3)  # git says nothing for longer than ``stale_after_s``
        assert (await two.status("alice", sid)).state == "cloning"
        git.gate.set()
        await one.wait("alice", sid)
        assert (await two.status("alice", sid)).state == "ready"

    async def test_a_worker_that_died_is_interrupted_once_it_has_been_silent(self, rig) -> None:
        sid = await _session(rig.store)
        clock = FrozenClock(T0)
        await rig.store.update("alice", sid, at=T0, payload=CloudSessionPayload(clone=CloneStatus(
            state="cloning", phase="receiving", percent=40, started_at=T0, updated_at=T0).as_dict()))
        service = rig.build(clock=clock)
        clock._now = T0 + timedelta(seconds=59)
        assert (await service.status("alice", sid)).state == "cloning"
        clock._now = T0 + timedelta(seconds=60)
        got = await service.status("alice", sid)
        assert got.state == "failed" and got.reason_code == "clone_interrupted"
        assert (await _run(service, sid)).state == "ready"

    async def test_a_clone_another_attempt_replaced_stops_and_leaves_it_alone(self, rig) -> None:
        sid, git, clock = await _session(rig.store), _HeldGit(rig.git), SystemClock()
        old = rig.build(git_impl=git, clock=clock, heartbeat_s=0.02)
        await old.start("alice", sid)
        await _until(lambda: git.clones == 1)
        newer = CloneStatus(state="ready", phase="done", percent=100, attempts=2, path="widgets", updated_at=clock.now())
        await rig.store.update("alice", sid, at=clock.now(), payload=CloudSessionPayload(clone=newer.as_dict()))

        await asyncio.wait_for(old.wait("alice", sid), 10)  # its heartbeat finds out; the gate stays shut
        stored = CloneStatus.from_mapping((await rig.store.get("alice", sid)).payload.clone)
        assert stored.state == "ready" and stored.attempts == 2
        assert _leftovers(rig.root) == [] and rig.runner.ran == []

    async def test_what_another_writer_put_in_the_session_meanwhile_is_kept(self, rig) -> None:
        sid, git, clock = await _session(rig.store), _HeldGit(rig.git), SystemClock()
        service = rig.build(git_impl=git, clock=clock, heartbeat_s=0.01)
        await service.start("alice", sid)
        await _until(lambda: git.clones == 1)
        for n in range(20):  # a turn writing its output while the clone writes its progress
            while True:
                row = await rig.store.get("alice", sid)
                await asyncio.sleep(0)
                payload = CloudSessionPayload(output=row.payload.output + f"{n},", clone=row.payload.clone)
                if await rig.store.update("alice", sid, at=clock.now(), payload=payload, if_updated_at=row.updated_at):
                    break
            await asyncio.sleep(0.005)
        git.gate.set()
        await service.wait("alice", sid)
        row = await rig.store.get("alice", sid)
        assert row.payload.output == "".join(f"{n}," for n in range(20)) and row.payload.clone["state"] == "ready"
