"""ADR-096: the file reader service as the gateway uses it.

What goes there and what stays; a file that takes long is *being read* in a chat, the Library and a
project until somebody collects it, and it is counted once; the day's listening time; and everything
still works, as before the service, when it is off or cannot be reached.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.adapters.file_reader_memory import InMemoryFileReader
from aura_core.llm.cache import InMemoryCache
from aura_core.api import Principal, build_app
from aura_core.domain.identifiers import UserId
from aura_core.knowledge.file_types import detect_file_type
from aura_core.tasks.file_reading import TICKET, FileReading, ListeningAllowance, Ticket
from aura_core.tasks.intake import AttachmentRead, Opened, read_attachment, read_from_dict, read_to_dict, reader_kind

M4A = b"\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00" + bytes(range(256)) * 8
XLS = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600 + "Workbook".encode("utf-16-le") + b"\0" * 600
CHAT = "/api/v3/chats/chat-1/files"
ANY = {"any_type": "true"}


class Recorder:
    """Writes out a "recording" the way the service's own programs do."""

    def open(self, name, kind, data):
        if kind.family == "audio":
            return Opened(text="[0:00] The supplier moved delivery to March.", details={"seconds": 540, "read_seconds": 540})
        if kind.code == "xls":
            return Opened(name="converted.csv", data=b"item,price\nA,100\nB,350\n")
        return None


@pytest.fixture
def reader(container):
    """The container with an in-memory service behind its one reader."""
    service = InMemoryFileReader(opener=Recorder())
    container.file_reading = FileReading(
        service=service, inline_wait_s=0.01,
        allowance=ListeningAllowance(container.cache_backend, per_file_s=1800),
    )
    # Nobody collects in the background here: each test says who looks.
    container.file_reading.follow = lambda settle, **_: None
    object.__setattr__(container.settings.chat_files, "enabled", True)
    return service


def _client(container, user: str = "ana"):
    from fastapi.testclient import TestClient

    async def authenticate(request):
        return Principal(user_id=UserId(user), email=f"{user}@example.com", email_verified=True)

    return TestClient(build_app(container, authenticator=authenticate))


def _send(client, url, name, data, **params):
    return client.post(url, files={"file": (name, data, "application/octet-stream")}, params=params or ANY)


class TestWhatGoesThere:
    @pytest.mark.parametrize("name, data, kind", [
        ("notes.txt", b"plain words", None), ("a.csv", b"a,b\n1,2\n", None), ("page.html", b"<html><p>x</p></html>", None),
        ("setup.exe", b"MZ" + b"\x00\x01" * 200, None), ("x.bin", bytes(range(256)), None),
        ("talk.m4a", M4A, "recording"), ("old.xls", XLS, "document"), ("scan.pdf", b"%PDF-1.7\n\xff\xfe", "scan"),
        ("a.zip", b"PK\x05\x06" + b"\0" * 18, "scan"), ("p.png", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "document"),
        ("m.eml", b"From: a@b.com\r\nSubject: Hi\r\nTo: c@d.com\r\n\r\nhello", "scan"),
    ])
    def test_only_what_a_program_has_to_open(self, name, data, kind) -> None:
        assert reader_kind(*detect_file_type(name, data)) == kind

    def test_an_answer_survives_the_way_back_and_a_bad_one_is_refused(self) -> None:
        read = read_attachment("a.csv", b"a,b\n1,2\n")
        assert read_from_dict(read_to_dict(read)) == read
        for bad in (None, [], {}, {**read_to_dict(read), "status": "fine"}, {**read_to_dict(read), "details": "x"}):
            with pytest.raises(ValueError):
                read_from_dict(bad)

    def test_a_path_in_an_answer_cannot_leave_the_workspace(self) -> None:
        raw = {**read_to_dict(AttachmentRead(kind="zip", status="read", text="x")), "files": [["../../etc/passwd", "x"], ["/..", "y"]]}
        assert read_from_dict(raw).files == (("etc/passwd", "x"),)

    def test_a_converted_file_keeps_its_own_type_and_name(self) -> None:
        read = read_attachment("Budget 2019.xls", XLS, opener=Recorder())
        assert read.status == "read" and "price: total 450" in read.text
        assert read.details["type"] == "xls" and read.details["rows"] == 2
        assert read.files[0][0] == "Budget 2019.xls.txt"


