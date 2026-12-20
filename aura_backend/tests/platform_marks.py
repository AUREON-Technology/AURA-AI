"""Skip marks for tests that need something only some hosts have (WP-TL-14 / TL-007, NFR-TL-04).

A Windows development run should show only these named skips, never a failure that is really "this
host cannot do that". They test the capability, not the operating system, so a Windows machine that
may create symlinks (Developer Mode) runs the tests that need them.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

__all__ = ["needs_symlinks", "needs_posix"]


def _can_symlink() -> bool:
    try:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "target"
            target.write_text("x")
            os.symlink(target, Path(raw) / "link")
        return True
    except (OSError, NotImplementedError):
        return False


#: The test creates a symlink (Windows needs a privilege for that).
needs_symlinks = pytest.mark.skipif(not _can_symlink(), reason="this host cannot create symlinks")
#: The test relies on POSIX permission bits, executable scripts or signals.
needs_posix = pytest.mark.skipif(sys.platform == "win32", reason="relies on POSIX file permissions or signals")
