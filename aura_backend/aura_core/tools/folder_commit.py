"""``commit_folder_changes``: commit, and push, what the person changed themselves.

Every other git tool of a chat works in the chat's own copy of the project, where the person's uncommitted
files are not (``domain/folder_commit.py``). This one works in the folder they opened, which is why it asks
every time: no permission mode, saved rule or approved plan covers it (it is on the always-asks list,
``tools/permissions.py``), and the call they are shown, prepared by the server from what git says at that
moment, is the call that runs. If the folder is no longer as shown, nothing is committed.

It is the only way AURA puts anything on a default branch, by the owner's decision (Dec 30).
"""

from __future__ import annotations

import asyncio
from typing import Any, Mapping, Sequence

from ..domain.errors import ToolExecutionError
from ..domain.folder import is_secret_file
from ..domain.folder_commit import (
    COMMIT_TOOL, MAX_COMMIT_FILES, MAX_MESSAGE, FolderChanges, parse_changes, plain_message,
)
from ..domain.repository_identity import github_slug_of, without_credentials
from ..domain.tools import NETWORK_TAG, ToolCategory, ToolSensitivity
from ..observability.logging import get_logger
from ..ports.runtime import Tool, ToolContext
from .base import param, tool

__all__ = ["build_folder_commit_tools"]

logger = get_logger("tools.folder_commit")

_STATUS = ("git", "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", "--", ".")
#: A person may first be asked on their computer as well (the daemon's own approval), then hooks run.
_TIMEOUT_S = 900.0
_STEP_TIMEOUT_S = 300.0
#: The files' names on one command line: Windows allows 32,767 characters for all of it.
_MAX_NAMES_CHARS = 20_000
_DIFF_CHARS = 12_000
_MESSAGE_TIMEOUT_S = 20.0


def _error(message: str) -> ToolExecutionError:
    return ToolExecutionError(message, tool=COMMIT_TOOL)


def _count(files: Sequence[str]) -> str:
    return f"{len(files)} file{'' if len(files) == 1 else 's'}"


def _pathspecs(files: Sequence[str]) -> list[str]:
    # From the top of the repository, whichever folder of it is open, and with `[id].tsx` a name, not a pattern.
    return [f":(top,literal){name}" for name in files]


