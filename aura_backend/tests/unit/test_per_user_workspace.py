"""``AURA_TOOLS_FILES_PER_USER``: one directory per user under the files root (backlog item 12)."""

from __future__ import annotations

import pytest

from aura_core.config.settings import load_settings
from aura_core.container import Container
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.per_user_workspace import user_directory_name


def _ctx(user: str) -> ToolContext:
    return ToolContext(user_id=UserId(user), correlation_id="c1", deadline_s=30.0)


class _Anonymous:
    """A user id that is empty. ``UserId`` refuses one, so a context could only carry it by mistake."""

    def __str__(self) -> str:
        return ""


def _container(monkeypatch, root, *, per_user: bool) -> Container:
    monkeypatch.setenv("AURA_TOOLS_FILES_ROOT", str(root))
    if per_user:
        monkeypatch.setenv("AURA_TOOLS_FILES_PER_USER", "true")
    else:
        monkeypatch.delenv("AURA_TOOLS_FILES_PER_USER", raising=False)
    return Container(load_settings(refresh=True, validate=False))


def _put(root, user: str, name: str, text: str) -> None:
    folder = root / user_directory_name(user)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


class TestDirectoryName:
    def test_it_is_safe_whatever_the_id_holds(self) -> None:
        for raw in ("alice", "../../etc", "a/b", "x" * 300, "", "  ", "user@example.com", "ñ"):
            name = user_directory_name(raw)
            assert "/" not in name and ".." not in name and name == name.strip()
            assert len(name) <= 46

    def test_two_ids_never_share_a_directory(self) -> None:
        assert user_directory_name("a/b") != user_directory_name("a_b")
        assert user_directory_name("alice") == user_directory_name("alice")


class TestPerUserFiles:
    async def test_each_user_reads_their_own_file_of_the_same_name(self, monkeypatch, tmp_path) -> None:
        _put(tmp_path, "alice", "note.txt", "alice's private note")
        _put(tmp_path, "bob", "note.txt", "bob's private note")
        container = _container(monkeypatch, tmp_path, per_user=True)
        read = container.tools.get("read_file")
        assert "alice's private note" in await read.execute({"path": "note.txt"}, _ctx("alice"))
        assert "bob's private note" in await read.execute({"path": "note.txt"}, _ctx("bob"))

    async def test_a_user_cannot_reach_another_users_directory(self, monkeypatch, tmp_path) -> None:
        _put(tmp_path, "bob", "secret.txt", "bob only")
        container = _container(monkeypatch, tmp_path, per_user=True)
        read = container.tools.get("read_file")
        theirs = f"../{user_directory_name('bob')}/secret.txt"
        with pytest.raises(ToolExecutionError):
            await read.execute({"path": theirs}, _ctx("alice"))
        with pytest.raises(ToolExecutionError):
            await read.execute({"path": "secret.txt"}, _ctx("alice"))

    async def test_listing_shows_only_the_callers_files(self, monkeypatch, tmp_path) -> None:
        _put(tmp_path, "alice", "mine.txt", "a")
        _put(tmp_path, "bob", "his.txt", "b")
        container = _container(monkeypatch, tmp_path, per_user=True)
        listed = await container.tools.get("list_files").execute({}, _ctx("alice"))
        assert "mine.txt" in listed and "his.txt" not in listed

    async def test_a_call_with_no_user_is_refused_not_sent_to_the_shared_root(self, monkeypatch, tmp_path) -> None:
        (tmp_path / "shared.txt").write_text("shared", encoding="utf-8")
        container = _container(monkeypatch, tmp_path, per_user=True)
        with pytest.raises(ToolExecutionError, match="signed-in user"):
            context = ToolContext(user_id=_Anonymous(), correlation_id="c1", deadline_s=30.0)  # type: ignore[arg-type]
            await container.tools.get("read_file").execute({"path": "shared.txt"}, context)

    async def test_the_tool_set_is_the_same_with_the_flag_on_or_off(self, monkeypatch, tmp_path) -> None:
        on = set(_container(monkeypatch, tmp_path, per_user=True).tools.names())
        off = set(_container(monkeypatch, tmp_path, per_user=False).tools.names())
        assert on == off


class TestTheFlagIsOptIn:
    async def test_off_keeps_one_shared_directory(self, monkeypatch, tmp_path) -> None:
        (tmp_path / "shared.txt").write_text("for everyone", encoding="utf-8")
        container = _container(monkeypatch, tmp_path, per_user=False)
        read = container.tools.get("read_file")
        assert "for everyone" in await read.execute({"path": "shared.txt"}, _ctx("alice"))
        assert "for everyone" in await read.execute({"path": "shared.txt"}, _ctx("bob"))

    def test_the_flag_needs_a_root(self, monkeypatch) -> None:
        from aura_core.domain.errors import ConfigurationError

        monkeypatch.delenv("AURA_TOOLS_FILES_ROOT", raising=False)
        monkeypatch.setenv("AURA_TOOLS_FILES_PER_USER", "true")
        settings = load_settings(refresh=True, validate=False)
        with pytest.raises(ConfigurationError) as caught:
            settings.validate()
        assert "AURA_TOOLS_FILES_PER_USER" in str(caught.value.details)
