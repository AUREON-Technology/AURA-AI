# ADR-093 — System care looks at AURA from outside it, and only looks

**Status:** Proposed 2027-01-01 (built, not run against the live platform; the owner accepts) · **Reads with:** ADR-001 (layers), ADR-037 (control center), ADR-060 (alerts carry no content), ADR-061 (no user tools in workers), ADR-087 (schedules) · **Plan:** [`system-care_plan.md`](../plans/system-care_plan.md), stage 2

## Context

AURA is to find its own faults, plan the fixes, and build them once the SuperAdmin approves. Everything after that first
step rests on a list of faults that is true and that holds nobody's words. Logs, addresses and error messages can hold
anything a person typed, and later a model that can write code will read this list.

## Decisions

1. **A process of its own** (`aura_backend/care_service.py`), not the gateway and not a Celery worker. A look that reads
   thousands of lines takes no room from people's chats, and a gateway that is down can still be seen to be down. It builds a
   database pool, its sources and the words of the code, never the container.
2. **It only looks.** The runner loads no kernel, no tool and no model; `tests/architecture/test_care_stays_apart.py` loads
   the real process and checks. The console and the runner meet only in four tables (migration 0074): a button leaves a
   request, the runner takes it.
3. **Words are let in, not filtered out** (`care/words.py`, `care/cleaner.py`). Patterns take out addresses, links, numbers,
   keys and quoted text, and then a word stays only if AURA's own code logs it, raises it or uses it as a name, or it is on a
   short list of technical words. A name nobody thought of is not in the code, so it does not stay. The cost is that a message
   from a library can lose a useful word. A test plants over one hundred invented details in every place a line has.
4. **The line's own level decides.** The platform calls everything on the error stream an error. A line that carries no level
   counts as an error only when it looks like one.
5. **Fixed rules say how serious a fault is** (`care/findings.py`), the same every time and free. Critical means AURA does not
   answer, or many sign-ins or payments fail.
6. **One fault is one cause.** Lines with the same cleaned words and the same place in the code are counted together. A fault
   not seen for a week is gone, and it opens again if it comes back. One the SuperAdmin set aside stays aside.
7. **Every look starts where the last one ended**, for each source alone, so nothing is counted twice and a source that was
   away is read again. A look that could not read a source, or not all of it, says so.
8. **A free alarm beside the schedule** asks every five minutes whether AURA answers. Two misses in a row are a critical fault.
9. **A phone alert goes only to a SuperAdmin who switched it on**, in words that name nothing. The gateway sends it, because it
   holds the key, so an alert about the gateway itself can arrive only once it is back. The platform's own uptime alert covers
   the time in between.
10. **The map of parts is in the code** (`care/parts.py`): 16 modules, 92 parts, and the files of each. A file no part names is
    shown as not placed yet.

### Amended 2027-01-01, after the first look

11. **AURA keeps a list of lines it already understands** (`care/known.py`), changed only in code review. A known fault has a
    fixed seriousness, a name and a meaning in both languages, and one row per service whatever words the line used. A
    **note** looks like a problem and is none; its entry must say why.
12. **Hiding is the risk, so it is narrow.** A note matches the whole line, never a part of it, never one with a traceback or a
    critical level. Every line no entry matches is judged by the old rules. The run counts the notes, and the console shows them.
13. **The start of a line is taken off before it is compared** (date, level, process, program), so the same message is the same
    fault whichever program wrote it, and the title is the message.
14. **Coming back counts.** On the third different day a fault goes one step up, never to critical.
15. **The rules have a number** (`findings.RULES`). The first look with a new number reads the last day of logs again, adds to a
    row it keeps only what that row had not counted, and moves log rows the new rules no longer make to gone. Whoever changes
    `known.py` so that lines already on the list get another row raises the number.
16. **No migration.** A known fault's name is read from the code when it is shown, and a check's last run is kept as its sample.

## Consequences

* Off until the owner sets `AURA_CARE_ENABLED` and creates the service. Until then the console says so.
* Railway has no read-only project token. The runner sends queries only, and refuses any other text, but whoever reads the
  runner's settings could do more with the token. It belongs on that service alone.
* The checks and the map read the public repository without a key. If it becomes private, both need one.
* Plans, approved fixes and improvements (stages 3 to 6) each need a decision of their own. A stage that gives this list to a
  model must still treat every line of it as data.
* Downgrading the migration deletes the history and the decisions, so the destructive-downgrade guard applies.
