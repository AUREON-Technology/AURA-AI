"""Table and column names read from the Alembic migrations, without a database.

The default suite has no Postgres, but several fitness tests need "every table that has an
``owner_id`` column" (erasure KAN-227, export KAN-229). Migrations are the one schema authority
(CB-20), so this reads their ``CREATE TABLE`` statements and ``op.create_table`` calls and their
``ADD COLUMN`` statements, upgrade side only. ``tests/load/test_owner_tables_postgres.py`` checks the
same list against ``information_schema`` of a really migrated database, which keeps this parser
honest.
"""

from __future__ import annotations

import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"

_CREATE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][\w]*)\s*\(", re.I)
_OP_CREATE = re.compile(r"op\.create_table\(\s*[\"']([\w]+)[\"']", re.I)
_ADD = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?([A-Za-z_]\w*)\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_]\w*)", re.I)
_SA_COL = re.compile(r"sa\.Column\(\s*[\"'](\w+)[\"']")
_CONSTRAINT = {"primary", "foreign", "unique", "check", "constraint", "like", "exclude"}


def _balanced(text: str, start: int) -> str:
    """The text between the parenthesis at ``start - 1`` and its match."""
    depth, i = 1, start
    while i < len(text) and depth:
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
    return text[start:i - 1]


def _columns_of_sql(body: str) -> set[str]:
    columns: set[str] = set()
    depth, current = 0, []
    for ch in body + ",":
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            words = "".join(current).split()
            if words and words[0].lower().strip('"') not in _CONSTRAINT:
                columns.add(words[0].strip('"'))
            current = []
        else:
            current.append(ch)
    return columns


def _upgrade_text(source: str) -> str:
    # Downgrades drop what upgrades create; only the creating half describes the schema.
    parts = re.split(r"^def downgrade\b", source, maxsplit=1, flags=re.M)
    return parts[0]


def schema_from_migrations() -> dict[str, set[str]]:
    """``{table: {columns}}`` as the migrations create them. A ``DROP TABLE`` is not applied: downgrade
    statements sit in module-level tuples, so telling them from an upgrade-side drop would need a
    real SQL parse; the real-Postgres test is the check that catches a table that no longer exists."""
    tables: dict[str, set[str]] = {}
    for path in sorted(VERSIONS.glob("*.py")):
        text = _upgrade_text(path.read_text(encoding="utf-8"))
        text = re.sub(r"--[^\n]*", "", text)
        for match in _CREATE.finditer(text):
            tables.setdefault(match.group(1), set()).update(_columns_of_sql(_balanced(text, match.end())))
        for match in _OP_CREATE.finditer(text):
            body = _balanced(text, text.index("(", match.start()) + 1)
            tables.setdefault(match.group(1), set()).update(_SA_COL.findall(body))
        for match in _ADD.finditer(text):
            tables.setdefault(match.group(1), set()).add(match.group(2))
    # The v2 sync tables are built in a loop by migration 0001 from the SQLAlchemy models, which
    # import without a database.
    from infrastructure.db.base import Base
    import infrastructure.db.models  # noqa: F401  (registers the tables)

    for name, table in Base.metadata.tables.items():
        tables.setdefault(name, set()).update(c.name for c in table.columns)
    return tables


def tables_with_columns(columns: frozenset[str] | set[str]) -> dict[str, set[str]]:
    """Tables that have at least one of ``columns``, with the ones they have."""
    return {t: cols & set(columns) for t, cols in schema_from_migrations().items() if cols & set(columns)}
