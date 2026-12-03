"""One definition of "a path inside the workspace root" for the file-reading tools.

``read_file`` and ``list_files`` (``tools/builtin.py``) and the ADR-042 readers (``tools/media.py``:
``ocr_image``, ``inspect_spreadsheet``, ``parse_document``, ``transcribe_audio``,
``analyze_image_requirements``) all take a path relative to ``AURA_TOOLS_FILES_ROOT``. They share
this function so the rule cannot drift between them: the path is joined to the root and then
**resolved, following symlinks**, and only the resolved result is compared with the root. Checking
before resolution is the classic bypass, since a symlink inside the root can point anywhere.
"""

from __future__ import annotations

from pathlib import Path

from ..domain.errors import ToolExecutionError
from ..domain.files import strip_absolute_prefix

__all__ = ["resolve_within"]

#: Directories and files that hold credentials or repository internals. ``list_files`` already hides
#: every dotfile; without this, ``read_file`` would still open one whose name the model guesses.
#: ``.env.example`` and its siblings are documentation, not secrets, and stay readable.
_SECRET_DIRS = frozenset({".git", ".ssh", ".aws", ".gnupg", ".kube", ".docker"})
_SECRET_FILES = frozenset({".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials"})
_ENV_DOC_SUFFIXES = (".example", ".sample", ".template", ".dist")


def _is_secret_path(relative: Path) -> bool:
    for part in relative.parts:
        lowered = part.lower()
        if lowered in _SECRET_DIRS or lowered in _SECRET_FILES:
            return True
        if (lowered == ".env" or lowered.startswith(".env.")) and not lowered.endswith(_ENV_DOC_SUFFIXES):
            return True
    return False


def resolve_within(root: Path, relative: str, tool_name: str) -> Path:
    """``relative`` resolved under ``root`` (itself already resolved), or a ``ToolExecutionError``."""
    if "\x00" in relative:
        raise ToolExecutionError("path contains a null byte", tool=tool_name)
    try:
        candidate = (root / strip_absolute_prefix(relative)).resolve()
    except (OSError, RuntimeError, ValueError) as exc:  # symlink loop, over-long name
        raise ToolExecutionError(f"{relative} cannot be resolved", tool=tool_name) from exc
    if candidate != root and root not in candidate.parents:
        raise ToolExecutionError(
            "path escapes the workspace directory", tool=tool_name, details={"requested": relative},
        )
    if candidate != root and _is_secret_path(candidate.relative_to(root)):
        raise ToolExecutionError(
            "path names a credentials or repository-internals file, which these tools do not open",
            tool=tool_name, details={"requested": relative},
        )
    return candidate
