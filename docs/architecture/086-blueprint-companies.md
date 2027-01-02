# ADR-086 — Blueprint companies: several projects in one install, addressed by name (amends ADR-019)

**Status:** Proposed · **Date:** 2026-12-22 · **Track:** [AP](../roadmaps/AURA_ADAPTIVE_PLATFORM_ROADMAP.md) ·
**Amends:** [ADR-019](019-one-project-per-install.md) · **Amended by:** [ADR-094](094-one-company-two-lists-joined.md) (decision 5: a company attached to a team takes its people from the team, and a Super Admin is let in only as a member) and [ADR-096](096-company-questions-from-its-own-apps.md) (a company's own apps ask with a key) · **Decided by the owner:** 2026-12-22 ·
**Plan:** `docs/plans/blueprint-companies_plan.md`

**Built is not proven.** This ADR records the decision and the contract of the backend as built on
`feat/blueprint-companies` (2026-12-22; see "As built" at the end of the plan). Nothing here counts as
proven until that backend is deployed and the VELVET re-onboard (below) has been run against it and its
evidence is committed.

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
     (same body as `/chat`; `agent` defaults to `project`), and `GET /api/v3/blueprint/{company}/agents`
     and `/tools` to list the company's agents and the tools they hold;
   - `/api/v3/admin/blueprint/{company}/{connectors,twin,blueprints,adaptation,approvals}/...` for
     everything an operator does to that company;
   - `/api/v3/admin/companies` and `/api/v3/admin/companies/{slug}/members` to manage companies and
     their members (Super Admin only).

   The slug pattern is the existing `PROJECT_ID_PATTERN` (`^[a-z][a-z0-9_-]{0,31}$`); a new company
   has `id == slug`; a few words are reserved (`admin`, `companies`, `members`, `chat`, `health`, `me`,
   `api`). The unscoped **admin** paths (`/api/v3/admin/connectors`, `.../twin/...` and so on) stay and
   resolve to the **default company**: `AURA_ADAPTATION_DEFAULT_COMPANY`, else the only company, else
   `p0`. `POST /api/v3/chat` is **not** an alias for a company and has no membership check: it is
   unchanged, the legacy `p0` project gated by `AURA_PROJECT_DATA_ROLES`, and a member holds
   `project:<company>` on the company routes only. No existing path is removed or changes meaning.
3. **What is shared, what is isolated.**

   | Shared (one set; rows keyed by `project_id`) | Isolated per company |
   | --- | --- |
   | The stores: connectors, twin versions, blueprints, drift findings, jobs, approvals, project knowledge | The services built on them: twin service, compiler, deployment, drift watch, jobs, project knowledge, tool materializer (`ProjectRuntimes` builds and caches one set per company) |
   | The database, the migrations, the process, the model providers | The tool registry entries and the agent registry entries |
   | The platform roles and the kernel | The access capability `project:<company id>` |

   Connector rows keep their global primary key `id`, so connector ids stay unique across the install;
   list, get and register filter by `project_id`. Approvals record `project_id` in their payload at
   creation, and `GET /api/v3/admin/blueprint/{company}/approvals` filters on it (deciding one is
   still `POST /api/v3/admin/approvals/{id}/decide`). Public `/health/ready` keeps
   `checks.blueprint` for the default company and adds only `companies: {live, degraded}`, counts of
   companies whose blueprint is active or degraded on that worker; it carries no company slug, state,
   version or digest, because it needs no token and a per-company map would let anyone list the
   companies. The per-company state is on the Super Admin routes: `GET /api/v3/admin/companies` and
   `.../{slug}` carry a `blueprint` object per company (`healthy`, `state`, `version?`, `digest?`),
   null until the company has been used on that worker. Audit events carry the company. The `blueprint_active` metric is still one
   value, whichever company swapped last; per-company labels are follow-up work.
4. **Tool and agent names never collide.** Provider function names are capped at 64 characters and
   tool names are snake_case, so each company has a 6-character snake_case `tag`, **derived from its
   id** and checked for uniqueness when the company is created. It is not stored: a stored field would
   change every blueprint digest. Tools are named `bpc_<tag>_v<ver>_<name>` (at most 64 characters:
   version 999 with a 48-character name) and agents `bp_<tag>_<agent>`. The legacy `p0` project keeps
   `bp<ver>_<name>` and `bp_<agent>`. The company form starts `bpc_` because a legacy tool is
   `bp<digits>_...`: a `bp1_` prefix would also have matched company tools, and `bpc_` can never be
   read as `bp<digits>_`, so the two never mix. The `ActiveBlueprint` overlay swaps one company's
   agents atomically and leaves the others untouched; a generated agent still cannot replace a core
   persona. Tool-name sets, swap and retirement are per company, so deploying or rolling back one
   company never disturbs another's live blueprint.
5. **Access is a per-company member list, not a platform role.** A Super Admin adds members by
   verified Google email (matched like the email role lists, `email_grant_eligible`, lower-cased,
   never by uid, and only while the caller's email is verified). Membership grants the capability
   `project:<company id>`, only on that company's routes and only to a member or a Super Admin;
   nothing else grants it. So a VELVET user can sign in on the web as `User` and reach only VELVET.
   The capabilities are:

   | | Company | Legacy `p0` |
   | --- | --- | --- |
   | Base, on generated tools and agents | `project:<company>` | `project_data` |
   | A role-governed selection | `project:<company>:<key>` | `project_data:<key>` |
   | A caller's binding to a source-system role | `project_role@<company>:<role>` | `project_role:<role>` |

   The binding uses `@` because a role id itself contains colons (`velvet-db:role:aura_ro`), so
   `project_role:<company>:<role>` could be read as a legacy role. Every refusal on a company route
   (unknown company, disabled company, not a member, unverified email, a caller not signed in as a
   member) is the same `404` "company not found", so the API does not reveal which companies exist.
   Service keys cannot reach these routes (they cannot use tools at all, ADR-029). Past that check,
   `agent` is the company's own: the short name (`project`) or the registered id works, and anything
   else (`orchestrator`, `auto`, another company's agent, an unknown id) is a `422` whose
   `details.agents` lists the company's agents, because the agent registry would otherwise resolve
   an unknown id to the orchestrator without saying so. A company with no live blueprint answers `409`.
   The shared surfaces keep the same silence: `GET /api/v3/agents`, custom agents (their base, their
   tools and overrides of built-ins), permission rules and the delegation tool leave out every generated
   agent and tool whose capability the caller does not hold. Because `project:<company>` is held on the
   company routes only, no company's agent appears there for anyone, a Super Admin included.
6. **The old global gate is not deprecated; it now gates only the legacy project.**
   `AURA_PROJECT_DATA_ROLES` and `project_data` keep working for `p0` and for `POST /api/v3/chat`,
   and grant nothing on a company. On that legacy route the agent id is the registered one,
   `bp_project`; sending `project` quietly answers as the orchestrator.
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
  `aura_adaptation_company_members`, backfills `p0` as `legacy`, and has a working `downgrade()`.
- `aura_adaptation_company_members` is classed "retained" in the ownership registry: it holds an email
  an operator typed, not a link to a person's account, and a Super Admin removes it. Whether deleting
  an account should also remove that email is an owner decision, not made here.
- Other documents that follow from this: the Track AP roadmap's "not in this track" line, the VELVET
  runbook and the VELVET OpenAPI file (updated with this ADR), and `docs/status/` (updated by the
  backend and console work).
