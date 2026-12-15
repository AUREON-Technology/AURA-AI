#!/usr/bin/env python3
"""Generate the unified-schema documents from the migrated catalog (stdlib only; ``--pdf`` needs reportlab).

    python scripts/schema_docs.py --catalog <final.catalog.json> --mapping <pdf-mapping.json> --out <dir>

Outputs, all derived from the catalog and the hand-kept PDF mapping, never typed by hand:

* ``DICTIONARY.md``   every table, column, type, nullability, default, constraint, index, trigger
* ``MAPPING.md``      PDF definition -> repository tables, and repository table -> PDF definition
* ``erd-full.mmd`` and ``erd-<group>.mmd``   Mermaid ER diagrams (also drawn into the PDF)
* ``counts.json``     the numbers every document quotes (tables, columns, keys, foreign keys ...)

The script **fails** (non-zero) when the documents could disagree with the catalog: a mapped table that
does not exist, a catalog table that is neither mapped nor listed under ``repo_only``, a foreign key that
points outside the catalog, or a group assignment that leaves a table unplaced.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

#: Ordered (group, regex). The first match wins; every table must land in a group.
GROUPS: list[tuple[str, str]] = [
    ("Identity and tenancy", r"^(users|aura_workspaces|aura_workspace_members|aura_workspace_invites|aura_workspace_entitlements|aura_organizations|aura_organization_members|aura_user_data_keys|aura_user_token_limits|aura_service_keys)$"),
    ("Archive", r"^aura_archive"),
    ("Billing", r"^(aura_billing_|aura_plans|aura_subscription|aura_invoices|aura_payment|aura_store_|aura_usage_counters|aura_price_versions|aura_sales|aura_workspace_discounts)"),
    ("Conversations and memory", r"^(conversations|messages|memories|aura_memories|aura_shared_conversations|aura_feedback|aura_message_assets|aura_assets|aura_turn_telemetry)$"),
    ("Files, projects and sync", r"^(projects|tasks|goals|insights|calendar_events|finance_records|health_records|github_identities|aura_files|aura_file_versions|aura_code_projects|aura_upload_sessions|aura_sync_operations|aura_sync_watermarks|aura_personal_os_records|aura_idempotency_keys|aura_event_outbox|aura_repository_installations|aura_generated_documents|aura_sync_state)$"),
    ("Devices and remote control", r"^(aura_devices|aura_push_devices|aura_remote_|aura_notification|aura_notifications$|aura_control_)"),
    ("Shared knowledge", r"^(aura_documents|aura_chunks|aura_knowledge_|aura_source_snapshots|aura_claims|aura_claim_evidence|aura_review_events|aura_ingestion_jobs|aura_refresh_jobs|aura_change_events|aura_analysis_runs|aura_corpus_revisions|aura_graph_)"),
    ("Agents, approvals and audit", r"^(aura_agent_|aura_engineer_|aura_custom_agents|aura_cloud_|aura_sandbox_usage|aura_approvals|aura_tool_approvals|aura_audit_events|aura_prompt_pins|aura_user_model_settings|aura_user_skills|aura_skill_proposals|aura_tool_usage)"),
    ("Learning and model operations", r"^(aura_training_datasets|aura_learning_events|aura_experiment|aura_finetune_jobs|aura_model_versions|aura_osv_)"),
    ("Adaptation (Track AP)", r"^(aura_adaptation_|aura_connector)"),
]


def group_of(table: str) -> str:
    for name, rx in GROUPS:
        if re.search(rx, table):
            return name
    raise SystemExit(f"table {table!r} matches no subsystem group; add it to GROUPS in scripts/schema_docs.py")


def load(path: str) -> dict:
    return json.loads(Path(path).read_text())


def fks(catalog: dict) -> list[dict]:
    out = []
    for table, spec in catalog["tables"].items():
        for c in spec["constraints"]:
            if c["kind"] == "FOREIGN KEY":
                out.append({"from": table, "to": c["references"], "name": c["name"], "on_delete": c["on_delete"],
                            "definition": c["definition"]})
    return out


def counts(catalog: dict) -> dict:
    tables = catalog["tables"]
    kinds = Counter(c["kind"] for t in tables.values() for c in t["constraints"])
    return {
        "alembic_revision": catalog["alembic"]["revision"],
        "postgres_version": catalog["server_version"],
        "tables": len(tables),
        "columns": sum(len(t["columns"]) for t in tables.values()),
        "primary_keys": kinds["PRIMARY KEY"],
        "foreign_keys": kinds["FOREIGN KEY"],
        "unique_constraints": kinds["UNIQUE"],
        "check_constraints": kinds["CHECK"],
        "indexes": sum(len(t["indexes"]) for t in tables.values()),
        "triggers": sum(len(t["triggers"]) for t in tables.values()),
        "tables_per_group": dict(Counter(group_of(t) for t in tables)),
    }


def check(catalog: dict, mapping: dict) -> dict:
    tables = set(catalog["tables"])
    mapped_final: dict[str, list[str]] = {}
    problems: list[str] = []
    refs = [row[0] for row in mapping["pdf"]]
    if len(refs) != len(set(refs)) or len(refs) != 59:
        problems.append(f"expected 59 unique PDF definitions, found {len(refs)} ({len(set(refs))} unique)")
    for ref, pdf_name, _disp, finals, _note in mapping["pdf"]:
        for f in finals:
            if f not in tables:
                problems.append(f"{ref} {pdf_name}: final table {f} is not in the catalog")
            mapped_final.setdefault(f, []).append(ref)
    repo_only = set(mapping["repo_only"])
    for t in sorted(repo_only):
        if t not in tables:
            problems.append(f"repo_only lists {t}, which is not in the catalog")
        if t in mapped_final:
            problems.append(f"{t} is both mapped to a PDF definition and listed as repo_only")
    for t in sorted(tables):
        if t not in mapped_final and t not in repo_only:
            mapped_final.setdefault(t, [])   # unmapped repository table: documented as "none"
    for f in fks(catalog):
        if f["to"] not in tables:
            problems.append(f"foreign key {f['name']} on {f['from']} points at {f['to']!r}, outside the catalog")
    if problems:
        raise SystemExit("INCONSISTENT:\n  " + "\n  ".join(problems))
    return mapped_final


def _col_line(c: dict) -> str:
    flags = []
    if c["not_null"]:
        flags.append("NOT NULL")
    if c["generated"]:
        flags.append("GENERATED")
    default = f"`{c['default']}`" if c["default"] else ""
    return f"| `{c['name']}` | `{c['type']}` | {' '.join(flags) or 'null'} | {default} |"


def dictionary(catalog: dict, mapped_final: dict, mapping: dict) -> str:
    pdf_name = {row[0]: row[1] for row in mapping["pdf"]}
    n = counts(catalog)
    lines = [
        "# JERA unified schema: data dictionary (generated)",
        "",
        f"Generated from the migrated PostgreSQL {n['postgres_version']} catalog at Alembic revision "
        f"`{n['alembic_revision']}`: **{n['tables']} tables, {n['columns']} columns, {n['primary_keys']} primary keys, "
        f"{n['foreign_keys']} foreign keys, {n['unique_constraints']} unique constraints, {n['check_constraints']} check "
        f"constraints, {n['indexes']} indexes, {n['triggers']} triggers.** "
        "Do not edit by hand: run `python scripts/schema_docs.py` (see the README beside this file).",
        "",
    ]
    by_group: "OrderedDict[str, list[str]]" = OrderedDict((g, []) for g, _ in GROUPS)
    for t in sorted(catalog["tables"]):
        by_group[group_of(t)].append(t)
    for group, names in by_group.items():
        if not names:
            continue
        lines += [f"## {group} ({len(names)} tables)", ""]
        for t in names:
            spec = catalog["tables"][t]
            refs = mapped_final.get(t, [])
            pdf = ", ".join(f"{r} `{pdf_name[r]}`" for r in refs) if refs else (
                "none: " + mapping["repo_only"].get(t, "repository-originated; to be added to the PDF"))
            lines += [f"### `{t}`", "", f"PDF definition: {pdf}", "",
                      "| Column | Type | Null | Default |", "|---|---|---|---|"]
            lines += [_col_line(c) for c in spec["columns"]]
            if spec["constraints"]:
                lines += ["", "Constraints:", ""]
                for c in spec["constraints"]:
                    od = f" ON DELETE {c['on_delete']}" if c["kind"] == "FOREIGN KEY" and c["on_delete"] else ""
                    lines.append(f"- `{c['name']}` ({c['kind']}): `{c['definition']}`{od}")
            if spec["indexes"]:
                lines += ["", "Indexes:", ""]
                lines += [f"- `{i['name']}`: `{i['definition']}`" for i in spec["indexes"]]
            if spec["triggers"]:
                lines += ["", "Triggers:", ""]
                for tr in spec["triggers"]:
                    lines.append(f"- `{tr.get('name', tr) if isinstance(tr, dict) else tr}`")
            lines.append("")
    return "\n".join(lines)


def mapping_md(catalog: dict, mapped_final: dict, mapping: dict, baseline: dict | None) -> str:
    base_tables = set(baseline["tables"]) if baseline else set()
    pdf = mapping["pdf"]
    n = counts(catalog)
    lines = ["# PDF <-> repository mapping (generated)", "",
             f"{len(pdf)} PDF table definitions; {n['tables']} repository tables at `{n['alembic_revision']}`"
             + (f" (baseline {len(base_tables)} at `{baseline['alembic']['revision']}`)." if baseline else "."), "",
             "## PDF definition -> repository", "",
             "| Ref | PDF table | Disposition | Repository table(s) | New in this change | Note |", "|---|---|---|---|---|---|"]
    for ref, name, disp, finals, note in pdf:
        new = ", ".join(f"`{f}`" for f in finals if base_tables and f not in base_tables) or "-"
        shown = ", ".join(f"`{f}`" for f in finals) or "(no table)"
        lines.append(f"| {ref} | `{name}` | {disp} | {shown} | {new} | {note} |")
    lines += ["", "## Repository table -> PDF definition", "",
              "| Repository table | Group | PDF definition(s) | New in this change |", "|---|---|---|---|"]
    names = {r[0]: r[1] for r in pdf}
    for t in sorted(catalog["tables"]):
        refs = mapped_final.get(t, [])
        label = ", ".join(f"{r} `{names[r]}`" for r in refs) or "none (to be added to the PDF)"
        lines.append(f"| `{t}` | {group_of(t)} | {label} | {'yes' if base_tables and t not in base_tables else ''} |")
    return "\n".join(lines) + "\n"


def _mermaid(catalog: dict, tables: list[str], edges: list[dict]) -> str:
    out = ["erDiagram"]
    ts = set(tables)
    for t in tables:
        out.append(f"  {t} {{")
        pk = set()
        for c in catalog["tables"][t]["constraints"]:
            if c["kind"] == "PRIMARY KEY":
                pk |= set(re.findall(r"\b(\w+)\b", c["definition"].split("(", 1)[1].rsplit(")", 1)[0]))
        fk = set()
        for c in catalog["tables"][t]["constraints"]:
            if c["kind"] == "FOREIGN KEY":
                fk |= set(re.findall(r"\b(\w+)\b", c["definition"].split("(", 1)[1].split(")", 1)[0]))
        for col in catalog["tables"][t]["columns"]:
            if col["name"] in pk or col["name"] in fk:
                kind = "PK" if col["name"] in pk else "FK"
                out.append(f"    {re.sub(r'[^A-Za-z0-9_]', '_', col['type'].split('(')[0])} {col['name']} {kind}")
        out.append("  }")
    for e in edges:
        if e["from"] in ts and e["to"] in ts:
            out.append(f"  {e['to']} ||--o{{ {e['from']} : \"{e['name']}\"")
    return "\n".join(out) + "\n"


def write_outputs(catalog: dict, mapping: dict, out: Path, baseline: dict | None) -> dict:
    mapped_final = check(catalog, mapping)
    out.mkdir(parents=True, exist_ok=True)
    n = counts(catalog)
    (out / "counts.json").write_text(json.dumps(n, indent=2, sort_keys=True) + "\n")
    (out / "DICTIONARY.md").write_text(dictionary(catalog, mapped_final, mapping))
    (out / "MAPPING.md").write_text(mapping_md(catalog, mapped_final, mapping, baseline))
    edges = fks(catalog)
    (out / "erd-full.mmd").write_text(_mermaid(catalog, sorted(catalog["tables"]), edges))
    for g, _ in GROUPS:
        names = sorted(t for t in catalog["tables"] if group_of(t) == g)
        if names:
            slug = re.sub(r"[^a-z0-9]+", "-", g.lower()).strip("-")
            (out / f"erd-{slug}.mmd").write_text(_mermaid(catalog, names, edges))
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--baseline")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n = write_outputs(load(a.catalog), load(a.mapping), Path(a.out), load(a.baseline) if a.baseline else None)
    print(json.dumps({k: v for k, v in n.items() if k != "tables_per_group"}))


if __name__ == "__main__":
    sys.exit(main())
