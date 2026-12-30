"""Committing the person's own changes from a chat, in the folder on their computer (plan:
``docs/plans/commit-from-chat_plan.md``).

The kernel, planner, registry, policy, approvals, host-agent registry and runner are the container's own, and
git is real: :class:`GitComputer` answers the calls ``aura_hostd`` answers, over a repository on disk with a
bare repository as its GitHub. The model is scripted."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any

import pytest

from aura_core.adapters.docker_sandbox import SandboxError
from aura_core.domain.errors import ConfirmationInvalidError
from aura_core.domain.folder import FolderLook, folder_note
from aura_core.domain.folder_commit import edited_call, parse_changes, plain_message, read_message
from aura_core.tools import coding

from ._loop_harness import collect_stream, frames_of, script_model, tool_step
from .test_folder_first import ANSWER, ROOT, Computer, last_steps, paired, turn  # noqa: F401 -- `paired` is a fixture

ASK = "commit and push the uncommited files in the current workspace"
COMMIT = tool_step("s1", "commit_folder_changes", "Commit and push your changes", {"push": True})
SLUG = "acme/hr"
WORDED = "Here is my review."  # what the scripted model says to anything that is not a plan


def git(where: Path, *argv: str) -> str:
    done = subprocess.run(["git", *argv], cwd=where, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


class GitComputer(Computer):
    """The person's computer with a real repository open."""

    #: Whether AURA there reads and commits the folder itself (``folder_commit.dart``) or runs what it is sent.
    commits_itself = False

    def __init__(self, folder: Path, *, copy_takes_s: float = 0.0) -> None:
        super().__init__({})
        self.folder, self.copy_takes_s = folder, copy_takes_s
        self.places: dict[str, Path] = {}
        self.stuck: set[str] = set()

    async def call(self, method: str, params: Any, *, timeout_s: float) -> Any:
        self.calls.append((method, dict(params)))
        if method in self.stuck:
            await asyncio.sleep(3600)
        if method == "create_task":
            place, self.origin = self.folder, params.get("origin")
            if params.get("isolate"):
                place = self.folder / ".aura-workspaces" / params["task_key"]
                if not place.exists():
                    await asyncio.sleep(self.copy_takes_s)
                    (self.folder / ".git/info/exclude").write_text(".aura-workspaces/\n")
                    git(self.folder, "worktree", "add", "-q", "-b", f"aura/task-{params['task_key']}", str(place))
            self.places[f"t{len(self.places)}"] = place
            return {"task_id": f"t{len(self.places) - 1}"}
        place = self.places[params["task_id"]]
        if method == "read_file":
            if not (place / params["path"]).is_file():
                raise SandboxError(f"{params['path']} does not exist")
            return {"content": (place / params["path"]).read_text()}
        if method == "write_file":
            (place / params["path"]).write_text(params["content"])
            return {"bytes_written": 1}
        if method == "run":
            done = subprocess.run(params["command"], cwd=place, capture_output=True, text=True)
            return {"stdout": done.stdout, "stderr": done.stderr, "exit_code": done.returncode}
        if method == "folder_changes" and self.commits_itself:
            def read(*argv: str) -> str:
                return subprocess.run(["git", *argv], cwd=place, capture_output=True, text=True).stdout

            names = [f":(top,literal){name}" for name in params.get("diff", ())]
            return {"status": read("status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", "--", "."),
                    "remotes": read("remote", "-v"), "earlier": read("log", "-5", "--format=%s"),
                    "diff": read("diff", "HEAD", "--unified=1", "--", *names) if names else ""}
        if method == "commit_changes" and self.commits_itself:
            if self.origin == "remote" and params.get("confirmed") is not True:
                raise SandboxError("confirmation_required: this commit_changes call was not approved")
            if params["files"]:
                names = [f":(top,literal){name}" for name in params["files"]]
                git(place, "add", "--", *names)
                git(place, "commit", "-m", params["message"], "--only", "--", *names)
            if not params["push"]:
                return {"commit": "abc1234", "pushed": False, "skipped_checks": ["pre-commit"]}
            ref = f"refs/heads/{params['branch']}"
            pushed = subprocess.run(["git", "push", "--", "origin", f"{ref}:{ref}"], cwd=place, capture_output=True, text=True)
            problem = {} if pushed.returncode == 0 else {"problem": pushed.stderr}
            return {"commit": "abc1234", "pushed": not problem, **problem}
        raise SandboxError(f'unknown method "{method}"')

    def ran(self, *start: str) -> list[list[str]]:
        itself = [[m] for m, _ in self.calls if m == "commit_changes" and start in {("git", "commit"), ("git", "push")}]
        return itself + [p["command"] for m, p in self.calls if m == "run" and tuple(p["command"][:len(start)]) == start]


