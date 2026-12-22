# VELVET integration runbook (Postgres connector)

How to attach VELVET (`anasibrahimgnedy-collab/VELVET`, a Django 6 / DRF e-commerce backend on
PostgreSQL) to AURA's adaptation system (Track AP) through a read-only Postgres connector, and the
evidence each step must leave behind. Modelled on `flame-integration-runbook.md`.

**Built is not proven.** Nothing in this runbook has been run against a live VELVET database. It
counts as proven only when a report with the evidence named in §8 is committed under `docs/reports/`.

All admin calls need a Super Admin token and use `/api/v3` as the prefix:

```bash
AURA=https://<aura-host>/api/v3
ADMIN="Authorization: Bearer $SUPERADMIN_JWT"
```

---

## 0. Shortest path: one change on VELVET, the rest on AURA

VELVET needs **no code, migration or setting change**. Its owner runs one file against the
database, `docs/guides/velvet/aura_ro.sql` (creates `aura_ro`, grants `SELECT` on every public table
except credentials, tokens, sessions, webhooks and audit tables), and makes Postgres reachable on
`5432` over TLS (§1). Everything else is driven from AURA by `deploy/scripts/onboard-velvet.sh`:

```bash
export AURA=https://<aura-host>/api/v3 ADMIN_JWT=<super admin token>
export VELVET_DB_URL=postgresql://<db-host>:5432/velvet_db VELVET_DB_PASSWORD=<aura_ro password>
S=deploy/scripts/onboard-velvet.sh
$S register                 # then a person decides the printed approval
$S activate; $S snapshot; $S compile; $S review
$S evaluate; $S approve     # prints a blueprint approval; a person decides it; run `approve` again
$S deploy
```

`DRY_RUN=1` prints each call without sending it. The script never decides an approval. It has only
been run in dry-run mode: the reply field names it reads (`approval.approval_id`, `version.version`,
`summary.version`) come from the code and are unconfirmed against a live gateway. §2 to §7 explain
each step and the checks to make; check `review` output before deploying.

---

## 1. Before you start

**AURA settings** (both off by default):

- `AURA_ADAPTATION_ENABLED=true`. Without it every `/admin/...` adaptation route answers 503.
- `AURA_PROJECT_DATA_ROLES=<role>`: the role of the people who will ask VELVET questions. Generated
  tools and agents need the `project_data` capability.
- Optional: `AURA_ADAPTATION_DRIFT_INTERVAL_S=21600` schedules a drift check (0 = off, minimum 900).

**One project per install (ADR-019).** If this AURA install is already attached to another project
(for example Flame), stop and read `docs/architecture/019-one-project-per-install.md`. VELVET then
needs its own install, or an explicit decision recorded as an ADR.

**VELVET side:**

- Postgres must be reachable from the AURA gateway's network and must **not** be AURA's own
  database. The connector refuses that target (`own_database`).
- **Connect to Postgres directly (or a read replica), not through PgBouncer.** VELVET's
  `deployment/pgbouncer.ini` listens on `6432` in `pool_mode = transaction`. The connector opens
  its session with `default_transaction_read_only=on`; PgBouncer rejects startup parameters it does
  not know unless `ignore_startup_parameters` lists them, and that setting would also weaken the
  read-only guarantee. Use port `5432`, or a separate replica endpoint.
- Use TLS: `sslmode` of `require` or stronger. `prefer` is the connector's default and is not enough
  across the internet.

## 2. Create the read-only role in VELVET's database

Run as a VELVET database owner. Use a generated password and keep it out of the repository.

```sql
CREATE ROLE aura_ro LOGIN PASSWORD '<generated>' NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

-- PostgreSQL < 15 lets every role CREATE in public by default; the connector reports that.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON DATABASE velvet_db FROM PUBLIC;

GRANT CONNECT ON DATABASE velvet_db TO aura_ro;
GRANT USAGE ON SCHEMA public TO aura_ro;
```

