# As-is system map: PDF in AURA

All items are VERIFIED FACT from the files named, read on 2026-12-10.

## Detected stack and layers

| Layer | Path | Stack | Relevant commands (from `CLAUDE.md`) |
|---|---|---|---|
| Backend | `aura_backend/` | Python 3.11, FastAPI, hexagonal layering, Alembic (head `0050`) | `pytest`, `pytest tests/architecture -q`, `alembic upgrade head` |
| Client | `aura_client/` | Flutter, Riverpod, go_router, Drift, `package:http` | `flutter analyze`, `flutter test`, `dart run build_runner build` |
| Console | `aura_admin/` | Next.js | not in scope |
| Host daemon | `aura_hostd/` | pure Dart | not in scope |
| Sandbox image | `deploy/sandbox/Dockerfile` | python:3.12-slim | not in scope |

## What exists for PDF today (all reading)

| Capability | Evidence |
|---|---|
| Only PDF library | `aura_backend/requirements.txt:16` `pypdf>=4.2.0`; `pillow` for image extraction |
| Knowledge upload extraction, OCR | `aura_core/knowledge/documents.py`, `api/v3.py` (`UPLOAD_TYPES = pdf, md, txt, html`) |
| Agent read tools | `tools/builtin.py` (`read_file`, `fetch_url` read a PDF in full), `tools/media.py` `parse_document` |
| PDF comparison | `tools/open/ui_visual_verifier.py` compares PDFs by extracted text |
| Client | `file_picker` only attaches a PDF for upload; no PDF package in `pubspec.yaml` |

## What does not exist

- Any PDF writer in the backend, client, console or sandbox. `deploy/sandbox/Dockerfile:26-35` installs
  `git`, `build-essential`, `curl`, `nodejs`, `npm` only.
- Any office-format writer (`docx`, `xlsx`, `pptx`). The only writer-adjacent dependency is `pillow`.
- Any file-delivery channel for a chat turn. `api/v3.py` has no artifact or download handling for chat.
- Any fonts in the backend image. Cairo exists only in `aura_client/assets/fonts/cairo/` and
  `aura_admin/app/fonts/cairo/`.
- Any Arabic shaping or bidi dependency in `requirements.txt`.
- Any roadmap, backlog or gap-register item for PDF generation or export (searched
  `docs/roadmaps/`, `docs/production/gap_register.yaml`, `docs/status/`, `docs/plans/`).

## Nearest existing delivery path: project task ZIP (ADR-063)

`GET /api/v3/agents/tasks/{id}/artifact` (`api/agent_tasks.py:755-777`) serves one artifact per task:
- media type hard-coded to `application/zip`;
- stored by `TaskArtifactStore` (`tasks/artifacts.py`) in the shared cache, one artifact per task,
  default TTL 7 days;
- built by the Engineer's `package_workspace` tool, which refuses outside a project task;
- limits: 500 files, 20 MB source, 10 MB zipped.

The Engineer's file tools write UTF-8 text only (ADR-063), so a binary PDF cannot go through `write_file`.

## Storage facts that decide D-4

- `deploy/docker-compose.prod.yml:1415-1416`: Redis `--maxmemory 512mb --maxmemory-policy allkeys-lru`.
  Cache entries can be evicted before their TTL.
- No object-store adapter, no S3 dependency, no Railway volume configuration found.
- Only Postgres is durable. The only binary column in the schema is `idempotency_keys.response_body BYTEA`
  (`alembic/versions/0006`). Latest migration is `0050_engineer_runs_created_index.py`.
- Storage ports take an explicit `owner_id` on every user-scoped method (`ports/storage.py` header):
  a signature-level tenant isolation rule a new store must follow.

## Tool and trust mechanics a new tool must respect

- Tools register through `tools/base.py` with `side_effecting` and a sensitivity; `package_workspace`
  is `side_effecting=False` because it writes only to the person's own download store (`tools/coding.py:2824`).
- Tool grants live in `agents/registry.py` per persona; file tools need `AURA_TOOLS_FILES_ROOT`.
- Retrieved content and tool output travel on the DATA channel; a quarantined turn cannot run a
  `side_effecting` tool without confirmation (ADR-006).
- Extraction runs off the event loop (`test_upload_extraction_off_loop.py`); rendering should too.

## Languages

`SUPPORTED_LANGUAGES = frozenset({"ar", "en"})` (`aura_core/text/language.py:17`); client ships
`app_ar.arb` and `app_en.arb`; the backend detects Arabic text (`aura_core/text/arabic.py`) and OCRs it.
