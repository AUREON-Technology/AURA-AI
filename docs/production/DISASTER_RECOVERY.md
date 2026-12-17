# Disaster Recovery

What AURA can recover from today, what has actually been proven, and what the plan needs before
recovery can be called production-grade. Part of
[MASTER_PRODUCTION_ROADMAP.md](MASTER_PRODUCTION_ROADMAP.md) Phase 20. Verified against tree
`11abb50` on 2026-09-24; **the backup, encryption and offsite rows were re-read against
[`docs/deployment/backups.md`](../deployment/backups.md) on 2026-12-16 (KAN-238), a document read, not a
drill**: nothing below was run on Railway, and sections 2 and 4 are unchanged. Production is the
Railway stack now (the VPS deploy path was removed on 2026-12-05); the VPS sections are history. The
operator procedure lives in
[`docs/guides/maintenance-guide.md`](../guides/maintenance-guide.md) ("Practise a restore"). Note
that it still shows `/opt/aura/...` paths, while the VPS checkout is at `/opt/aura-stack`
(GAP-039).

## 1. What exists

| Component | What it does | Source |
| --- | --- | --- |
| `backup` service | Long-lived container (`postgres:16-alpine` + rclone/wget/redis-cli). Every `BACKUP_INTERVAL_SECONDS` (default 86400) it takes a Postgres custom dump (`pg_dump --format=custom --compress=6`), **verifies** it with `pg_restore --list` plus a TABLE DATA count, copies a Qdrant snapshot file per collection, and takes a Redis RDB over the wire. It prunes after `BACKUP_RETENTION_DAYS` (default 14) and writes Prometheus textfile metrics | `deploy/scripts/backup.sh:1-140`, `deploy/docker-compose.prod.yml:920-955`, `deploy/backup/Dockerfile` |
| Offsite copy | After a successful local cycle, `rclone` copies `$BACKUP_DIR` to `BACKUP_S3_URI` when that's set, with separate offsite retention | `backup.sh` `copy_offsite`, compose env `BACKUP_S3_*` |
| `restore.sh` | Destructive Postgres restore (`pg_restore --clean --if-exists --jobs=2`). It requires the typed DB name or `RESTORE_CONFIRM=$PGDATABASE`, and reminds the operator to `POST /api/v3/admin/index/rebuild` afterwards (documents are the source of truth, ADR-007). It must be invoked with `--entrypoint /bin/sh`, or it silently runs another backup | `deploy/scripts/restore.sh` |
| `restore-drill.sh` | Throwaway `postgres:18-alpine` (`DRILL_PG_IMAGE`; was 16 until 2026-11-17, which cannot read the Railway server's pg_dump 18 archives, while 18 reads the VPS's 16 ones). Refuses to run if `PGHOST`/`PGDATABASE`/`PGUSER` is set. Restores and asserts both tables **and rows** | `deploy/scripts/restore-drill.sh` |
| `pre-migration-backup.sh` | Backup before migrations | `deploy/scripts/pre-migration-backup.sh` |
| `backup-fetch.sh` | Pulls a set back from offsite: the newest set held by any `BACKUP_OFFSITE_TARGETS` remote, from the first provider whose copy verifies keyless. Built and stub-tested (#252), not yet run against a real provider | `deploy/scripts/backup-fetch.sh` |
| Railway cron backup | Backs up the LIVE data (Railway Postgres and Redis, Qdrant Cloud) nightly with the same `backup.sh` in run-once mode, to B2 + R2, both age keys, heartbeat on success. Proven locally against stock services (2026-11-17), not yet on Railway | `deploy/backup/railway.Dockerfile`, `docs/deployment/backups.md` |
| Alerts | `AuraBackupStale`, `AuraBackupOffsiteFailed`, `AuraBackupUnderReplicated` (last set on fewer than `BACKUP_OFFSITE_MIN_COPIES` providers), `AuraBackupOffsiteStale` (no durable offsite set in 36 h), `AuraBackupSingleKey` (fewer than two age keys can decrypt new sets) on `aura_backup_last_success_timestamp_seconds`, `aura_backup_offsite_*` | `deploy/monitoring/alerts/aura.yml` |
| Host rebuild | Runbooks for moving or provisioning a host | `docs/guides/host-migration-runbook.md`, `provisioning-runbook.md` |

## 2. What is proven

Phase A2 ([phase-a2-restore-drill.md](../reports/phase-a2-restore-drill.md), run 2026-08-23
against `aa43ed9`) is the only recovery evidence:

- **Where:** a disposable Linux container with Docker. The report says, verbatim: *"No VPS or
  production data was involved."*
- The drill failed on its first-ever run (a missing `-U drill`) and was fixed. Its assertion was
  tightened from table count to row count.
- The `backup` service ran one cycle against a seeded data tier and produced all three artefacts.
- **All three stores restored from that output:** Postgres (9 tables, 7 FKs, `alembic_version`
  0003, `users` row intact, `tasks.title_enc` ciphertext byte-identical), Qdrant (collection and
  point payload back via `snapshots/recover`), and Redis (key restored from the RDB).
- Retention pruning was tested rather than assumed.

## 3. What is not proven

| Item | State | Gap |
| --- | --- | --- |
| Offsite copy | Railway cron: copies to Backblaze B2 **and** Cloudflare R2, verifies each, and exits 0 only when both verified (`backups.md`); proven locally with two folders standing in for them (2026-11-17), **never against the real buckets or on Railway**. The VPS `rclone` copy was never exercised (roadmap A2) | GAP-028 |
| `restore.sh` | Never exercised against a real target (roadmap A2) | GAP-028 |
| Drill on the production VPS / production-sized data | Never. A2 used seeded data in a sandbox | GAP-028 |
| Backup encryption | **Depends on the path.** The Railway cron backup (`docs/deployment/backups.md`) encrypts every artifact to **both** age public keys before it leaves the job, so either private key restores; built and run locally against stock services on 2026-11-17, **not run on Railway**. Dumps, snapshots and RDBs taken by the old VPS `backup` service are plaintext locally and when copied offsite. Memory, documents and v3 personal-OS content are plaintext in Postgres itself (GAP-016) | GAP-016 |
| Qdrant rebuild vs snapshot | A2 restored a snapshot. The rebuild-from-Postgres path **was drilled and timed on 2026-12-15** for knowledge *and* memory (section 7); not on the production host or at production size | GAP-028 |
| Host loss (VPS destroyed) | No rebuild drill. Backups default to `./backups` on the **same VPS** unless offsite is configured, so losing the host loses the backups with it | GAP-028, GAP-029 |
| Ollama model volume, secrets, `.env` | Not in `backup.sh`. Models can be re-pulled (by tag only, GAP-030). Secrets and `.env` recovery rely on the operator | GAP-028 |
| Measured RPO / RTO | **Never measured.** The Railway backup runs nightly, so the worst-case loss is up to 24 h of data, payment and billing state included, until a drill measures otherwise. KAN-238 closes when a real Railway backup-and-restore drill report in `docs/reports/` shows measured RPO and RTO for the Railway Postgres and this page cites it | GAP-028 |

## 4. Proposed objectives (unmeasured targets)

These are **proposals**. Nothing here has been measured, and none of them may be quoted as a
capability until a drill report shows it.

| Scenario | Proposed RPO | Proposed RTO | Current mechanism | Measured? |
| --- | --- | --- | --- | --- |
| Gateway/worker container crash | 0 | ≤ 5 min | `restart: unless-stopped` | NOT MEASURED |
| Postgres data corruption / bad migration | ≤ 24 h (daily dump). Target ≤ 1 h after WAL archiving | ≤ 1 h | `restore.sh` + index rebuild | NOT MEASURED |
| Qdrant loss | 0 for content (rebuild from Postgres). ≤ 24 h via snapshot | ≤ 2 h (corpus-size dependent) | `rebuild_index.py --all` (knowledge **and** memory) or snapshot recover + `reconcile_vectors.py` | **Measured on a dev machine, not on the production host** (section 7): about 23 knowledge chunks/s and 212 memories/s with `multilingual-e5-small` on 4 CPU cores |
| Redis loss | Sessions and rate-limit state are acceptable to lose. Refresh tokens are lost, so users re-login | ≤ 15 min | RDB restore or start empty | NOT MEASURED |
| Full VPS loss | ≤ 24 h (only if offsite is configured, otherwise **total loss**) | ≤ 8 h rebuild onto a fresh host | host-migration runbook + offsite restore | NOT MEASURED |
| GPU inference host loss (target topology) | N/A (stateless, weights pinned and mirrored) | Degrade to CPU Ollama immediately. Replacement ≤ 24 h | router failover | NOT BUILT |

## 5. Work to close (Phase 20 exit criteria)

1. Configure and verify the offsite copy, with **client-side encryption** (rclone `crypt` or
   age/gpg) and key custody off the VPS.
2. A quarterly drill that restores the **offsite** copy onto a **fresh host**: Postgres via
   `restore.sh`, Qdrant via snapshot *and* via index rebuild, and Redis. Record wall-clock time per
   step, to give the measured RTO and RPO. The report goes in `docs/reports/`.
3. Add WAL archiving (or more frequent dumps) if the 24 h RPO is unacceptable.
4. Include the `.env`, secret material (sealed) and the pinned model digests in the recovery kit.
5. Page on `AuraBackupStale` / `AuraBackupOffsiteFailed` / `AuraBackupUnderReplicated` /
   `AuraBackupOffsiteStale`. Confirm Alertmanager routes to a human.

## 6. Encryption keys: escrow, rotation and restore (KAN-228)

A restored backup is only as useful as the keys that open it. Postgres dumps hold **ciphertext**
for everything below, and `backup.sh` deliberately leaves `secrets/` and `.env` out (section 3), so
**without the key list a restore recovers rows nobody can read** and, for the personal-OS tables,
no way to recover the per-user data keys either. There are two independent key sets.

### 6.1 What each key opens (audit of every `FieldCipher` use, 2026-12-15)

| Key set | Setting | Opens | Rotated by | Lost key means |
|---|---|---|---|---|
| **Data key list (KEK)** | `AURA_DATA_ENCRYPTION_KEYS` | `aura_memories.content` (`adapters/postgres_store.py`); legacy `aura_personal_os_records.fields` (`postgres_personal_os.py`); `aura_user_data_keys.wrapped_key` (`postgres_user_data_keys.py`), which wraps every user's data key and therefore every synced `*_enc` row in `tasks`, `calendar_events`, `finance_records`, `health_records` (`postgres_synced_personal_os.py`); `aura_cloud_sessions.payload` (`postgres_cloud_sessions.py`); `aura_generated_documents.title/content` (`postgres_generated_documents.py`); `aura_subscriptions.card_token/customer_profile_id` (`postgres_billing.py`); the server-run-turn log in the cache (`cache_turn_run_log.py`, expires with its TTL, never restored from backup) | `scripts/reencrypt_fields.py --tables data` | **Every user's memories and personal-OS data are unrecoverable.** Not a degraded mode: permanent loss |
| **Secrets key list** | `AURA_SECRETS_ENCRYPTION_KEY` | third-party credentials: `aura_connector_credentials`, GitHub OAuth tokens in `github_identities` (`secrets_crypto.py`, `credential_vault.py`, `postgres_adaptation.py`) | `scripts/reencrypt_fields.py --tables secrets` | Users reconnect GitHub; connectors need their credentials re-entered. Annoying, not data loss |

Checked and **not** under either key: `aura_shared_conversations.messages` (plaintext at rest; shared
chats are a copy the user chose to share, and key loss does not affect them), knowledge documents and
chunks (plaintext, GAP-016), and the client-sealed `*_enc` columns of the v2 sync tables a device wrote
itself. `scripts/reencrypt_fields.py` covers every database column in the table above; the cache
turn log is deliberately excluded because it is not a backup source.
`tests/unit/test_key_escrow_runbook.py` fails if a new module starts using `FieldCipher` without
being added here, which is what keeps this table honest.

### 6.2 Escrow: where the key list lives, and who owns it

| Item | Requirement |
|---|---|
| **What is escrowed** | The *complete current* `AURA_DATA_ENCRYPTION_KEYS` value (every key, newest first) and the current `AURA_SECRETS_ENCRYPTION_KEY` value, as two lines of one text file. A copy of the setting, in the same grammar (`scripts/key_escrow_drill.py` parses it) |
| **Where** | **Independent of the database and of every backup set.** Two copies, in two different custody systems: (1) the Platform Owner's team password manager, in a vault item named `AURA production data keys`; (2) an offline copy, printed or on an encrypted drive, held by the deputy. **Never** in the backup bucket, in the repository, in CI, or in the same Railway project as the database: a dump plus its key in one place removes the point of encrypting at rest |
| **Owner** | The **Platform Owner** (the Railway project owner and Super-Admin) is accountable and may not be the only person who can reach the escrow. A named **deputy** (second operator) holds copy (2) and can open (1). Both names are recorded in the vault item's notes, and the item is reviewed on every owner or operator change |
| **How many old keys to retain** | After a rotation keep the **previous key** in the list until `scripts/reencrypt_fields.py` (run without `--dry-run`) reports nothing left under it **and** every backup set that predates the rotation has aged out of retention (`BACKUP_RETENTION_DAYS`, default 14, offsite retention longer) *or* has been re-taken. A backup written under key K is unreadable once K leaves the list. Archive a retired key in the vault for the length of the longest offsite retention, then destroy it |
| **When it must be updated** | In the same change that edits the Railway variable. Order matters: (1) prepend the new key in the vault copy, (2) set the Railway variable and redeploy, (3) run `reencrypt_fields.py`, (4) update the offline copy. Never the other way round: a deploy with a key that exists nowhere else is the one unrecoverable state |

> **To be completed by the owner (the repository cannot know them):** the actual vault name and
> location, the names of the owner and deputy, and the date the offline copy was last verified.
> Until a drill has been run from the real escrow copy (6.4) this procedure is **documented, not
> proven**.

### 6.3 Rotation (summary; the commands are in `scripts/reencrypt_fields.py`)

1. Generate a key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
2. Add it to the escrow vault **first** (6.2).
3. Prepend it to `AURA_DATA_ENCRYPTION_KEYS` (comma-separated, newest first), redeploy.
4. `python scripts/reencrypt_fields.py --dry-run`, then without `--dry-run`, until it reports nothing
   left under an older key. (Memories, legacy personal-OS rows, wrapped data keys, cloud sessions,
   generated documents and stored card tokens are all covered.)
5. Take a fresh backup, run the drill (6.4) against it with the escrow file, then retire the old key per 6.2.

### 6.4 Restore with only the escrowed keys

1. Fetch and open the backup set (`docs/deployment/backups.md` section 5/6; `backup-open.sh`).
2. Restore Postgres into the target (`restore.sh`; `alembic upgrade head` if the schema is behind).
3. Set `AURA_DATA_ENCRYPTION_KEYS` and `AURA_SECRETS_ENCRYPTION_KEY` on the new gateway **from the
   escrow copy**, never from memory or from the lost host. Start the gateway; `/health/ready` must be healthy.
4. Verify decryption before declaring recovery: sign in as a test user and recall a memory; read a task
   in the app; or run `python scripts/reencrypt_fields.py --dry-run`, which opens every sealed row and
   exits 1 listing the ids it cannot open (a missing key).
5. Rebuild the vector indexes from Postgres (section 7).

**Drill (repeatable, any machine with Postgres client tools):**

```bash
cd aura_backend
python scripts/key_escrow_drill.py --admin-url postgresql://USER:PW@HOST:5432/postgres \
    --report ../docs/reports/key-escrow-drill-$(date +%F).md
```

It creates a throwaway database, seals a memory and a synced personal-OS task under a rotated key
list, takes a `pg_dump`, restores it into a clean database, then reads both rows back in a clean-room
interpreter whose only source of keys is the escrow file, and checks that no key, a wrong key, and a
list that dropped the old key all fail. Result of the first run: `docs/reports/key-escrow-drill-2026-12-15.md`
(PASS, local Postgres 16, throwaway keys; **not** run against the real escrow copy or Railway). The same
check is `tests/load/test_key_escrow_drill.py` (`pytest -m load`, needs `AURA_TEST_DATABASE_URL`).

## 7. Qdrant loss: rebuild both vector collections from Postgres (KAN-233)

Postgres holds every document, chunk and memory; Qdrant only holds points derived from them. Losing Qdrant
therefore loses **no content**: recall and retrieval return nothing until the points exist again, which
`restore.sh` used to leave to a single knowledge-only reminder (`POST /admin/index/rebuild`). Memory has its
own collection (named after the embedding model) and its own rebuild, so a restore that only rebuilt
knowledge left every memory unrecallable, silently.

### 7.1 The procedure

1. Restore Postgres (`restore.sh`; the keys that open it are section 6) and start the gateway on the new
   Qdrant (empty, or restored from a snapshot).
2. **Whole index lost / embedder changed**: inside the gateway container, `python scripts/rebuild_index.py --all`
   (Railway: `railway ssh`). It builds the knowledge index from the chunks in Postgres, gates it (error rate,
   chunk count, minimum size), promotes it (alias repoint), then re-embeds every active memory into the memory
   collection and publishes it. `--dry-run` first. Exit 1 means the gate failed or a batch failed: read why
   before `--force`. HTTP equivalent: `POST /api/v3/admin/index/rebuild` **and** `POST /api/v3/admin/memory/reindex`.
3. **Restored from a snapshot** (older than Postgres): `python scripts/reconcile_vectors.py --measure-only`
   then without the flag, which re-embeds only the points written since (`docs/deployment/vector-reconciler.md`).
4. Verify: `/health/ready` -> `knowledge_index.matches_embedder` and `memory_index.matches_embedder` are both
   `true`; `python scripts/reconcile_vectors.py --measure-only` exits 0; ask a question whose answer is in a
   known document and one that needs a known memory.

### 7.2 The drill (reproducible)

```bash
cd aura_backend
python scripts/vector_rebuild_drill.py --admin-url postgresql://USER:PW@HOST:5432/postgres \
    --documents 120 --memories 400 --embedding-price-per-million-tokens 0.02 \
    --report ../docs/reports/vector-rebuild-drill-$(date +%F).md
# for figures that mean something, the production embedder (downloads the model):
AURA_EMBEDDING_PROVIDER=sentence-transformers AURA_EMBEDDING_MODEL=intfloat/multilingual-e5-small \
AURA_EMBEDDING_DIMENSION=384 python scripts/vector_rebuild_drill.py ...
```

It creates a throwaway migrated Postgres, indexes documents and memories into the real `QdrantVectorStore`
adapter (over qdrant-client's in-process engine), **replaces the Qdrant with an empty one**, checks that
retrieval and recall now find nothing, rebuilds both collections from Postgres alone, and requires every
probe to retrieve or recall again and the reconciler to report no drift. The same run is
`tests/load/test_vector_rebuild_drill.py` (`pytest -m load`, hash embedder, needs `AURA_TEST_DATABASE_URL`).

### 7.3 Measured (2026-12-15; `docs/reports/vector-rebuild-drill-2026-12-15.md`)

Result **PASS**. 120 documents (360 chunks, 402,180 characters), 400 memories, `multilingual-e5-small`, a 4-core
CPU dev container, local Postgres 16, Qdrant in-process, an otherwise idle machine.

| Figure | Measured |
|---|---|
| Knowledge rebuild (360 chunks) | 15.6 s, **23.1 chunks/s** (about 1,100 characters per chunk) |
| Memory re-embed (400 memories) | 1.9 s, **212 memories/s** (short texts) |
| Both, end to end | 17.5 s |
| Texts embedded / estimated tokens | 760 texts, about 106,800 tokens (characters / 4, the estimate the codebase uses) |
| Estimated embedding cost | **0 USD** with the self-hosted embedder (CPU time only). At an assumed hosted price of 0.02 USD per million tokens it would be 0.0021 USD for this corpus: a rebuild's money cost scales linearly with the corpus, about 0.02 USD per 1 M tokens |
| Retrieval / recall after the rebuild | 30 of 30 document probes, 25 of 25 memory probes (same as before the loss; 0 right after it) |

**What the figures license, and what they do not.**

- **RPO for the vector tier: 0 for content.** Nothing in Qdrant is unique; the Postgres RPO (the backup interval) is the
  only data-loss bound.
- **RTO for the vector tier: linear in the corpus.** `RTO(vector) = chunks / 23 + memories / 212` seconds on a
  4-core CPU running e5-small, plus the fixed steps (restore, gateway start, a few minutes). So 100,000 chunks
  and 20,000 memories is roughly 1.2 hours of embedding on that machine, inside the 2 h proposed RTO; a corpus
  ten times larger is not. **That is an extrapolation from a corpus of 360 chunks on a dev machine, not a measurement
  at size and not on the production host.** Before quoting an RTO for production, run the drill with the real
  corpus size on the real host (Railway's CPU class will differ) and replace this table.
- **Not measured:** a real Qdrant server or Qdrant Cloud (network round trips, snapshot recovery time), concurrent
  user traffic during the rebuild, and a GPU or hosted embedder.
