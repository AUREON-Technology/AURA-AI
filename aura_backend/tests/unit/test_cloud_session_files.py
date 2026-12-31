"""ADR-072 decision 5 / WP-08: a cloud session's changed files, diffs, content and Undo.

Real git in a real (temp-directory) workspace through the in-memory runner, the real tool registry,
the real gate and the real routes. What is *not* real: the Railway broker and the Docker daemon
(``tests/load`` and the live report are what prove those).
"""

from __future__ import annotations

import os
from dataclasses import replace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.cloud_gate_defaults import (  # noqa: E402
    CloudAllowanceLookups,
    InMemoryCloudConsent, InMemorySandboxAllowance, InMemorySandboxCapacity,
)
from aura_core.adapters.coding_fakes import InMemorySandboxRunner  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.config.settings import CloudSessionSettings  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import ToolCallId, UserId  # noqa: E402
from aura_core.domain.messages import ToolCall  # noqa: E402
from aura_core.domain.tenancy import WorkspaceContext  # noqa: E402
from aura_core.domain.workspace_changes import (  # noqa: E402
    MAX_CONTENT_BYTES, MAX_DIFF_CHARS, MAX_FILES, is_secret_workspace_path, normalize_changed_path,
)
from aura_core.domain.errors import ValidationError  # noqa: E402
from aura_core.ports.runtime import ToolContext  # noqa: E402
from aura_core.tools.cloud_gate import ENGINEER_VIA_PLAN, CloudGate  # noqa: E402
from aura_core.tools.coding import build_sandbox_tools  # noqa: E402
from aura_core.tools.policy import ToolPolicy  # noqa: E402
from aura_core.tools.registry import ToolRegistry  # noqa: E402
from aura_core.tools.workspaces import WorkspaceManager  # noqa: E402

ALICE, BOB, CAROL, ERIN = "alice", "bob", "carol", "erin"
USERS = (ALICE, BOB, CAROL, ERIN)
REPO = "acme/web"
API = "/api/v3/cloud/sessions"


