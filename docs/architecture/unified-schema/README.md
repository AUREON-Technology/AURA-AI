# Unified schema: sources and how the documents are produced

Nothing in `generated/` or the PDF is typed by hand. Everything is computed from the migrated database.

| File | Kind | Purpose |
|---|---|---|
| `data/baseline-0045.catalog.json` | generated | Catalog of the recorded baseline (`origin/fares` at `84ce058d`, revision 0045). |
| `data/base-0049.catalog.json` | generated | Catalog of the integrated base (`origin/fares` at `4b2ae4ea`, revision 0049). |
| `data/final-0054.catalog.json` | generated | Catalog of this change (revision 0054, single head). |
| `pdf-mapping.json` | hand-kept | The 59 PDF table definitions mapped to repository tables, both directions. |
| `decision-register.json` | hand-kept | Approved, proposed and unresolved decisions, each with its evidence. |
| `generated/` | generated | `DICTIONARY.md`, `MAPPING.md`, Mermaid ERDs (`erd-*.mmd`), `counts.json`. |
| `JERA_Unified_Schema.pdf` | generated | The English document: counts, decisions, ERDs, both mappings, dictionary. |

## Regenerate (disposable PostgreSQL 16, Python 3.11 venv from the lockfiles, `reportlab` for the PDF)

```bash
cd aura_backend
createdb cat_head && DATABASE_URL=postgresql+asyncpg://localhost/cat_head alembic upgrade head
DATABASE_URL=postgresql://localhost/cat_head python scripts/schema_catalog.py > ../docs/architecture/unified-schema/data/final-0054.catalog.json
D=../docs/architecture/unified-schema
python scripts/schema_docs.py --catalog $D/data/final-0054.catalog.json --mapping $D/pdf-mapping.json \
    --baseline $D/data/base-0049.catalog.json --out $D/generated
PYTHONPATH=scripts python scripts/schema_pdf.py --catalog $D/data/final-0054.catalog.json \
    --baseline $D/data/baseline-0045.catalog.json --base $D/data/base-0049.catalog.json \
    --mapping $D/pdf-mapping.json --decisions $D/decision-register.json --out $D/JERA_Unified_Schema.pdf \
    --baseline-sha <84ce058d...> --base-sha <4b2ae4ea...> --head-sha <HEAD>
```

`schema_docs.py` exits non-zero when a mapped table is missing from the catalog, a table is neither mapped nor
listed under `repo_only`, or a foreign key points outside the catalog. The device-local Drift schema is a
separate store and is never added to these totals.
