# Recording live migration verification (KAN-88)

Status: **tool built and tested against a stub gateway; no verification of production recorded.**
One attempt from the build container (2026-12-06) got HTTP 404 from `https://aureon-ai.tech/health/ready`
with an empty body. That says the request did not reach a gateway answering that route from
there (a proxy, a different host or a routing change are all possible); it is **not** evidence
about the production schema either way. The owner runs it from a machine that can reach production.

## Run

```bash
python3 deploy/scripts/verify_live_migration.py https://aureon-ai.tech \
    --expect-sha "$(git rev-parse origin/main)" --operator "<name>" \
    > docs/reports/LIVE_MIGRATION_$(date +%F).md
```

It reads `/health/ready` (`checks.schema`: stamped revision and health) and `/health/version`
(serving commit), and compares the stamped revision with this repository's Alembic head. It
passes only on equality; a 503 with a stale revision is read and reported as NOT VERIFIED.
Exit 0 verified, 1 not verified, 2 unreachable or unparseable.

## Then complete by hand

The generated report ends with a table for what an endpoint cannot show: the pre-deploy log of
the deployment that ran the migration (`revision before: ... after: ...`, `=== MIGRATION OK ===`),
row counts around any backfill, an authenticated call that reads the newest migration's column,
and the backup taken first. Commit the report; update the status line in `CLAUDE.md` / `docs/status/`
only from a VERIFIED report.