def hdr(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {user}"}


class _Github:
    async def is_connected(self, user_id: UserId) -> bool:
        return True


class _Desktop:
    """A paired desktop for the users named: the tool must then refuse (not applicable)."""

    def __init__(self, *users: str) -> None:
        self.users = set(users)

    async def resolve(self, user_id: UserId):
        return object() if user_id.value in self.users else None


class World:
    def __init__(self, container) -> None:
        self.container = container
        container.settings = replace(
            container.settings, cloud_sessions=CloudSessionSettings(enabled=True),
            security=replace(container.settings.security, engineer_for_customers=True))
        # AURA_FILEVIEW_DOCKER_IMAGE=<image with git> runs this whole file against the real
        # DockerSandboxRunner (real containers, bind-mounted checkouts) instead of the in-memory
        # one: the live check for WP-08 (see docs/reports/). Unset, nothing changes.
        image = os.environ.get("AURA_FILEVIEW_DOCKER_IMAGE")
        if image:
            import tempfile

            from aura_core.adapters.docker_sandbox import DockerSandboxRunner

            root = tempfile.mkdtemp(prefix="aura-fileview-")
            os.chmod(root, 0o777)  # the sandbox user (uid 10001) must be able to write checkouts
            self.runner = DockerSandboxRunner(image=image, network="", memory_limit="512m", host_root=root)
            self.manager = WorkspaceManager(
                runner=self.runner, store=container.workspaces, host_root=root, min_free_memory_mb=0,
                max_running=8, max_workspaces=16, disk_quota_mb=64)
        else:
            self.runner = InMemorySandboxRunner()
            self.manager = WorkspaceManager(
                runner=self.runner, store=container.workspaces, min_free_memory_mb=0, max_running=8,
                max_workspaces=16, disk_quota_mb=64)
        container.workspace_manager = self.manager
        consent, allowance, capacity = InMemoryCloudConsent(), InMemorySandboxAllowance(), InMemorySandboxCapacity()
        for user in USERS:
            consent.grant(UserId(user))
        for user in (CAROL, ERIN):
            allowance.set_hours(UserId(user), 10.0)
        container.cloud_gate = CloudGate(
            sandbox_available=lambda: True, customers_enabled=True, github=_Github(), consent=consent,
            plan=CloudAllowanceLookups(container.cloud_allowance),  # the real plans
            allowance=allowance, capacity=capacity)
        self.set_tools()

    def set_tools(self, *, desktop: tuple[str, ...] = ()) -> ToolRegistry:
        registry = ToolRegistry(policy=ToolPolicy(allow_autonomous=False), audit=self.container.audit)
        registry.register_all(build_sandbox_tools(
            self.runner, workspace_manager=self.manager, host_agent_registry=_Desktop(*desktop),
            server_gate=self.container._gate_server_sandbox))
        self.container.tools = registry
        return registry

    async def plans(self) -> None:
        c = self.container
        ws = (await c.tenancy.ensure_personal(CAROL)).id
        await c.plans.set_plan("sa", ws, "pro", 1)
        await c.tenancy.ensure_personal(ERIN)

    def app(self):
        async def authenticator(request):
            header = request.headers.get("authorization", "")
            user = header[7:]
            if user not in USERS:
                raise AuthenticationError("unknown principal")
            staff = user in (ALICE, BOB)
            return Principal(
                user_id=UserId(user), email=f"{user}@example.com", role="Developer" if staff else "User",
                capabilities=("engineer_agent",) if staff else (), email_verified=True)

        return build_app(self.container, authenticator=authenticator)

    # -- a real checkout in the person's workspace ------------------------------------------------

    async def sh(self, user: str, script: str, *, repo: str = REPO) -> str:
        opened = await self.manager.open(UserId(user), repo)
        result = await self.runner.run(opened.handle, ["sh", "-c", script], timeout_s=60)
        assert result.exit_code == 0, f"{script!r}: {result.stderr}"
        return result.stdout

    async def checkout(self, user: str, *, sub: str = ".", repo: str = REPO) -> None:
        """A repository whose default branch is ``main`` (as ``origin/main``) and whose session branch
        is ``feature``, with a few tracked files."""
        await self.sh(user, f"""
            mkdir -p '{sub}' && cd '{sub}' && git init -q -b main . &&
            git config user.email t@example.com && git config user.name t &&
            printf 'one\\ntwo\\nthree\\n' > app.py && printf 'keep\\n' > keep.txt && printf 'bye\\n' > gone.txt &&
            mkdir -p src && printf 'x = 1\\n' > src/mod.py && git add -A && git commit -qm init &&
            git remote add origin https://example.invalid/acme/web.git &&
            git update-ref refs/remotes/origin/main HEAD &&
            git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/main &&
            git checkout -q -b feature
        """, repo=repo)

    async def work(self, user: str, *, sub: str = ".") -> None:
        """What a session typically leaves: one modified, one added, one deleted, one secret."""
        await self.sh(user, f"""
            cd '{sub}' && printf 'one\\nTWO\\nthree\\nfour\\n' > app.py && printf 'new\\n' > new.py &&
            rm gone.txt && printf 'TOKEN=abc\\n' > .env
        """)

    async def push_recorded(self, user: str, *, sub: str = ".") -> None:
        """What ``git_push`` leaves in the workspace after a successful push (tools/coding.py)."""
        await self.sh(user, f"""
            cd '{sub}' && git add -A && git commit -qm work &&
            git update-ref refs/remotes/origin/feature HEAD &&
            git branch --quiet --set-upstream-to=origin/feature feature
        """)

    async def read(self, user: str, path: str, *, sub: str = ".") -> str:
        return await self.sh(user, f"cat '{sub}/{path}'")

    async def exists(self, user: str, path: str, *, sub: str = ".") -> bool:
        return (await self.sh(user, f"[ -e '{sub}/{path}' ] && echo y || echo n")).strip() == "y"

    def session(self, client, user: str, repo: str = REPO) -> str:
        made = client.post(API, headers=hdr(user), json={"repo": repo})
        assert made.status_code in (200, 201), made.text
        return made.json()["session_id"]


@pytest.fixture
async def world(container) -> World:
    w = World(container)
    await w.plans()
    return w


def files_of(response) -> dict[str, dict]:
    assert response.status_code == 200, response.text
    return {f["path"]: f for f in response.json()["files"]}


# -- the flag and who may ask ---------------------------------------------------------------------


async def test_every_route_is_404_while_cloud_sessions_are_off(world, monkeypatch) -> None:
    world.container.settings = replace(world.container.settings, cloud_sessions=CloudSessionSettings(enabled=False))
    with TestClient(world.app()) as client:
        assert client.get(f"{API}/x/files", headers=hdr(ALICE)).status_code == 404
        assert client.get(f"{API}/x/files/content?path=a", headers=hdr(ALICE)).status_code == 404
        assert client.post(f"{API}/x/files/undo", headers=hdr(ALICE), json={"path": "a"}).status_code == 404


async def test_unauthenticated_callers_are_refused(world) -> None:
    with TestClient(world.app()) as client:
        assert client.get(f"{API}/x/files").status_code in (401, 403)
        assert client.post(f"{API}/x/files/undo", json={"path": "a"}).status_code in (401, 403)


async def test_another_persons_session_is_a_404_on_every_route_and_nothing_changes(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        missing = client.get(f"{API}/nope/files", headers=hdr(BOB))
        for response in (
            client.get(f"{API}/{sid}/files", headers=hdr(BOB)),
            client.get(f"{API}/{sid}/files/content?path=app.py", headers=hdr(BOB)),
            client.post(f"{API}/{sid}/files/undo", headers=hdr(BOB), json={"path": "app.py"}),
        ):
            assert response.status_code == 404
            assert response.json()["error"] == missing.json()["error"]  # exactly as a session that does not exist
    assert "TWO" in await world.read(ALICE, "app.py")  # bob's attempted undo changed nothing
    assert await world.manager.list_for_user(UserId(BOB)) == []  # and opened nothing of his own


async def test_a_customer_without_the_engineer_is_refused_and_a_pro_customer_is_not(
        world, no_engineer_free) -> None:
    # Every built-in plan includes the Engineer; this is a catalogue that leaves it out of Free.
    await world.checkout(CAROL)
    await world.work(CAROL)
    with TestClient(world.app()) as client:
        erin = world.session(client, ERIN)
        assert client.get(f"{API}/{erin}/files", headers=hdr(ERIN)).status_code == 403
        assert client.post(f"{API}/{erin}/files/undo", headers=hdr(ERIN), json={"path": "a"}).status_code == 403
        carol = world.session(client, CAROL)
        assert "app.py" in files_of(client.get(f"{API}/{carol}/files", headers=hdr(CAROL)))
        # The Engineer a customer's plan gives reaches the tool layer the way a turn's does.
        undone = client.post(f"{API}/{carol}/files/undo", headers=hdr(CAROL), json={"path": "app.py"})
        assert undone.status_code == 200, undone.text
    assert await world.read(CAROL, "app.py") == "one\ntwo\nthree\n"


async def test_a_customer_is_refused_while_the_customer_flag_is_off(world) -> None:
    await world.checkout(CAROL)
    world.container.cloud_gate = CloudGate(sandbox_available=lambda: True, customers_enabled=False)
    with TestClient(world.app()) as client:
        sid = world.session(client, CAROL)
        refused = client.get(f"{API}/{sid}/files", headers=hdr(CAROL))
        assert refused.status_code == 503 and refused.json()["error"] == "cloud_unavailable"


# -- the list -------------------------------------------------------------------------------------


async def test_the_list_has_only_what_the_session_changed_with_status_counts_and_state(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
    files = {f["path"]: f for f in body["files"]}
    assert set(files) == {"app.py", "new.py", "gone.txt", ".env"}  # keep.txt, src/mod.py: untouched, not listed
    assert files["app.py"]["status"] == "modified" and (files["app.py"]["added"], files["app.py"]["removed"]) == (2, 1)
    assert files["new.py"]["status"] == "added" and files["new.py"]["added"] == 1
    assert files["gone.txt"]["status"] == "deleted" and files["gone.txt"]["removed"] == 1
    assert all(f["state"] == "uncommitted" and f["undoable"] for k, f in files.items() if k != ".env")
    assert body["workspace"]["state"] == "ready" and body["workspace"]["id"]
    assert body["pushed"] is False and body["truncated"] is False and body["checkout"] == "."


async def test_a_secret_file_is_listed_but_marked_and_not_undoable(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        files = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
    assert files[".env"]["secret"] is True and files[".env"]["undoable"] is False
    assert "TOKEN" not in str(files)  # the list carries no content at all


async def test_the_list_is_capped_and_says_so(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, f"for i in $(seq 1 {MAX_FILES + 30}); do printf x > f$i.txt; done")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
    assert len(body["files"]) == MAX_FILES and body["omitted"] == 30 and body["truncated"] is True


async def test_a_checkout_in_a_subdirectory_is_found(world) -> None:
    await world.checkout(ALICE, sub="web")
    await world.work(ALICE, sub="web")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        assert body["checkout"] == "web" and "app.py" in {f["path"] for f in body["files"]}
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "new.py"}).status_code == 200
    assert not await world.exists(ALICE, "new.py", sub="web")


# -- honest states --------------------------------------------------------------------------------


async def test_a_session_with_no_workspace_reads_empty_and_starts_nothing(world) -> None:
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        assert body["workspace"] == {"state": "no_workspace", "id": None} and body["files"] == []
        assert client.get(f"{API}/{sid}/files/content?path=app.py", headers=hdr(ALICE)).json()["file"] is None
        undone = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "app.py"})
        assert undone.status_code == 409 and undone.json()["details"]["code"] == "workspace_missing"
    assert await world.manager.list_for_user(UserId(ALICE)) == []  # a read or an Undo never creates one


