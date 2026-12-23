# Plan: companies (blueprint projects) addressed by name, with per-company members

**Status:** Approved and built (2026-12-23), not deployed · **Date:** 2026-12-22 · **Branch:**
`claude/blueprint-companies`, which joins the backend (#621), docs (#620) and console (#619) branches · **Amends:** ADR-019 (one project per install)

## Goal

Every blueprint project is a **company** with a URL name, its own data and its own member list:

- `POST /api/v3/blueprint/<company>/chat` and `POST /api/v3/blueprint/<company>/chat/stream`
- `/api/v3/admin/blueprint/<company>/...` for everything an operator does to that company
- a **dedicated access role per company**: its members, not a platform role, decide who may use its
  agents and tools

VELVET becomes the company `velvet`. A second company needs no second install.

## User decisions (do not re-ask) — 2026-12-22

1. **Full multi-company in one install.** Each company has its own connectors, twin, blueprint,
   drift watch, jobs and approvals; tools and agents are namespaced so two companies never collide.
   This amends ADR-019.
2. **The dedicated role is a per-company member list.** A Super Admin adds members by verified Google
   email. Membership grants the capability `project:<company>`, separate from the platform role, so
   a VELVET user can sign in on the web as `User` and reach only VELVET. A shared platform role
   (for example Premium) is rejected: it is global and not per company.
3. **The admin side and the console are per company too.** The old unscoped admin paths stay as an
   alias for the default company.
4. **VELVET moves from `p0` to `velvet`**, so internal ids are uniform and `p0` stays free. This is a
   re-onboard, not a row update (see Migration of VELVET).

## Assumptions to confirm with this plan (not yet decided by you)

- A Super Admin may use every company's chat and admin routes without being a member.
- A non-member, or an unknown or disabled company, gets the same `404` (no company-existence leak).
- Only a Super Admin creates companies and edits members. Members are matched by verified Google email
  (same rule as the email role lists, `email_grant_eligible`), not by uid.
- `AURA_PROJECT_DATA_ROLES` is deprecated: it keeps working only for a blueprint that still names
  `project_data` (the `p0` one) and grants nothing on new companies.
- A company's chat agent is `project` by default, and a request can only name agents of that company.

## Why this is bigger than it looks

Today one `project_id="p0"` is built into `container.py` for the twin, compiler, deployment, drift
watch, jobs, project knowledge and the tool materializer; tools register process-wide as
`bp<version>_*`; agents as `bp_*` in one overlay; the gate is one global capability, `project_data`.
The tables already carry `project_id`, and the stores take it per call, so the stores can be shared;
the **services and registries cannot**.

## Backend (`aura_backend/aura_core`)

Follow the layering: domain and ports stdlib only, engines on domain and ports, adapters lazy,
`container.py` the only wiring point.

**Domain and ports**
- `Company` (`id`, `slug`, `name`, `state`: `active` | `disabled` | `legacy`, `tag`, `created_by`,
  `created_at`) and `CompanyMember` (`company_id`, `email` lower-cased, `added_by`, `added_at`).
  Slug pattern is the existing `PROJECT_ID_PATTERN` (`^[a-z][a-z0-9_-]{0,31}$`); new companies get
  `id == slug`.
- `tag`: a 6-character, unique, snake_case code made at creation. It exists only because provider
  function names are capped at 64 characters and tool names are snake_case.
- Ports `CompanyStore`, `MemberStore` with in-memory adapters (the real substrate in the default
  suite) and Postgres adapters.

**Services**
- `CompanyRegistry`: list, get by slug, create, rename, disable, add or remove member. Audited.
- `ProjectRuntimes` (replaces the singletons): builds and caches, per company, the twin service,
  compiler, deployment, drift watch, jobs, project knowledge and tool materializer from the shared
  stores. `container.twins`, `blueprint_deployment` and the rest become accessors for the default
  company, so existing call sites keep working during the move.
- Default company: `AURA_ADAPTATION_DEFAULT_COMPANY`; when exactly one company exists it is the default.

**Namespacing**
- Tool names: `bp<ver>_<tag>_<name>` (at most 61 characters with the 48-character tool name). The
  legacy `p0` blueprint keeps `bp<ver>_`. `names_of(version)` and retirement become per company.
- Agent ids: `bp_<tag>_<agent>`; the `ActiveBlueprint` overlay swaps one company's agents atomically
  and leaves the others untouched. A generated agent still cannot replace a core persona.
- Capability on a generated tool or agent: `project:<company id>`; with role bindings
  `project:<id>:<selection>`, as `project_data:<selection>` works now.

**Access**
- Capability `project:<id>` is added to the caller **on the company routes only**, when the caller is
  a Super Admin or a member of that company. Nothing else grants it. Service keys stay refused
  (`SERVICE_ROUTES` unchanged, tools forced off).
- `role_bindings` keep working, but company members carry no company role labels in this work (see
  Out of scope).

**Connectors and approvals**
- Connector list, get and register filter by `project_id`. The primary key stays `id`, so ids remain
  globally unique; the runbook says to prefix them with the company (`velvet-db`).
- Approvals record `project_id` in their payload at creation; the per-company list filters on it.

**Routes**
- New `api/blueprint_chat.py`: `POST /api/v3/blueprint/{company}/chat` and `/chat/stream`. Same body
  as `/chat` (`agent` defaults to `project`). Steps: resolve the company, require member or Super Admin
  (else `404`), build a principal that carries `project:<id>`, then run the **existing** chat turn code
  (extract its body from `api/v3.py` into a shared function; no copy).
- New `api/admin_companies.py`: `GET/POST /api/v3/admin/companies`, `PATCH /api/v3/admin/companies/{slug}`,
  `GET/PUT/DELETE /api/v3/admin/companies/{slug}/members[/{email}]`. Super Admin only.
- `api/admin_adaptation.py`: every existing route is also served under
  `/api/v3/admin/blueprint/{company}/...`; the unscoped paths resolve to the default company.
- `POST /api/v3/chat` with `agent: project` keeps working as an alias for the default company, with
  the same membership check.
- Readiness: `checks.blueprint` keeps its current fields for the default company and adds
  `companies: {<slug>: {...}}`. Metrics and audit events gain a `company` label.

**Migration `0068_adaptation_companies.py`** (check the head again at build time; main is `0067`)
- Create `aura_adaptation_companies` and `aura_adaptation_company_members`, additive, with a working
  `downgrade()`.
- Backfill one company row for the existing project: id `p0`, state `legacy`, so the live blueprint
  keeps serving with no change.
- Must pass `tests/load/test_migration_roundtrip_postgres.py` (restores the parent schema exactly).

**Tests** (behaviour, no mocks of internals)
- Two companies on one install: separate connectors, twins, blueprints; tool and agent names never
  collide; a member of A cannot reach B (404) nor see B's tools in `/tools` or `/agents`.
- Member, non-member, Super Admin, service key, disabled company, unknown company, mixed-case email,
  unverified email (no grant).
- Per-company swap and retirement do not disturb another company's live blueprint.
- Default-company alias for the old admin paths and `/chat agent=project`.
- Architecture tests stay green; refresh the API contract snapshot
  (`tests/unit/test_api_contract_snapshot.py`) for the new routes.

## Console (`aura_admin`)

- Company switcher in the shell; the choice sets the `<company>` in every adaptation call
  (`src/lib/adaptation.ts`). Old page addresses keep working through `src/lib/redirects.ts`.
- New **Companies** page (list, create, disable) and a **Members** tab per company (add or remove an
  email; the state of each member).
- Every string in `en.ts` **and** `ar.ts`; layout checked right-to-left.
- Playwright mock gateway gets the new routes. `npm run lint` (warnings fail), `build`, `test:e2e`.

## Docs and contract

- A new ADR (next free number after 085) amending ADR-019: why multi-company, what is shared, what is
  isolated. ADR-019 gets a pointer.
- Update `docs/guides/velvet-integration-runbook.md` and `docs/guides/velvet/velvet-link-openapi.yaml`
  (new routes, members, the `velvet-db` naming rule). Update `docs/status/` for the backend and
  console, and the Track AP roadmap line that lists multi-project as excluded.

## Contract (additive only)

| New | Notes |
|---|---|
| `POST /api/v3/blueprint/{company}/chat`, `.../chat/stream` | Member or Super Admin; else 404. |
| `/api/v3/admin/blueprint/{company}/{connectors,twin,blueprints,adaptation,approvals}/...` | Super Admin. |
| `/api/v3/admin/companies`, `.../{slug}`, `.../{slug}/members` | Super Admin. |
| `checks.blueprint.companies` in `/health/ready` | Additive; existing keys unchanged. |

Unchanged for older callers: every current path, `agent: project`, and `bp1_*` tool names for the
`p0` blueprint while it lives.

## Migration of VELVET (`p0` to `velvet`) — a re-onboard

A blueprint's digest covers its project id, and the twin digest and the stores re-verify digests, so
the `p0` rows cannot be renamed in place. Instead, with `p0` still live the whole time:

1. Merge and deploy the backend. Nothing changes for VELVET (`p0` runs as the `legacy` company).
2. As Super Admin: create company `velvet`; register its connector (the read-only database account's
   password has to be entered again; it is never echoed); health check; activate under an approval.
3. Snapshot the twin; compile; run the evaluation gate as a **job** (about 28 minutes for 261 tools);
   request approval; approve; deploy.
4. Add VELVET's members; run the manual test against `/api/v3/blueprint/velvet/chat`.
5. Only then disable `p0`. Its rows stay as history; nothing is deleted.

Rollback at any step before 5: disable `velvet`; `p0` is still serving.

## Rollout order

Backend (with migration) → console → docs and spec → VELVET re-onboard → retire `p0`. Railway
waits for CI and skips a deploy whose checks are red, so the package-audit fix (#622) merges first; the
merge needs the owner's explicit go-ahead.

## Verification

- Backend (`cd aura_backend`): `pytest`, `pytest tests/architecture -q`,
  `TESTING=True python -m unittest discover -p "test_*.py"`, and the Postgres migration round trip
  against a throwaway database built with `alembic upgrade head`.
- Console (`cd aura_admin`): `npm run lint`, `npm run build`, `npm run test:e2e`.
- Manual test (after build): sign in as a VELVET member on the web, call the company chat route and
  the stream route, see only that company's tools; a non-member gets 404; a second throwaway company
  stays invisible to VELVET's member.

## Out of scope

- Company role labels on members, mapped to a source database's roles (`role_bindings` for members).
- Per-company quotas, billing, rate limits or model routing.
- The Flutter app and Playwright coverage beyond the console.
- Service keys that can use tools.
- Deleting `p0`'s rows; inviting members by email before they have signed in.

## As built (2026-12-22) -- where the build differs from the plan above

The plan is unchanged as a record of what was approved; these are the places the code does something
different, and why. None changes a user decision.

- **Tool names are `bpc_<tag>_v<ver>_<name>`**, not `bp<ver>_<tag>_<name>`. A legacy tool is
  `bp<digits>_...`, so a prefix of `bp1_` also matched a company tool and a legacy tool named like
  `bp1_orders_list` looked like a company one. `bpc_` cannot be read as `bp<digits>_`, so the two never
  mix. At most 64 characters (version 999, a 48-character name).
- **Company role capabilities are `project_role@<company>:<role>`**, not `project_role:<company>:<role>`:
  a role id itself contains colons (`velvet-db:role:aura_ro`), so the colon form could be read as a
  legacy role. The base capability is `project:<company>` and the selections `project:<company>:<key>`,
  as planned. The legacy project keeps `project_data`, `project_data:<key>`, `project_role:<role>`.
- **The agent id a client sends is the short one (`project`).** The registered id is `bp_<tag>_project`
  (legacy: `bp_project`), and the registry resolves an unknown id to the orchestrator without saying so.
  The company routes accept the short name or the registered one and refuse anything else with a 422
  that lists the company's agents. (Before this work the only way to reach the legacy agent was to send
  `bp_project`; sending `project` quietly answered as the orchestrator.)
- **Added: `GET /api/v3/blueprint/{company}/agents` and `/tools`.** The request was to reach a
  company's agents and tools, not only its chat.
- **Not built: `POST /api/v3/chat` as an alias for the default company.** It stays exactly as it was:
  the legacy project, gated by `AURA_PROJECT_DATA_ROLES`. A member's company capability is added on the
  company routes only. The unscoped *admin* paths do follow the default company
  (`AURA_ADAPTATION_DEFAULT_COMPANY`, else the only company, else `p0`).
- **No stored `tag` and no `slug` column.** The tag is derived from the id (a stored field would change
  every blueprint digest) and the id is the URL name; the admin API returns both `id` and `slug`.
- **`aura_adaptation_company_members` is classified "retained"** in the ownership registry: it holds an
  email an operator typed, not a link to a person's account, and a Super Admin removes it. Whether an
  account deletion should also remove that email is an owner decision, not made here.
- **Metrics:** the `blueprint_active` gauge is still a single value; with several companies live it
  shows whichever swapped last. Per-company labels are follow-up work.
- **`/health/ready` names no company** (changed after review, 2026-12-23). The report is public, so the
  per-company map the plan listed (slug, state, version, digest) would let anyone enumerate companies,
  against the one-404 rule. `checks.blueprint` keeps the default company's fields as before and gains
  only `companies: {live, degraded}` (counts). Each company's blueprint status is the `blueprint` field
  of `GET /api/v3/admin/companies` (and `/{slug}`), Super Admin only.
- **Company names no longer leak through the shared agent routes** (found in review, 2026-12-23).
  `GET /api/v3/agents` listed every company's generated agents, names included, to any signed-in person,
  and the delegation tool named them to the model. Listing, forking, overriding, permission rules and
  delegation now apply the capability check that running an agent already had. One visible effect on the
  legacy project: `bp_project` is listed only for people who hold `project_data`.
- **`deploy/scripts/onboard-velvet.sh` takes `COMPANY=<slug>`**, so the re-onboard no longer has to be done
  by hand. Unset, its calls are what they were.
- **The three pull requests ship as one.** The console calls the company routes only, so on its own it
  would have shown errors until the backend was live.
