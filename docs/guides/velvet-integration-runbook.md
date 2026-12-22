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

**AURA settings.** `AURA_ADAPTATION_ENABLED` and `AURA_PROJECT_DATA_ROLES` are off or empty by default.

- `AURA_ADAPTATION_ENABLED=true`. Without it every `/admin/...` adaptation route answers 503.
- `AURA_PROJECT_DATA_ROLES=<role>`: the role of the people who will ask VELVET questions. Generated
  tools and agents need the `project_data` capability, so an empty value leaves them with no one
  allowed to use them.
- Optional: `AURA_ADAPTATION_DRIFT_INTERVAL_S=21600` schedules a drift check (0 = off, minimum 900).

**Where this stands on production (checked 2026-12-22, `AURA-AI` on Railway, API host
`api.aureon-ai.tech`).** Both variables, and `AURA_ADAPTATION_DRIFT_INTERVAL_S` and
`AURA_ADAPTATION_GATE_PROBE_SEEDS`, exist on the service. The read-only Railway access used for that
check returns names only, so **the values were not read**. `/health/ready` reports a `blueprint` check
in state `core_only`, which is only registered when adaptation is enabled and means no blueprint is
deployed yet. So adaptation is on and no project is deployed; that is not the same as ready for VELVET.
Two things remain to be confirmed by a person, in this order, before §2:

1. **The role value is not empty.** In the Railway dashboard, open `AURA-AI` > Variables and read
   `AURA_PROJECT_DATA_ROLES`. If it is empty, set it to the role of the people who will ask VELVET
   questions and redeploy.
2. **No other project is attached** (below).

**One project per install (ADR-019).** Check that nothing is attached with a Super Admin token:

```bash
curl -H "$ADMIN" "$AURA/admin/adaptation/overview"   # active and latest_twin should both be null
curl -H "$ADMIN" "$AURA/admin/connectors"            # 200, supported_kinds lists postgres, no other project's connectors
```

A 503 from either means adaptation is off after all. If an active blueprint, a twin or another
project's connectors already exist (for example Flame), stop and read
`docs/architecture/019-one-project-per-install.md`: VELVET then needs its own install, or an explicit
decision recorded as an ADR.

**VELVET side:**

- Postgres must be reachable from the AURA gateway's network and must **not** be AURA's own
  database. The connector refuses that target (`own_database`).
- **Connect to Postgres directly (or a read replica), not through PgBouncer.** VELVET's
  `deployment/pgbouncer.ini` listens on `6432` in `pool_mode = transaction`. The connector opens
  its session with `default_transaction_read_only=on`; PgBouncer rejects startup parameters it does
  not know unless `ignore_startup_parameters` lists them, and that setting would also weaken the
  read-only guarantee. Use port `5432`, or a separate replica endpoint.
- Use TLS: `sslmode` of `verify-full` (see §2a); `require` encrypts but does not check the server. `prefer` is the connector's default and is not enough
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
never be read. **Do not type table names by hand.** VELVET's Django apps use CamelCase labels, so 36 of
its 62 tables are mixed case (`Products_product`, `ExportsAndImports_invoice`, `FinancialAccounts_account`)
and need quoting in SQL; a lower-case `GRANT ... ON products_product` fails. `docs/guides/velvet/aura_ro.sql`
grants every public table except the ones below, quoting each name for you.

Withheld by `aura_ro.sql`. Tested on 2026-12-22 against a PostgreSQL 16 database built with VELVET's own
migrations: of 66 tables, 42 are granted and 24 withheld (the groups below). The role could read
`"ExportsAndImports_invoice"`, was refused `payments_payment`, could not write, and had no CREATE rights:

| Withheld | Why |
| --- | --- |
| `auth_*`, `authtoken_token`, `token_blacklist_*`, `django_*` (sessions, admin log, migrations) | password hashes, tokens, sessions |
| `Accounts_devicetoken`, `Accounts_passwordreset*`, `Accounts_auditlog` | push tokens, reset codes, audit trail |
| `payments_*` (payment, payment attempt, refund, receipt, webhook event, method config) | gateway tokens, checkout links, raw gateway request and response JSON, card details. None of it is needed for stock or order status. |
| `adminapi_platformsetting` | free-form `key` and `value` rows: a secret stored as a value would not be caught by AURA's column-name checks |