Grant `SELECT` per table, not `pg_read_all_data`: the wider grant also exposes tables that should
never be read. Django names tables `<app_label>_<model>` in lower case; list them first and decide:

```sql
SELECT table_name FROM information_schema.tables
 WHERE table_schema = 'public' ORDER BY 1;
```

Start from the catalog and business tables, and leave the sensitive ones out:

| Grant | Leave out |
| --- | --- |
| `products_*` (product, variant, category, supplier, price tier, stock), `exportsandimports_*` (orders, invoices, coupons, stock movements), `financialaccounts_*` (ledger, accounts, journal) | `auth_user` and anything with password or session data, `accounts_devicetoken`, `accounts_passwordreset*`, `accounts_auditlog`, `payments_webhookevent`, `payments_paymentmethodconfig`, `django_session`, `django_admin_log` |

```sql
-- one statement per table you decided to grant, for example:
GRANT SELECT ON products_product, products_productvariant, products_category TO aura_ro;
```

Check the role is clean before any AURA call. Every `*_write`, `*_create` and role flag must be
`false`:

```sql
SELECT r.rolsuper, r.rolcreaterole, r.rolcreatedb, r.rolreplication, r.rolbypassrls,
       has_database_privilege('aura_ro', current_database(), 'CREATE') AS database_create,
       has_schema_privilege('aura_ro', 'public', 'CREATE')            AS schema_create
  FROM pg_roles r WHERE r.rolname = 'aura_ro';
```

Also confirm VELVET has no security-definer function that writes and is executable by `aura_ro`; the
connector does not detect those.

## 3. Register the connector

```bash
curl -X POST "$AURA/admin/connectors" -H "$ADMIN" -H "Content-Type: application/json" -d '{
  "id": "velvet-db", "kind": "postgres", "identity_mode": "service_account",
  "display_name": "VELVET",
  "endpoint": "postgresql://<db-host>:5432/velvet_db",
  "secret": "<aura_ro password>",
  "options": {"user": "aura_ro", "sslmode": "require", "schemas": "public"}
}'
```

- The password goes only in `secret`. It is vaulted and never echoed. Never put it in the endpoint.
- The endpoint must not carry `host`, `port`, `dbname` or similar in its query string; those are
  refused.
- This call is not idempotency-keyed on purpose. A retry returns 409 because the id exists.
- The reply carries an `approval` object. Keep its id.

## 4. Approve and activate

A second person should decide the approval. A self-approval is allowed but is recorded as
`self_approved: true` in the audit entry.

```bash
curl -X POST "$AURA/admin/approvals/$APPROVAL/decide" -H "$ADMIN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: velvet-approve-1" -d '{"approved": true}'
curl -X POST "$AURA/admin/connectors/velvet-db/activate" -H "$ADMIN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: velvet-activate-1" -d "{\"approval_id\": \"$APPROVAL\"}"
```

Expect `"state": "active"`. Activation is refused when the privilege inspection reports any finding
(`superuser`, `createrole`, `createdb`, `replication`, `bypassrls`, `table_write`, `schema_create`,
`database_create`): fix the role (§2), call `POST /admin/connectors/velvet-db/health`, and retry.
Re-activating a connector later needs a new approval:
`POST /admin/connectors/velvet-db/request-approval`.

## 5. Snapshot and compile

Prefer a background job (one at a time per project, with progress and cancel):

```bash
curl -X POST "$AURA/admin/adaptation/jobs" -H "$ADMIN" -H "Content-Type: application/json" \
  -d '{"kind": "snapshot", "connector_ids": ["velvet-db"], "max_seconds": 300}'
curl "$AURA/admin/adaptation/jobs/$JOB" -H "$ADMIN"    # until state is `succeeded`
curl "$AURA/admin/twin/versions" -H "$ADMIN"            # note the new twin version $TWIN
```

`sample_values` stays `false` (the default): discovery reads structure and statistics, not row
values. Then compile, with no personal columns allowed yet:

