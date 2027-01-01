"""The lines system care already understands (ADR-093, amended): the real ones of the first look on 2027-01-01."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import aura_core
from aura_core.adapters.care_store import InMemoryCareStore
from aura_core.care.cleaner import without_prefix
from aura_core.care.findings import RULES, find
from aura_core.care.known import KNOWN, describe, known_line, note_words
from aura_core.care.parts import MODULES
from aura_core.care.runner import CareRunner
from aura_core.care.service import RULES_KEY, CareService, fault_payload
from aura_core.care.words import code_vocabulary
from aura_core.domain.care import CareJob, FaultKind, FaultState, Observation, SeenFault, Severity, SourceReading

WORDS = code_vocabulary(Path(aura_core.__file__).resolve().parent)
NOW = datetime(2027, 1, 1, 16, 0, tzinfo=timezone.utc)
PG, SEARX = "2027-01-01 02:05:38.830 UTC [528777] ", "2027-01-01 11:35:26,033 ERROR:searx.engines: (PID 589) "


def log(service: str, text: str, times: int = 1, *, level: str = "", at: datetime = NOW, **more) -> list[Observation]:
    return [Observation(kind=FaultKind.LOG, service=service, at=at, text=text, level=level, label="error", **more)] * times


def check(name: str, ran: datetime = NOW) -> Observation:
    return Observation(kind=FaultKind.CHECK, service="GitHub", at=NOW, text=f"the check {name} fails on main", ran_at=ran)


FIRST_LOOK = [
    *log("Postgres", PG + "ERROR:  deadlock detected", 2),
    *log("Postgres", PG + 'CONTEXT:  while updating tuple (1992,58) in relation "aura_graph_entities"'),
    *log("Postgres", PG + "STATEMENT:  "), *log("Postgres", "\tProcess 528778 waits for ShareLock on transaction 9"),
    *(o for site in ("openstreetmap", "wikidata", "wikipedia") for o in (
        *log("searxng", f"{SEARX}{site}: can't register engine (loading engine failed)", 5),
        *log("searxng", f"{SEARX}{site}: engine setup was not successful", 5),
        *log("searxng", f"2027-01-01 11:35:26,006 ERROR:searx.engines.{site}: {site} engine requires "
                        "general.contact_url (SEARXNG_CONTACT_URL)", 5))),
    *log("searxng", SEARX + "torch: can't register engine (loading engine failed)", 5),
    *log("searxng", "2027-01-01 11:35:26,332 ERROR:searx.botdetection: X-Forwarded-For nor X-Real-IP header is set!", 5),
    *log("AURA-Admin", "Error: aborted", 13), *log("AURA-Admin", "    at abortIncoming (node:_http_server:840:17)", 13),
    *log("AURA-Admin", "  code: 'ECONNRESET'", 13), *log("AURA-Admin", "}", 60),
    *log("AURA-Admin", 'Error: The Server Reference ID did not match the expected format. Received "y".', 3),
    *log("aura-cloud-cleanup", "host-agent relay off: a paired desktop is reachable only from the gateway worker holding "
                               "its socket, so run one worker (AURA_WORKERS=1)", 287, level="WARNING"),
    *log("aura-cloud-cleanup", "no enabled provider declares SUPPORTS_JSON_MODE=true: structured-output (json_schema) "
                               "requests will find no eligible provider. Set it.", 287, level="WARNING"),
    *log("AURA-AI", "hosted open-weight inference permitted by AURA_ALLOW_HOSTED_INFERENCE; prompts and retrieved "
                    "content are sent to this provider", 66),
    *log("aura-worker", "redis cache operation failed", 16, level="WARNING"),
    *log("aura-worker", "prompt pin sync failed; keeping the last known pins", 3, level="ERROR",
         exception="redis.exceptions.ConnectionError: gone"),
    check("assurance-nightly"), check("web-app-main-channel"),
]


def rows(observations) -> list[tuple[str, str, int]]:
    return [(f.severity, f.title, f.count) for f in find(observations, WORDS).faults]


def test_the_first_look_gives_five_rows() -> None:
    assert sorted(rows(FIRST_LOOK)) == sorted([
        (Severity.MEDIUM, "Two knowledge updates blocked each other, and one was lost", 2),
        (Severity.MEDIUM, "Web search starts without Wikipedia, Wikidata and OpenStreetMap", 45),
        (Severity.MEDIUM, "the check assurance-nightly fails on main", 1),
        (Severity.MEDIUM, "the check web-app-main-channel fails on main", 1),
        (Severity.LOW, "A background worker lost the shared cache for a while", 19),
    ])
    notes = find(FIRST_LOOK, WORDS).notes
    assert notes[("relay-off", "aura-cloud-cleanup")] == 287 and notes[("page-closed", "AURA-Admin")] == 13


@pytest.mark.parametrize("seen,title", [
    (log("searxng", "2027-01-01 11:35:26,033 ERROR:searx.search: the whole search failed"), "the whole search failed"),
    (log("Postgres", PG + "FATAL:  out of shared memory"), "out of shared memory"),
    (log("AURA-AI", "upload failed", level="ERROR"), "upload failed"),
    # A known line with one more thing in it, from another service, or with a traceback is not a note.
    (log("AURA-Admin", "Error: aborted while writing the file"), "Error: aborted while writing the file"),
    (log("aura-worker", "Error: aborted"), "Error: aborted"),
    (log("AURA-AI", "remote inference host permitted by AURA_ALLOW_REMOTE_INFERENCE", level="CRITICAL"), None),
    (log("AURA-AI", "remote inference host permitted by AURA_ALLOW_REMOTE_INFERENCE", level="ERROR",
         exception="ValueError: x"), None),
])
def test_what_it_does_not_know_still_shows(seen, title) -> None:
    found = find(FIRST_LOOK + seen, WORDS)
    assert len(found.faults) == 6
    assert title is None or title in [f.title for f in found.faults]


def test_a_block_in_another_table_is_not_called_a_knowledge_update() -> None:
    (fault,) = find(log("Postgres", PG + "ERROR:  deadlock detected")
                    + log("Postgres", PG + 'CONTEXT:  while updating tuple (1,2) in relation "aura_usage_counters"')
                    + log("Postgres", PG.replace("528777", "1") + 'CONTEXT:  in relation "aura_graph_entities"'), WORDS).faults
    assert (fault.title, fault.part) == ("Two updates blocked each other, and the database stopped one", "platform.database")


@pytest.mark.parametrize("line,left", [
    (PG + "ERROR:  deadlock detected", "deadlock detected"), (SEARX + "x failed", "x failed"),
    ("2027/01/01 08:00:00 [error] 30#30: *71 upstream timed out", "upstream timed out"),
    ("[2027-01-01 10:00:00,1: ERROR/MainProcess] task died", "task died"), ("ERROR:    Exception in app", "Exception in app"),
    ("it failed at 2027-01-01 02:05:38.830 UTC [1] ERROR:  x", "it failed at 2027-01-01 02:05:38.830 UTC [1] ERROR:  x"),
])
def test_the_start_of_a_line_is_taken_off(line, left) -> None:
    assert without_prefix(line)[0] == left


def test_every_entry_says_what_it_means_in_both_languages() -> None:
    parts = {p.key for m in MODULES for p in m.parts}
    for entry in KNOWN:
        assert all(w[lang].strip() for w in (entry.name, entry.meaning) for lang in ("en", "ar")), entry.key
        assert entry.severity in (None, Severity.LOW, Severity.MEDIUM, Severity.HIGH)
        assert entry.severity is None or entry.part in parts
        assert known_line((entry.services or ("AURA-AI",))[0], "anything at all") is None


def test_no_persons_words_reach_a_known_row() -> None:
    line = ('2026/12/31 22:35:50 [error] 30#30: *71 upstream sent too big header while reading response header from '
            'upstream, client: 100.64.0.39, request: "GET /android HTTP/1.1", host: "mona.example"')
    found = find(log("AURA-Web", line) + log("searxng", SEARX + "wikipedia: can't register engine mona@example.com"), WORDS)
    assert "mona" not in str(found) and "100.64" not in str(found) and len(found.faults) == 1


class Logs:
    name = "logs"

    def __init__(self, *seen: Observation) -> None:
        self.seen, self.asked = seen, []

    async def read(self, since, until):
        self.asked.append(since)
        return SourceReading(tuple(o for o in self.seen if since < o.at <= until))


class Clock:
    at = NOW

    def now(self) -> datetime:
        return self.at


async def test_the_first_look_with_new_rules_clears_the_old_rows() -> None:
    store, clock, hour = InMemoryCareStore(), Clock(), timedelta(hours=1)

    def old(print_: str, title: str, kind: str = FaultKind.LOG) -> SeenFault:
        return SeenFault(print_, kind, "AURA-AI", title, Severity.LOW, 4, NOW - 3 * hour, NOW - 3 * hour)

    same = log("AURA-AI", "upload failed", level="ERROR", at=NOW - 3 * hour)
    print_ = find(same, WORDS).faults[0].fingerprint
    left = log("AURA-AI", "a line to leave", level="ERROR", at=NOW - 3 * hour)
    left_print = find(left, WORDS).faults[0].fingerprint
    await store.record_faults([old("gone-name", "… UTC […: deadlock detected"), old(print_, "upload failed"),
                               old(left_print, "left"), old("r", "GET / answers 500", FaultKind.REQUEST)], NOW)
    aside = next(f for f in await store.faults(state=None, limit=9) if f.fingerprint == left_print)
    await store.decide_fault(aside.id, state=FaultState.SET_ASIDE, by="root", reason=None, now=NOW)
    await store.put_value("cursor:logs", {"until": (NOW - 2 * hour).isoformat()}, NOW)
    source = Logs(*same, *left, *log("AURA-AI", "upload failed", level="ERROR", at=NOW - hour),
                  *log("Postgres", PG + "ERROR:  deadlock detected", at=NOW - 3 * hour))
    care, console = CareRunner(store, (source,), WORDS, clock), CareService(store, clock, enabled=True)

    async def look() -> dict:
        await care.beat()
        await console.start(CareJob.ANALYSIS, by="root")
        await care.tick()
        return {f.title: (f.state, f.count, f.came_back) for f in await store.faults(state=None, limit=9)}

    seen = await look()
    assert source.asked == [NOW - 24 * hour]
    assert seen == {
        "… UTC […: deadlock detected": ("gone", 4, False),
        "Two updates blocked each other, and the database stopped one": ("open", 1, False),
        "upload failed": ("open", 5, False),  # only the new one is added; the old look had counted the other
        "left": ("set_aside", 4, False), "GET / answers 500": ("open", 4, False)}
    assert (await store.value(RULES_KEY)) == {"version": RULES}
    clock.at = NOW + hour
    assert await look() == seen  # an ordinary look again: it reads from the last one on and clears nothing
    assert source.asked[1] == NOW


async def test_what_the_console_gets() -> None:
    store, clock = InMemoryCareStore(), Clock()
    console = CareService(store, clock, enabled=True)
    assert await console.notes() == {"notes": [], "notes_at": None}
    source = Logs(*FIRST_LOOK[:-2], *log("AURA-AI", "upload failed", level="ERROR"))
    care = CareRunner(store, (source,), WORDS, clock)
    await care.beat()
    await console.start(CareJob.ANALYSIS, by="root")
    await care.tick()
    told = await console.notes()
    assert told["notes_at"] == NOW.isoformat()
    first = told["notes"][0]
    assert (first["count"], first["service"]) == (287, "aura-cloud-cleanup") and first["reason"]["ar"]
    faults = {f["title"]: f for f in await console.faults("open", 50)}
    known = faults["Two knowledge updates blocked each other, and one was lost"]
    assert known["name"]["ar"].startswith("تحديثين") and "documents are safe" in known["meaning"]["en"]
    assert (faults["upload failed"]["name"], faults["upload failed"]["meaning"]) == (None, None)


async def test_a_check_says_when_it_last_ran() -> None:
    store = InMemoryCareStore()
    for day in (0, 1):
        await store.record_faults(find([check("assurance-nightly", NOW + timedelta(days=day))], WORDS).faults, NOW)
    (fault,) = await store.faults(state=None, limit=5)
    shown = fault_payload(fault)
    assert (shown["ran_at"], shown["samples"]) == ((NOW + timedelta(days=1)).isoformat(timespec="seconds"), [])
    assert shown["name"]["en"] == "GitHub check fails: assurance-nightly" and "small test model" in shown["meaning"]["en"]
    await store.record_faults(find([check("some-new-check")], WORDS).faults, NOW)
    other = next(f for f in await store.faults(state=None, limit=5) if f.id != fault.id)
    assert describe(other)[1] is None and note_words("nothing") is None
