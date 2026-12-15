"""Deleting and renaming one entry inside a sandbox workspace, shared by both server-side runners.

``DockerSandboxRunner`` and ``InMemorySandboxRunner`` mirror each other on purpose (the in-memory
one is what every test exercises), and the rules for these two operations are subtle enough that
two copies would drift. The desktop daemon (``aura_hostd``, ``task_handler.dart``) enforces the
same rules on the user's own machine; this is their server-side twin.

The rules, and why:

* **An entry is named, not followed.** The parent directory is resolved (so a symlinked directory
  cannot lead outside the workspace) but the final component is kept as written. Resolving the whole
  path would make deleting or renaming a symlink act on whatever it points at.
* **Delete removes one file or link, never a directory.** Deleting a tree is the call that destroys
  the most for the least typing; it stays an explicit ``run_command``.
* **Rename never replaces.** Overwriting would be a delete the caller did not ask for.
* **Nothing at or under ``.git``.** A repository's own storage is changed with ``git``, not by
  moving its files around; the daemon refuses the same paths.
"""

from __future__ import annotations

import errno
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from ..domain.files import strip_absolute_prefix

__all__ = [
    "delete_entry", "rename_entry", "open_parent", "read_regular", "make_dirs_at", "ConfinementError",
]


class ConfinementError(OSError):
    """A path component was a symlink (or otherwise not what the check saw) when it was opened.

    The callers resolve a path and check containment *before* touching the file, but the workspace
    is a bind mount a command in the container can rewrite at any moment. Anything opened here
    is therefore opened one component at a time, relative to the descriptor of the directory
    above it, refusing a symlink at every step (``O_NOFOLLOW``). A resolved path contains no
    symlinks, so a legitimate call never meets one; meeting one means the tree changed after the
    check, and the call fails closed instead of following it (audit AG-020).
    """


def _open_dir_at(parent_fd: int, name: str) -> int:
    try:
        return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise ConfinementError(exc.errno, f"{name!r} is not a plain directory (symlink or file)") from exc
        raise


def _parts_of(root: Path, path: Path) -> tuple[str, ...]:
    try:
        parts = path.relative_to(root).parts
    except ValueError as exc:
        raise ConfinementError(errno.EXDEV, f"{path.name!r} is outside the workspace") from exc
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise ConfinementError(errno.EINVAL, f"{path.name!r} does not name an entry in the workspace")
    return parts


@contextmanager
def open_parent(
    root: Path, path: Path, *, create: bool = False,
    on_create: Callable[[int, Path], None] | None = None,
    created: list[Path] | None = None,
) -> Iterator[tuple[int, str]]:
    """Yield ``(directory_fd, final_name)`` for ``path`` (an absolute path under ``root``).

    Every directory on the way is opened with ``O_NOFOLLOW`` relative to its parent, starting at
    ``root``. With ``create`` the missing ones are made (``mkdirat``) and, when ``on_create`` is
    given, handed to it as ``(fd, path)`` so the caller can grant them; ``created`` collects them
    outermost first. The descriptor is closed on exit.
    """
    parts = _parts_of(root, path)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        walked = root
        for name in parts[:-1]:
            walked = walked / name
            try:
                nxt = _open_dir_at(fd, name)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(name, 0o777, dir_fd=fd)
                except FileExistsError:
                    # A concurrent writer made it between our open and our mkdir (``clone_repository``
                    # writes its files in parallel). It is theirs to report and grant; ours to enter.
                    nxt = _open_dir_at(fd, name)
                else:
                    nxt = _open_dir_at(fd, name)
                    if created is not None:
                        created.append(walked)
                    if on_create is not None:
                        on_create(nxt, walked)
            os.close(fd)
            fd = nxt
        yield fd, parts[-1]
    finally:
        os.close(fd)


def make_dirs_at(
    root: Path, directory: Path, *, on_create: Callable[[int, Path], None] | None = None
) -> list[Path]:
    """``mkdir -p`` for ``directory`` under ``root`` without following a symlink; returns what it made."""
    created: list[Path] = []
    if directory == root:
        return created
    with open_parent(root, directory / "_", create=True, on_create=on_create, created=created):
        pass
    return created