async def test_a_released_workspace_says_asleep_with_its_id_and_reading_does_not_wake_it(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    record = (await world.manager.list_for_user(UserId(ALICE)))[0]
    await world.manager.pause(record.id)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        assert body["workspace"] == {"state": "asleep", "id": record.id.value} and body["files"] == []
        assert client.get(f"{API}/{sid}/files/content?path=app.py", headers=hdr(ALICE)).json()["workspace"]["state"] == "asleep"
    after = await world.manager.get(UserId(ALICE), REPO)
    assert after.status != "hot"  # still asleep: a look costs no sandbox hours


async def test_a_workspace_with_nothing_cloned_yet_is_empty_not_an_error(world) -> None:
    await world.sh(ALICE, "true")  # a running workspace, no repository in it
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        response = client.get(f"{API}/{sid}/files", headers=hdr(ALICE))
        assert response.status_code == 200 and response.json()["files"] == []


# -- content and diff -----------------------------------------------------------------------------


async def test_content_and_diff_for_modified_added_and_deleted_files(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)

        def one(path):
            r = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": path})
            assert r.status_code == 200, r.text
            return r.json()["file"]

        modified = one("app.py")
        assert modified["content"] == "one\nTWO\nthree\nfour\n" and "-two" in modified["diff"] and "+TWO" in modified["diff"]
        assert (modified["added"], modified["removed"]) == (2, 1) and modified["withheld"] is None
        added = one("new.py")
        assert added["content"] == "new\n" and "--- /dev/null" in added["diff"] and "+new" in added["diff"]
        deleted = one("gone.txt")
        assert deleted["content"] is None and deleted["withheld"] == "deleted" and "-bye" in deleted["diff"]


async def test_a_file_the_session_did_not_change_is_not_readable(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        for path in ("keep.txt", "src/mod.py", "src", "nope.txt", "*", ":(glob)**", ":(top)keep.txt", "."):
            r = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": path})
            assert r.status_code in (404, 422), (path, r.status_code)
            assert "file" not in r.json() and "x = 1" not in r.text


@pytest.mark.parametrize("path", [
    "../outside.txt", "a/../../etc/passwd", "/etc/passwd", "C:\\Windows\\win.ini", "a\\b", "~/x", "a\x00b", "",
])
async def test_paths_that_leave_the_checkout_are_refused_before_anything_is_read(world, path) -> None:
    await world.checkout(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        r = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": path})
        assert r.status_code == 422, (path, r.status_code, r.text)
        u = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": path})
        assert u.status_code == 422, (path, u.status_code)


@pytest.mark.parametrize("path", [".env", "config/.env.production", "deploy/server.pem", "id_rsa", ".git/config",
                                  ".ssh/config", "aws/credentials", "app/secrets.json", "k.key"])
async def test_secret_paths_are_refused_for_content_and_for_undo_even_when_unchanged(world, path) -> None:
    await world.checkout(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        r = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": path})
        assert r.status_code == 403 and r.json()["details"]["reason"] == "secret_file", (path, r.text)
        u = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": path})
        assert u.status_code == 403, (path, u.status_code)


async def test_a_changed_secret_file_is_never_shown_or_restored(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        assert client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": ".env"}).status_code == 403
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": ".env"}).status_code == 403
    assert await world.read(ALICE, ".env") == "TOKEN=abc\n"  # untouched


async def test_a_symlink_out_of_the_workspace_is_listed_never_followed(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, "ln -s /etc/passwd leak && ln -s /etc linkdir")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        files = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
        assert files["leak"]["symlink"] is True and files["leak"]["added"] is None
        shown = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": "leak"}).json()["file"]
        assert shown["content"] is None and shown["diff"] is None and shown["withheld"] == "symlink"
        # A file *under* a symlinked directory is not a changed file: git does not list it.
        through = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": "linkdir/hostname"})
        assert through.status_code == 404 and "file" not in through.json()
        # Undoing the link removes the link, never what it points at.
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "leak"}).status_code == 200
    assert os.path.exists("/etc/passwd")
    assert not await world.exists(ALICE, "leak")


async def test_a_tracked_symlink_swapped_for_a_directory_link_cannot_be_read_through(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, "rm -rf src && ln -s /etc src")  # src/mod.py is now "deleted" and src is a link
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        files = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
        assert files["src/mod.py"]["status"] == "deleted"
        r = client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": "src/mod.py"})
        assert r.status_code == 200 and r.json()["file"]["content"] is None  # a deleted file: from git, not the disk
        assert "root:" not in r.text


async def test_binary_and_oversized_files_have_no_body_and_a_long_diff_is_cut(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, f"""
        head -c 2000 /dev/urandom > blob.bin
        head -c {MAX_CONTENT_BYTES + 5000} /dev/zero | tr '\\0' 'a' > big.txt
        seq 1 20000 > app.py
    """)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)

        def one(path):
            return client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": path}).json()["file"]

        assert one("blob.bin")["withheld"] == "binary" and one("blob.bin")["content"] is None
        big = one("big.txt")
        assert big["withheld"] == "too_large" and big["content"] is None and big["truncated"] is True
        long = one("app.py")
        assert long["truncated"] is True and len(long["diff"]) <= MAX_DIFF_CHARS


async def test_odd_filenames_are_handled_as_paths_not_options(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, "printf a > ./-n && printf b > ./--force && printf c > 'with space.txt' && printf d > 'multi\nline.txt'")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        files = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
        assert {"-n", "--force", "with space.txt", "multi\nline.txt"} <= set(files)
        assert client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE), params={"path": "-n"}).json()["file"]["content"] == "a"
        for path in ("-n", "--force"):
            assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": path}).status_code == 200
    assert not await world.exists(ALICE, "-n") and await world.exists(ALICE, "with space.txt")


