"""Every table that holds a person's data is classified for erasure (KAN-227).

The ``aura_*`` tables carry a plain ``owner_id`` / ``user_id`` with no FK to ``users``, so a new
one is not removed by deleting the account unless somebody writes a step for it. This test makes
that somebody impossible to forget: it reads every table out of the migrations and fails for one
that is not in ``aura_core.security.owner_tables`` with a step, a cascade, or a written reason.
KAN-229's export test reuses the same enumeration.
"""

from __future__ import annotations

import re
from pathlib import Path

from aura_core.security.owner_tables import (
    ATTRIBUTION_COLUMNS, ERASE_CASCADE, ERASE_RETAINED, ERASE_STEP, OWNER_COLUMNS, OWNER_TABLES,
    erase_steps,
)
from tests.migration_schema import schema_from_migrations, tables_with_columns

BACKEND = Path(__file__).resolve().parents[2]


def _core_steps() -> set[str]:
    source = (BACKEND / "api" / "admin_platform.py").read_text(encoding="utf-8")
    core = source.split("async def _erase_core", 1)[1].split("async def erase_account", 1)[0]
    return set(re.findall(r'await step\(\s*"([\w]+)"', core))


def test_every_owner_keyed_table_is_classified() -> None:
    found = tables_with_columns(OWNER_COLUMNS | ATTRIBUTION_COLUMNS)
    unclassified = sorted(set(found) - set(OWNER_TABLES))
    assert not unclassified, (
        f"tables with an owner/user column and no erasure decision: {unclassified}. Add each to "
        "aura_core/security/owner_tables.py with the `_erase_core` step that removes it (and add "
        "the step to api/admin_platform.py), the users-FK cascade, or the reason it is retained."
    )


def test_every_registered_table_exists_in_the_schema() -> None:
    schema = schema_from_migrations()
    stale = sorted(t for t in OWNER_TABLES if t not in schema)
    assert not stale, f"registered tables that no migration creates: {stale}"


def test_every_named_erase_step_exists_in_erase_core() -> None:
    missing = sorted(erase_steps() - _core_steps())
    assert not missing, f"registry names erase steps that _erase_core does not run: {missing}"


def test_a_retention_names_its_reason_and_a_cascade_names_its_key() -> None:
    for table in OWNER_TABLES.values():
        assert table.erase in {ERASE_STEP, ERASE_CASCADE, ERASE_RETAINED}, table
        if table.erase in (ERASE_RETAINED, ERASE_CASCADE):
            assert len(table.erase_detail) >= 20, f"{table.table}: say why, in words"


def test_a_cascade_table_really_has_the_foreign_key() -> None:
    """A table claimed to cascade from ``users`` must declare it (0001 models, or 0019/0020)."""
    import infrastructure.db.models  # noqa: F401
    from infrastructure.db.base import Base

    declared = {
        t.name for t in Base.metadata.tables.values()
        if any(fk.column.table.name == "users" for fk in t.foreign_keys)
    }
    migrations = "".join(p.read_text(encoding="utf-8") for p in (BACKEND / "alembic" / "versions").glob("*.py"))
    for table in OWNER_TABLES.values():
        if table.erase == ERASE_CASCADE and table.table != "users" and table.table not in declared:
            assert re.search(rf"{table.table}[\s\S]{{0,2500}}REFERENCES\s+users\s*\(", migrations), (
                f"{table.table} is registered as cascading from users but no foreign key was found"
            )
