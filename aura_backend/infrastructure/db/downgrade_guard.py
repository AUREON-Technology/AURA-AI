"""A global guard for migration downgrades that delete data (KAN-80).

A downgrade that drops a table or column, or deletes rows, destroys data the older schema has no
place for; it cannot be undone by re-upgrading. Before this guard only ``0019`` and ``0030``
refused on their own (``tests/load/test_migration_data_guards_postgres.py``); about forty others
ran silently, so one ``alembic downgrade -1`` on production could erase a feature's data.

The guard classifies each revision by reading its ``downgrade()`` source, not from a list someone
has to remember to extend: a new migration that drops or deletes is covered the day it is added.
``alembic/env.py`` runs it before any step executes, so a refused downgrade touches nothing.

Opt in with ``AURA_ALLOW_DESTRUCTIVE_DOWNGRADE=true`` or ``alembic -x allow_destructive=true ...``.
Upgrades are never affected.
"""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path
from typing import Callable, Iterable, Mapping

ENV_FLAG = "AURA_ALLOW_DESTRUCTIVE_DOWNGRADE"
X_ARGUMENT = "allow_destructive"

#: What makes a downgrade destructive: SQL text or Alembic operations that remove tables, columns,
#: schemas or rows. Matched against ``downgrade()``'s own source, comments included -- a false
#: positive costs one extra flag, a miss costs data.
_DESTRUCTIVE = re.compile(
    r"drop\s+table|drop\s+column|drop\s+schema|delete\s+from|truncate\b"
    r"|\bdrop_table\b|\bdrop_column\b",
    re.IGNORECASE,
)

_TRUTHY = {"1", "true", "yes", "on"}


class DestructiveDowngradeRefused(RuntimeError):
    """Raised before any step runs, so nothing has been changed."""


def _names_used(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def downgrade_source(path: Path) -> str:
    """Everything ``downgrade()`` runs, as source text ('' when the revision has none).

    That is the function's own body *plus* the module-level constants and helper functions it
    refers to, transitively. Several revisions keep their undo SQL in a tuple
    (``DOWNGRADE_STATEMENTS``) that ``downgrade()`` merely loops over; scanning only the function
    body saw a loop and no ``DROP TABLE``, so a downgrade that deletes a feature's tables looked
    harmless. Names that ``downgrade()`` does not reach (the upgrade's own SQL) are not scanned.
    """
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    module_level: dict[str, ast.AST] = {}
    downgrade_node: ast.AST | None = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            if node.name == "downgrade":
                downgrade_node = node
            else:
                module_level[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    module_level[target.id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            module_level[node.target.id] = node
    if downgrade_node is None:
        return ""
    segments = [ast.get_source_segment(source, downgrade_node) or ""]
    seen: set[str] = set()
    pending = _names_used(downgrade_node)
    while pending:
        name = pending.pop()
        if name in seen or name not in module_level:
            continue
        seen.add(name)
        node = module_level[name]
        segments.append(ast.get_source_segment(source, node) or "")
        pending |= _names_used(node) - seen
    return "\n".join(segments)


def is_destructive(path: Path) -> bool:
    return bool(_DESTRUCTIVE.search(downgrade_source(path)))


def destructive_revisions(versions_dir: Path) -> dict[str, str]:
    """``{revision id: file name}`` for every revision whose downgrade removes data."""
    found: dict[str, str] = {}
    for path in sorted(versions_dir.glob("*.py")):
        if path.name.startswith("__"):
            continue
        if not is_destructive(path):
            continue
        match = re.search(r"^revision(?:\s*:\s*[^=]+)?\s*=\s*['\"]([^'\"]+)['\"]", path.read_text("utf-8"), re.M)
        if match:
            found[match.group(1)] = path.name
    return found


def opted_in(x_arguments: Mapping[str, str] | None = None, environ: Mapping[str, str] | None = None) -> bool:
    environ = os.environ if environ is None else environ
    if (environ.get(ENV_FLAG) or "").strip().lower() in _TRUTHY:
        return True
    return str((x_arguments or {}).get(X_ARGUMENT, "")).strip().lower() in _TRUTHY


def check_steps(
    steps: Iterable,
    destructive: Mapping[str, str],
    *,
    x_arguments: Mapping[str, str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Refuse when ``steps`` downgrade past a destructive revision without the opt-in."""
    hit = [
        (step.revision.revision, destructive[step.revision.revision])
        for step in steps
        if step.is_downgrade and step.revision.revision in destructive
    ]
    if not hit or opted_in(x_arguments, environ):
        return
    listing = "\n".join(f"  - {rev}  ({name})" for rev, name in hit)
    raise DestructiveDowngradeRefused(
        "refusing to downgrade: these revisions delete data their downgrade cannot restore:\n"
        f"{listing}\n"
        f"Take a backup first, then re-run with {ENV_FLAG}=true "
        f"(or: alembic -x {X_ARGUMENT}=true downgrade ...). Nothing was changed."
    )


def guarded(fn: Callable, versions_dir: Path, x_arguments: Mapping[str, str] | None = None) -> Callable:
    """Wrap Alembic's per-command work function so the check runs before the first step."""
    destructive = destructive_revisions(versions_dir)

    def checked(rev, context):
        steps = list(fn(rev, context))
        check_steps(steps, destructive, x_arguments=x_arguments)
        return steps

    return checked
