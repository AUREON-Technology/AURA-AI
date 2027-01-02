"""Asking a company's live tools from that company's own apps (ADR-097).

A company's server calls AURA with a service key and says, for one signed-in person, which tables
their role opens there and which columns stay hidden from them. This module holds what that means:

* :class:`CompanyAskScope` -- the tables, hidden columns and area names of one question;
* :meth:`CompanyAskScope.narrow` -- one compiled read, cut to that scope, or ``None`` when it reaches
  anything outside it. **Denied by default**: a table that is not listed, an API read and a document
  search are all outside.
* the route a key for asking is issued for, which names its one company.

Nothing here decides who the person is: the company's server does, and the key proves it is that
server. Stdlib only (ADR-001).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping

from .ausm import PROJECT_ID_PATTERN
from .errors import ValidationError
from .templates import FilterOp, ReadTemplate, SqlSelect, TemplateKind

__all__ = [
    "ASK_ROUTE_TEMPLATE",
    "ASK_READ_ROUTE_TEMPLATE",
    "COMPANY_ASK_PROMPT_CHARS",
    "COMPANY_ASK_PROMPT_ID",
    "COMPANY_SCOPE_KEY",
    "CompanyAskScope",
    "WEEKDAYS",
    "ask_dates_note",
    "ask_route",
    "ask_route_company",
    "nothing_found",
    "read_notes",
    "without_repeats",
]

#: The route templates the gateway registers; the key's grant is the first with its company filled in.
ASK_ROUTE_TEMPLATE = "/api/v3/blueprint/{company}/ask"
ASK_READ_ROUTE_TEMPLATE = "/api/v3/blueprint/{company}/ask/{question_id}"

#: Where a turn's scope rides to the tools: ``ToolContext.metadata[COMPANY_SCOPE_KEY]``.
COMPANY_SCOPE_KEY = "company_scope"
#: The one system prompt an asked question runs under, whichever of the company's agents answers.
COMPANY_ASK_PROMPT_ID = "system.company_ask"
#: Room for the planner to see a whole shop's tools. A question in Arabic shares no words with the
#: tools' English names, so what does not fit is cut by order, not by relevance.
COMPANY_ASK_PROMPT_CHARS = 36_000

_ASK_ROUTE = re.compile(r"^POST /api/v3/blueprint/([^/{}]+)/ask$")
_TABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,62}(?:\.[A-Za-z_][A-Za-z0-9_$]{0,62})?$")
_COLUMN = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,62}$")
#: A person as the company's server names them: a number or a code. No ``@`` and no space, so an
#: email or a name cannot be sent by mistake.
_PERSON = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
#: Area names go into the system prompt, so they are letters, digits, spaces and a few signs only.
_AREA = re.compile(r"^[^\W_](?:[\w &,'()/-]{0,38}[\w)])?$", re.UNICODE)
_MAX_TABLES, _MAX_COLUMNS, _MAX_AREAS = 200, 200, 40


def ask_route(company_id: str) -> str:
    """The one route a key for asking about ``company_id`` is issued for."""
    return f"POST {ASK_ROUTE_TEMPLATE.replace('{company}', company_id)}"


def ask_route_company(route: str) -> str | None:
    """The company an ask route names, or ``None`` when ``route`` is not one."""
    match = _ASK_ROUTE.match(route)
    if match is None or not PROJECT_ID_PATTERN.match(match.group(1)):
        return None
    return match.group(1)


def _checked(values: Iterable[str], pattern: re.Pattern[str], limit: int, field: str) -> frozenset[str]:
    found = frozenset(values)
    if len(found) > limit:
        raise ValidationError(f"{field} holds at most {limit} names", details={"field": field})
    bad = sorted(v for v in found if not isinstance(v, str) or not pattern.match(v))
    if bad:
        raise ValidationError(f"{field} holds a name that is not valid", details={"field": field})
    return found


@dataclass(frozen=True, slots=True)
class CompanyAskScope:
    """What one question may read. ``tables`` are names in the ``public`` schema, or
    ``schema.table``; ``hidden`` are column names, hidden in every table."""

    company: str
    company_name: str
    person: str
    tables: frozenset[str]
    hidden: frozenset[str] = frozenset()
    areas: tuple[str, ...] = ()
    #: The company's day: what "today" and a bare date in an argument mean, and its first weekday.
    timezone: str = "UTC"
    week_start: str = "saturday"
    #: A list the company made for AURA -> the tables it stands in for. Once the list is live the tables
    #: are left out, so one question never has two answers.
    replaces: Mapping[str, Iterable[str]] = field(default_factory=dict, compare=False)
    #: What each read of this question did, for the audit row and for "nothing was found": the table, the
    #: dates and how many rows -- never a value from a row. Filled as the reads run.
    reads: list[dict[str, Any]] = field(default_factory=list, compare=False, repr=False)

    def __post_init__(self) -> None:
        if not _PERSON.match(self.person or ""):
            raise ValidationError(
                "person is 1 to 64 letters, digits, - or _: a number or a code, never a name or an email",
                details={"field": "person"})
        name = " ".join(re.sub(r"[^\w &.'-]", " ", self.company_name or "").split())[:60]
        object.__setattr__(self, "company_name", name or self.company)
        object.__setattr__(self, "tables", _checked(self.tables, _TABLE, _MAX_TABLES, "can_read"))
        object.__setattr__(self, "hidden", _checked(self.hidden, _COLUMN, _MAX_COLUMNS, "hide"))
        areas = tuple(dict.fromkeys(a.strip() for a in self.areas))
        _checked(areas, _AREA, _MAX_AREAS, "areas")
        object.__setattr__(self, "areas", areas)
        if self.week_start not in WEEKDAYS:
            raise ValidationError("week_start is a day of the week", details={"field": "week_start"})
        object.__setattr__(self, "replaces", {
            name: _checked(tables, _TABLE, _MAX_TABLES, "replaces") for name, tables in dict(self.replaces).items()})

    @property
    def fingerprint(self) -> str:
        """Changes when what the person may read does, so an earlier answer never outlives the access
        it was given under."""
        import hashlib

        parts = "\n".join((self.company, self.person, ",".join(sorted(self.tables)), ",".join(sorted(self.hidden))))
        return hashlib.sha256(parts.encode("utf-8")).hexdigest()[:24]

    def opens(self, schema: str, table: str) -> bool:
        return f"{schema}.{table}" in self.tables or (schema == "public" and table in self.tables)

    def narrow(self, template: ReadTemplate) -> ReadTemplate | None:
        """``template`` cut to this scope, or ``None`` when it may not run at all.

        A hidden column is taken out of the columns a read returns. A read that filters, groups, sorts
        or totals by one is refused whole: its answer would say something about the hidden value. A
        figures read keeps what it can still say: its hidden totals, splits and filters are taken out."""
        if template.kind is not TemplateKind.SQL or template.sql is None:
            return None
        select = template.sql
        if not self.opens(select.schema, select.table):
            return None
        if not self.hidden:
            return template
        if select.choice_param is not None:
            return self._narrow_figures(template, select)
        used = {f.column for f in (*select.filters, *select.any_of)}
        used |= {a.column for a in select.aggregates if a.column is not None}
        used |= set(select.group_by) | set(select.order_by)
        if used & self.hidden:
            return None
        columns = tuple(c for c in select.columns if c.name not in self.hidden)
        if columns == select.columns:
            return template
        if not columns:
            return None
        return replace(template, sql=replace(select, columns=columns))

    def _narrow_figures(self, template: ReadTemplate, select: SqlSelect) -> ReadTemplate | None:
        if not select.referenced_columns() & self.hidden:
            return template
        if any(f.column in self.hidden and not f.optional for f in select.filters):
            return None
        return replace(template, sql=replace(
            select,
            filters=tuple(f for f in select.filters if f.column not in self.hidden),
            aggregates=tuple(a for a in select.aggregates if a.column not in self.hidden),
            choices=tuple(c for c in select.choices if c.column not in self.hidden)))

    def stood_in_for(self, live: Iterable[tuple[str, str]]) -> frozenset[str]:
        """The tables whose stand-in list is among the ``live`` (schema, table) pairs."""
        names = {t for schema, table in live for t in ((f"{schema}.{table}", table) if schema == "public"
                                                       else (f"{schema}.{table}",))}
        return frozenset(t for name, tables in self.replaces.items() if name in names for t in tables)


#: In the order Python counts them, Monday first.
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _month(day: date, back: int) -> date:
    months = day.year * 12 + day.month - 1 - back
    return date(months // 12, months % 12 + 1, 1)


def _same_day(day: date, back: int) -> date:
    """``day``, ``back`` months earlier; the last day of a month that is too short."""
    first, after = _month(day, back), _month(day, back - 1)
    return min(date(first.year, first.month, 1) + timedelta(days=day.day - 1), after - timedelta(days=1))


def ask_dates_note(now: datetime, week_start: str, zone: str) -> str:
    """The dates people's words mean today, for the planner: a model that works out "this week" itself
    gets its first day wrong, and a wrong first day is a wrong number."""
    today = now.date()
    week = today - timedelta(days=(today.weekday() - WEEKDAYS.index(week_start)) % 7)
    month, year = _month(today, 0), date(today.year, 1, 1)
    day = timedelta(days=1)
    spans = (
        ("today", today, today), ("yesterday", today - day, today - day),
        ("this week", week, today), ("last week", week - 7 * day, week - day),
        ("last 7 days", today - 6 * day, today), ("last 30 days", today - 29 * day, today),
        ("this month", month, today), ("last month", _month(today, 1), month - day),
        ("last 3 months", _same_day(today, 3), today), ("last 6 months", _same_day(today, 6), today),
        ("this year", year, today), ("last year", date(today.year - 1, 1, 1), year - day),
    )
    listed = "; ".join(f"{name}: {start} to {end}" for name, start, end in spans)
    return (f"Dates here are {zone} dates, and a week starts on {week_start.capitalize()}. Use these, both days "
            f"included: {listed}. For how many, how much or which most, use a figures tool, never a list: a list is cut "
            "short. To count one status, split the figures by status and read its line. To find something by its name, "
            "search one part of the name first. A tool with aura_ in its name holds the company's own totals: when one "
            "fits, use it before any other.")


#: No read ran, so nothing is known: "there is no data on low stock" was told of a shop that keeps both
#: figures, with advice to ask a person who may not exist.
NOTHING_READ_NOTE = (
    "Execution note (system): no records were read for this question, so you do not know whether they hold "
    "the answer. If it asks about the company's records, say you could not look it up this time and offer one "
    "way to ask it again. Never say there is no data, and never send the person to a colleague or a manager.")


def nothing_found(reads: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the question was about something by its name and nothing has that name."""
    done = list(reads)
    return any(r["kind"] == "search" for r in done) and not any(r["matched"] for r in done)


