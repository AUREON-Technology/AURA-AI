"""What a cloud session may show of its workspace, and what Undo may touch (ADR-072 decision 5, WP-08).

Stdlib only (ADR-001). The rules in one place, so the route, the Undo tool and the tests read the
same deny-list and the same size caps:

* **A path is relative to the checkout, or it is refused.** No null byte, no absolute path, no
  ``..``, no drive letter, no backslash tricks. The path a caller names is only ever *looked up* in the
  set of files git reports as changed; it is never joined onto a directory and opened. That, not this
  function, is what keeps a symlink or a ``../`` from reaching outside the workspace; the checks here
  are the first of several layers.
* **Secret files are never shown, diffed or listed with content.** The list names them (the person
  should know the session changed ``.env``) but marks them ``secret`` and the content/diff routes
  refuse them. Undo of one is refused too: Undo reads the old content to restore it.
* **Everything is size-capped.** A cap that cuts is reported (``truncated``), never silent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .engineer_output import is_secret_path as _engineer_secret_path
from .errors import ValidationError

__all__ = [
    "MAX_FILES", "MAX_DIFF_CHARS", "MAX_CONTENT_BYTES", "MAX_PATH_CHARS", "ChangedFile", "is_secret_workspace_path",
    "normalize_changed_path", "looks_binary", "PUSHED",
]

#: Files listed for one session. More than this is "too many to review on a phone"; the response says so.
MAX_FILES = 200
#: One file's unified diff, in characters.
MAX_DIFF_CHARS = 64 * 1024
#: One file's full content, in bytes. Larger files are refused for content (the diff is still capped).
#: Kept well under the Docker runner's 200,000-byte cap on a command's stdout (which keeps the *end* of
#: a longer output, so a read that hit it would be cut at the wrong end without a word).
MAX_CONTENT_BYTES = 128 * 1024
MAX_PATH_CHARS = 1024

#: ``ChangedFile.state`` value of a change the remote already has: shown, never undone.
PUSHED = "pushed"

# What "a file of secrets" means beyond ``engineer_output.is_secret_path`` (.env*, keys, certificates,
# id_rsa*, *secret*, *credential*). Checked case-insensitively on every path component, because a
# secret *directory* (``.ssh/config``, ``.aws/config``) hides files whose own names look harmless.
_SECRET_NAMES = frozenset({
    ".netrc", "_netrc", ".npmrc", ".pypirc", ".pgpass", ".htpasswd", ".git-credentials", ".dockercfg",
    "terraform.tfvars", "secrets.yml", "secrets.yaml", "secrets.json", "kubeconfig", "service-account.json",
    "serviceaccount.json", "token", "tokens", "auth.json", "keystore", "truststore",
})
_SECRET_DIRS = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure", ".secrets", "secrets"})
_SECRET_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".asc", ".gpg", ".tfstate", ".tfvars",
    ".token", ".secret", ".secrets", ".ovpn",
)
_SECRET_FRAGMENTS = re.compile(r"(secret|credential|passwd|password|private[_-]?key|api[_-]?key|access[_-]?token)", re.I)
_SERVICE_ACCOUNT = re.compile(r"(^|[-_.])service[-_]?account.*\.json$", re.I)


def _git_internals(parts: list[str]) -> bool:
    # Windows ignores trailing dots and spaces, so ``.git.`` and ``.git `` are ``.git`` there too.
    return any(part.lower().rstrip(". ") == ".git" for part in parts)


def is_secret_workspace_path(path: str | None) -> bool:
    """Whether ``path`` must never be shown, diffed or restored through a cloud session.

    True for ``.env*``, private keys and certificates, credential/secret/token files, cloud and SSH
    credential directories, Terraform state, anything inside ``.git``. Deliberately broad: a false
    positive hides a file's body from the phone (the file stays listed and the person can open it in
    the repository); a false negative leaks a credential to a screen, a screenshot, a log."""
    if not path:
        return False
    text = str(path).replace("\\", "/")
    if _engineer_secret_path(text):
        return True
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts:
        return False
    if _git_internals(parts):
        return True
    lowered = [p.lower() for p in parts]
    name = lowered[-1]
    if any(p in _SECRET_DIRS for p in lowered[:-1]):
        return True
    if name in _SECRET_NAMES or name.endswith(_SECRET_SUFFIXES):
        return True
    if name.startswith((".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")):
        return True
    if _SERVICE_ACCOUNT.search(name) or _SECRET_FRAGMENTS.search(name):
        return True
    return False


def normalize_changed_path(raw: object) -> str:
    """``raw`` as a clean relative POSIX path, or :class:`ValidationError`.

    Refuses what could only be an attempt to leave the checkout. It does not decide whether the file
    exists or changed: the caller looks the result up in git's list of changed files."""
    text = "" if raw is None else str(raw)
    if not text.strip():
        raise ValidationError("path must not be empty", details={"field": "path", "reason": "empty"})
    if "\x00" in text or any(ord(c) < 32 for c in text):
        raise ValidationError("path contains a control character", details={"field": "path", "reason": "control_character"})
    if len(text) > MAX_PATH_CHARS:
        raise ValidationError("path is too long", details={"field": "path", "reason": "too_long"})
    if "\\" in text:
        raise ValidationError("path must use forward slashes", details={"field": "path", "reason": "backslash"})
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text) or text.startswith("~"):
        raise ValidationError("path must be relative to the repository", details={"field": "path", "reason": "absolute"})
    parts = text.split("/")
    if ".." in parts:
        raise ValidationError("path must stay inside the repository", details={"field": "path", "reason": "escapes_workspace"})
    clean = [p for p in parts if p not in ("", ".")]
    if not clean:
        raise ValidationError("path does not name a file", details={"field": "path", "reason": "empty"})
    return "/".join(clean)


def looks_binary(data: bytes) -> bool:
    """A NUL in the first 8 KiB, git's own heuristic."""
    return b"\x00" in data[:8000]


@dataclass(frozen=True, slots=True)
class ChangedFile:
    """One file the session changed, as the list shows it."""

    path: str
    #: ``modified`` | ``added`` | ``deleted``
    status: str
    added: int | None = None
    removed: int | None = None
    #: ``uncommitted`` | ``committed`` | ``pushed``: how far the change has travelled. ``pushed`` is
    #: the boundary Undo never crosses.
    state: str = "uncommitted"
    secret: bool = False
    binary: bool = False
    #: A symbolic link: never followed, so it has a path and a status but no diff and no content.
    symlink: bool = False

    @property
    def undoable(self) -> bool:
        return self.state != PUSHED and not self.secret

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path, "status": self.status, "added": self.added, "removed": self.removed,
            "state": self.state, "secret": self.secret, "binary": self.binary, "symlink": self.symlink,
            "undoable": self.undoable,
        }
