# Turning on gated promotion

Until these steps are done, production still deploys ungated (Railway's git integration ships every
`main` push). Nothing in the repository changes that by itself. Status: **not executed**.

Do them in order. Step 6 before steps 1-5 would leave production with no deploy path.

1. **Staging.** In Railway, create a NEW empty environment `staging` (never "duplicate
   production": that copies production secrets). Add Postgres, Redis, Qdrant, an Ollama service
   with a small model, and the services `gateway`, `worker-realtime`, `worker-ingestion`, `beat`.
   Give it its own secrets and `AURA_ENVIRONMENT=staging` (see `settings.py` validation for the
   required set). On `gateway` set the pre-deploy command `sh /app/scripts/railway-predeploy.sh`;
   set the worker and beat start commands. This adds monthly cost.
2. **Registry access.** The release workflow pushes `ghcr.io/<org>/aura-backend`. Make the package
   readable by Railway (public, or registry credentials on each service).
3. **GitHub.** Environment `staging`; environment `production` with required reviewers. Secrets
   `RAILWAY_STAGING_TOKEN`, `RAILWAY_TOKEN`. Variables `AURA_STAGING_URL`, `AURA_STAGING_HOST`,
   `AURA_STAGING_SERVICES`, `AURA_PRODUCTION_ORIGIN`, `AURA_PRODUCTION_SERVICES` (gateway first).
4. **Rehearse.** `AURA_STAGING_ENABLED=true`. Run *Assurance (release)*; confirm staging serves the
   SHA. Roll back by promoting the previous digest with `deploy/scripts/promote-image.sh`.
5. **Release blockers.** The gate will block on every required suite without evidence. Today that
   includes `mobile-journeys`, `desktop-journeys` (not built) and `engineer-workspaces-vps` (no
   isolated host). Build them, or record dated waivers.
6. **Cut over.** Require the `assurance-gate` check (and the existing CI checks) on `main`.
   Disconnect the git source of each production backend service
   (`railway service source disconnect --service <name> --environment production`), then set
   `AURA_PROMOTION_ENABLED=true`. Add `push: branches: [main]` back to the `on:` block of
   `.github/workflows/assurance-release.yml`, so every `main` push runs the gate again.

Until step 6, *Assurance (release)* runs only by hand. On every push it held Railway's
"Wait for CI" for about two hours and then failed, so no production deploy went out.

## What this does not cover yet

- `AURA-Web` (two deploy workflows) and `AURA-Admin` still build per deploy: their URLs and CSP are
  baked in at build time, so one artifact cannot serve staging and production.
- The VPS deploy path (`vps-update.sh`, `Deploy VPS`) was removed on 2026-12-05; only the QA stack
  still builds from the compose files.
- The Hugging Face Space is validated by its own workflow.
- A manual dispatch of *Deploy Control Plane (Railway)* still bypasses the gate: it is the
  rollback path. Restrict it with the `production` environment's reviewers.
