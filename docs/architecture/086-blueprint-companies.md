# ADR-086 — Blueprint companies: several projects in one install, addressed by name (amends ADR-019)

**Status:** Proposed · **Date:** 2026-12-22 · **Track:** [AP](../roadmaps/AURA_ADAPTIVE_PLATFORM_ROADMAP.md) ·
**Amends:** [ADR-019](019-one-project-per-install.md) · **Decided by the owner:** 2026-12-22 ·
**Plan:** `docs/plans/blueprint-companies_plan.md`

**Built is not proven.** This ADR records a decision and the contract the backend is being written to.
Nothing here counts as proven until the VELVET re-onboard (below) has been run against the deployed
backend and its evidence is committed.

## Context

ADR-019 fixed one project per install: a customer with two connected systems runs two installs. It
rejected a multi-project install because that "requires a tenant boundary everywhere above", and it
noted that the `project_id` key every Track AP table carries would let a later change avoid a
full-table rewrite, "it would amend this ADR".

That later change is now wanted. VELVET is the first project, and the owner wants a second one to
need no second install, no second database and no second deployment. The key was kept for this: the
tables already carry `project_id` and the stores already take it per call. What blocks it is that the
*services* are built for one project: the twin, compiler, deployment, drift watch, jobs, project
knowledge and tool materializer are single instances wired in `container.py` with `project_id="p0"`,
tools register process-wide as `bp<version>_*`, generated agents as `bp_*` in one overlay, and access
is one global capability, `project_data`, granted by a platform role list
(`AURA_PROJECT_DATA_ROLES`).

## Decision

1. **A project is a company.** Every blueprint project is a *company* with a URL name (its slug), its
   own data and its own member list. One install serves several. This amends ADR-019 decision 1;
   ADR-019 decisions 2 and 3 stand (the `project_id` key is still non-null and still names a company's
   rows, and personal AURA is still Project 0).
2. **Addressed by name.** The company is part of the path:
   - `POST /api/v3/blueprint/{company}/chat` and `POST /api/v3/blueprint/{company}/chat/stream`
     (same body as `/chat`; `agent` defaults to `project`);
   - `/api/v3/admin/blueprint/{company}/{connectors,twin,blueprints,adaptation,approvals}/...` for
     everything an operator does to that company;
   - `/api/v3/admin/companies` and `/api/v3/admin/companies/{slug}/members` to manage companies and
     their members (Super Admin only).

   The slug pattern is the existing `PROJECT_ID_PATTERN` (`^[a-z][a-z0-9_-]{0,31}$`); a new company
   has `id == slug`. The unscoped admin paths stay and resolve to the **default company**
   (`AURA_ADAPTATION_DEFAULT_COMPANY`; when exactly one company exists it is the default), and
   `POST /api/v3/chat` with `agent: project` stays an alias for it, with the same membership check.
   No existing path is removed or changes meaning.
3. **What is shared, what is isolated.**

   | Shared (one set; rows keyed by `project_id`) | Isolated per company |
   | --- | --- |
   | The stores: connectors, twin versions, blueprints, drift findings, jobs, approvals, project knowledge | The services built on them: twin service, compiler, deployment, drift watch, jobs, project knowledge, tool materializer (`ProjectRuntimes` builds and caches one set per company) |
   | The database, the migrations, the process, the model providers | The tool registry entries and the agent registry entries |
   | The platform roles and the kernel | The access capability `project:<company id>` |

   Connector rows keep their global primary key `id`, so connector ids stay unique across the install;
   list, get and register filter by `project_id`. Approvals record `project_id` in their payload at
   creation and the per-company list filters on it. Readiness keeps `checks.blueprint` for the default
   company and adds `checks.blueprint.companies.<slug>`; metrics and audit events gain a `company`
   label.
