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

**Companies (ADR-086, built on `feat/blueprint-companies`, not yet deployed).** One install can serve several projects, each a *company*
with a URL name, its own connectors, twin, blueprint, jobs and approvals, and its own member list. VELVET
is meant to become the company `velvet`. The calls in §3 to §7 are written without a company
(`$AURA/admin/connectors`); each one is also served under
`$AURA/admin/blueprint/<company>/connectors` and so on, and the unscoped form means the **default
company** (`AURA_ADAPTATION_DEFAULT_COMPANY`, else the only company, else `p0`). `POST /api/v3/chat` is
not part of that: it stays the legacy `p0` project, unchanged. Everything
about companies, members and moving VELVET from `p0` to `velvet` is in §10. Until the backend of
`docs/architecture/086-blueprint-companies.md` is deployed, only the unscoped form exists and §10 cannot be
run. Plan: `docs/plans/blueprint-companies_plan.md`.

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

With `COMPANY=<slug>` set, every step acts on that company (`/admin/blueprint/<slug>/...`), keeps its saved
ids in that company's own folder (`.velvet-onboard/<slug>/`) and starts the evaluation as a background job.
Without it the script calls the unscoped paths, which mean the default company: set it for `velvet` while
`p0` is still the default (§10).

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
  allowed to use them. This is how the live `p0` blueprint, and `POST /api/v3/chat`, are gated. Under
  ADR-086 it gates **only** that legacy project and grants nothing on a company created under §10, where
  the member list decides who may ask.
- `AURA_ADAPTATION_DEFAULT_COMPANY=<slug>` (ADR-086): the company the unscoped **admin** paths
  (`$AURA/admin/connectors` and so on) act on. Unset, it is the only company if there is exactly one,
  else `p0`. It does not change `POST /api/v3/chat`. Leave it unset while only one company exists; set it
  deliberately when a second one is created (§10).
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

**One project per install (ADR-019), or one company per project (ADR-086).** Check what is attached with a
Super Admin token:

```bash
curl -H "$ADMIN" "$AURA/admin/adaptation/overview"   # active and latest_twin should both be null
curl -H "$ADMIN" "$AURA/admin/connectors"            # 200, supported_kinds lists postgres, no other project's connectors
```

A 503 from either means adaptation is off after all. On an install without companies, if an active
blueprint, a twin or another project's connectors already exist (for example Flame), stop and read
`docs/architecture/019-one-project-per-install.md`: VELVET then needs its own install, or a company of its
own under ADR-086 (§10). Where companies exist, these two calls describe the default company only; list
them with `curl -H "$ADMIN" "$AURA/admin/companies"`.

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

**Since 2026-12-24 the owner's choice is the private tunnel in [`deploy/velvet-link`](../../deploy/velvet-link/README.md)**.
It replaces every step below: the database port stays closed, Velvet's database needs no TLS of its own (the tunnel adds
it), the address is `velvet-link.railway.internal:5432`, and `sslmode` is `require`. The steps below are for a server
without the tunnel.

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

Under companies (§10) put the company in the path, `$AURA/admin/blueprint/velvet/connectors`, and give the
connector an id that starts with the company, `velvet-db`. Connector ids are unique across the whole
install, not per company, which is why the prefix matters. The call and the body are otherwise the same.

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
  it every generated agent is open to all `project_data` users (on a company: to all its members).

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

The console's Companies section (Sources, Blueprints and Drift inbox, Super Admin only) walks the same steps, the first
compile of a new company included (*Build the tools* on Blueprints, since 2027-01-02), if it is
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
- **Switch off:** `POST /admin/connectors/velvet-db/disable`; `DELETE` removes it. A whole company is
  switched off with `PATCH /admin/companies/<slug>` (§10).
- **Never** grant `aura_ro` any write privilege, point it at the AURA database, or change the gate to
  `advisory` to make a deploy pass.

## 10. Companies, members, and moving VELVET from `p0` to `velvet`

**Built is not proven, and not yet deployed.** This section is the operator's side of ADR-086
(`docs/architecture/086-blueprint-companies.md`), written from the backend as built on
`feat/blueprint-companies` on 2026-12-22. It has not been run against a deployed gateway. A route or
field named here that the deployed backend does not answer is a defect in this section, not a reason to
improvise: check `docs/guides/velvet/velvet-link-openapi.yaml`. Only a Super Admin does anything under
10.1 to 10.4 except the company chat calls.

