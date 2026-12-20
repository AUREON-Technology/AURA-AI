"""One adapter owns each shared table (KAN-87).

A table with two code paths drifts: one path learns about field encryption, tombstones or a new
column and the other does not. The three tables below carry user data under ADR-032's field
encryption, so each has exactly one owning adapter; everything else reaches it through that
adapter's port (``MemoryStore``, ``PersonalOsStore``, ``UserDataKeyStore``).

The test reads the code (AST string constants), not the review. A file may name an owned table
in SQL only if it is the owner or is listed in ``REVIEWED_EXCEPTIONS`` with the reason -- adding
a line there is a design decision, not a test fix.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("aura_core", "services", "api", "infrastructure", "scripts", "tasks.py", "aura_service.py")

#: table -> the one file whose SQL may name it.
OWNERS = {
    "aura_memories": "aura_core/adapters/postgres_store.py",
    "aura_personal_os_records": "aura_core/adapters/postgres_personal_os.py",
    "aura_user_data_keys": "aura_core/adapters/postgres_user_data_keys.py",
    "aura_generated_documents": "aura_core/adapters/postgres_generated_documents.py",
    #: ADR-084: reports and safety refusals on made files; the reason is sealed.
    "aura_generated_file_reports": "aura_core/adapters/postgres_generated_documents.py",
    #: The Fawry card on file is sealed at rest (SEC-002, revision 0053).
    "aura_subscriptions": "aura_core/adapters/postgres_billing.py",
}

#: (table, file) -> why it may touch the table directly. Reviewed.
REVIEWED_EXCEPTIONS = {
    ("aura_memories", "scripts/reencrypt_fields.py"):
        "operator re-encryption job: must read and rewrite the stored ciphertext itself, which the "
        "store deliberately never exposes",
    ("aura_memories", "scripts/key_escrow_drill.py"):
        "KAN-228 drill: proves the restored column is ciphertext (a read through the store would decrypt it)",
    ("aura_personal_os_records", "scripts/reencrypt_fields.py"): "same: ciphertext in place",
    ("aura_user_data_keys", "scripts/reencrypt_fields.py"): "same: wraps/rotates the stored keys",
    ("aura_generated_documents", "scripts/reencrypt_fields.py"): "same: title and PDF bytes in place (ADR-074)",
    ("aura_subscriptions", "scripts/reencrypt_fields.py"): "same: the card token and Fawry profile in place (SEC-002)",
    ("aura_personal_os_records", "scripts/move_personal_os_records.py"):
        "one-shot operator move between owners (ADR-032 account merge); an owner-id rewrite the "
        "store's per-owner API cannot express",
}

_SQL = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+(" + "|".join(OWNERS) + r")\b", re.IGNORECASE)


def _files():
    for entry in SCANNED:
        path = ROOT / entry
        if path.is_file():
            yield path
        elif path.is_dir():
            yield from (p for p in path.rglob("*.py") if "__pycache__" not in p.parts)


def _sql_strings(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node.value


def _offenders():
    found = []
    for path in _files():
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("alembic/"):
            continue
        for text in _sql_strings(path):
            for match in _SQL.finditer(text):
                table = match.group(1).lower()
                if rel != OWNERS[table] and (table, rel) not in REVIEWED_EXCEPTIONS:
                    found.append((table, rel))
    return sorted(set(found))


def test_each_owned_table_is_reached_only_through_its_adapter():
    assert _offenders() == [], (
        "SQL on an owned table outside its adapter: route it through the port, or add a reviewed "
        "exception with a reason"
    )


def test_owners_and_exceptions_exist_and_exceptions_are_still_needed():
    for table, owner in OWNERS.items():
        assert (ROOT / owner).is_file(), f"{table}: owner {owner} is gone"
        names = {m.group(1).lower() for text in _sql_strings(ROOT / owner) for m in _SQL.finditer(text)}
        assert table in names, f"{owner} no longer touches {table}; update OWNERS"
    for table, rel in REVIEWED_EXCEPTIONS:
        path = ROOT / rel
        assert path.is_file(), f"exception for {rel} is stale (file gone)"
        names = {m.group(1).lower() for text in _sql_strings(path) for m in _SQL.finditer(text)}
        assert table in names, f"{rel} no longer touches {table}; remove the exception"