Everything else is granted, including customer-facing tables such as `Accounts_userprofile` and
`Accounts_address`. AURA hides personal columns (phone, address, email and similar) unless you allow
them per table at the review step (§6), but that is a second layer: if a table should never be read,
withhold it here. Preview exactly what will be granted before you run the file (this needs VELVET's
checkout and a database with its migrations applied, or run the final check query below on the real
database after the file has run):

```sql
SELECT table_name FROM information_schema.role_table_grants
 WHERE grantee = 'aura_ro' ORDER BY 1;
```

To read payment status from AURA later, expose a view with only the safe columns (id, reference,
order and invoice ids, amount, currency, status, paid_at) and grant `SELECT` on the view, instead of the
payment tables. Column-level grants on the tables do not work: AURA treats a table as readable only
when the whole table can be selected.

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

## 2a. Make VELVET's Postgres reachable from AURA over TLS

VELVET's compose file publishes no database port, and the connector only talks to Postgres through
Postgres's own TLS (the driver negotiates it inside the protocol), so a generic TLS proxy in front of
the port does not work. Nothing here changes VELVET's code or its `docker-compose.yml`. **Not yet run
on a real VELVET host**; the commands below are reasoned from Postgres and Docker behaviour.

1. **Hostname and certificate.** Point a DNS name (for example `db.<domain>`) at the VPS and get a
   Let's Encrypt certificate for it. Register the connector with `"sslmode": "verify-full"`, so AURA
   checks the certificate; a self-signed one fails that check.
2. **Certificate where Postgres can read it.** Postgres refuses a key it does not own or that is too
   open. Check the postgres uid first (`id postgres` in the container: 999 on Debian images, 70 on
   Alpine):

   ```bash
   sudo install -d -m 700 /etc/velvet-pg-tls
   sudo cp /etc/letsencrypt/live/db.<domain>/{fullchain,privkey}.pem /etc/velvet-pg-tls/
   sudo chown 999:999 /etc/velvet-pg-tls/*.pem && sudo chmod 600 /etc/velvet-pg-tls/privkey.pem
   ```

   Repeat the copy after each renewal, then `SELECT pg_reload_conf();`.
3. **Turn TLS on with an override file**, `docker-compose.aura.yml`, next to VELVET's compose file:

   ```yaml
   services:
     db:
       ports: ["<VPS_PUBLIC_IP>:5432:5432"]
       volumes: ["/etc/velvet-pg-tls:/certs:ro"]
       command: postgres -c ssl=on -c ssl_cert_file=/certs/fullchain.pem -c ssl_key_file=/certs/privkey.pem
   ```

   Start it with `docker compose -f docker-compose.yml -f docker-compose.aura.yml up -d db`. If `db`
   already has a `command`, copy its flags into this one: the override replaces it.
4. **Force TLS and limit the source for `aura_ro`.** The image's default `host all all all
   scram-sha-256` line matches first, so insert two rules at the top of `pg_hba.conf`, inside the
   container, then reload:

   ```bash
   sed -i '1i hostnossl all aura_ro all reject\nhostssl velvet_db aura_ro <AURA_EGRESS_IP>/32 scram-sha-256' "$PGDATA/pg_hba.conf"
   psql -U "$POSTGRES_USER" -c "SELECT pg_reload_conf();"
   ```

5. **Firewall the port.** Docker's published ports bypass `ufw`; restrict in the `DOCKER-USER` chain:

   ```bash
   sudo iptables -I DOCKER-USER -p tcp --dport 5432 ! -s <AURA_EGRESS_IP> -j DROP
   ```

6. **Test from AURA.** Register with `VELVET_DB_URL=postgresql://db.<domain>:5432/velvet_db` (the
   script defaults to `verify-full`; set `SSLMODE=require` only for a test), then
   `POST /admin/connectors/velvet-db/health`.

Find AURA's egress address before steps 4 and 5 (for example `railway ssh`, then `curl ifconfig.me`).
If it is not stable you cannot pin one address, and the password, the TLS requirement and the
`SELECT`-only role are what protect the port. Never use PgBouncer's port `6432`.

## 3. Register the connector

```bash
curl -X POST "$AURA/admin/connectors" -H "$ADMIN" -H "Content-Type: application/json" -d '{
  "id": "velvet-db", "kind": "postgres", "identity_mode": "service_account",
  "display_name": "VELVET",
  "endpoint": "postgresql://<db-host>:5432/velvet_db",
  "secret": "<aura_ro password>",
  "options": {"user": "aura_ro", "sslmode": "verify-full", "schemas": "public"}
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