### 10.1 What a company is

A company has an `id`, which is also its `slug` (the name in the URL; 1 to 32 characters, a lower-case
letter first, then letters, digits, `-` or `_`; `admin`, `companies`, `members`, `chat`, `health`, `me` and
`api` are reserved), a `name`, a `state` (`active`, `disabled` or `legacy`) and a `capability`. Its
connectors, twin, blueprints, drift watch, jobs and approvals are its own. AURA derives a 6-character tag
from the id (it is not stored and you never type it), and generated tools are named
`bpc_<tag>_v<version>_<name>`, so two companies never collide. The live VELVET blueprint belongs to the
company `p0`, state `legacy`, capability `project_data`: it keeps serving, with tool names `bp1_*`, until
you disable it (§10.4).

```bash
curl -H "$ADMIN" "$AURA/admin/companies"                                    # {companies: [...], default}
curl -X POST "$AURA/admin/companies" -H "$ADMIN" -H "Content-Type: application/json" \
  -d '{"slug": "velvet", "name": "VELVET"}'                                   # 201 {company}
curl -H "$ADMIN" "$AURA/admin/companies/velvet"                             # {company}
curl -X PATCH "$AURA/admin/companies/velvet" -H "$ADMIN" -H "Content-Type: application/json" \
  -d '{"name": "VELVET"}'                                                     # rename
```

To switch a company off or on, send `{"state": "disabled"}` or `{"state": "active"}` (or
`{"enabled": false}` / `{"enabled": true}`; if you send both they must agree). A disabled company's routes
answer `404` and its agents leave the registry; nothing is deleted. Re-enabling `p0` puts it back to
`legacy`. The list's `default` is the company the unscoped admin paths act on. Each company carries a
`blueprint` object (`healthy`, `state`, `version` and `digest` when live), which is the operator's readiness
check for it.

Every adaptation call for it then takes the company in the path:

```bash
C=$AURA/admin/blueprint/velvet     # was $AURA/admin; connectors, twin, blueprints, adaptation, approvals
curl -H "$ADMIN" "$C/connectors"
```

### 10.2 Members: who may ask

**A company attached to a team (ADR-094) does not use the list below.** Its people are the team's: the Owner and Admins, or
everyone, as chosen when it was attached. Add and remove people in the team. `PUT .../members/<email>` then answers `409`, and a
Super Admin gets in only as a member of the team. To attach it, read who keeps, loses and gains access, then send back `seen`:

```bash
curl -H "$ADMIN" "$AURA/admin/teams?search=velvet"                           # the team's workspace_id
curl -H "$ADMIN" "$AURA/admin/companies/velvet/team/preview?workspace_id=$WS&access=admins"
curl -X PUT "$AURA/admin/companies/velvet/team" -H "$ADMIN" -H "Content-Type: application/json" \
  -d "{\"workspace_id\": \"$WS\", \"access\": \"admins\", \"seen\": \"$SEEN\"}"
```

The console does the same: Companies, then *Give it a company*. To go back, press *Disconnect* there, or read the preview
without `workspace_id` and send `DELETE .../team?seen=$SEEN`. Everything below is for a company
that belongs to no team.

Membership, not a platform role, decides who may use a company's agents and tools. Add a person by the
email of their verified Google account (lower-cased; matched the way the email role lists are, never by
user id). They do not need a platform role beyond `User`.

```bash
curl -H "$ADMIN" "$AURA/admin/companies/velvet/members"                     # list
curl -X PUT -H "$ADMIN" "$AURA/admin/companies/velvet/members/person@example.com"      # add
curl -X DELETE -H "$ADMIN" "$AURA/admin/companies/velvet/members/person@example.com"   # remove
```

`PUT` answers `201 {member, added: true}`, or `200 {member, added: false}` when the person already was a
member; `DELETE` answers `{removed: true|false}`. The list is `{members: [{company, email, added_by,
added_at}]}`.

