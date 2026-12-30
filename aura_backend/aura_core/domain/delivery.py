"""Where a project task's finished code goes, and the branch the agents work on.

Owner decisions (audit report ``audit-reports/engineer-task-to-delivery-objective-compliance-audit.md``,
§10):

* D-2: the agents' branch is ``aura/<task-id>-<short-name>``;
* D-4: with a repository the code is delivered as a pull request (always a draft, D-1); without
  one, a cloud run delivers a ZIP and a desktop run leaves the code in the user's own folder.

This module only *names* those things. Nothing here opens a pull request or writes an archive.
Standard library only (``domain`` layer).
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

__all__ = [
    "BRANCH_PATTERN", "PLACE_KEY", "REPO_PATTERN", "SERVER_PLACES", "TARGETS", "Delivery", "agent_branch_name", "build_workspace_zip", "chat_repo_note",
    "delivery_note",
    "is_repo_name",
    "is_valid_branch",
]

#: ``owner/name`` on GitHub.
REPO_PATTERN = r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$"
#: A plain branch name: no leading ``-`` (option injection), no ``..``, no trailing ``/`` or ``.``.
BRANCH_PATTERN = r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}(?<![./])$"
_BRANCH_RE = re.compile(BRANCH_PATTERN)


def is_valid_branch(name: str) -> bool:
    """Whether ``name`` is a plain branch name (Python ``re``: the pattern uses look-arounds, which
    pydantic's Rust regex engine refuses, so request models check with this instead)."""
    return bool(_BRANCH_RE.fullmatch(name))


#: Where the Engineer works (D-3): AURA's sandbox, the person's own computer, or GitHub alone -- its
#: files, branches and pull requests through the person's connection, with nothing run anywhere.
TARGETS = ("cloud", "desktop", "github")
#: The places that are never the person's computer, however many of theirs are connected.
SERVER_PLACES = frozenset({"cloud", "github"})
#: The key under which a turn's place rides ``ToolContext.metadata``.
PLACE_KEY = "place"

_TASK_ID_CHARS = 8
_SHORT_NAME_CHARS = 40


def agent_branch_name(task_id: str, goal: str) -> str:
    """``aura/<first 8 of the task id>-<slug of the goal's first line>`` (D-2).

    The slug keeps ``[a-z0-9]``, joins everything else into single dashes, is cut to 40
    characters without a trailing dash, and is ``task`` when nothing is left (a goal written
    entirely in another script, for example)."""
    ident = re.sub(r"[^0-9a-z]", "", task_id.lower())[:_TASK_ID_CHARS]
    if not ident:
        raise ValueError("a task id must contain letters or digits")
    first_line = next((line for line in goal.splitlines() if line.strip()), "")
    slug = re.sub(r"[^a-z0-9]+", "-", first_line.lower()).strip("-")
    slug = slug[:_SHORT_NAME_CHARS].rstrip("-") or "task"
    return f"aura/{ident}-{slug}"


@dataclass(frozen=True, slots=True)
class Delivery:
    """A task's delivery intent: the repository and base branch, if any, and where it runs."""

    repo: str | None
    base: str | None
    target: str = "cloud"

    def __post_init__(self) -> None:
        if self.target not in TARGETS:
            raise ValueError(f"target must be one of {TARGETS}")
        if self.target == "github" and not self.repo:
            raise ValueError("target github needs a repo")

    @property
    def mode(self) -> str:
        """``pull_request`` with a repository; else ``zip`` (cloud) or ``folder`` (desktop)."""
        if self.repo:
            return "pull_request"
        return "zip" if self.target == "cloud" else "folder"

    def to_dict(self, task_id: str, goal: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "repo": self.repo, "base": self.base, "target": self.target, "mode": self.mode,
        }
        if self.repo:
            body["agent_branch"] = agent_branch_name(task_id, goal)
        return body

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Delivery":
        return cls(
            repo=data.get("repo") or None,
            base=data.get("base") or None,
            target=str(data.get("target") or "cloud"),
        )


#: ZIP entries carry a fixed timestamp so the same files always give the same bytes.
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def build_workspace_zip(files: Sequence[tuple[str, str]]) -> bytes:
    """A deflated ZIP of ``(path, text)`` pairs, in path order, UTF-8, deterministic."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in sorted(files):
            info = zipfile.ZipInfo(path, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, text.encode("utf-8"))
    return buffer.getvalue()


def is_repo_name(repo: str | None) -> bool:
    """Whether ``repo`` is a plain ``owner/name``, so nothing a request smuggles in reaches a prompt."""
    return bool(repo) and re.fullmatch(REPO_PATTERN, repo or "") is not None


def chat_repo_note(repo: str | None) -> str:
    """The server's own line to the Engineer's planner naming the repository the person chose for
    this chat (the chat screen's Repository button). Empty for no repo or one that is not a plain
    ``owner/name``, so nothing a request smuggles in reaches the plan as text."""
    if not is_repo_name(repo):
        return ""
    return (
        f"Repository: the person chose the GitHub repository {repo} for this chat. Use it for "
        "repository work unless the person names another one; the GitHub tools use it when a "
        "call names no repo. \"The website\", \"the app\", \"the project\" and words like them mean this "
        "repository, so look there first and do not ask which they mean."
    )


def delivery_note(delivery: Mapping[str, Any] | None) -> str:
    """The server's own instruction to the Engineer's planner on how this task is delivered
    (ADR-063). Written here, not by a model, and enforced by the tools whatever the plan says."""
    if not delivery:
        return ""
    mode = delivery.get("mode")
    if mode == "pull_request":
        branch = delivery.get("agent_branch") or "the task's branch"
        base = delivery.get("base")
        into = base or "the repository's default branch"
        start = base or "the default branch"
        if delivery.get("continues"):
            # A follow-up in an ongoing build: the branch, and usually its draft pull request,
            # already exist from the earlier turns. Pushing updates that pull request.
            return (
                f"Delivery: this continues an earlier build on the branch {branch} in "
                f"{delivery.get('repo')}. When the work is done and its tests pass, put it on "
                f"{branch} with github_commit_files or git_push (create it from {start} only if it "
                "no longer exists). A draft pull request from that branch may already be open, and "
                "pushing updates it; open one with github_create_draft_pull_request from "
                f"{branch} into {into} only if none is open. The person confirms each push, commit "
                "and pull request."
            )
        return (
            f"Delivery: when the work is done and its tests pass, put it on the branch {branch} "
            f"in {delivery.get('repo')} (create it from {start} if it does not exist), with "
            f"github_commit_files or git_push to {branch}, then open a draft pull request from "
            f"{branch} into {into} with github_create_draft_pull_request. The person confirms "
            "each push, commit and pull request."
        )
    if mode == "zip":
        return (
            "Delivery: when the work is done and verified, call package_workspace as the last step, "
            "so the person can download the project as a ZIP."
        )
    return (
        "Delivery: the files are written straight into the person's own folder on their computer; "
        "there is nothing to push or package."
    )
