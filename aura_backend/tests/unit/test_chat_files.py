"""ADR-082: files attached to one chat are kept and offered to every later turn of that chat.

Pins the fitting rules (whole, parts, left out; never past the room), the store's scoping and
limit, the ``/chats/{id}/files`` routes, deletion with the chat, and the kernel's handling: the
files ride the DATA channel, never history, and are left out when no provider may take them.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from aura_core.adapters.chat_files import InMemoryChatFileStore
from aura_core.api import Principal, build_app
from aura_core.domain.chat_files import (
    MODE_LEFT_OUT, MODE_PARTS, MODE_WHOLE, ChatFile, ChatFileLimit, fit_chat_files,
)
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.untrusted import MAX_UNTRUSTED_CHARS


def _file(n: int, text: str, *, owner: str = "u", session: str = "s") -> ChatFile:
    return ChatFile(id=f"{n:08d}-0000-0000-0000-000000000000", owner_id=owner, session_id=session,
                    name=f"file{n}.txt", kind="text", bytes=len(text), status="read", text=text)


class TestFit:
    def test_small_files_go_in_whole_and_every_file_has_a_header(self) -> None:
        files = [_file(1, "alpha " * 50), _file(2, "beta " * 40)]
        fitted = fit_chat_files(files, query="anything", budget_chars=6000)
        assert [r.mode for r in fitted.reports] == [MODE_WHOLE, MODE_WHOLE]
        headers = [e for e in fitted.entries if e[0].endswith("-h")]
        assert len(headers) == 2
        assert "file1.txt" in headers[0][2] and "whole file follows" in headers[0][2]

    def test_a_big_file_gives_its_opening_and_the_parts_that_match_the_question(self) -> None:
        filler = "unrelated text about nothing in particular. " * 200
        target = "The notice period is two months in writing. " * 20
        big = _file(1, filler + target + filler)
        fitted = fit_chat_files([big], query="what is the notice period", budget_chars=4000)
        (report,) = fitted.reports
        assert report.mode == MODE_PARTS
        body = " ".join(e[2] for e in fitted.entries)
        assert "notice period is two months" in body
        assert fitted.chars_used <= 4000

    def test_nothing_goes_past_the_room_and_no_entry_is_longer_than_caller_evidence_allows(self) -> None:
        files = [_file(i, f"word{i} " * 3000) for i in range(1, 6)]
        fitted = fit_chat_files(files, query="word3", budget_chars=7000)
        assert fitted.chars_used <= 7000
        assert all(len(text) <= MAX_UNTRUSTED_CHARS for _, _, text in fitted.entries)
        assert {r.mode for r in fitted.reports} <= {MODE_PARTS, MODE_LEFT_OUT}

    def test_newer_files_win_the_room_for_whole_files(self) -> None:
        files = [_file(1, "old " * 600), _file(2, "new " * 600)]   # each ~2400, room for one
        fitted = fit_chat_files(files, query="", budget_chars=3200)
        modes = {r.name: r.mode for r in fitted.reports}
        assert modes["file2.txt"] == MODE_WHOLE and modes["file1.txt"] != MODE_WHOLE

    def test_a_file_that_does_not_fit_at_all_is_reported_left_out(self) -> None:
        fitted = fit_chat_files([_file(1, "x " * 2000)], query="", budget_chars=150)
        assert fitted.reports[0].mode == MODE_LEFT_OUT
        assert "did not fit" in fitted.entries[0][2]

    def test_entries_come_back_in_reading_order(self) -> None:
        files = [_file(1, "a " * 100), _file(2, "b " * 100)]
        ids = [e[0] for e in fit_chat_files(files, query="", budget_chars=6000).entries]
        assert ids.index(f"chat-file-{files[0].id[:12]}-h") < ids.index(f"chat-file-{files[1].id[:12]}-h")


    def test_a_file_known_by_name_only_says_so_and_takes_no_room(self) -> None:
        logo = replace(_file(1, ""), name="Logo.fig", status="unreadable", bytes=6 * 1024 * 1024,
                       details={"label": "Figma design", "reason": "unsupported"})
        fitted = fit_chat_files([logo, _file(2, "alpha " * 20)], query="", budget_chars=6000)
        header = fitted.entries[0][2]
        assert "Logo.fig (Figma design, 6.0 MB)" in header and "Never guess" in header
        assert fitted.reports[0].as_dict()["reason"] == "name_only"
        assert fitted.reports[0].mode == MODE_LEFT_OUT and fitted.reports[1].mode == MODE_WHOLE
        assert "reason" not in fitted.reports[1].as_dict()

    def test_a_disguised_program_is_called_out_to_the_model(self) -> None:
        file = replace(_file(1, ""), name="Invoice.pdf",
                       details={"label": "Windows program", "reason": "program", "claimed": "pdf"})
        header = fit_chat_files([file], query="", budget_chars=6000).entries[0][2]
        assert "never opened" in header and "warn the person" in header

    def test_a_file_still_being_read_is_named_as_missing(self) -> None:
        fitted = fit_chat_files([replace(_file(1, ""), state="reading")], query="", budget_chars=6000)
        assert "still being read" in fitted.entries[0][2] and fitted.reports[0].reason == "reading"

    def test_a_tables_totals_always_reach_the_answer(self) -> None:
        totals = "Table: 9,000 rows, 3 columns.\n" + "- amount: total 1,234,567 " * 40
        big = replace(_file(1, totals + "\n\n" + "row,1,2\n" * 9000), details={"summary_chars": len(totals)})
        fitted = fit_chat_files([big], query="nothing that matches", budget_chars=4000)
        outline = next(text for entry, _, text in fitted.entries if entry.endswith("-p0"))
        assert outline.count("1,234,567") == 40


class TestStore:
    async def test_files_are_scoped_to_their_owner_and_chat(self) -> None:
        store = InMemoryChatFileStore()
        await store.add(_file(1, "x", owner="ana", session="c1"), limit=3)
        await store.add(_file(2, "y", owner="ana", session="c2"), limit=3)
        await store.add(_file(3, "z", owner="bo", session="c1"), limit=3)
        assert [f.name for f in await store.list_for_session("ana", "c1")] == ["file1.txt"]
        assert await store.get("bo", "c1", _file(1, "x").id) is None

    async def test_the_limit_is_checked_at_write(self) -> None:
        store = InMemoryChatFileStore()
        await store.add(_file(1, "x"), limit=1)
        with pytest.raises(ChatFileLimit):
            await store.add(_file(2, "y"), limit=1)

    async def test_deleting_a_chat_deletes_only_its_files(self) -> None:
        store = InMemoryChatFileStore()
        await store.add(_file(1, "x", session="c1"), limit=3)
        await store.add(_file(2, "y", session="c2"), limit=3)
        removed = await store.delete_for_session("u", "c1")
        assert [f.name for f in removed] == ["file1.txt"]
        assert [f.name for f in await store.list_for_session("u", "c2")] == ["file2.txt"]
        assert await store.delete_for_owner("u") == 1


def _client(container, user: str = "ana"):
    from fastapi.testclient import TestClient

    async def authenticate(request):
        return Principal(user_id=UserId(user), email=f"{user}@example.com")

    return TestClient(build_app(container, authenticator=authenticate))


@pytest.fixture
def enabled(container):
    object.__setattr__(container.settings.chat_files, "enabled", True)
    return container


class TestRoutes:
    def test_off_by_default(self, container) -> None:
        with _client(container) as client:
            caps = client.get("/api/v3/capabilities").json()
            refused = client.get("/api/v3/chats/chat-1/files")
        assert caps["chat_files"]["enabled"] is False
        assert refused.status_code == 503
        assert refused.json()["error"] == "feature_disabled"
        assert refused.json()["details"]["feature"] == "chat_files"

    def test_attach_list_and_remove(self, enabled) -> None:
        with _client(enabled) as client:
            made = client.post("/api/v3/chats/chat-1/files",
                               files={"file": ("lease.txt", b"The notice period is two months.", "text/plain")})
            assert made.status_code == 201, made.text
            body = made.json()
            assert body["file"]["name"] == "lease.txt" and body["file"]["mode"] == MODE_WHOLE
            assert "text" not in body["file"]
            listed = client.get("/api/v3/chats/chat-1/files").json()
            assert [f["name"] for f in listed["files"]] == ["lease.txt"]
            assert 0 < listed["room"]["used_share"] <= 1
            other = client.get("/api/v3/chats/chat-2/files").json()
            assert other["files"] == []
            gone = client.delete(f"/api/v3/chats/chat-1/files/{body['file']['id']}")
            assert gone.status_code == 200 and gone.json()["files"] == []
            again = client.delete(f"/api/v3/chats/chat-1/files/{body['file']['id']}")
            assert again.status_code == 404

    def test_another_person_cannot_see_or_remove_a_file(self, enabled) -> None:
        with _client(enabled, "ana") as client:
            made = client.post("/api/v3/chats/chat-1/files",
                               files={"file": ("a.txt", b"private words", "text/plain")}).json()
        with _client(enabled, "bo") as client:
            assert client.get("/api/v3/chats/chat-1/files").json()["files"] == []
            assert client.delete(f"/api/v3/chats/chat-1/files/{made['file']['id']}").status_code == 404

    def test_a_file_with_no_readable_text_is_refused(self, enabled) -> None:
        with _client(enabled) as client:
            refused = client.post("/api/v3/chats/chat-1/files",
                                  files={"file": ("tool.exe", b"MZ\x00\x01\x02\x03" * 10, "application/octet-stream")})
        assert refused.status_code == 422
        assert refused.json()["details"]["reason"] == "chat_file_unreadable"

    def test_it_is_kept_by_name_for_an_app_that_can_show_that(self, enabled) -> None:
        """ADR-095: any file can be attached, and AURA is told that the name is all there is."""
        with _client(enabled) as client:
            made = client.post("/api/v3/chats/chat-1/files", params={"any_type": "true"},
                               files={"file": ("Invoice.pdf", b"MZ\x00\x01\x02\x03" * 10, "application/pdf")})
            assert made.status_code == 201, made.text
            file = made.json()["file"]
            saved = client.post(f"/api/v3/chats/chat-1/files/{file['id']}/knowledge")
        assert (file["status"], file["state"], file["chars"]) == ("unreadable", "ready", 0)
        assert file["details"]["reason"] == "program" and file["details"]["claimed"] == "pdf"
        assert file["mode"] == MODE_LEFT_OUT
        assert saved.status_code == 422, "there is nothing in it to save"

    def test_what_was_read_can_be_checked_a_page_at_a_time(self, enabled, monkeypatch) -> None:
        monkeypatch.setattr("aura_core.api.chat_files.TEXT_PAGE_CHARS", 10)
        with _client(enabled, "ana") as client:
            made = client.post("/api/v3/chats/chat-1/files", files={"file": ("a.txt", b"0123456789abcde", "text/plain")})
            path = f"/api/v3/chats/chat-1/files/{made.json()['file']['id']}"
            first = client.get(path).json()
            rest = client.get(path, params={"offset": first["next_offset"]}).json()
            wrong_chat = client.get(path.replace("chat-1", "chat-2"))
        assert first["text"] + rest["text"] == "0123456789abcde" and rest["next_offset"] is None
        assert first["file"]["name"] == "a.txt" and wrong_chat.status_code == 404
        with _client(enabled, "bo") as client:
            assert client.get(path).status_code == 404

    def test_the_app_is_told_any_type_is_accepted(self, enabled) -> None:
        with _client(enabled) as client:
            caps = client.get("/api/v3/capabilities").json()
        assert caps["chat_files"]["any_type"] and caps["knowledge"]["any_type"] and caps["agent_tasks"]["any_type"]

    def test_over_the_size_limit_is_413(self, enabled) -> None:
        object.__setattr__(enabled.settings.chat_files, "max_file_bytes", 2048)
        with _client(enabled) as client:
            refused = client.post("/api/v3/chats/chat-1/files",
                                  files={"file": ("big.txt", b"x" * 5000, "text/plain")})
        assert refused.status_code == 413

    def test_a_full_chat_answers_402_chat_files(self, enabled) -> None:
        object.__setattr__(enabled.settings.chat_files, "max_files", 1)
        object.__setattr__(enabled.settings.chat_files, "max_files_free", 1)
        with _client(enabled) as client:
            assert client.post("/api/v3/chats/chat-1/files",
                               files={"file": ("a.txt", b"one", "text/plain")}).status_code == 201
            full = client.post("/api/v3/chats/chat-1/files", files={"file": ("b.txt", b"two", "text/plain")})
        assert full.status_code == 402, full.text
        assert full.json()["details"]["limit"] == "chat_files"

    def test_deleting_the_session_removes_its_files(self, enabled) -> None:
        with _client(enabled) as client:
            client.post("/api/v3/chats/chat-1/files", files={"file": ("a.txt", b"one", "text/plain")})
            deleted = client.delete("/api/v3/sessions/chat-1")
            assert deleted.json()["files_removed"] == 1
            assert client.get("/api/v3/chats/chat-1/files").json()["files"] == []

    def test_saving_to_knowledge_is_per_file_and_idempotent(self, enabled) -> None:
        with _client(enabled) as client:
            made = client.post("/api/v3/chats/chat-1/files",
                               files={"file": ("notes.txt", b"Quarterly notes about the move.", "text/plain")}).json()
            first = client.post(f"/api/v3/chats/chat-1/files/{made['file']['id']}/knowledge")
            assert first.status_code == 200, first.text
            assert first.json()["file"]["in_knowledge"] is True
            second = client.post(f"/api/v3/chats/chat-1/files/{made['file']['id']}/knowledge")
            assert second.json()["document_id"] == first.json()["document_id"]


class TestTurnEndToEnd:
    def test_a_streamed_turn_reports_the_files_and_keeps_them_out_of_history(self, enabled) -> None:
        import json

        with _client(enabled) as client:
            client.post("/api/v3/chats/chat-9/files",
                        files={"file": ("lease.txt", b"UNIQUE-LEASE-TOKEN notice is two months.", "text/plain")})
            response = client.post("/api/v3/chat/stream", json={"message": "what is the notice?",
                                                                 "session_id": "chat-9", "use_tools": False})
        frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        done = next(f for f in frames if f.get("type") == "done")
        assert [f["name"] for f in done["chat_files"]] == ["lease.txt"]
        assert done["chat_files"][0]["mode"] == MODE_WHOLE
        # The file is one readable source card, not its header and text ids (2026-12-20).
        files = [src for src in done["sources"] if src["kind"] == "chat_file"]
        assert [src["title"] for src in files] == ["lease.txt"]
        assert all(ref.startswith("chat-file-") for ref in files[0]["refs"])

    async def test_history_never_holds_the_file_text(self, enabled) -> None:
        with _client(enabled) as client:
            client.post("/api/v3/chats/chat-8/files",
                        files={"file": ("a.txt", b"UNIQUE-FILE-WORDS-77", "text/plain")})
            client.post("/api/v3/chat", json={"message": "hello there", "session_id": "chat-8", "use_tools": False})
        snapshot = await enabled.episodic.history_snapshot(SessionId("chat-8"), UserId("ana"))
        assert "UNIQUE-FILE-WORDS-77" not in repr(snapshot)


class TestTurn:
    async def test_the_chat_files_reach_the_turn_as_data(self, enabled) -> None:
        from aura_core.api.chat_files import turn_chat_files

        await enabled.chat_files.add(_file(1, "The deposit is 2 months.", owner="ana", session="chat-1"), limit=5)
        caller = Principal(user_id=UserId("ana"), email="ana@example.com")
        entries, report, room = await turn_chat_files(enabled, caller, SessionId("chat-1"), "deposit?")
        assert room == enabled.settings.chat_files.prompt_tokens
        assert any("deposit is 2 months" in e.content() for e in entries)
        assert report[0]["mode"] == MODE_WHOLE
        none, _, _ = await turn_chat_files(enabled, caller, SessionId("chat-2"), "deposit?")
        assert none == ()

    async def test_the_kernel_joins_them_to_caller_evidence_and_never_to_history(self, enabled) -> None:
        from aura_core.api.chat_files import turn_chat_files
        from aura_core.kernel.kernel import TurnRequest

        await enabled.chat_files.add(_file(1, "SECRET-CLAUSE-42 applies.", owner="ana", session="chat-1"), limit=5)
        caller = Principal(user_id=UserId("ana"), email="ana@example.com")
        entries, report, room = await turn_chat_files(enabled, caller, SessionId("chat-1"), "hello")
        request = TurnRequest(message="hello", user_id=UserId("ana"), session_id=SessionId("chat-1"),
                              chat_files=entries, chat_files_report=report, chat_files_prompt_tokens=room)
        admitted = enabled.kernel._admit_chat_files(request)
        assert admitted.chat_files == ()
        assert any("SECRET-CLAUSE-42" in c.content() for c in admitted.caller_context)
        assert enabled.kernel._max_prompt_tokens(admitted) >= room
        # Admitted before the data scope opens: the turn starts SENSITIVE, so nothing routed
        # before the context step can reach a provider that may not see the files.
        from aura_core.domain.llm import DataClassification

        assert enabled.kernel._baseline_classification(admitted)[0] is DataClassification.SENSITIVE
        assert "SECRET-CLAUSE-42" not in enabled.kernel._history_message(admitted)

    async def test_left_out_when_no_provider_may_take_them(self, enabled, monkeypatch) -> None:
        from aura_core.domain.caller_context import CallerContext
        from aura_core.kernel.kernel import TurnRequest

        kernel = enabled.kernel
        monkeypatch.setattr(kernel, "_sensitive_unservable", lambda request: True)
        request = TurnRequest(
            message="hello", user_id=UserId("ana"), session_id=SessionId("chat-1"),
            chat_files=(CallerContext.of(id="chat-file-x-h", text="private"),),
            chat_files_report=({"id": "x", "name": "a.txt", "mode": MODE_WHOLE, "chars_used": 7},),
            chat_files_prompt_tokens=6000,
        )
        admitted = kernel._admit_chat_files(request)
        summary = kernel._chat_files_summary(admitted)
        assert admitted.caller_context == () and admitted.chat_files_prompt_tokens == 0
        assert admitted.chat_files_skipped is True
        assert summary == [{"id": "x", "name": "a.txt", "mode": MODE_LEFT_OUT, "chars_used": 0}]

    async def test_image_descriptions_are_kept_as_chat_files_when_asked(self, enabled) -> None:
        from aura_core.domain.caller_context import CallerContext
        from aura_core.kernel.kernel import TurnRequest

        class _Perception:
            entries = (CallerContext.of(id="attached-images", text="A water meter reading 0412.", source="images"),)

        request = TurnRequest(message="hi", user_id=UserId("ana"), session_id=SessionId("chat-1"),
                              keep_image_descriptions=True, image_names=("meter.jpg",))
        await enabled.kernel._keep_image_descriptions(request, _Perception())
        await enabled.kernel._keep_image_descriptions(replace(request, keep_image_descriptions=False), _Perception())
        kept = await enabled.chat_files.list_for_session("ana", "chat-1")
        assert [f.name for f in kept] == ["meter.jpg (description)"]
        assert "0412" in kept[0].text

    async def test_image_descriptions_keep_the_plan_file_count_and_storage(self, enabled) -> None:
        """Review of #589 (2026-12-21): a kept description counts like an attached file -- the
        plan's per-chat count (3 on Free) and the plan's storage meter."""
        from aura_core.domain.caller_context import CallerContext
        from aura_core.domain.plans import PlanLimitError
        from aura_core.kernel.kernel import TurnRequest

        class _Perception:
            entries = tuple(CallerContext.of(id=f"img-{i}", text=f"Picture {i}.", source="images") for i in range(5))

        charged: list[int] = []
        freed: list[int] = []

        async def admit(nbytes: int) -> None:
            charged.append(nbytes)

        async def free(nbytes: int) -> None:
            freed.append(nbytes)

        request = TurnRequest(message="hi", user_id=UserId("ana"), session_id=SessionId("chat-2"),
                              keep_image_descriptions=True, image_description_limit=3,
                              image_description_storage=("ws-1", admit, free))
        await enabled.kernel._keep_image_descriptions(request, _Perception())
        kept = await enabled.chat_files.list_for_session("ana", "chat-2")
        assert len(kept) == 3 and all(f.storage_workspace == "ws-1" for f in kept)
        assert len(charged) == 4 and len(freed) == 1  # the fourth was charged, refused, given back

        async def full(_nbytes: int) -> None:
            raise PlanLimitError("full", limit="storage", plan="free", used=1, allowed=1)

        await enabled.kernel._keep_image_descriptions(
            replace(request, session_id=SessionId("chat-3"), image_description_storage=("ws-1", full, free)),
            _Perception())
        assert await enabled.chat_files.list_for_session("ana", "chat-3") == []


class TestAnswerSources:
    def test_the_chat_answer_lists_the_file_as_one_source(self, enabled) -> None:
        with _client(enabled) as client:
            client.post("/api/v3/chats/chat-10/files",
                        files={"file": ("lease.txt", b"notice is two months.", "text/plain")})
            body = client.post("/api/v3/chat", json={"message": "what is the notice?",
                                                       "session_id": "chat-10", "use_tools": False}).json()
        files = [src for src in body["sources"] if src["kind"] == "chat_file"]
        assert [src["title"] for src in files] == ["lease.txt"]
        assert "【source=" not in body["message"]