- A member, and a Super Admin, may call `POST /api/v3/blueprint/velvet/chat` and `.../chat/stream` (same
  body as `/chat`), and `GET /api/v3/blueprint/velvet/agents` and `/tools` to see what is there. `agent`
  defaults to `project`; the short name or the registered id (`bp_<tag>_project`) works. Anything else
  (`orchestrator`, `auto`, another company's agent, an unknown id) is a `422` whose `details.agents` lists
  the company's agents. A company with no live blueprint yet answers `409`.
- Every other refusal (an unknown or disabled company, not a member, an unverified email, a caller not
  signed in as a member) is the same `404` "company not found". Do not tell someone "you are not a
  member" from the API's answer; it gives nothing away on purpose.
- A person is matched by the verified Google email they sign in with, case-insensitively; an unverified
  email grants nothing. Inviting someone by email before they have ever signed in is not part of this
  work. The member list holds only an email an operator typed; removing a member is a Super Admin's call,
  and an account deletion does not remove it (an owner decision still open).
- A service key cannot reach these routes. A key made for the company can ask on its own address (10.5).
- `POST /api/v3/chat` is a different thing: it is the legacy `p0` project, gated by
  `AURA_PROJECT_DATA_ROLES`, and its agent id is the registered one, `bp_project`. Sending `project`
  there quietly answers as the orchestrator, because an unknown agent id resolves to it.

### 10.3 Re-onboard VELVET: `p0` to `velvet`

It is a re-onboard, not a rename. A blueprint's digest covers its project id and the twin and the
stores re-verify digests, so the `p0` rows cannot be changed in place. `p0` keeps serving the whole
time; nothing is deleted.

1. **Merge and deploy the backend.** Nothing changes for VELVET: `p0` runs as the `legacy` company, its
   tools are still `bp1_*`, and the unscoped paths and `POST /api/v3/chat` still reach it. Check
   `GET /health/ready`: `blueprint` is as before (it describes the default company) and now has
   `companies: {live, degraded}`, counts only; the public response names no company. A company's own
   readiness is `GET $AURA/admin/companies`, field `blueprint.state` (`active`, `core_only`, `degraded` or
   `disabled`; `null` until that company has been used on this worker).
2. **Create `velvet`** (§10.1). Then register its connector under it, with the company's path and an id
   that starts with it. The read-only database account's password has to be entered again (it is never
   echoed):

   ```bash
   curl -X POST "$C/connectors" -H "$ADMIN" -H "Content-Type: application/json" -d '{
     "id": "velvet-db", "kind": "postgres", "identity_mode": "service_account",
     "display_name": "VELVET",
     "endpoint": "postgresql://<db-host>:5432/velvet_db?sslrootcert=/etc/ssl/certs/ca-certificates.crt",
     "secret": "<aura_ro password>",
     "options": {"user": "aura_ro", "sslmode": "verify-full", "schemas": "public"}
   }'
   ```

   **Id collision.** Connector ids are unique install-wide. If the connector the `p0` blueprint reads is
   already registered as `velvet-db`, this call answers 409; register the new one as, say, `velvet-pg`
   and use that id in every later step. Do not delete the `p0` connector to free the name: `p0` is
   still serving from it.
   Then run the health check, decide the approval and activate (§4), all on `$C`.
3. **Snapshot, compile, evaluate, approve, deploy** on `$C` (§5 to §7). The evaluation gate ran about 28
   minutes for 261 tools on the live run: start it as a **job** (`POST $C/adaptation/jobs`,
   `{"kind": "evaluate", "version": <n>}`), never as the plain `evaluate` call, which the edge cuts at 300
   seconds. `deploy/scripts/onboard-velvet.sh` drives steps 2 and 3 with `export COMPANY=velvet` (and
   `CONNECTOR_ID=velvet-pg` if the id was taken): it then uses `$C` and evaluates as a job. **Without
   `COMPANY` it calls the unscoped paths, which mean the default company, and that is still `p0`.** Do not
   change the default company yet.
