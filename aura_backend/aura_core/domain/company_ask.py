"""Asking a company's live tools from that company's own apps (ADR-096).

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
from dataclasses import dataclass, replace
from typing import Iterable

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
    "ask_route",
    "ask_route_company",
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
COMPANY_ASK_PROMPT_CHARS = 30_000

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
        or totals by one is refused whole: its answer would say something about the hidden value."""
        if template.kind is not TemplateKind.SQL or template.sql is None:
            return None
        select = template.sql
        if not self.opens(select.schema, select.table):
            return None
        if not self.hidden:
            return template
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


def without_repeats(reads: dict[str, SqlSelect]) -> set[str]:
    """The names in ``reads`` that add nothing: "the orders of one customer" is the orders list with
    its customer filter. Left out so a large system's tools fit what the planner is shown."""
    lists: dict[tuple[str, str], list[SqlSelect]] = {}
    for select in reads.values():
        if not select.aggregates and not select.any_of and select.filters and all(f.optional for f in select.filters):
            lists.setdefault((select.schema, select.table), []).append(select)
    repeated: set[str] = set()
    for name, select in reads.items():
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