def build_folder_commit_tools(sandbox_runner: Any, sessions: Any, *, write_message: Any = None) -> list[Tool]:
    """``write_message`` is ``async (context, diff, files, earlier) -> str``: a message for the changes."""

    async def git(handle: Any, argv: Sequence[str], *, timeout_s: float = 15.0) -> Any:
        return await sandbox_runner.run(handle, list(argv), timeout_s=timeout_s)

    def said(result: Any) -> str:
        text = result.stderr.strip() or result.stdout.strip() or f"exit code {result.exit_code}"
        return without_credentials(text)[:300]

    async def folder(context: ToolContext) -> Any:
        return await sessions.live_handle(context)

    async def own_reading(handle: Any, diff_of: Sequence[str] = ()) -> Mapping[str, str] | None:
        """The computer's own reading of the folder, which asks nobody; ``None`` from an AURA there that is
        older than it, where each git command is run instead, and may be asked about one by one."""
        read = getattr(sandbox_runner, "folder_changes", None)
        return None if read is None else await read(handle, diff_of)

    async def changes_in(handle: Any, context: ToolContext) -> tuple[FolderChanges, str | None]:
        """What has changed, and where the remotes point when the computer read the folder itself."""
        own = await own_reading(handle)
        if own is not None:
            status = own["status"]
        else:
            try:
                result = await git(handle, _STATUS)
            except Exception as exc:
                if (context.metadata or {}).get("origin") == "remote":
                    raise _error(
                        "committing from the phone or the web needs a newer AURA on the computer. On the computer, "
                        "the person can ask in AURA there or use its Source Control panel") from exc
                raise
            if result.exit_code != 0:
                raise _error(f"git could not read the folder: {said(result)}")
            status = result.stdout
        try:
            found = parse_changes(status)
        except (IndexError, StopIteration, ValueError, RuntimeError) as exc:  # the computer cut a very long list
            raise _error("git's list of changed files could not be read; the person can commit in the Source "
                         "Control panel") from exc
        if not found.branch:
            raise _error("the folder is not on a branch; switch to one first")
        if found.conflicts:
            raise _error(f"{_count(found.conflicts)} still have merge conflicts to solve first")
        return found, None if own is None else own["remotes"]

    async def pushes_to(handle: Any, changes: FolderChanges, remotes: str | None) -> str:
        """The GitHub repository a push of this branch really goes to, or an error that says why not."""
        if remotes is None:
            remotes = (await git(handle, ["git", "remote", "-v"])).stdout
        urls = [line.split("\t", 1)[1].removesuffix(" (push)") for line in remotes.splitlines()
                if line.startswith("origin\t") and line.endswith(" (push)")]
        if not urls:
            raise _error("the folder has no 'origin' to push to, so it can only be committed (push: false)")
        slugs = {github_slug_of(without_credentials(url.strip())) for url in urls}
        if None in slugs or len(slugs) != 1:
            raise _error(f"origin is {', '.join(without_credentials(u) for u in urls)}, and only one github.com "
                         "repository can be pushed to from here; it can be committed (push: false)")
        if changes.upstream and changes.upstream != f"origin/{changes.branch}":
            raise _error(f"the branch {changes.branch} follows {changes.upstream}, not a branch of its own name "
                         "on origin, so it can only be committed (push: false)")
        if changes.behind:
            raise _error(f"GitHub has {changes.behind} commit{'' if changes.behind == 1 else 's'} on {changes.branch} "
                         "that this folder does not have. The person has to pull first")
        return str(slugs.pop())

    async def message_for(handle: Any, context: ToolContext, files: Sequence[str], new: frozenset[str]) -> str:
        """AURA's own message, from the changes. Never raises: which files changed is a message too."""
        if write_message is not None:
            try:
                shown = [f for f in files if f not in new and not is_secret_file(f)]
                own = await own_reading(handle, shown)
                if own is not None:
                    diff, earlier = own["diff"], own["earlier"]
                else:
                    ran = await git(handle, ["git", "diff", "HEAD", "--unified=1", "--", *_pathspecs(shown)]) if shown else None
                    diff = ran.stdout if ran is not None and ran.exit_code == 0 else ""
                    log = await git(handle, ["git", "log", "-5", "--format=%s"])
                    earlier = log.stdout if log.exit_code == 0 else ""
                wrote = await asyncio.wait_for(write_message(
                    context, diff[:_DIFF_CHARS], files, earlier.splitlines()), timeout=_MESSAGE_TIMEOUT_S)
                if wrote:
                    return str(wrote)
            except Exception:  # noqa: BLE001
                logger.info("no commit message was written; naming the files instead", exc_info=True)
        return plain_message(files)

    async def prepare(arguments: Mapping[str, Any], context: ToolContext) -> Mapping[str, Any]:
        handle = await folder(context)
        changes, remotes = await changes_in(handle, context)
        push = bool(arguments.get("push"))
        wanted = [str(p).strip().replace("\\", "/").removeprefix("./").rstrip("/") for p in arguments.get("paths") or ()]
        files = [f for f in changes.files if not wanted or any(f == w or f.startswith(f"{w}/") for w in wanted)]
        if not files and (wanted or not (push and (changes.ahead or not changes.upstream))):
            raise _error(
                ("none of those files has" if wanted else "the folder the person opened has no") + " uncommitted changes. "
                "What AURA changed in this chat is in the chat's own copy of the project, not here")
        if len(files) > MAX_COMMIT_FILES or sum(map(len, files)) > _MAX_NAMES_CHARS:
            raise _error(f"{len(files)} files have changed, too many to show on one card. The person can commit "
                         "them in the Source Control panel, or name some of them")
        repo = await pushes_to(handle, changes, remotes) if push else ""
        message = str(arguments.get("message") or "").strip()
        if files and not message:
            message = await message_for(handle, context, files, changes.new)
        return {
            "message": message, "push": push, "files": files, "branch": changes.branch, "repo": repo,
            "earlier_commits": changes.ahead if push else 0,
        }

    @tool(
        COMMIT_TOOL,
        "Commit the person's OWN uncommitted changes in the folder they opened, and push them when `push` is "
        "true. Use it when they ask to commit or push their changes; plan nothing before it. The server lists "
        "the files, the branch and where it goes, and the person approves that card. Takes `message` only when "
        "they gave the words, and `paths` only when they named files. Returns what was committed and pushed. "
        "Not for what you changed in this chat (use git_commit and git_push).",
        param("message", "string", "The commit message, only when the person gave one.", required=False,
              max_length=MAX_MESSAGE),
        param("push", "boolean", "Also push the branch to GitHub.", required=False, default=False),
        param("paths", "array", "Only these files or folders, when the person named them.", required=False,
              item_type="string"),
        param("files", "array", "The files to commit.", required=False, item_type="string"),
        param("branch", "string", "The branch they are on.", required=False, max_length=250),
        param("repo", "string", "The GitHub repository the push goes to.", required=False, max_length=250),
        param("earlier_commits", "integer", "Commits made before that the push sends too.", required=False),
        category=ToolCategory.DEVELOPMENT, sensitivity=ToolSensitivity.CONFIDENTIAL, side_effecting=True,
        required_capability="engineer_agent", timeout_s=_TIMEOUT_S, tags=(NETWORK_TAG,),
        audit_target=("repo", "branch", "files"), prepare=prepare,
        server_filled=("files", "branch", "repo", "earlier_commits"),
    )
    async def commit_folder_changes(
        context: ToolContext, message: str = "", push: bool = False, paths: list | None = None,
        files: list | None = None, branch: str = "", repo: str = "", earlier_commits: int = 0,
    ) -> str:
        if files is None or not branch or (files and not message.strip()) or (push and not repo):
            raise _error("the call was not prepared, so nothing was committed")
        handle = await folder(context)
        now, remotes = await changes_in(handle, context)
        gone = [f for f in files if f not in now.files]
        if now.branch != branch or gone or (push and (
                now.ahead != earlier_commits or (await pushes_to(handle, now, remotes)).lower() != repo.lower())):
            raise _error("the folder has changed since the person was asked, so nothing was committed or pushed. "
                         "Ask them again")
        committed_as = f"Committed {_count(files)} to {branch} in the person's folder"
        about = f": {message.strip().splitlines()[0]}" if files else ""
        pushed_as = f"Pushed {branch} to {repo}" + (
            f", with {earlier_commits} earlier commit{'' if earlier_commits == 1 else 's'}" if earlier_commits else "")
        done: list[str] = []
        if remotes is not None:
            # The computer does it all itself: asked about once there, checked once more, then done.
            result = await sandbox_runner.commit_changes(handle, {
                "files": files, "message": message, "branch": branch, "push": push, "repo": repo,
                "earlier_commits": earlier_commits, "remotes": remotes}, timeout_s=_TIMEOUT_S - 30)
            if files:
                done.append(committed_as + (f" ({result['commit']})" if result["commit"] else "") + about)
            if result["skipped_checks"]:
                done.append("The project's own git checks did not run, because this folder is not trusted there or "
                            f"commands from the phone are off: {', '.join(result['skipped_checks'])}")
            if push and not result["pushed"]:
                raise _error(". ".join([*done, f"The push to {repo} did not go through: "
                                        + without_credentials(str(result["problem"] or "git said no"))[:300]]))
            return ". ".join([*done, *([pushed_as] if push else [])]) + "."
        if files:
            new = [f for f in files if f in now.new]
            if new:
                added = await git(handle, ["git", "add", "--", *_pathspecs(new)], timeout_s=_STEP_TIMEOUT_S)
                if added.exit_code != 0:
                    raise _error(f"nothing was committed. git add failed: {said(added)}")
            # `--only` commits these files as they are and leaves anything else staged where it was.
            committed = await git(handle, ["git", "commit", "-m", message, "--only", "--", *_pathspecs(files)],
                                  timeout_s=_STEP_TIMEOUT_S)
            if committed.exit_code != 0:
                raise _error(f"nothing was committed. git commit failed: {said(committed)}")
            last = await git(handle, ["git", "log", "-1", "--format=%h"])
            done.append(committed_as + (
                f" ({last.stdout.strip()})" if last.exit_code == 0 and last.stdout.strip() else "") + about)
        if push:
            ref = f"refs/heads/{branch}"
            try:
                pushed = await git(
                    handle, ["git", "push", *(() if now.upstream else ("--set-upstream",)), "--", "origin", f"{ref}:{ref}"],
                    timeout_s=_STEP_TIMEOUT_S)
                problem = None if pushed.exit_code == 0 else said(pushed)
            except Exception as exc:  # noqa: BLE001 -- the commit is made; saying only "failed" would hide it
                problem = str(getattr(exc, "message", None) or exc)[:300]
            if problem is not None:
                raise _error(". ".join([*done, f"The push to {repo} did not go through: {problem}"]))
            done.append(pushed_as)
        return ". ".join(done) + "."

    return [commit_folder_changes]
