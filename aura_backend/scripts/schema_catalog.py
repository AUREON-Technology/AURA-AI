#!/usr/bin/env python3
"""Extract the application schema of a PostgreSQL database as JSON (unified schema work).

The catalog is the single source for the schema dictionary, the ERDs and the PDF
(``scripts/schema_docs.py``). It is read from ``pg_catalog``, never from model files, so what the
documents say is what ``alembic upgrade head`` built.

    DATABASE_URL=postgresql://user@host/db python scripts/schema_catalog.py > catalog.json

Three populations are kept apart and never summed:

* ``tables``: application tables in schema ``public`` (every table except ``alembic_version``);
* ``alembic``: the migration bookkeeping (the revision the database is at);
* the device-local Drift schema is **not** in PostgreSQL at all; ``scripts/schema_docs.py`` reads it
  from ``aura_client`` separately.

Reads through the standard ``psql`` client, so it adds no Python dependency and works on any
disposable database. ``--psql`` overrides the client path.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

_COLUMNS = """
select c.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
       coalesce(pg_get_expr(d.adbin, d.adrelid), ''), a.attgenerated <> ''
from pg_attribute a
join pg_class c on c.oid = a.attrelid
join pg_namespace n on n.oid = c.relnamespace
left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
where n.nspname = 'public' and c.relkind = 'r' and a.attnum > 0 and not a.attisdropped
order by c.relname, a.attnum
"""

_CONSTRAINTS = """
select c.relname, k.conname, k.contype::text, pg_get_constraintdef(k.oid), k.confdeltype::text,
       coalesce(rc.relname, '')
from pg_constraint k
join pg_class c on c.oid = k.conrelid
join pg_namespace n on n.oid = c.relnamespace
left join pg_class rc on rc.oid = k.confrelid
where n.nspname = 'public' and k.contype in ('p', 'f', 'u', 'c')
order by c.relname, k.contype, k.conname
"""

_INDEXES = """
select tablename, indexname, indexdef from pg_indexes where schemaname = 'public'
order by tablename, indexname
"""

_TRIGGERS = """
select c.relname, t.tgname, pg_get_triggerdef(t.oid)
from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and not t.tgisinternal
order by c.relname, t.tgname
"""

_DELETE_ACTIONS = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT", " ": ""}


def _psql(psql: str, url: str, sql: str) -> list[list[str]]:
    proc = subprocess.run(
        [psql, url, "-X", "-A", "-t", "-F", "\x1f", "-R", "\x1e", "-c", sql],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise SystemExit(f"psql failed: {proc.stderr.strip()}")
    return [row.split("\x1f") for row in proc.stdout.split("\x1e") if row.strip("\n")]


def extract(url: str, psql: str = "psql") -> dict:
    version = _psql(psql, url, "select version_num from alembic_version")
    server = _psql(psql, url, "show server_version")
    tables: dict[str, dict] = {}
    for rel, _num, name, typ, notnull, default, generated in _psql(psql, url, _COLUMNS):
        t = tables.setdefault(rel, {"columns": [], "constraints": [], "indexes": [], "triggers": []})
        t["columns"].append(
            {"name": name, "type": typ, "not_null": notnull == "t", "default": default, "generated": generated == "t"}
        )
    for rel, name, kind, definition, deltype, ref in _psql(psql, url, _CONSTRAINTS):
        if rel in tables:
            tables[rel]["constraints"].append(
                {"name": name, "kind": {"p": "PRIMARY KEY", "f": "FOREIGN KEY", "u": "UNIQUE", "c": "CHECK"}[kind],
                 "definition": definition, "on_delete": _DELETE_ACTIONS.get(deltype, "") if kind == "f" else "",
                 "references": ref}
            )
    for rel, name, definition in _psql(psql, url, _INDEXES):
        if rel in tables:
            tables[rel]["indexes"].append({"name": name, "definition": definition})
    for rel, name, definition in _psql(psql, url, _TRIGGERS):
        if rel in tables:
            tables[rel]["triggers"].append({"name": name, "definition": definition})
    app = {name: body for name, body in sorted(tables.items()) if name != "alembic_version"}
    return {
        "alembic": {"revision": version[0][0].strip() if version else None, "table": "alembic_version" in tables},
        "server_version": server[0][0].strip().split()[0] if server else None,
        "table_count": len(app),
        "column_count": sum(len(t["columns"]) for t in app.values()),
        "tables": app,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--url", default=os.environ.get("DATABASE_URL", ""), help="libpq URL (default: $DATABASE_URL)")
    parser.add_argument("--psql", default="psql")
    args = parser.parse_args(argv)
    if not args.url:
        parser.error("a database URL is required (--url or DATABASE_URL)")
    # psql wants a libpq URL, not SQLAlchemy's +asyncpg form
    url = re.sub(r"^postgresql\+\w+://", "postgresql://", args.url)
    json.dump(extract(url, args.psql), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
