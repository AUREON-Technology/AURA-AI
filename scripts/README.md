# Scripts

Operational helpers that run from the repository root. Each script resolves paths relative to
the repo root, so they work whether invoked directly or via the thin wrappers at the repository
root (`deploy_app.ps1`, `deploy_client.sh`, etc.).

| Script | Purpose |
| --- | --- |
| `deploy_app.ps1` | Publishes one release of the phone and Windows apps: pulls origin main, builds, signs, puts it on GitHub Releases. Installed apps then update themselves. Setup and options: `docs/guides/app-updates.md`. Tests: `tests/deploy_app.tests.ps1` |
| `deploy_client.sh` / `.ps1` | Production Flutter build with `BACKEND_URL` from `deploy/.env` |
| `deploy_client_desktop.sh` / `.ps1` | Desktop Flutter build (Linux/macOS via `.sh`, Windows via `.ps1`) with the same `BACKEND_URL` resolution; does not build or bundle `aura_hostd` |
| `run_desktop_stack.sh` / `.ps1` | Build (or `--skip-build`/`-SkipBuild` reuse) `aura_hostd` + the desktop client, then run both together on this machine — the one-shot way to actually use the desktop Engineer agent locally |
| `AURA-Desktop-Setup.cmd` | The end-user Windows setup file for the Desktop IDE: a single double-clickable file that downloads and installs the newest `main` build from the install page (aura.aureon-ai.tech, no GitHub access needed) every time it runs (see `docs/guides/desktop-releases.md`, "Always-latest setup") |
| `run_client_device.ps1` | Physical Android debug run against production HTTPS |
| `deploy_rules.ps1` | Deploy Firebase rules from `firebase/` |
| `init_infra.ps1` | Legacy GCP/Firebase bootstrap (historical) |
| `collect-vps-logs.ps1` | Pull last N days of VPS logs into `docs/reports/` (Windows) |

## Dual-environment VPS

Production (`aura` compose project) and development (`aura-dev`) run in parallel on the same
host. Prod nginx routes `dev.aureon-ai.tech` to the dev gateway/console over the shared Docker
network `aura_edge`; Ollama stays on prod to save RAM.

| Script / file | Purpose |
| --- | --- |
| `deploy/docker-compose.dev.yml` | Dev stack — isolated Postgres/Qdrant/Redis, shared Ollama |
| `deploy/.env.development.example` | Template for `deploy/.env.development` |
| `deploy/scripts/seed-dev.sh` | Seed Loop B console data on `aura-dev` only (refuses prod) |
| `aura_backend/scripts/seed_dev_console.py` | Wipes Loop B tables, inserts ratings, runs the fine-tune pipeline on its own written examples |

Typical dev bring-up (on the VPS, after prod is running):

```bash
cp deploy/.env.development.example deploy/.env.development
docker compose -p aura-dev -f deploy/docker-compose.dev.yml \
  --env-file deploy/.env.development --profile training up -d
docker compose -p aura-dev -f deploy/docker-compose.dev.yml \
  --env-file deploy/.env.development run --rm dev-gateway alembic upgrade head
./deploy/scripts/seed-dev.sh
```

The Flutter app can switch between prod and dev URLs in **Settings → Server environment**
without rebuilding the APK.

See `docs/guides/deployment-guide.md` § Dual-environment VPS for TLS and Google OAuth steps.