# -- undo -----------------------------------------------------------------------------------------


async def test_undo_restores_a_modified_file_removes_an_added_one_and_brings_back_a_deleted_one(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    await world.sh(ALICE, "git add new.py")  # staged-added: the index must end clean too
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        for path, action in (("app.py", "restored"), ("new.py", "removed"), ("gone.txt", "restored")):
            done = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": path})
            assert done.status_code == 200, (path, done.text)
            assert done.json()["undone"] is True and done.json()["action"] == action and done.json()["path"] == path
        after = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
    assert set(after) == {".env"}  # only the secret, which Undo never touches
    assert await world.read(ALICE, "app.py") == "one\ntwo\nthree\n" and await world.read(ALICE, "gone.txt") == "bye\n"
    assert not await world.exists(ALICE, "new.py")
    assert (await world.sh(ALICE, "git status --porcelain")).strip() == "?? .env"  # index and tree both clean


async def test_undo_of_a_file_the_session_did_not_change_is_refused_and_changes_nothing(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        refused = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "keep.txt"})
        assert refused.status_code == 409 and refused.json()["details"]["code"] == "not_changed"
        again = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "src/mod.py"})
        assert again.status_code == 409
    assert await world.read(ALICE, "keep.txt") == "keep\n"


async def test_undo_a_committed_but_unpushed_change_goes_back_to_the_branch_point(world) -> None:
    await world.checkout(ALICE)
    await world.sh(ALICE, "printf 'changed\\n' > keep.txt && git commit -qam c1")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        listed = files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))
        assert listed["keep.txt"]["state"] == "committed" and listed["keep.txt"]["undoable"] is True
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "keep.txt"}).status_code == 200
    assert await world.read(ALICE, "keep.txt") == "keep\n"