def read_notes(reads: Iterable[Mapping[str, Any]]) -> list[str]:
    """What the answer has to know about the reads behind it, in our own words: the dates each covered,
    a zero that is a zero, a list that was cut. Rows alone say none of it, and the same empty result was
    once told as "none this week" and nine minutes later as "no data" (ADR-098)."""
    reads = list(reads)
    if not reads:
        return [NOTHING_READ_NOTE]
    notes: list[str] = []
    for read in reads:
        what = re.sub(r"[^a-z0-9]+", " ", read["table"].lower().removeprefix("aura_")).strip()
        start, end = read["from"], read["to"]
        covered = (f"from {start} to {end}" if start and end else f"from {start} on" if start
                   else f"up to {end}" if end else "all dates")
        if not read["matched"] and read["worded"]:
            said = ("0 records match the status or kind asked for, and that word may not be one these records use. "
                    "Say none were found with it, name the word, and do not call it a total of zero")
        elif read["kind"] == "figures" and read["cut"]:
            said = f"only the {read['rows']} largest groups are shown. Do not add them up to a total"
        elif read["kind"] == "figures":
            said = (f"{read['matched']} records match, and each figure is over all of them" if read["matched"]
                    else "0 records match. That is a real zero: answer 0, never \"no data\"")
        elif not read["matched"]:
            said = ("nothing has that name. Say which name was not found; do not guess another"
                    if read["kind"] == "search" else
                    "0 records match. That is a real zero: answer 0, never \"no data\"")
        elif read["cut"]:
            said = (f"only the first {read['rows']} were read and there can be more. Never count or add up these "
                    "rows; say the list was cut short unless that many were asked for")
        else:
            said = f"{read['rows']} records, all of them"
        note = f"Execution note (system): the read of {what}{f' covered {covered}' if read['dated'] else ''}: {said}."
        if start or end:
            note += " Name these dates in the answer."
        notes.append(note)
    return list(dict.fromkeys(notes))


def without_repeats(reads: dict[str, SqlSelect]) -> set[str]:
    """The names in ``reads`` that add nothing: "the orders of one customer" is the orders list with
    its customer filter, and a table's figures say all its single totals do. Left out so a large
    system's tools fit what the planner is shown, and the better read is the one it picks."""
    counted = {(s.schema, s.table) for s in reads.values() if s.choice_param is not None}
    lists: dict[tuple[str, str], list[SqlSelect]] = {}
    for select in reads.values():
        if not select.aggregates and not select.any_of and select.filters and all(f.optional for f in select.filters):
            lists.setdefault((select.schema, select.table), []).append(select)
    repeated: set[str] = set()
    for name, select in reads.items():
        if select.aggregates and select.choice_param is None and (select.schema, select.table) in counted:
            repeated.add(name)
            continue
        if select.aggregates or select.any_of or len(select.filters) != 1:
            continue
        only = select.filters[0]
        if only.optional or only.op is not FilterOp.EQ:
            continue
        for wider in lists.get((select.schema, select.table), ()):
            if set(select.columns) <= set(wider.columns) and any(
                    f.column == only.column and f.op is FilterOp.EQ for f in wider.filters):
                repeated.add(name)
                break
    return repeated