def read_regular(root: Path, path: Path, *, limit: int | None = None) -> bytes | None:
    """The bytes of the regular file at ``path``; ``None`` when nothing is there.

    Raises :class:`ConfinementError` for a symlink anywhere on the way (final component included),
    ``IsADirectoryError`` for what is not a regular file, and ``OSError(EFBIG)`` above ``limit``.
    The size is taken from the opened descriptor, not from a prior ``stat``.
    """
    try:
        with open_parent(root, path) as (dir_fd, name):
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dir_fd)
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise ConfinementError(exc.errno, f"{name!r} is a symlink") from exc
                raise
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    raise IsADirectoryError(errno.EISDIR, f"{name!r} is not a regular file")
                if limit is not None and info.st_size > limit:
                    raise OSError(errno.EFBIG, f"{name!r} is {info.st_size} bytes (limit {limit})")
                with os.fdopen(fd, "rb", closefd=False) as handle:
                    return handle.read()
            finally:
                os.close(fd)
    except FileNotFoundError:
        return None


def _entry_within(root: Path, relative: str, error: type[Exception]) -> Path:
    """The path of the entry ``relative`` names inside ``root``, or ``error`` if it cannot name one
    there (null byte, the root itself, ``.``/``..``, or a parent that resolves outside ``root``)."""
    if "\x00" in relative:
        raise error("path contains a null byte")
    root = root.resolve()
    candidate = root / strip_absolute_prefix(relative)
    name = candidate.name
    if name in ("", ".", ".."):
        raise error(f"{relative!r} does not name a file or directory entry")
    parent = candidate.parent.resolve()
    if parent != root and root not in parent.parents:
        raise error(f"path {relative!r} escapes the sandbox workspace")
    return parent / name


def _refuse_git_internals(entry: Path, relative: str, verb: str, error: type[Exception]) -> None:
    if any(part.lower().rstrip(". ") == ".git" for part in entry.parts):
        raise error(
            f"{verb} of {relative!r} is refused: it is inside a .git directory -- use git commands "
            "to change a repository's own storage"
        )


def delete_entry(root: Path, relative: str, error: type[Exception]) -> None:
    """Delete the one file or symlink ``relative`` names inside ``root``."""
    entry = _entry_within(root, relative, error)
    _refuse_git_internals(entry, relative, "delete", error)
    if not os.path.lexists(entry):
        raise error(f"{relative} does not exist in the sandbox workspace")
    if entry.is_dir() and not entry.is_symlink():
        raise error(
            f"{relative} is a directory -- delete_file removes one file at a time; use "
            "run_command to remove a directory"
        )
    try:
        # Unlinked relative to a descriptor for the parent opened without following symlinks, so
        # a directory swapped for a link after the check above cannot redirect the unlink.
        with open_parent(root.resolve(), entry) as (dir_fd, name):
            os.unlink(name, dir_fd=dir_fd)
    except ConfinementError as exc:
        raise error(f"path {relative!r} escapes the sandbox workspace") from exc
    except OSError as exc:
        raise error(f"could not delete {relative}: {exc.strerror or exc}") from exc


def rename_entry(root: Path, relative: str, new_relative: str, error: type[Exception]) -> None:
    """Move ``relative`` to ``new_relative`` inside ``root``; the destination must not exist."""
    source = _entry_within(root, relative, error)
    destination = _entry_within(root, new_relative, error)
    _refuse_git_internals(source, relative, "rename", error)
    _refuse_git_internals(destination, new_relative, "rename", error)
    if not os.path.lexists(source):
        raise error(f"{relative} does not exist in the sandbox workspace")
    if os.path.lexists(destination):
        raise error(f"{new_relative} already exists -- rename never replaces an existing entry")
    if source.is_dir() and not source.is_symlink() and source in destination.parents:
        raise error(f"cannot move {relative} into itself ({new_relative})")
    try:
        base = root.resolve()
        make_dirs_at(base, destination.parent)
        with open_parent(base, source) as (src_fd, src_name), \
                open_parent(base, destination) as (dst_fd, dst_name):
            os.rename(src_name, dst_name, src_dir_fd=src_fd, dst_dir_fd=dst_fd)
    except ConfinementError as exc:
        raise error(f"path {relative!r} or {new_relative!r} escapes the sandbox workspace") from exc
    except OSError as exc:
        raise error(f"could not rename {relative} to {new_relative}: {exc.strerror or exc}") from exc
