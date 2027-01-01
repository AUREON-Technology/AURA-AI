"""What a log line may keep (ADR-093). One hundred planted private details, in every place a line can carry one;
none may reach a title or a sample. Every value here is invented."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

import aura_core
from aura_core.care.cleaner import clean_path, clean_text, exception_of, real_level
from aura_core.care.findings import find_faults
from aura_core.care.words import code_vocabulary
from aura_core.domain.care import FaultKind, Observation

WORDS = code_vocabulary(Path(aura_core.__file__).resolve().parent)
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)

PLANTED = [
    # people's names, as written in full, in small letters and in Arabic
    "Ahmed Hassan", "ahmed hassan", "Mariam Adel", "mariam", "Youssef", "Omar Khaled", "Laila", "Nour Eldin", "Fatma",
    "Karim Mostafa", "John Smith", "Grace Hopper", "Will Stone", "Mark Rivers", "sara", "AMIRA", "أحمد حسن", "مريم",
    "يوسف عادل", "فاطمة", "José Álvarez", "Zoë", "Mohamed-Ali", "El-Sayed", "O'Brien",
    # addresses of every kind
    "mona.adel@example.com", "a+b@mail.example.org", "someone@localhost", "12 Tahrir Street", "Maadi", "Zamalek", "Giza",
    "flat 4b", "192.168.10.44", "10.0.0.7:5432", "2001:db8::ff00:42:8329", "fe80::1", "https://example.com/u/mona?t=1",
    "ftp://files.example.com/cv.pdf", "postgres://u:hunter2@db.example.com/app", "C:\\Users\\mona\\cv.docx",
    "/home/mona/notes.txt",
    # numbers
    "+20 100 123 4567", "01001234567", "0100-123-4567", "(02) 2735 1234", "4111 1111 1111 1111", "4111111111111111",
    "29801011234567", "EG380019000500000000263180002", "A12345678", "1990-05-17", "17/05/1990", "EGP 12500", "$1,234.56",
    # keys, tickets and IDs
    "sk-proj-abcdEFGH1234ijklMNOP", "gh" + "p_16C7e42F292c6912E7710c838347Ae178B4a", "AKIA" + "IOSFODNN7EXAMPLE",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sflKxwRJSMeKKF2QT4", "Bearer abcdefghijklmnop", "password=hunter",
    "token: qwertyuiop", "secret zxcvbnm", "cookie=sessionvalue", "3f2504e0-4f89-11d3-9a0c-0305e82c3301",
    "cmFuZG9tLXZhbHVlLXRoYXQtaXMtbG9uZw==", "deadbeefcafebabe", "u_8f3kd02", "ws_mona_private", "sess-9f8e7d",
    "inv_2026_0042", "QWERTYUIOPASDFGHJKLZXCVBNMQWERTYUIOP",
    # words a person typed
    "my knee hurts since Friday", "divorce papers", "pregnancy test", "the salary of Hany", "عايز أعرف نتيجة التحليل",
    "biopsy", "bankrupt", "قرض", "chemotherapy", "my boss hates me", "طلاق", "insulin", "therapist", "lawsuit",
    # teams, companies and files they named
    "Nile Foods LLC", "Velora", "Project Falcon", "budget_2026_final.xlsx", "Hany CV.pdf", "salaries.csv",
    "acme-internal", "wedding plans.docx", "نتايج.pdf", "#family-chat", "@mona_adel", "Blue Lotus Clinic", "MonaAdel",
    "monaAdel", "mona_adel",
]

#: The words of a planted detail that AURA's own code uses too say nothing about a person. What must not survive is the
#: detail itself, or any word of it that the code does not use.
_ORDINARY = {"project", "street", "test", "the", "of", "my", "me", "since", "plans", "files", "internal", "chat",
             "private", "papers", "session", "password", "token", "secret", "cookie", "bearer", "home", "notes", "blue", "egp",
             "budget", "final", "flat", "users", "family", "will", "mark", "example", "localhost", "postgres", "com",
             "https", "ftp", "app", "pdf", "txt", "csv", "db", "mail", "org", "u", "a", "b", "t", "proj", "inv", "el", "stone"}


def _carriers(detail: str) -> list[Observation]:
    def log(**fields: str) -> Observation:
        return Observation(kind=FaultKind.LOG, service="AURA-AI", at=NOW, level="error", **fields)

    trace = ('Traceback (most recent call last):\n  File "/app/aura_core/llm/router.py", line 12, in complete\n'
             f'    raise ValueError("{detail}")\nValueError: could not read {detail}')
    return [
        log(text=f"request failed for user {detail}"),
        log(text=f"{detail} could not be saved"),
        log(text=f"upload failed: {detail}, will retry"),
        log(text=f'message was "{detail}"'),
        log(text=f"row={detail} rejected", logger=f"aura.{detail}"),
        log(text="the turn failed", exception=trace),
        log(text=trace),
        Observation(kind=FaultKind.REQUEST, service="AURA-AI", at=NOW, method="GET", status=500,
                    path=f"/api/v3/chat/shared/{detail}?name={detail}"),
        Observation(kind=FaultKind.REQUEST, service="AURA-AI", at=NOW, method=detail, status=500, path=detail),
    ]


def test_one_hundred_details_are_planted() -> None:
    assert len(PLANTED) == len(set(PLANTED)) >= 100


@pytest.mark.parametrize("detail", PLANTED)
def test_no_planted_detail_is_kept(detail: str) -> None:
    kept = "\n".join(text for f in find_faults(_carriers(detail), WORDS) for text in (f.title, *f.samples))
    assert kept, "the faults themselves must still be there"
    assert detail.lower() not in kept.lower()
    words = {w.strip(".,:;()[]#@$=\"'").lower() for w in detail.replace("/", " ").replace("\\", " ").split()}
    left = {w for w in words - _ORDINARY if len(w) > 1 and w in kept.lower().split()}
    assert not left, kept


@pytest.mark.parametrize("line,cleaned", [
    ("Connection reset by peer", "Connection reset by peer"),
    ('relation "aura_chats" does not exist', "relation … does not exist"),
    ("QueuePool limit of size 5 overflow 10 reached, connection timed out",
     "… limit of size … overflow … reached, connection timed out"),
    ("", ""),
    ("\x1b[31mfailed\x00 to connect\n", "failed to connect"),
])
def test_the_shape_of_a_message_stays(line: str, cleaned: str) -> None:
    assert clean_text(line, WORDS) == cleaned


def test_a_long_line_is_cut() -> None:
    assert len(clean_text("connection failed " * 1000, WORDS)) <= 240


@pytest.mark.parametrize("path,cleaned", [
    ("/api/v3/chat/runs/abc123", "/api/v3/chat/runs/{…}"), ("/api/v3/chat?x=1#y", "/api/v3/chat"),
    ("/api/v3/admin/plans/Pro/limits", "/api/v3/admin/plans/{…}/limits"), ("", "/"), ("//wp-login.php", "/{…}"),
])
def test_an_address_keeps_its_fixed_steps(path: str, cleaned: str) -> None:
    assert clean_path(path, WORDS) == cleaned


@pytest.mark.parametrize("line,label,level", [
    ("2027-01-01 08:00:00.123 UTC [57] LOG:  checkpoint complete: wrote 12 buffers", "error", "info"),
    ("2027-01-01 08:00:00.123 UTC [57] ERROR:  deadlock detected", "error", "error"),
    ("2027-01-01 08:00:00 UTC [1] FATAL:  the database system is starting up", "error", "critical"),
    ("2027/01/01 08:00:00 [notice] 1#1: start worker process 30", "error", "info"),
    ("2027/01/01 08:00:00 [error] 31#31: open() failed", "error", "error"),
    ("INFO:     Started server process [1]", "error", "info"),
    ("[2027-01-01 08:00:00,1: INFO/MainProcess] Task tasks.x received", "error", "info"),
    ('{"level": "WARNING", "message": "slow"}', "error", "warning"),
    ("Traceback (most recent call last):", "error", "error"), ("ValueError: no", "info", "error"),
    ("TypeError: x is not a function", "error", "error"), ("listening on port 3000", "error", "warning"),
    ("listening on port 3000", "info", "info"), ("", "", "info"),
])
def test_the_programs_own_level_wins_over_the_platforms_label(line: str, label: str, level: str) -> None:
    assert real_level(line, label) == level


def test_a_traceback_gives_its_type_and_the_deepest_step_in_our_code() -> None:
    trace = ('Traceback (most recent call last):\n  File "/app/aura_core/kernel/kernel.py", line 9, in run\n    x()\n'
             '  File "/app/aura_core/llm/router.py", line 12, in complete\n    y()\n'
             '  File "/usr/lib/python3.11/site-packages/httpx/_client.py", line 1, in send\n    z()\n'
             "httpx.ReadTimeout: for https://example.com/mona")
    assert exception_of(trace, WORDS) == ("ReadTimeout", "aura_core/llm/router.py in complete")
    assert exception_of("all is well", WORDS) is None
    assert exception_of("mona.MonaError: x", WORDS) == ("Exception", "")
