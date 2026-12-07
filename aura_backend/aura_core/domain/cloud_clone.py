"""Cloud sessions: clone state, stated limits and the branch-ownership rule (ADR-072 WP-10).

Stdlib only (ADR-001). Three things live here because every layer needs the same words for them:

* **Clone state** -- ``queued`` -> ``cloning`` -> ``ready`` | ``failed``. ``ready`` is only ever
  written after the checkout is whole and in place; a clone that stops for any reason is ``failed``
  with a reason code, never a checkout that merely looks finished.
* **Limits** -- what a repository may cost (:class:`CloneLimits`), and the named reason a clone that
  breaks one is refused with. Each reason has one stable ``code`` a client can switch on.
* **Branch ownership** -- a cloud session may push only to branches in its own namespace
  (``aura/cs-<session>/...``). Never the default branch, never another person's branch, never a
  force-push. :func:`check_push_branch` is the one place that rule is written.

The GitHub token appears nowhere in this module: it is neither a field nor an argument.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Collection, Mapping

from .errors import AuraError

__all__ = [
    "CLONE_STATES", "CLONE_ACTIVE_STATES", "CloneLimits", "CloneStatus", "GitRefusal", "CloneRefused",
    "PushRefused", "REASONS", "session_branch_prefix", "session_branch_name", "check_push_branch",
    "scrub_secrets", "DEFAULT_LIMITS",
]

CLONE_STATES = ("queued", "cloning", "ready", "failed")
#: States in which a clone is (or claims to be) in flight: a second start returns it rather than
#: running another.
CLONE_ACTIVE_STATES = ("queued", "cloning")

#: Every reason code, with the sentence a person sees. The code is the contract; the sentence may be
#: reworded. ``{limit}`` / ``{value}`` are filled by the refusing code.
REASONS: Mapping[str, str] = {
    "clone_repo_too_large": "{repo} is larger than the {limit} limit for cloud sessions ({value}).",
    "clone_too_many_files": "{repo} has more files than the limit for cloud sessions ({value} > {limit}).",
    "clone_timeout": "cloning {repo} took longer than {limit} and was stopped.",
    "clone_failed": "cloning {repo} failed: {value}",
    "clone_interrupted": "the clone of {repo} was interrupted (the server restarted); start it again.",
    "clone_not_ready": "the repository is not cloned yet (state: {value}).",
    "push_default_branch": "refusing to push to {value!r}, the default branch. Push a session branch and open a pull request.",
    "push_branch_not_owned": "refusing to push to {value!r}: a cloud session may push only to its own branches ({limit}...).",
    "push_force_refused": "force-push is never allowed ({value!r}).",
    "push_branch_invalid": "{value!r} is not a plain branch name.",
    "push_too_large": "the push is larger than the {limit} limit ({value}).",
}


class GitRefusal(AuraError):
    """A clone or push the platform refuses on purpose. ``details["reason_code"]`` is the stable code."""

    kind = "git_refused"
    http_status = 409
    retryable = False

    def __init__(self, code: str, **fields: Any) -> None:
        template = REASONS.get(code, code)
        try:
            message = template.format(**fields)
        except (KeyError, IndexError):  # a missing field must not turn a refusal into a crash
            message = template
        super().__init__(f"[{code}] {message}", details={"reason_code": code, "reason": message})
        self.code = code
        self.reason = message


class CloneRefused(GitRefusal):
    """A clone stopped by a limit or a failure (the state is ``failed`` with this code)."""


class PushRefused(GitRefusal):
    """A push refused by the branch-ownership rule or the size limit. Audited by the caller."""


@dataclass(frozen=True, slots=True)
class CloneLimits:
    """What one cloud-session clone and push may cost. Settings supply the numbers (see
    ``CloudCloneSettings``); every one has a safe default so the rule never silently disappears."""

    max_repo_bytes: int = 500 * 1024 * 1024
    max_files: int = 200_000
    max_clone_s: float = 600.0
    #: Shallow history. Partial clone (``--filter=blob:none``) is deliberately not used: the sandbox
    #: holds no token, so a lazy fetch of a missing blob from inside it could never authenticate.
    depth: int = 50
    max_push_bytes: int = 100 * 1024 * 1024

    def validated(self) -> "CloneLimits":
        if min(self.max_repo_bytes, self.max_files, self.depth, self.max_push_bytes) < 1 or self.max_clone_s <= 0:
            raise ValueError("clone limits must be positive")
        return self


DEFAULT_LIMITS = CloneLimits()


def human_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"  # pragma: no cover


@dataclass(frozen=True, slots=True)
class CloneStatus:
    """Where a session's clone stands. Small and non-secret, so it is safe to return from any read."""

    state: str = "queued"
    #: What git is doing: ``queued``, ``counting``, ``receiving``, ``resolving``, ``checking``,
    #: ``placing``, ``done``. Free-form for the client to show, not to switch on.
    phase: str = "queued"
    #: 0-100 where git reports one for the current phase, else ``None``.
    percent: int | None = None
    reason_code: str | None = None
    message: str | None = None
    attempts: int = 1
    started_at: datetime | None = None
    updated_at: datetime | None = None
    finished_at: datetime | None = None
    #: Subdirectory of the workspace the checkout is in, once ``ready``.
    path: str | None = None

    @property
    def active(self) -> bool:
        return self.state in CLONE_ACTIVE_STATES

    def as_dict(self) -> dict[str, Any]:
        def iso(v: datetime | None) -> str | None:
            return v.isoformat() if v else None

        return {
            "state": self.state, "phase": self.phase, "percent": self.percent,
            "reason_code": self.reason_code, "message": self.message, "attempts": self.attempts,
            "started_at": iso(self.started_at), "updated_at": iso(self.updated_at),
            "finished_at": iso(self.finished_at), "path": self.path,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> "CloneStatus | None":
        if not value or value.get("state") not in CLONE_STATES:
            return None

        def when(key: str) -> datetime | None:
            raw = value.get(key)
            try:
                return datetime.fromisoformat(raw) if raw else None
            except (TypeError, ValueError):
                return None

        pct = value.get("percent")
        return cls(
            state=str(value["state"]), phase=str(value.get("phase") or value["state"]),
            percent=pct if isinstance(pct, int) and not isinstance(pct, bool) else None,
            reason_code=value.get("reason_code") or None, message=value.get("message") or None,
            attempts=int(value.get("attempts") or 1), started_at=when("started_at"),
            updated_at=when("updated_at"), finished_at=when("finished_at"), path=value.get("path") or None,
        )


# -- branch ownership ---------------------------------------------------------------------

_SESSION_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def session_branch_prefix(session_id: str) -> str:
    """The namespace a session owns: ``aura/cs-<first 12 characters of its id>/``.

    Twelve hex characters of a random uuid4 are not guessable and do not collide in practice, and a
    prefix keeps the name readable in a pull-request list. Another session's prefix differs."""
    if not _SESSION_ID.match(session_id or ""):
        raise ValueError("not a cloud session id")
    return f"aura/cs-{session_id[:12].lower()}/"


def session_branch_name(session_id: str, short_name: str) -> str:
    """A branch this session may create and push: its prefix plus a sanitized short name."""
    slug = re.sub(r"\.{2,}", ".", re.sub(r"[^A-Za-z0-9._-]+", "-", short_name.strip())).strip("-.") or "work"
    slug = slug.removesuffix(".lock") or "work"
    return f"{session_branch_prefix(session_id)}{slug[:60]}"


def check_push_branch(
    branch: str, *, session_id: str, default_branches: Collection[str], force: bool = False
) -> str:
    """The branch a cloud session may push, or :class:`PushRefused` with the reason code.

    The order matters for the message the person sees: force first (the loudest mistake), then a name
    that is not a plain branch, then the default branch, then ownership. ``default_branches`` is every
    name the caller believes is protected (the checkout's own idea *and* the forge's answer).
    """
    raw = branch or ""
    if force or raw.startswith(("+", "--force", "-f")):
        raise PushRefused("push_force_refused", value=raw)
    name = raw.removeprefix("refs/heads/")
    if not _BRANCH.match(name) or ".." in name or "//" in name or name.endswith(("/", ".", ".lock")) or ":" in name:
        raise PushRefused("push_branch_invalid", value=raw)
    if name in {d.removeprefix("refs/heads/") for d in default_branches} or name in ("main", "master"):
        raise PushRefused("push_default_branch", value=name)
    prefix = session_branch_prefix(session_id)
    if not name.startswith(prefix) or len(name) == len(prefix):
        raise PushRefused("push_branch_not_owned", value=name, limit=prefix)
    return name


def scrub_secrets(text: str, *secrets: str | None) -> str:
    """Remove each secret, and any ``user:password@`` URL credential, from text bound for a log, an
    error or a stored status. Applied to every message that leaves this feature."""
    out = text or ""
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, "***")
    return re.sub(r"(https?://)[^/\s@]+@", r"\1***@", out)