4. **Add VELVET's members** (§10.2) and run the manual test against the company route. Evidence to keep
   (commit it under `docs/reports/`, as in §8):
   - a member's question answered through `POST /api/v3/blueprint/velvet/chat`, with the
     `bpc_<tag>_v<n>_*` tool call that answered it (`tools_used`, `tool_outcomes`) and the `/chat/stream`
     route doing the same;
   - a signed-in non-member, and a second throwaway company's member, each getting `404`;
   - `GET /api/v3/blueprint/velvet/tools` and `/agents` as a member showing only VELVET's tools and agents.
5. **Only then retire `p0`.** Set `AURA_ADAPTATION_DEFAULT_COMPANY=velvet` (so the unscoped admin paths
   act on VELVET) and redeploy, check them, then disable `p0`: `PATCH $AURA/admin/companies/p0` with
   `{"state": "disabled"}`. Its rows, connector and history stay. Disabling `p0` takes its agents out of
   the registry, so the legacy `POST /api/v3/chat` route no longer reaches VELVET: from then on people
   use the company route. Nothing is deleted by this runbook.

### 10.4 Rollback

At any step before 5: disable `velvet` (`PATCH $AURA/admin/companies/velvet` with
`{"state": "disabled"}`); `p0` was never stopped and is still serving, so nobody lost anything. After step
5: set `AURA_ADAPTATION_DEFAULT_COMPANY` back to `p0` (or unset it), redeploy, and re-enable `p0` with
`PATCH $AURA/admin/companies/p0` and `{"state": "active"}`; it comes back as `legacy`. Rolling back a single blueprint inside one company is still
`POST $C/blueprints/rollback`; it never touches another company's live blueprint.

### 10.5 Asking from VELVET's own apps (ADR-097)

**Built is not proven, and not yet deployed.** VELVET's server asks for its signed-in staff, with a key that opens this address
and nothing else. VELVET needs a live blueprint first (§7).

Make the key in the console: Companies, VELVET, *Asking from its own apps*, *Make a key*. It shows once; put it on VELVET's
server yourself. By hand it is `POST $AURA/admin/service-keys` with
`{"name": "velvet-apps", "routes": ["POST /api/v3/blueprint/velvet/ask"]}`.

```bash
ASK=https://aura-api.aureon-ai.tech/api/v3/blueprint/velvet/ask; KEY="Authorization: Bearer $VELVET_ASK_KEY"
curl -X POST "$ASK" -H "$KEY" -H "Content-Type: application/json" \
  -d '{"question": "How many orders came in this week?", "person": "staff-12", "can_read": ["Orders_order"], "areas": ["Orders"]}'
curl -H "$KEY" "$ASK/<id>?person=staff-12"        # every 2 seconds until status is answered or failed
```

- `person` is a number or a code; an email is refused. `can_read` holds table names as the database has them (`table` or
  `schema.table`), `hide` column names, `areas` what the shop calls those areas. What is not listed is closed.
- `replaces` (ADR-098) names the lists the shop made for AURA and the tables each stands in for, for example
  `{"aura_orders": ["Orders_order"]}`. Keep the tables in `can_read` too: they are used until a version with the list is live.
  A list is a database view whose name begins with `aura_`, with an `id`, that the read-only account may `SELECT`.
- The answer: `status` (`working`, `answered`, `failed`), `answer`, `read` (the tables used), `conversation` (send it with a
  follow-up), `counted` (`false` when the question was given back), `left_today`, `resets_at`, and on a failure `reason` (`error`, `busy`, `too_long`, `interrupted`).
- Refusals: `401` a stopped or wrong key; `403` `no_open_areas`, or another route or company; `404` the company is off or the
  question is not this person's; `409` nothing is live yet; `429` `daily_limit` (`scope`: `person` or `company`) or too many a
  minute; `503` questions cannot be counted.
- Limits: `AURA_COMPANY_ASK_PERSON_DAILY` (20) and `AURA_COMPANY_ASK_COMPANY_DAILY` (100). Days are `AURA_COMPANY_ASK_TIMEZONE`
  days (Africa/Cairo) and a week starts on `AURA_COMPANY_ASK_WEEK_START` (`saturday`).
- A wrong figure: AURA's log line `company question` has, for each read, the table, the dates and how many rows it gave.
- To stop it: *Stop* beside the key, or `POST $AURA/admin/service-keys/<key_id>/revoke`. It counts from the next request. Before
  going back to an AURA older than ADR-097, stop these keys.
