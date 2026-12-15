"""Every code path to the four tables two stacks share (evaluation 2026-12-10, §4.4, R7).

``users``, ``goals``, ``insights`` and ``github_identities`` are reached two ways: raw SQL through
the ``aura_core`` asyncpg adapters, and the legacy SQLAlchemy ORM (``infrastructure/db/models.py``)
that ``services/``, ``api/v2`` and ``tasks.py`` use. Two paths to one table drift: one learns about
a column, a tombstone or an encryption rule and the other does not.
``test_single_access_path_per_table.py`` already gives the encrypted tables one owner; these four
are not there yet.

This test is the inventory, as a ratchet. Every path is listed with its reason. A new path fails,
and so does a listed path that disappeared, so the list can only shrink towards each table's
``aura_core`` owner. R7 (moving auth and the legacy services behind ``aura_core`` ports) is what
shrinks it.

A path is either a SQL string naming the table (``sql``) or an import of its ORM model (``orm``).
Paths are backend-relative and POSIX-style on every OS.
"""

from __future__ import annotations

import ast
import re
from functools import cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
SCANNED = ("aura_core", "services", "api", "infrastructure", "scripts", "tasks.py", "aura_service.py")
MODELS = BACKEND / "infrastructure" / "db" / "models.py"

#: The ``aura_core`` adapter each table should end up reachable through alone.
OWNERS = {
    "users": "aura_core/adapters/postgres_app_users.py",
    "goals": "aura_core/adapters/postgres_goals.py",
    "insights": "aura_core/adapters/postgres_insights.py",
    "github_identities": "aura_core/adapters/postgres_github_identity.py",
}

#: Every other path, with why it exists today. Shrink it; do not grow it.
KNOWN_PATHS: dict[tuple[str, str, str], str] = {
    # -- users -----------------------------------------------------------------------------------
    ("users", "sql", "aura_core/adapters/postgres_github_identity.py"): "reads users to resolve the identity's owner",
    ("users", "sql", "aura_core/adapters/postgres_goals.py"): "joins users to scope goals to their owner",
    ("users", "sql", "aura_core/adapters/postgres_insights.py"): "reads users to resolve the insight owner",
    ("users", "sql", "api/admin_platform.py"): "archive_account marks the row deleted and records the archive (decision register: archive, never erase); moves to the users owner with R7",
    ("users", "sql", "scripts/audit_user_continuity.py"): "operator audit: read-only scan of accounts",
    ("users", "sql", "scripts/import_users_to_firebase.py"): "one-shot operator export to Firebase Auth",
    ("users", "orm", "api/admin_platform.py"): "legacy admin routes: role assignment, erasure (R7)",
    ("users", "orm", "api/v2/github_integration.py"): "legacy GitHub link route resolves the caller (R7)",
    ("users", "orm", "api/v2/insights.py"): "legacy insights routes resolve the caller (R7)",
    ("users", "orm", "services/daily_briefing.py"): "legacy briefing job iterates users (R7)",
    ("users", "orm", "services/insights.py"): "legacy insight generation iterates users (R7)",
    ("users", "orm", "services/security.py"): "legacy auth: account existence for a token subject (R7)",
    ("users", "orm", "tasks.py"): "Celery insights and briefing jobs iterate users (R7)",
    # -- goals -----------------------------------------------------------------------------------
    ("goals", "orm", "services/daily_briefing.py"): "legacy briefing reads a user's goals (R7)",
    # -- insights --------------------------------------------------------------------------------
    ("insights", "orm", "api/v2/insights.py"): "legacy insights routes (R7)",
    ("insights", "orm", "services/daily_briefing.py"): "legacy briefing writes its insight row (R7)",
    ("insights", "orm", "services/insights.py"): "legacy insight generation writes insights (R7)",
    ("insights", "orm", "tasks.py"): "Celery briefing job reads the last briefing per user (R7)",
    # -- github_identities -------------------------------------------------------------------------
    ("github_identities", "sql", "scripts/reencrypt_fields.py"): "operator re-encryption of the stored token",
}

_SQL = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+(" + "|".join(OWNERS) + r")\b", re.IGNORECASE)


@cache
def _orm_classes() -> dict[str, str]:
    """ORM class name -> table, for the four tables, read from the models module."""
    found: dict[str, str] = {}
    for node in ast.parse(MODELS.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if (
                isinstance(item, ast.Assign)
                and any(getattr(t, "id", "") == "__tablename__" for t in item.targets)
                and isinstance(item.value, ast.Constant)
                and item.value.value in OWNERS
            ):
                found[node.name] = item.value.value
    return found


def _files():
    for entry in SCANNED:
        path = BACKEND / entry
        if path.is_file():
            yield path
        elif path.is_dir():
            yield from (p for p in sorted(path.rglob("*.py")) if "__pycache__" not in p.parts)


def _paths() -> set[tuple[str, str, str]]:
    classes = _orm_classes()
    found: set[tuple[str, str, str]] = set()
    for path in _files():
        rel = path.relative_to(BACKEND).as_posix()
        if rel == "infrastructure/db/models.py":
            continue  # the ORM's own definitions
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for match in _SQL.finditer(node.value):
                    found.add((match.group(1).lower(), "sql", rel))
            elif isinstance(node, ast.ImportFrom) and (node.module or "").endswith("db.models"):
                for alias in node.names:
                    if alias.name in classes:
                        found.add((classes[alias.name], "orm", rel))
    return {p for p in found if p[2] != OWNERS[p[0]]}


def test_every_path_to_a_shared_table_is_known() -> None:
    found = _paths()
    new = sorted(found - set(KNOWN_PATHS))
    assert not new, (
        f"new code path(s) to a table two stacks share: {new}. Reach the table through its aura_core "
        f"owner ({OWNERS}) instead of adding SQL or an ORM import; listing it in KNOWN_PATHS is a design "
        "decision that moves R7 backwards."
    )


def test_the_inventory_has_no_stale_entries() -> None:
    stale = sorted(set(KNOWN_PATHS) - _paths())
    assert not stale, f"{stale} no longer reach their table: remove them from KNOWN_PATHS"


def test_the_scan_sees_the_owners_and_the_models() -> None:
    # A moved models module or a renamed owner would let the checks above pass on nothing.
    assert set(_orm_classes().values()) == set(OWNERS)
    for owner in OWNERS.values():
        assert (BACKEND / owner).is_file(), owner