```bash
curl -X POST "$AURA/admin/twin/versions/$TWIN/compile" -H "$ADMIN" -H "Content-Type: application/json" -d '{}'
```

The reply's `summary` names the new `proposed` blueprint version `$BP`. Nothing is active yet.

## 6. Review what the tools can read

```bash
curl "$AURA/admin/blueprints/$BP" -H "$ADMIN"
```

Check `data_access` and the `dropped` items:

- Secret columns (names containing password, token, hash, salt, otp, cvv, api key, national id and
  similar) are never read, whatever you allow.
- Personal columns (email, phone, address, IBAN, salary, coordinates, IP and similar) are hidden
  unless the table is named in `allow_personal`. Leave them hidden by default. To show them for one
  table, compile again:

  ```bash
  curl -X POST "$AURA/admin/twin/versions/$TWIN/compile" -H "$ADMIN" -H "Content-Type: application/json" \
    -d '{"allow_personal": ["<twin ENTITY id of the table>"]}'
  ```

- Classification is by column name and type only, so Django columns named unusually (for example an
  Arabic-transliterated field) can be misjudged. Read the whole list once.
- Optionally bind AURA roles to VELVET roles with `"role_bindings"` in the same compile body; without
  it every generated agent is open to all `project_data` users.

## 7. Evaluate, approve, deploy

```bash
curl -X POST "$AURA/admin/blueprints/$BP/evaluate" -H "$ADMIN"
curl "$AURA/admin/blueprints/$BP/evaluation" -H "$ADMIN"
curl -X POST "$AURA/admin/blueprints/$BP/request-approval" -H "$ADMIN"
curl -X POST "$AURA/admin/approvals/$BP_APPROVAL/decide" -H "$ADMIN" -H "Idempotency-Key: velvet-bp-1" \
  -H "Content-Type: application/json" -d '{"approved": true}'
curl -X POST "$AURA/admin/blueprints/$BP/approve" -H "$ADMIN" -H "Content-Type: application/json" \
  -d "{\"approval_id\": \"$BP_APPROVAL\"}"
curl -X POST "$AURA/admin/blueprints/$BP/deploy" -H "$ADMIN"
```

- Record the gate report as it is. A case that cannot reach the source is `not_run`, never a pass.
  A gate failure in enforce mode (`AURA_ADAPTATION_GATE_MODE`, default `enforce`) blocks deploy; do
  not switch to `advisory` to get past it.
- The `sensitive_columns` suite must pass: it fails any template that reads a secret column.
- Roll back with `POST /admin/blueprints/rollback`, naming `expected_active_version`.

The console's Project Factory (`/adaptation`, Super Admin only) walks the same steps if it is
deployed on this install.

## 8. Evidence to commit

Write `docs/reports/velvet-link-live.md` with the date, AURA and VELVET revisions, and:

1. `GET /admin/connectors/velvet-db`: `state: active`, no findings.
2. The job record and twin version from §5, with table and column counts.
3. The blueprint's `data_access` and `dropped` lists, showing secret columns hidden.
4. The gate report, unedited, including any `not_run`.
5. One question asked through AURA and the tool call that answered it, and one question that must
   be refused (for example asking for a password hash or a customer's phone number while personal
   columns are hidden).
6. A drift check after adding a column in a VELVET staging copy: a finding appears and the affected
   tool is paused or listed (`GET /admin/adaptation/drift`).

## 9. Operations

- **Rotate the password:** create the new one in Postgres, then re-register the connector with the
  new secret (a new approval is needed), then drop the old one. Not yet exercised.
- **Schema change in VELVET:** a Django migration that drops or renames a column pauses the tools
  that read it on the next drift check. Compile a new version from the finding, or dismiss it.
- **Switch off:** `POST /admin/connectors/velvet-db/disable`; `DELETE` removes it.
- **Never** grant `aura_ro` any write privilege, point it at the AURA database, or change the gate to
  `advisory` to make a deploy pass.
