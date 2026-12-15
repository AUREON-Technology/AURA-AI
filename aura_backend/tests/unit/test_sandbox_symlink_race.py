"""AG-020: a symlink swapped in *after* the path check must not redirect a workspace file operation.

``DockerSandboxRunner`` resolves a path, checks containment, and only then touches the file. The
workspace is a bind mount a command in the container (uid 10001) can rewrite at any moment, so
between the check and the use that command can replace a directory with a symlink to somewhere
outside. These tests reproduce the swap deterministically: the resolver is made to return the path
it *would* have returned before the swap, and the symlink is already in place when the operation
runs. Every operation must fail closed and leave the outside target untouched.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from aura_core.adapters import sandbox_fs
from aura_core.adapters.docker_sandbox import (
    DockerSandboxRunner,
    SandboxError,
    apply_write_plan,
)
from aura_core.ports.coding import FileWriteOp

pytestmark = pytest.mark.skipif(os.name != "posix", reason="fd-anchored file access is POSIX-only")


@pytest.fixture
def arena(tmp_path: Path):
    """A workspace root, an outside directory with a secret, and a ``swap`` link into it."""
    root = tmp_path / "ws"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("TOP SECRET")
    (outside / "victim.txt").write_text("untouched")
    (root / "swap").symlink_to(outside)  # what the racing command leaves behind
    return root.resolve(), outside


def _runner_pretending_resolution_passed(tmp_path: Path, root: Path, monkeypatch) -> tuple:
    runner = DockerSandboxRunner(image="x", network="", host_root=str(tmp_path / "hr"))
    handle = type("H", (), {"task_id": "t"})()
    monkeypatch.setattr(runner, "_scratch", lambda _h: root)
    # The check ran before the swap, so it returned the lexical path through ``swap``.
    monkeypatch.setattr(runner, "_resolve_within", lambda _h, rel: root / rel)
    return runner, handle


def test_write_through_a_swapped_parent_directory_is_refused(arena) -> None:
    root, outside = arena
    with pytest.raises(SandboxError):
        apply_write_plan([(root / "swap" / "new.txt", b"pwned")], root)
    assert not (outside / "new.txt").exists()


def test_overwrite_through_a_swapped_parent_directory_is_refused(arena) -> None:
    root, outside = arena
    with pytest.raises(SandboxError):
        apply_write_plan([(root / "swap" / "victim.txt", b"pwned")], root)
    assert (outside / "victim.txt").read_text() == "untouched"


def test_mkdir_through_a_swapped_parent_directory_is_refused(arena) -> None:
    root, outside = arena
    with pytest.raises(SandboxError):
        apply_write_plan([(root / "swap" / "deep" / "er" / "f.txt", b"x")], root)
    assert not (outside / "deep").exists()


async def test_read_through_a_swapped_parent_directory_is_refused(arena, tmp_path, monkeypatch) -> None:
    root, _ = arena
    runner, handle = _runner_pretending_resolution_passed(tmp_path, root, monkeypatch)
    with pytest.raises(SandboxError):
        await runner.read_file(handle, "swap/secret.txt")


async def test_read_of_a_final_component_swapped_for_a_symlink_is_refused(
    arena, tmp_path, monkeypatch
) -> None:
    root, outside = arena
    (root / "notes.txt").symlink_to(outside / "secret.txt")
    runner, handle = _runner_pretending_resolution_passed(tmp_path, root, monkeypatch)
    with pytest.raises(SandboxError):
        await runner.read_file_bytes(handle, "notes.txt")


async def test_find_replace_read_through_a_swapped_directory_is_refused(
    arena, tmp_path, monkeypatch
) -> None:
    root, outside = arena
    runner, handle = _runner_pretending_resolution_passed(tmp_path, root, monkeypatch)
    op = FileWriteOp(path="swap/victim.txt", find="untouched", replace="pwned")
    with pytest.raises(SandboxError):
        await runner.write_files(handle, [op])
    assert (outside / "victim.txt").read_text() == "untouched"


def test_delete_through_a_swapped_parent_directory_is_refused(arena, monkeypatch) -> None:
    root, outside = arena
    monkeypatch.setattr(sandbox_fs, "_entry_within", lambda r, rel, err: r / rel)
    with pytest.raises(SandboxError):
        sandbox_fs.delete_entry(root, "swap/victim.txt", SandboxError)
    assert (outside / "victim.txt").exists()


def test_rename_through_a_swapped_parent_directory_is_refused(arena, monkeypatch) -> None:
    root, outside = arena
    (root / "mine.txt").write_text("mine")
    monkeypatch.setattr(sandbox_fs, "_entry_within", lambda r, rel, err: r / rel)
    with pytest.raises(SandboxError):  # moving *out* of the workspace
        sandbox_fs.rename_entry(root, "mine.txt", "swap/stolen.txt", SandboxError)
    assert (root / "mine.txt").exists() and not (outside / "stolen.txt").exists()
    with pytest.raises(SandboxError):  # moving *in* from outside
        sandbox_fs.rename_entry(root, "swap/victim.txt", "taken.txt", SandboxError)
    assert (outside / "victim.txt").exists() and not (root / "taken.txt").exists()


def test_a_tmp_file_swapped_for_a_symlink_is_not_chowned_through(arena, monkeypatch) -> None:
    """The grant step must act on the file this call created, never on whatever the name now is."""
    root, outside = arena
    seen: list[Path] = []
    real_chown = os.chown

    def spy(path, uid, gid, *, dir_fd=None, follow_symlinks=True):
        seen.append(Path(path) if not isinstance(path, int) else Path("<fd>"))
        return real_chown(path, uid, gid, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(os, "chown", spy)
    from aura_core.adapters.docker_sandbox import _grant_path

    victim = outside / "victim.txt"
    link = root / "tmp-link"
    link.symlink_to(victim)
    before = victim.stat()
    _grant_path(link, directory=False)  # a path that is, by now, a symlink
    after = victim.stat()
    assert (before.st_uid, before.st_gid, before.st_mode) == (after.st_uid, after.st_gid, after.st_mode)


def test_ordinary_nested_writes_reads_and_overwrites_still_work(tmp_path: Path) -> None:
    root = (tmp_path / "ws").resolve()
    root.mkdir()
    apply_write_plan([(root / "a" / "b" / "c.txt", b"one")], root)
    assert (root / "a" / "b" / "c.txt").read_bytes() == b"one"
    apply_write_plan([(root / "a" / "b" / "c.txt", b"two")], root)
    assert (root / "a" / "b" / "c.txt").read_bytes() == b"two"
    assert not [p for p in root.rglob(".aura-*.tmp")]


class TestConcurrentWritesIntoANewDirectory:
    """``clone_repository`` writes its files concurrently. Two writers that both find a directory
    missing must not fail because the other one made it first (found after AG-020's descriptor-based
    ``mkdirat``: the loser got ``FileExistsError`` -- "could not write widgets/src/app.py: File exists")."""

    def test_two_threads_creating_the_same_directory_both_succeed(self, tmp_path) -> None:
        import threading

        from aura_core.adapters.sandbox_fs import make_dirs_at

        root = tmp_path.resolve()
        for round_no in range(200):
            target = root / f"d{round_no}" / "src"
            barrier = threading.Barrier(2)
            errors: list[BaseException] = []

            def worker() -> None:
                try:
                    barrier.wait()
                    make_dirs_at(root, target)
                except BaseException as exc:  # noqa: BLE001 - the test reports whatever escaped
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            assert errors == [], f"round {round_no}: {errors!r}"
            assert target.is_dir()