async def test_undo_is_refused_for_a_change_that_was_pushed_and_the_state_is_captured(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    await world.push_recorded(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        files = {f["path"]: f for f in body["files"]}
        assert body["pushed"] is True
        assert files["app.py"]["state"] == "pushed" and files["app.py"]["undoable"] is False
        refused = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "app.py"})
        assert refused.status_code == 409 and refused.json()["details"]["code"] == "already_pushed"
        assert client.get(f"{API}/{sid}/files/content", headers=hdr(ALICE),
                          params={"path": "app.py"}).json()["file"]["undoable"] is False
    assert "TWO" in await world.read(ALICE, "app.py")  # the pushed change is still there


async def test_a_file_edited_again_after_a_push_goes_back_to_what_was_pushed_never_past_it(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    await world.push_recorded(ALICE)
    await world.sh(ALICE, "printf 'after the push\\n' > app.py")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        assert files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))["app.py"]["state"] == "uncommitted"
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "app.py"}).status_code == 200
    assert await world.read(ALICE, "app.py") == "one\nTWO\nthree\nfour\n"  # the pushed version, not the original


async def test_undo_wakes_a_released_workspace_the_way_a_turn_would(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    record = (await world.manager.list_for_user(UserId(ALICE)))[0]
    await world.manager.pause(record.id)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        done = client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "app.py"})
        assert done.status_code == 200, done.text
        assert client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()["workspace"]["state"] == "ready"