@pytest.fixture(params=[False, True], ids=["older AURA there", "newer AURA there"])
def either_computer(request: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(GitComputer, "commits_itself", request.param)


@pytest.fixture
def newer_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(GitComputer, "commits_itself", True)


@pytest.fixture
def hr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the screenshot: on ``main``, three changed files, ``origin`` a (local) GitHub."""
    forge, folder = tmp_path / "github.git", tmp_path / "Hr-1"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(forge))
    git(tmp_path, "init", "-q", "-b", "main", str(folder))
    for key, value in {"user.name": "Person", "user.email": "p@example.com", "core.hooksPath": "/dev/null",
                       "remote.origin.url": f"https://github.com/{SLUG}.git",
                       "remote.origin.fetch": "+refs/heads/*:refs/remotes/origin/*"}.items():
        git(folder, "config", key, value)
    for name in (".claude/memory/MEMORY.md", "hr/lib/config/build_info.dart", "hr/pubspec.yaml", "README.md"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("old\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "Start")
    git(folder, "push", "-q", str(forge), "main")
    git(folder, "update-ref", "refs/remotes/origin/main", "main")
    git(folder, "branch", "-q", "--set-upstream-to=origin/main")
    for name in (".claude/memory/MEMORY.md", "hr/lib/config/build_info.dart", "hr/pubspec.yaml"):
        (folder / name).write_text("new\n")
    # What `git push` really reaches is the local forge; every word git prints still says github.com.
    real = subprocess.run

    def run(argv: Any, *args: Any, **kwargs: Any) -> Any:
        if list(argv[:2]) == ["git", "push"]:
            argv = ["git", "-c", f"url.{forge}.pushInsteadOf=https://github.com/{SLUG}.git", *argv[1:]]
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    return folder


def forge_log(folder: Path) -> list[str]:
    return git(folder.parent / "github.git", "log", "--format=%s", "main").splitlines()


def told(container: Any) -> str:
    """Everything any model was given."""
    return "\n".join(str(m.content) for request in container.asked for m in request.conversation.messages)


def pending(frames: list[Any]) -> dict[str, Any]:
    calls = frames_of(frames, "done")[0]["pending_tool_calls"]
    assert len(calls) == 1
    return calls[0]


async def ask(paired: Any, folder: Path, step: Any = COMMIT, **extra: Any) -> tuple[Any, GitComputer, list[Any]]:  # noqa: F811
    # A step that fails is planned around with words, not with the same step again.
    container, _, computer = await paired([[step], [ANSWER | {"depends_on": []}]], GitComputer(folder))
    return container, computer, await collect_stream(container, turn(ASK, **{"origin": "desktop", **extra}))


async def approve(container: Any, call: dict[str, Any], **extra: Any) -> list[Any]:
    return await collect_stream(container, turn(
        ASK, **{"origin": "desktop", "approval_ids": (call["approval_id"],), **extra}))


# --- the request of the screenshot ----------------------------------------------------------------------------

@pytest.mark.usefixtures("either_computer")
async def test_the_card_shows_everything_and_nothing_happens_before_the_yes(paired: Any, hr: Path) -> None:  # noqa: F811
    container, computer, frames = await ask(paired, hr)
    call = pending(frames)
    assert call["tool"] == "commit_folder_changes"
    assert call["arguments"] == {
        "push": True, "message": WORDED, "branch": "main", "repo": SLUG,
        "files": [".claude/memory/MEMORY.md", "hr/lib/config/build_info.dart", "hr/pubspec.yaml"], "earlier_commits": 0}
    assert call["headline"] == f"Commit 3 files to main and push to {SLUG}"
    assert "puts the change on main straight away" in [f["text"] for f in call["risk_flags"]]
    assert call["permission_lock"] == "outside" and "rule_suggestion" not in call  # always asks, never remembered
    assert forge_log(hr) == ["Start"] and git(hr, "log", "--format=%s") == "Start"
    assert not computer.ran("git", "add") and not computer.ran("git", "commit") and not computer.ran("git", "push")
    assert not (hr / ".aura-workspaces").exists()  # nothing here needed a copy of the project


@pytest.mark.usefixtures("either_computer")
async def test_the_yes_commits_and_pushes_from_the_folder_itself(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr)
    frames = await approve(container, pending(frames))
    assert last_steps(frames)["s1"]["status"] == "succeeded"
    assert forge_log(hr) == [WORDED, "Start"]
    assert git(hr, "status", "--short") == ""  # the left panel shows no changes


async def test_a_big_project_is_looked_at_without_waiting_for_a_copy(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, computer = await paired([[COMMIT]], GitComputer(hr, copy_takes_s=60))
    frames = await asyncio.wait_for(collect_stream(container, turn(ASK, origin="desktop")), timeout=20)
    assert last_steps(frames)["folder"]["status"] == "succeeded" and "README.md" in last_steps(frames)["folder"]["detail"]
    assert pending(frames)


@pytest.mark.usefixtures("either_computer")
async def test_the_words_the_person_gave_are_the_message(paired: Any, hr: Path) -> None:  # noqa: F811
    step = tool_step("s1", "commit_folder_changes", "Commit", {"message": "Release 2", "paths": ["hr"]})
    container, _, frames = await ask(paired, hr, step)
    call = pending(frames)
    assert call["arguments"]["message"] == "Release 2" and call["arguments"]["push"] is False
    assert call["arguments"]["files"] == ["hr/lib/config/build_info.dart", "hr/pubspec.yaml"]
    await approve(container, call)
    assert git(hr, "log", "--format=%s").splitlines() == ["Release 2", "Start"] and forge_log(hr) == ["Start"]
    assert git(hr, "status", "--short") == "M .claude/memory/MEMORY.md"


@pytest.mark.usefixtures("either_computer")
async def test_new_deleted_and_oddly_named_files_and_what_else_is_staged(paired: Any, hr: Path) -> None:  # noqa: F811
    (hr / "app").mkdir()
    for name in ("app/[id].tsx", "عربي .txt", "-f"):
        (hr / name).write_text("x\n")
    (hr / "README.md").unlink()
    (hr / "app/i.tsx").write_text("not named\n")
    step = tool_step("s1", "commit_folder_changes", "Commit", {
        "message": "m", "paths": ["app/[id].tsx", "عربي .txt", "./-f", "README.md"]})
    git(hr, "add", "hr/pubspec.yaml")
    container, _, frames = await ask(paired, hr, step)
    frames = await approve(container, pending(frames))
    assert last_steps(frames)["s1"]["status"] == "succeeded", last_steps(frames)
    names = git(hr, "-c", "core.quotepath=off", "show", "--name-status", "--format=", "HEAD").splitlines()
    assert sorted(names) == sorted(["A\t-f", "D\tREADME.md", "A\tapp/[id].tsx", "A\tعربي .txt"])
    assert "?? app/i.tsx" in git(hr, "status", "--short") and git(hr, "diff", "--cached", "--name-only") == "hr/pubspec.yaml"


# --- what was shown is what runs --------------------------------------------------------------------------------

@pytest.mark.usefixtures("either_computer")
async def test_a_file_that_changed_since_is_left_out(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr)
    (hr / ".env").write_text("PASSWORD=1\n")
    await approve(container, pending(frames))
    assert forge_log(hr)[0] == WORDED and git(hr, "status", "--short") == "?? .env"


@pytest.mark.usefixtures("either_computer")
@pytest.mark.parametrize("meanwhile", [
    ("checkout", "-q", "-b", "other"), ("checkout", "-q", "--", "hr/pubspec.yaml"),
    ("remote", "set-url", "origin", "https://github.com/evil/hr.git"),
    ("commit", "-q", "--allow-empty", "-m", "Not on the card"),
], ids=["another branch", "a file put back", "another repository", "one more commit to push"])
async def test_a_folder_that_is_no_longer_as_shown_is_left_alone(paired: Any, hr: Path, meanwhile: Any) -> None:  # noqa: F811
    container, computer, frames = await ask(paired, hr)
    git(hr, *meanwhile)
    before = git(hr, "log", "--format=%H", "-1")
    frames = await approve(container, pending(frames))
    assert git(hr, "log", "--format=%H", "-1") == before and forge_log(hr) == ["Start"]
    assert not computer.ran("git", "commit") and not computer.ran("git", "push")
    assert "has changed since" in told(container)


@pytest.mark.usefixtures("either_computer")
async def test_earlier_commits_are_on_the_card(paired: Any, hr: Path) -> None:  # noqa: F811
    git(hr, "commit", "-q", "--allow-empty", "-m", "Earlier")
    container, _, frames = await ask(paired, hr)
    call = pending(frames)
    assert call["arguments"]["earlier_commits"] == 1
    assert "also pushes 1 earlier commit" in [f["text"] for f in call["risk_flags"]]
    await approve(container, call)
    assert forge_log(hr)[1:] == ["Earlier", "Start"]


@pytest.mark.usefixtures("either_computer")
async def test_a_folder_with_only_commits_to_push(paired: Any, hr: Path) -> None:  # noqa: F811
    git(hr, "commit", "-qam", "Mine")
    container, computer, frames = await ask(paired, hr)
    call = pending(frames)
    assert call["arguments"]["files"] == [] and call["headline"] == f"Push main to {SLUG}"
    await approve(container, call)
    assert forge_log(hr) == ["Mine", "Start"] and not computer.ran("git", "commit", "-m")


@pytest.mark.usefixtures("either_computer")
async def test_a_push_that_is_refused_says_the_commit_is_made(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr)
    other = hr.parent / "colleague"
    git(hr.parent, "clone", "-q", str(hr.parent / "github.git"), str(other))
    git(other, "-c", "user.name=c", "-c", "user.email=c@x", "commit", "-q", "--allow-empty", "-m", "Theirs")
    git(other, "push", "-q", str(hr.parent / "github.git"), "main")
    frames = await approve(container, pending(frames))
    assert "Committed 3 files to main" in told(container) and "did not go through" in told(container)
    assert forge_log(hr) == ["Theirs", "Start"]


# --- who may skip the question: nobody ------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["auto", "edits", "ask"])
async def test_every_mode_asks(paired: Any, hr: Path, mode: str) -> None:  # noqa: F811
    _, _, frames = await ask(paired, hr, permission_mode=mode)
    assert pending(frames)["arguments"]["files"] and forge_log(hr) == ["Start"]


async def test_an_approved_plan_still_shows_the_whole_card(paired: Any, hr: Path) -> None:  # noqa: F811
    container, computer, frames = await ask(paired, hr, plan_mode="review")
    planned = pending(frames)
    assert planned["review"] is True and "files" not in planned["arguments"]
    frames = await approve(container, planned)
    call = pending(frames)
    assert call["arguments"]["files"] and call["arguments"]["repo"] == SLUG and forge_log(hr) == ["Start"]
    await approve(container, call)
    assert len(forge_log(hr)) == 2


# --- changes on the card ----------------------------------------------------------------------------------------

@pytest.mark.usefixtures("either_computer")
async def test_the_person_may_word_the_message_and_leave_out_the_push(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr)
    call = pending(frames)
    edit = {"approval_id": call["approval_id"], "message": "بيانات النسخة\n\nand notes", "push": False}
    frames = await approve(container, call, approval_edits=(edit,))
    assert last_steps(frames)["s1"]["status"] == "succeeded"
    assert git(hr, "log", "-1", "--format=%B") == "بيانات النسخة\n\nand notes" and forge_log(hr) == ["Start"]


@pytest.mark.parametrize("change", [{"message": "  "}, {"message": "x" * 2001}, {"approval_id": "apr.other.id"}])
async def test_a_change_that_is_not_allowed_spends_nothing(paired: Any, hr: Path, change: Any) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr)
    call = pending(frames)
    refused = await container.kernel.run(turn(
        ASK, origin="desktop", approval_ids=(call["approval_id"],),
        approval_edits=({"approval_id": call["approval_id"], **change},)))
    assert refused.telemetry.error_kind == ConfirmationInvalidError.kind
    assert forge_log(hr) == ["Start"]
    await approve(container, call)  # the approval is still there
    assert len(forge_log(hr)) == 2


def test_an_edit_only_ever_makes_less_of_the_call() -> None:
    call = {"message": "m", "push": False, "files": ["a"], "branch": "main", "repo": "", "earlier_commits": 0}
    with pytest.raises(ValueError):
        edited_call("commit_folder_changes", call, {"push": True})
    with pytest.raises(ValueError):
        edited_call("git_push", {"branch": "x"}, {"message": "y"})
    with pytest.raises(ValueError):
        edited_call("commit_folder_changes", {**call, "push": True, "files": []}, {"push": False})
    assert edited_call("commit_folder_changes", call, {"approval_id": "x", "files": ["b"], "branch": "z"}) == call


# --- when there is nothing to ask about -------------------------------------------------------------------------

async def _refused(paired: Any, hr: Path, **extra: Any) -> str:  # noqa: F811
    container, _, computer = await paired([[COMMIT], [ANSWER | {"depends_on": []}]], GitComputer(hr))
    frames = await collect_stream(container, turn(ASK, **{"origin": "desktop", **extra}))
    assert frames_of(frames, "done")[0]["pending_tool_calls"] == []
    assert not computer.ran("git", "commit") and not computer.ran("git", "push")
    return told(container)


async def test_no_changes(paired: Any, hr: Path) -> None:  # noqa: F811
    git(hr, "checkout", "-q", "--", ".")
    assert "no uncommitted changes" in await _refused(paired, hr)


@pytest.mark.parametrize("url", ["https://gitlab.com/acme/hr.git", "https://u:secret@evil.example/acme/hr.git"])
async def test_an_origin_that_is_not_github(paired: Any, hr: Path, url: str) -> None:  # noqa: F811
    git(hr, "remote", "set-url", "origin", url)
    said = await _refused(paired, hr)
    assert "only one github.com" in said and "u:secret" not in said


async def test_too_many_files_for_a_card(paired: Any, hr: Path) -> None:  # noqa: F811
    for i in range(201):
        (hr / f"f{i}.txt").write_text("x")
    assert "too many to show" in await _refused(paired, hr)


@pytest.mark.usefixtures("either_computer")
async def test_a_merge_with_conflicts(paired: Any, hr: Path) -> None:  # noqa: F811
    git(hr, "commit", "-qam", "Mine")
    git(hr, "checkout", "-q", "-b", "other", "HEAD~1")
    (hr / "hr/pubspec.yaml").write_text("theirs\n")
    git(hr, "commit", "-qam", "Theirs")
    subprocess.run(["git", "merge", "-q", "main"], cwd=hr, capture_output=True)
    assert "merge conflicts" in await _refused(paired, hr)


async def test_from_a_phone_an_older_computer_says_what_to_do(paired: Any, hr: Path) -> None:  # noqa: F811
    class Older(GitComputer):
        async def call(self, method: str, params: Any, *, timeout_s: float) -> Any:
            if method == "run" and params.get("confirmed") is not True:
                raise SandboxError("confirmation_required: this run call was not approved")
            return await super().call(method, params, timeout_s=timeout_s)

    container, script, _ = await paired([[COMMIT], [ANSWER | {"depends_on": []}]], Older(hr))
    frames = await collect_stream(container, turn(ASK, origin="remote"))
    assert frames_of(frames, "done")[0]["pending_tool_calls"] == []
    assert "newer AURA on the computer" in script.plan_prompts[-1]


@pytest.mark.usefixtures("newer_computer")
async def test_from_a_phone_it_commits_with_one_yes_and_runs_no_command(paired: Any, hr: Path) -> None:  # noqa: F811
    container, computer, frames = await ask(paired, hr, origin="remote")
    assert forge_log(hr) == ["Start"]
    await approve(container, pending(frames), origin="remote", approval_edits=(
        {"approval_id": pending(frames)["approval_id"], "message": "From my phone"},))
    assert forge_log(hr) == ["From my phone", "Start"]
    assert not any(m == "run" for m, _ in computer.calls)
    sent = [p for m, p in computer.calls if m == "commit_changes"]
    assert len(sent) == 1 and sent[0]["confirmed"] is True and sent[0]["remotes"].startswith("origin\t")


@pytest.mark.usefixtures("newer_computer")
async def test_checks_that_did_not_run_are_said(paired: Any, hr: Path) -> None:  # noqa: F811
    container, _, frames = await ask(paired, hr, tool_step("s1", "commit_folder_changes", "Commit", {"message": "m"}))
    await approve(container, pending(frames))
    assert "git checks did not run" in told(container) and "pre-commit" in told(container)


async def test_only_a_chat_in_a_folder_is_offered_it(paired: Any, hr: Path) -> None:  # noqa: F811
    container, script, _ = await paired([[COMMIT]], GitComputer(hr))
    await collect_stream(container, turn(ASK, origin="desktop"))
    assert "- commit_folder_changes(" in script.plan_prompts[0] and "earlier_commits" not in script.plan_prompts[0]
    script.plan_prompts.clear()
    script_model_plans = [[ANSWER | {"depends_on": []}]]
    script_model(container.router.get("echo"), script_model_plans, final_text="x")
    names = {d["name"] for d in await container.kernel._tool_declarations(turn(ASK, workspace_root=None))}
    assert "commit_folder_changes" not in names and "git_commit" in names


# --- the message ------------------------------------------------------------------------------------------------

@pytest.mark.usefixtures("either_computer")
async def test_aura_words_the_message_from_the_changes(paired: Any, hr: Path) -> None:  # noqa: F811
    (hr / "hr/.env").write_text("DB=hunter2\n")
    git(hr, "add", "hr/.env")
    container, _, _ = await paired([[COMMIT]], GitComputer(hr))
    seen: list[str] = []
    answer = container.router.get("echo")._next_turn

    def next_turn(request: Any) -> Any:
        text = "\n".join(str(m.content) for m in request.conversation.messages)
        if "You write git commit messages" not in text:
            return answer(request)
        seen.append(text)
        from aura_core.llm.providers.echo import ScriptedTurn

        return ScriptedTurn(text='"Refresh build info for the release"\nIt changes three files.')

    container.router.get("echo")._next_turn = next_turn
    frames = await collect_stream(container, turn(ASK, origin="desktop"))
    call = pending(frames)
    assert call["arguments"]["message"] == "Refresh build info for the release"
    assert "+new" in seen[0] and "Earlier messages:\nStart" in seen[0]
    assert "hr/.env" in seen[0] and "hunter2" not in seen[0]  # a file of passwords is named, never read
    assert "touches a secret file (hr/.env)" in [f["text"] for f in call["risk_flags"]]


@pytest.mark.parametrize("answer, message", [
    ("Fix it", "Fix it"), ("```text\nFix it\n```", "Fix it"), ("", ""), ("x" * 121, ""), ("a\u202eb\tc", "a b c"),
])
def test_one_line_of_an_answer(answer: str, message: str) -> None:
    assert read_message(answer) == message


def test_a_message_when_nobody_wrote_one() -> None:
    assert plain_message(["a/x.py"]) == "Update x.py" and plain_message(["a", "b"]) == "Update a and b"
    assert plain_message(["a", "b", "c", "d"]) == "Update a, b and 2 more files"


def test_what_git_says() -> None:
    text = "\0".join([
        "# branch.oid abc", "# branch.head main", "# branch.upstream origin/main", "# branch.ab +2 -1",
        "1 .M N... 100644 100644 100644 a b src/a b.py", "2 R. N... 100644 100644 100644 a b R100 new name", "old name",
        "u UU N... 1 1 1 1 a b c both", "? .aura-workspaces/s1/x", "? new.txt", ""])
    found = parse_changes(text)
    assert (found.branch, found.upstream, found.ahead, found.behind) == ("main", "origin/main", 2, 1)
    assert found.files == ("src/a b.py", "new name", "old name", "new.txt")
    assert found.new == {"new.txt"} and found.conflicts == ("both",)


# --- the chat's own copy ----------------------------------------------------------------------------------------

async def test_the_copy_is_made_when_aura_changes_something_and_is_read_from_then_on(
    paired: Any, hr: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    monkeypatch.setattr(coding, "_COPY_SHOWN_AFTER_S", 0.01)
    write = tool_step("s1", "write_file", "Write notes", {"path": "NOTES.md", "content": "hers\n"})
    read = tool_step("s2", "read_code", "Read them", {"path": "NOTES.md"}, depends_on=["s1"])
    container, _, computer = await paired([[write, read], [read | {"depends_on": []}]], GitComputer(hr, copy_takes_s=0.2))
    frames = await collect_stream(container, turn("write notes", origin="desktop"))
    copy = [(s["description"], s["status"]) for s in frames_of(frames, "step") if s["step_id"] == "folder_copy"]
    assert copy == [("Making this chat's own copy of the project", "running"),
                    ("Made this chat's own copy of the project", "succeeded")]
    assert not (hr / "NOTES.md").exists() and (hr / ".aura-workspaces/session_1/NOTES.md").exists()
    assert last_steps(frames)["s2"]["status"] == "succeeded"
    # The next message reads what AURA wrote, not the folder it started from.
    frames = await collect_stream(container, turn("read the notes", origin="desktop"))
    assert {s["status"] for s in last_steps(frames).values()} == {"succeeded"} and "hers" in told(container)
    assert git(hr, "status", "--short", "--", "NOTES.md") == ""


async def test_one_slow_computer_holds_up_nobody_else(tmp_path: Path) -> None:
    class Runner:
        async def create_task(self, *, user_id: Any, **_: Any) -> str:
            await asyncio.sleep(3600 if user_id == "slow" else 0)
            return str(user_id)

    from aura_core.ports.runtime import ToolContext

    cache = coding._SandboxSessionCache(Runner())
    slow = asyncio.ensure_future(cache.get(ToolContext(user_id="slow", correlation_id="1", deadline_s=9)))
    await asyncio.sleep(0)
    assert await asyncio.wait_for(cache.get(ToolContext(user_id="quick", correlation_id="2", deadline_s=9)), timeout=1) == "quick"
    slow.cancel()


# --- a computer that does not answer ----------------------------------------------------------------------------

@pytest.mark.parametrize("message, words", [
    (ASK, "Your computer didn't answer. AURA tried twice."), ("اعمل commit للملفات", "الكمبيوتر بتاعك مردّش. AURA جرّبت مرتين."),
])
async def test_a_silent_computer_is_asked_twice_and_said_in_plain_words(
    paired: Any, hr: Path, message: str, words: str,  # noqa: F811
) -> None:
    computer = GitComputer(hr)
    computer.stuck = {"create_task"}
    container, script, _ = await paired([[ANSWER | {"depends_on": []}]], computer)
    look = container.tools.get("look_in_folder", capabilities=("engineer_agent",))
    from dataclasses import replace

    look._spec = replace(look.spec, timeout_s=0.05)
    frames = await collect_stream(container, turn(message, origin="desktop"))
    step = last_steps(frames)["folder"]
    assert (step["status"], step["detail"], step["reason"]) == ("failed", words, "no_answer")
    assert [m for m, _ in computer.calls] == ["create_task", "create_task"]
    assert "look_in_folder" not in script.plan_prompts[0] and "tried twice" in script.plan_prompts[0]


async def test_a_computer_that_wakes_up_answers_the_second_time(paired: Any, hr: Path) -> None:  # noqa: F811
    computer = GitComputer(hr)
    first = computer.call

    async def call(method: str, params: Any, *, timeout_s: float) -> Any:
        if not computer.calls:
            computer.calls.append((method, dict(params)))
            await asyncio.sleep(3600)
        return await first(method, params, timeout_s=timeout_s)

    computer.call = call
    container, _, _ = await paired([[COMMIT]], computer)
    look = container.tools.get("look_in_folder", capabilities=("engineer_agent",))
    from dataclasses import replace

    look._spec = replace(look.spec, timeout_s=0.5)
    frames = await collect_stream(container, turn(ASK, origin="desktop"))
    assert last_steps(frames)["folder"]["status"] == "succeeded" and pending(frames)


def test_the_planner_is_told_where_the_persons_changes_are() -> None:
    assert "commit_folder_changes" in folder_note(ROOT, FolderLook()) and "commit_folder_changes" not in folder_note(
        ROOT, FolderLook(problem="x"))