4. **Tool and agent names never collide.** Provider function names are capped at 64 characters and
   tool names are snake_case, so each company gets a 6-character, unique, snake_case `tag`, made at
   creation. Tools are named `bp<ver>_<tag>_<name>` (at most 61 characters with the 48-character
   tool name) and agents `bp_<tag>_<agent>`. The legacy `p0` blueprint keeps `bp<ver>_`. The
   `ActiveBlueprint` overlay swaps one company's agents atomically and leaves the others untouched;
   a generated agent still cannot replace a core persona. Tool-name sets, swap and retirement are
   per company, so deploying or rolling back one company never disturbs another's live blueprint.
5. **Access is a per-company member list, not a platform role.** A Super Admin adds members by
   verified Google email (matched like the email role lists, `email_grant_eligible`, lower-cased,
   never by uid). Membership grants the capability `project:<company id>`, only on that company's
   routes and only to a member or a Super Admin; nothing else grants it. So a VELVET user can sign in
   on the web as `User` and reach only VELVET. Generated tools and agents carry
   `project:<company id>` (and `project:<id>:<selection>` where a role binding narrows it, as
   `project_data:<selection>` does today). A non-member, a disabled company and an unknown company
   all get the same `404`, so the API does not reveal which companies exist. Service keys stay refused
   on these routes (tools forced off, `SERVICE_ROUTES` unchanged).
6. **The old global gate is deprecated.** `AURA_PROJECT_DATA_ROLES` keeps working only for a blueprint
   that still names `project_data` (the `p0` one) and grants nothing on a new company.
7. **VELVET moves from `p0` to `velvet` by re-onboarding, not by renaming.** A blueprint's digest
   covers its project id, and the twin digest and the stores re-verify digests, so the `p0` rows
   cannot be renamed in place. Migration `0068` backfills one company row, id `p0`, state `legacy`,
   so the live blueprint keeps serving unchanged. VELVET is then onboarded again as company `velvet`
   while `p0` is still live; only after the manual test passes is `p0` disabled. Nothing is deleted.
   The steps and the rollback are in
   [`docs/guides/velvet-integration-runbook.md`](../guides/velvet-integration-runbook.md) §10.

## Alternatives rejected

- **One install per company (ADR-019 as written).** Still the right answer for a customer who wants
  host-level isolation, but it makes a second company cost a second database, deployment and operator
  routine, which is what the owner wants to stop paying.
- **A shared platform role (for example Premium) as the company's access role.** Rejected by the
  owner: it is global, so it cannot say "this person may use VELVET and nothing else".
- **A caller-supplied `project_id` in the body or a header.** ADR-019 forbids it. A name in the path
  that is checked against membership is the same need made explicit and auditable.
- **Renaming `p0` to `velvet` in place.** Digests cover the project id; rewriting the rows would make
  every stored digest fail its re-verification.
- **The company slug inside tool names.** Slugs run to 32 characters; a 6-character tag keeps names
  inside the provider cap.

## Consequences

- This is a tenant boundary **inside one process**, not process isolation. What keeps company A from
  reaching company B is the membership check on the route, the per-company registries, the
  `project:<company>` capability, and the tests that prove it. A customer who needs the stronger
  guarantee still runs a second install.
- Every company's connector credentials sit in the same vault; the connector id prefix (`velvet-db`)
  is a naming rule, not a security boundary.
- Out of scope here (see the plan): company role labels on members, per-company quotas, billing, rate
  limits or model routing, and deleting `p0`'s rows. `role_bindings` keep working for the capability
  but members carry no role labels.
- Migration `0068_adaptation_companies` is additive: it creates `aura_adaptation_companies` and
  `aura_adaptation_company_members`, backfills `p0` as `legacy`, and has a working `downgrade()`. The
  head must be checked again at build time.
- Other documents that follow from this: the Track AP roadmap's "not in this track" line, the VELVET
  runbook and the VELVET OpenAPI file (updated with this ADR), and `docs/status/` (updated by the
  backend and console work).