# -- through the registry: capability, policy, quarantine, audit, history ---------------------------


async def _call(world, user: str, *, caps, tainted=False, desktop=(), **arguments):
    registry = world.set_tools(desktop=desktop)
    context = ToolContext(user_id=UserId(user), correlation_id=f"c-{user}", deadline_s=60.0, capabilities=caps,
                          tainted=tainted)
    return await registry.execute(ToolCall(ToolCallId.new(), "undo_file_change", arguments), context, capabilities=caps)


async def test_undo_runs_in_a_quarantined_context_because_it_is_workspace_local(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    result, _ = await _call(world, ALICE, caps=("engineer_agent",), tainted=True, path="app.py", repo=REPO)
    assert result.ok, result.content  # no confirmation: the user's own workspace, their own change, not past a push
    assert await world.read(ALICE, "app.py") == "one\ntwo\nthree\n"


async def test_a_quarantined_undo_still_cannot_cross_the_push_or_leave_the_session_files(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    await world.push_recorded(ALICE)
    pushed, _ = await _call(world, ALICE, caps=("engineer_agent",), tainted=True, path="app.py", repo=REPO)
    assert not pushed.ok and "undo_refused:already_pushed" in pushed.content
    other, _ = await _call(world, ALICE, caps=("engineer_agent",), tainted=True, path="keep.txt", repo=REPO)
    assert not other.ok and "undo_refused:not_changed" in other.content


async def test_the_tool_needs_the_engineer_capability(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    result, _ = await _call(world, ALICE, caps=(), path="app.py", repo=REPO)
    assert not result.ok and result.metadata["allowed"] is False
    assert "TWO" in await world.read(ALICE, "app.py")


async def test_the_tool_refuses_on_a_computer_session(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    result, _ = await _call(world, ALICE, caps=("engineer_agent",), desktop=(ALICE,), path="app.py", repo=REPO)
    assert not result.ok and "not on a paired computer" in result.content
    assert "TWO" in await world.read(ALICE, "app.py")


async def test_an_undo_writes_audit_rows_and_a_run_history_row_with_who_asked(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        assert client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "app.py"}).status_code == 200
        client.post(f"{API}/{sid}/files/undo", headers=hdr(ALICE), json={"path": "keep.txt"})  # refused
    rows = await world.container.audit.query(actor=ALICE, action="tool.undo_file_change")
    assert {r.outcome for r in rows} >= {"attempted"}  # written before the call ran
    attempted = [r for r in rows if r.outcome == "attempted"]
    assert len(attempted) == 2  # the refused one is on the record too
    assert any(r.detail.get("target", {}).get("path") == "app.py" for r in attempted)
    assert all(r.actor == ALICE for r in rows)
    runs = [r for r in await world.container.engineer_runs.list_for_user(UserId(ALICE)) if r.tool == "undo_file_change"]
    assert len(runs) == 2 and {r.status for r in runs} == {"succeeded", "failed"}
    assert all(r.persona == "user" and r.turn_id == sid for r in runs)
    assert any(r.path == "app.py" for r in runs)


async def test_a_refused_undo_by_policy_is_audited_as_denied(world) -> None:
    await world.checkout(ALICE)
    await _call(world, ALICE, caps=(), path="app.py", repo=REPO)
    rows = await world.container.audit.query(actor=ALICE, action="tool.undo_file_change")
    assert [r.outcome for r in rows] == ["denied"]


# -- the pure rules -------------------------------------------------------------------------------


@pytest.mark.parametrize("path", [
    ".env", ".env.local", "a/.env.production", "x.pem", "x.KEY", "id_rsa", "id_ed25519.pub", "creds/credentials.json",
    "my-secret.txt", ".git/config", ".GIT/HEAD", ".git./x", ".ssh/known_hosts", ".aws/config", ".netrc", ".npmrc",
    "terraform.tfstate", "prod.tfvars", "service-account-prod.json", "token", "api_key.txt", "keystore.jks",
])
def test_secret_paths_are_recognised(path) -> None:
    assert is_secret_workspace_path(path)


@pytest.mark.parametrize("path", ["app.py", "src/mod.py", "README.md", "docs/environment.md", "tests/test_auth.py",
                                  "package.json", "Dockerfile", "src/keyboard.ts"])
def test_ordinary_paths_are_not_secret(path) -> None:
    assert not is_secret_workspace_path(path)


@pytest.mark.parametrize("raw", ["../a", "a/../b", "/abs", "C:/x", "~/x", "a\\b", "a\x00b", "a\nb\x01", "", "  ", ".", "./", "x" * 2000])
def test_paths_that_cannot_name_a_checkout_file_are_refused(raw) -> None:
    with pytest.raises(ValidationError):
        normalize_changed_path(raw)


def test_paths_are_normalised() -> None:
    assert normalize_changed_path("./a//b/./c.txt") == "a/b/c.txt"
    assert normalize_changed_path("multi word.txt") == "multi word.txt"


# -- a runner that cuts a command's output (found by the real-Docker run) ----------------------------


def test_a_listing_over_its_cap_is_reported_cut_and_its_last_record_dropped() -> None:
    from aura_core.tools.workspace_changes import _sections

    paths = [f"dir/file{i}.txt" for i in range(10)]
    framed = "num\0" + "\0".join(paths) + "\0\0"
    records, cut = _sections(framed, cap=40)
    assert cut is True and records["num"] == paths[: len(records["num"])] and len(records["num"]) < len(paths)
    whole, cut = _sections(framed, cap=10_000)
    assert cut is False and whole["num"] == paths


async def test_output_the_runner_itself_cut_is_reported_not_shown_as_a_short_list(world) -> None:
    from types import SimpleNamespace

    from aura_core.tools.workspace_changes import list_changes

    class Cutting:
        async def run(self, handle, argv, *, timeout_s):
            return SimpleNamespace(
                stdout="refs\0head=a\0upstream=\0root=a\0base=a\0bound=a\0\0raw\0\0num\0\0head\0\0up\0\0new\0\0",
                stderr="\n[aura] stdout truncated: showing only the end of the output", exit_code=0)

    found = await list_changes(Cutting(), object(), ".")
    assert found.truncated is True and found.files == ()


# -- the list a message leaves behind (Dec 31) ----------------------------------------------------


async def _asleep(world, user: str = ALICE) -> None:
    """The person's message ends: the workspace is put to sleep the way a turn's end does it."""
    from datetime import timedelta

    from aura_core.tools.saved_changes import SavedChangesKeeper

    world.manager.before_sleep = SavedChangesKeeper(
        world.container.cloud_sessions, world.container.clock.now, keep_for=timedelta(hours=72)).keep
    await world.manager.pause((await world.manager.list_for_user(UserId(user)))[0].id)


async def test_the_list_and_the_diffs_are_there_while_the_workspace_sleeps(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        awake = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        await _asleep(world)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        assert body["workspace"]["state"] == "asleep" and "saved" not in awake
        assert body["files"] == awake["files"]
        assert body["saved"]["at"] < body["saved"]["kept_until"]
        shown = client.get(f"{API}/{sid}/files/content?path=app.py", headers=hdr(ALICE)).json()
        assert "-two" in shown["file"]["diff"] and "+TWO" in shown["file"]["diff"]
        assert shown["file"]["diff"].startswith("--- a/app.py")
        assert shown["file"]["content"] is None and shown["saved"] == body["saved"]
        new = client.get(f"{API}/{sid}/files/content?path=new.py", headers=hdr(ALICE)).json()["file"]
        assert "+new" in new["diff"] and new["status"] == "added"
        assert client.get(f"{API}/{sid}/files/content?path=keep.txt", headers=hdr(ALICE)).status_code == 404
    assert (await world.manager.get(UserId(ALICE), REPO)).status != "hot"


async def test_what_a_secret_file_holds_is_never_saved(world) -> None:
    await world.checkout(ALICE)
    await world.work(ALICE)
    await world.sh(ALICE, "printf 'key = \"ghp_%s\"\\n' abcdefghijklmnopqrstuvwxyz0123456789 > config.py")
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        await _asleep(world)
        assert files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE)))[".env"]["secret"] is True
        assert client.get(f"{API}/{sid}/files/content?path=.env", headers=hdr(ALICE)).status_code == 403
    stored = str((await world.container.cloud_sessions.get(ALICE, sid)).payload.changes)
    assert "TOKEN=abc" not in stored and "ghp_abcdefghijklmnop" not in stored and "config.py" in stored


async def test_a_saved_list_is_not_shown_once_its_workspace_is_gone_or_its_time_is_up(world) -> None:
    from datetime import timedelta

    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        await _asleep(world)
        store = world.container.cloud_sessions
        payload = (await store.get(ALICE, sid)).payload
        old = {**payload.changes, "kept_until": (world.container.clock.now() - timedelta(minutes=1)).isoformat()}
        await store.update(ALICE, sid, at=world.container.clock.now(), payload=replace(payload, changes=old))
        assert files_of(client.get(f"{API}/{sid}/files", headers=hdr(ALICE))) == {}
        await store.update(ALICE, sid, at=world.container.clock.now(), payload=payload)
        await world.manager.destroy((await world.manager.list_for_user(UserId(ALICE)))[0])
        gone = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
        assert gone["workspace"]["state"] == "no_workspace" and gone["files"] == []


async def test_a_workspace_that_is_slow_to_start_shows_the_saved_list_meanwhile(world, monkeypatch) -> None:
    import asyncio

    from aura_core.api import cloud_session_files
    from aura_core.tools import workspace_changes

    await world.checkout(ALICE)
    await world.work(ALICE)
    with TestClient(world.app()) as client:
        sid = world.session(client, ALICE)
        await _asleep(world)
        await world.sh(ALICE, "true")  # awake again

        async def slow(*_args):
            await asyncio.sleep(5)

        monkeypatch.setattr(cloud_session_files, "LIVE_WAIT_S", 0.05)
        monkeypatch.setattr(workspace_changes, "locate_checkout", slow)
        body = client.get(f"{API}/{sid}/files", headers=hdr(ALICE)).json()
    assert body["workspace"]["state"] == "ready" and "app.py" in {f["path"] for f in body["files"]} and body["saved"]


def test_the_smallest_diffs_are_kept_when_there_is_not_room_for_all() -> None:
    from datetime import datetime, timedelta, timezone

    from aura_core.domain.saved_changes import MAX_FILE_DIFF_CHARS, MAX_SAVED_CHARS, SavedChanges

    many = MAX_SAVED_CHARS // MAX_FILE_DIFF_CHARS + 2
    rows = [{"path": f"big{i}", "diff": "x" * MAX_FILE_DIFF_CHARS} for i in range(many)] + [
        {"path": "small", "diff": "y"}, {"path": "huge", "diff": "z" * (MAX_FILE_DIFF_CHARS + 1)}]
    saved = SavedChanges.of(rows, at=datetime.now(timezone.utc), keep=timedelta(hours=72))
    assert saved.find("small")["diff"] == "y" and saved.find("huge")["withheld"] == "too_large"
    assert sum(len(f["diff"] or "") for f in saved.files) <= MAX_SAVED_CHARS
    again = SavedChanges.from_mapping(saved.as_mapping())
    assert again == saved and "diff" not in again.rows()[0]


def test_a_stored_list_this_code_cannot_read_is_no_list() -> None:
    from aura_core.domain.saved_changes import SavedChanges

    assert SavedChanges.from_mapping({"files": []}) is None and SavedChanges.from_mapping({}) is None


def test_waking_is_a_step_in_the_language_of_the_turn() -> None:
    from aura_core.domain.folder import waking_step_frame

    running = waking_step_frame("running", "ar")
    assert (running["step_id"], running["kind"], running["status"]) == ("waking", "workspace", "running")
    assert running["description"] == "بنصحّي مساحة العمل" and running["detail"]
    awake = waking_step_frame("succeeded", None, 31_000.4)
    assert awake["description"] == "The workspace is awake" and awake["detail"] == "" and awake["elapsed_ms"] == 31_000.4
    assert waking_step_frame("failed", "en")["description"] == "Could not wake the workspace"