class TestChat:
    def test_a_quick_file_is_ready_in_the_same_answer(self, container, reader) -> None:
        with _client(container) as client:
            made = _send(client, CHAT, "Budget 2019.xls", XLS).json()["file"]
        assert made["state"] == "ready" and made["status"] == "read"
        assert made["details"]["totals"] == 1 and TICKET not in made["details"]
        assert len(reader.forgotten) == 1, "what the service held is deleted once it is kept here"

    def test_a_long_one_is_being_read_until_someone_looks(self, container, reader) -> None:
        reader.hold, reader.progress = True, (3, 9, "minutes")
        with _client(container) as client:
            made = _send(client, CHAT, "Team meeting.m4a", M4A).json()["file"]
            assert made["state"] == "reading" and made["details"]["type"] == "m4a"
            assert TICKET not in made["details"]
            listed = client.get(CHAT).json()["files"][0]
            assert listed["details"]["progress_done"] == 3 and listed["details"]["progress_unit"] == "minutes"
            assert reader.forgotten == []
            reader.release()
            done = client.get(CHAT).json()["files"][0]
            assert done["state"] == "ready" and done["mode"] == "whole"
            assert "progress_done" not in done["details"]
            text = client.get(f"{CHAT}/{made['id']}").json()["text"]
        assert "delivery to March" in text and len(reader.forgotten) == 1

    @pytest.mark.asyncio
    async def test_a_turn_answers_without_it_then_with_it(self, container, reader) -> None:
        from types import SimpleNamespace

        from aura_core.api.chat_files import turn_chat_files
        from aura_core.domain.identifiers import SessionId

        reader.hold = True
        with _client(container) as client:
            _send(client, CHAT, "Team meeting.m4a", M4A)
        caller = SimpleNamespace(is_service=False, user_id=UserId("ana"))
        entries, report, _ = await turn_chat_files(container, caller, SessionId("chat-1"), "when is delivery?")
        assert report[0]["reason"] == "reading" and "still being read" in str(entries[0].text._value)
        reader.release()
        entries, report, _ = await turn_chat_files(container, caller, SessionId("chat-1"), "when is delivery?")
        assert report[0]["mode"] == "whole" and any("delivery to March" in str(e.text._value) for e in entries)

    def test_a_lost_file_says_so_and_does_not_wait_for_ever(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            _send(client, CHAT, "Team meeting.m4a", M4A)
            reader.lose()
            assert client.get(CHAT).json()["files"][0]["state"] == "failed"

    def test_out_of_time_is_a_reason_not_a_failure(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            _send(client, CHAT, "Old.xls", XLS)
            reader.release(failed="time")
            file = client.get(CHAT).json()["files"][0]
        assert (file["state"], file["status"], file["details"]["reason"]) == ("ready", "unreadable", "time")

    def test_removing_a_file_stops_its_reading(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            made = _send(client, CHAT, "Team meeting.m4a", M4A).json()["file"]
            assert client.delete(f"{CHAT}/{made['id']}").status_code == 200
        assert len(reader.forgotten) == 1

    def test_an_older_app_gets_what_it_always_did(self, container, reader) -> None:
        with _client(container) as client:
            refused = client.post(CHAT, files={"file": ("talk.m4a", M4A, "audio/mp4")})
        assert refused.status_code == 422 and refused.json()["details"]["reason"] == "chat_file_unreadable"
        assert reader.asked == {}

    def test_the_service_being_down_costs_only_what_needs_it(self, container, reader) -> None:
        reader.down = True
        with _client(container) as client:
            sheet = _send(client, CHAT, "a.csv", b"a,b\n1,2\n").json()["file"]
            talk = _send(client, CHAT, "talk.m4a", M4A).json()["file"]
        assert sheet["state"] == "ready" and talk["state"] == "failed"

    def test_apps_are_told_what_is_read(self, container, reader) -> None:
        with _client(container) as client:
            caps = client.get("/api/v3/capabilities").json()
            assert caps["chat_files"]["reads_media"] and caps["knowledge"]["reads_media"] and caps["agent_tasks"]["reads_media"]
            assert caps["chat_files"]["max_file_bytes"] == caps["knowledge"]["max_upload_bytes"] == 25 * 1024 * 1024
            container.file_reading = FileReading()
            assert client.get("/api/v3/capabilities").json()["chat_files"]["reads_media"] is False


class TestLibrary:
    URL = "/api/v3/knowledge/documents"

    def _upload(self, client, name, data):
        return client.post(f"{self.URL}/upload", files={"file": (name, data, "application/octet-stream")},
                           data={"title": name}, params=ANY)

    def test_a_long_file_joins_when_it_is_done(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            sent = self._upload(client, "Talk.m4a", M4A)
            assert sent.status_code == 202 and sent.json()["reading"]["name"] == "Talk.m4a"
            page = client.get(self.URL).json()
            assert page["documents"] == [] and page["reading"][0]["state"] == "reading"
            assert TICKET not in page["reading"][0]["details"]
            assert "reading" not in client.get(self.URL, params={"offset": 50}).json()
            reader.release()
            page = client.get(self.URL).json()
            assert page["reading"] == [] and [d["title"] for d in page["documents"]] == ["Talk.m4a"]
            assert page["documents"][0]["file"]["seconds"] == 540
            found = client.post("/api/v3/knowledge/search", json={"query": "delivery supplier March"}).json()
        assert found["results"] and len(reader.forgotten) == 1

    def test_two_people_looking_store_it_once(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            self._upload(client, "Talk.m4a", M4A)
            reader.release()
            for _ in range(3):
                page = client.get(self.URL).json()
            assert len(page["documents"]) == 1 and len(reader.forgotten) == 1

    def test_one_that_is_lost_stays_in_the_list_as_failed(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            self._upload(client, "Talk.m4a", M4A)
            reader.lose()
            for _ in range(2):
                assert [(r["name"], r["state"]) for r in client.get(self.URL).json()["reading"]] == [("Talk.m4a", "failed")]

    def test_deleting_everything_includes_what_is_being_read(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            self._upload(client, "Talk.m4a", M4A)
            client.delete(self.URL, params={"confirm": "true"})
            assert client.get(self.URL).json()["reading"] == []
        assert len(reader.forgotten) == 1

    def test_another_person_never_sees_it(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            self._upload(client, "Talk.m4a", M4A)
        with _client(container, "bo") as client:
            assert client.get(self.URL).json()["reading"] == []

    def test_down_is_said_for_what_needs_it(self, container, reader) -> None:
        reader.down = True
        with _client(container) as client:
            assert self._upload(client, "Talk.m4a", M4A).status_code == 503
            assert self._upload(client, "a.csv", b"a,b\n1,2\n").status_code == 200


class TestProjects:
    URL = "/api/v3/agents/tasks/attachments"

    def test_a_long_attachment_can_be_asked_after(self, container, reader) -> None:
        reader.hold = True
        with _client(container) as client:
            made = _send(client, self.URL, "Client call.m4a", M4A).json()["attachment"]
            assert made["state"] == "reading" and TICKET not in made["details"]
            assert client.get(f"{self.URL}/{made['id']}").json()["attachment"]["state"] == "reading"
            refused = client.post("/api/v3/agents/tasks", json={"goal": "Build it", "attachments": [made["id"]]})
            assert refused.status_code == 409 and refused.json()["details"]["reason"] == "attachments_reading"
            reader.release()
            done = client.get(f"{self.URL}/{made['id']}").json()["attachment"]
            assert done["state"] == "ready" and done["status"] == "read" and "text" not in done
            assert client.get(f"{self.URL}/nope").status_code == 404
        assert len(reader.forgotten) == 1
        assert next(iter(reader.asked.values()))["keep_source"] is True

    def test_another_person_cannot_ask_after_it(self, container, reader) -> None:
        with _client(container) as client:
            made = _send(client, self.URL, "Client call.m4a", M4A).json()["attachment"]
        with _client(container, "bo") as client:
            assert client.get(f"{self.URL}/{made['id']}").status_code == 404


class TestListening:
    @pytest.mark.asyncio
    async def test_time_is_set_aside_and_what_was_not_used_comes_back(self) -> None:
        now = [1_798_850_000.0]
        allowance = ListeningAllowance(InMemoryCache(), per_file_s=1800, clock=lambda: now[0])
        first, day = await allowance.take("ana", 1800)
        assert first == 1800 and (await allowance.take("ana", 1800))[0] == 0, "a second upload cannot spend the same minutes"
        assert (await allowance.take("bo", 1800))[0] == 1800
        await allowance.give_back("ana", Ticket(job="j", at=0, listen_s=first, day=day), 540.2)
        assert (await allowance.take("ana", 1800))[0] == 1800 - 541
        now[0] += 86_400
        assert (await allowance.take("ana", 1800))[0] == 1800

    @pytest.mark.asyncio
    async def test_two_uploads_at_once_share_one_day(self) -> None:
        allowance = ListeningAllowance(InMemoryCache(), per_file_s=1800)
        got = await asyncio.gather(*(allowance.take("ana", 2400) for _ in range(5)))
        assert sum(seconds for seconds, _ in got) == 2400

    def test_used_up_is_said_and_nothing_is_sent(self, container, reader) -> None:
        object.__setattr__(container.settings.file_reader, "paid_daily_s", 540)
        object.__setattr__(container.settings.file_reader, "free_daily_s", 540)
        with _client(container) as client:
            assert _send(client, CHAT, "one.m4a", M4A).json()["file"]["status"] == "read"
            second = _send(client, CHAT, "two.m4a", M4A).json()["file"]
        assert second["details"]["reason"] == "allowance" and second["state"] == "ready"
        assert len(reader.asked) == 1

    def test_a_lost_recording_costs_nothing(self, container, reader) -> None:
        object.__setattr__(container.settings.file_reader, "paid_daily_s", 600)
        object.__setattr__(container.settings.file_reader, "free_daily_s", 600)
        reader.hold = True
        with _client(container) as client:
            _send(client, CHAT, "one.m4a", M4A)
            reader.lose()
            client.get(CHAT)
            reader.hold = False
            assert _send(client, CHAT, "two.m4a", M4A).json()["file"]["status"] == "read"


class TestFollow:
    @pytest.mark.asyncio
    async def test_it_goes_on_until_the_file_is_finished(self) -> None:
        reading, asked = FileReading(), []

        async def settle(wait_s: float) -> bool:
            asked.append(wait_s)
            return len(asked) == 3

        reading.follow(settle, every_s=0)
        for _ in range(50):
            await asyncio.sleep(0.01)
        assert asked == [20.0] * 3
        await reading.aclose()


class TestSettings:
    def test_a_wrong_setup_is_named_and_never_stops_the_chats(self, monkeypatch) -> None:
        from aura_core.config.settings import FileReaderSettings

        assert FileReaderSettings().problems() == []
        monkeypatch.setenv("AURA_FILE_READER_SECRET", "short")
        problems = FileReaderSettings(url="http://reader.example.com:8080").problems()
        assert len(problems) == 2 and "short" not in " ".join(problems)
        monkeypatch.setenv("AURA_FILE_READER_SECRET", "x" * 32)
        assert FileReaderSettings(url="http://aura-file-reader.railway.internal:8080").problems() == []
