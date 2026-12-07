# Cloud session record (ADR-072 WP-03) — implementation plan

**Scope:** decisions 1 (record, one open per repo, status vocabulary) and 4 (encrypted at rest) of
ADR-072. **Not in scope:** wiring message/events/stop to turns (waits for WP-02, server-run turns),
the purge job and orphan sweeper (WP-07), the per-request eligibility gate (WP-04), consent/limits/
erasure (WP-05, migration 0047).

## Decisions (builder's calls, recorded here as ADR-072 §4 asks)

* **Key store:** the existing `AURA_DATA_ENCRYPTION_KEYS` (`adapters/field_crypto.FieldCipher`, built by
  `container._field_cipher()`): a deployment secret outside the database, rotatable newest-first, with
  `scripts/reencrypt_fields.py`. No second key. The cipher is refused-without-key in staging/production
  by `build_field_cipher`, so a production record is never plaintext.
* **What is sealed:** one JSONB `payload` column holds `{title, text, output, events}` through
  `FieldCipher.encrypt_mapping`, **context-bound** to `cloud_session:<owner>:<session id>`, so a payload
  copied into another row fails authentication. Everything a query filters on (owner, repo, status,
  timestamps) stays in the clear.
* **One open session per (owner, repo):** partial unique index `(owner_id, lower(repo)) WHERE archived_at
  IS NULL`; create is `INSERT ... ON CONFLICT DO NOTHING` then read the winner, so a second create — even
  from another worker — returns the existing session.
* **Delete vs archive:** `DELETE` removes the row (ADR §4: deleted when the person deletes it). `POST
  .../archive` frees the repo slot but keeps the record until the retention purge (WP-07).
* **Flag:** `AURA_CLOUD_SESSIONS_ENABLED` (default false). Off → every route answers 404.

## Steps (TDD)

1. `domain/cloud_sessions.py` + `ports/cloud_sessions.py` + `adapters/cloud_sessions.py` (in-memory) — tests
   in `tests/unit/test_cloud_sessions.py`.
2. Migration `0048_cloud_sessions.py` (renumbered from 0046 to 0048 after WP-05's `0047` landed on `main` with parent `0045`; parent is now `0047`), `adapters/postgres_cloud_sessions.py`,
   `tests/load/test_cloud_sessions_postgres.py` (constraint under concurrency, ciphertext at rest,
   context binding); the round-trip test picks the migration up by itself.
3. Settings + container wiring + `api/cloud_sessions.py` routes (`/api/v3/cloud/sessions`), IDOR tests and
   `tests/security/test_idor.py` COVERED entries; regenerate `docs/guides/api-reachability.md`.
4. `docs/status/BACKEND_STATUS.md` entry; gates: `pytest`, `pytest tests/architecture`, legacy `unittest`.
