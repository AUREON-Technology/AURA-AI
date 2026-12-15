"""``GET /me/export`` covers every owner-keyed store, or says why not (KAN-229).

Shares its table enumeration with the erasure fitness test (``test_owner_tables_registry``): the same
migrations, the same registry. A new table with an owner column cannot ship until someone decides both
what erasing an account does to it *and* whether the person gets it back in their download.
"""

from __future__ import annotations

from aura_core.api.export import BUNDLE_SECTIONS
from aura_core.security.owner_tables import (
    ATTRIBUTION_COLUMNS, EXPORT_EXCLUDED, EXPORT_SECTION, OWNER_COLUMNS, OWNER_TABLES, export_sections,
)
from tests.migration_schema import tables_with_columns


def test_every_owner_keyed_table_is_in_the_export_or_explicitly_excluded() -> None:
    found = tables_with_columns(OWNER_COLUMNS | ATTRIBUTION_COLUMNS)
    undecided = sorted(
        t for t in found
        if t not in OWNER_TABLES or OWNER_TABLES[t].export_detail == "not yet classified"
    )
    assert not undecided, (
        f"tables with no export decision: {undecided}. Add a section to aura_core/api/export.py and name it "
        "in aura_core/security/owner_tables.py (_EXPORT), or exclude it there with the reason."
    )


def test_a_table_said_to_be_exported_names_a_section_the_bundle_has() -> None:
    for table in OWNER_TABLES.values():
        if table.export == EXPORT_SECTION:
            assert table.export_detail in BUNDLE_SECTIONS, (
                f"{table.table} is exported as {table.export_detail!r}, which BUNDLE_SECTIONS lacks")


def test_a_table_left_out_of_the_export_says_why() -> None:
    for table in OWNER_TABLES.values():
        if table.export == EXPORT_EXCLUDED:
            assert len(table.export_detail) >= 20, f"{table.table}: an exclusion needs a real reason"


def test_every_section_of_the_bundle_is_accounted_for_by_a_table() -> None:
    assert set(BUNDLE_SECTIONS) <= export_sections(), (
        f"bundle sections no table is registered against: {sorted(set(BUNDLE_SECTIONS) - export_sections())}")


def test_the_bundle_no_longer_has_any_cap() -> None:
    import aura_core.api.export as export

    assert not [n for n in vars(export) if n.startswith("MAX_")], "a hard cap came back into the export"
