# Plan: a simpler console layout and one website header

Branch `claude/simpler-admin-web-layout`, cut from `main@a972401` (2026-12-13). Built as its own
draft PR. Status: BUILT, not run. No lint, typecheck, build or Playwright run has been done on this
branch yet. The website's Python tests passed locally.

## Goal

1. The operator console (`aura_admin/`) has seven sidebar items instead of fifteen pages in four
   groups. Related pages sit together as tabs in one section, and no page loses a feature.
2. Every page of the public site (`aura_web/site/`) shows the same header: the same logo link and
   the same links, in the same order.
3. Every old console address keeps working.

## User decisions (do not re-ask)

Approved Dec 13 2026: console nav Health · AI stack · Knowledge · People and billing · Approvals ·
History · Platform; website one shared header; built as its own draft PR.

## What was built

### Console: seven sections

| Section | Tabs (pages) | Who sees it |
| --- | --- | --- |
| Health | Overview (scorecard, provider status, Grafana panels), Model monitor, Engineer activity, Monitoring | Monitoring tab: Super Admin |
| AI stack | Providers, Models, Workers AI, Prompts, Learning | Workers AI tab: Super Admin |
| Knowledge | (one page) | all |
| People and billing | People, Workspaces, Held payments, Payments, Pricing | all tabs but People: Super Admin |
| Approvals | (one page; the sidebar shows how many are pending) | all |
| History | the audit log and the control center's changes in one list, filter "Source" | the changes: Super Admin |
| Platform | Overview, Railway, GPU Space, Cloudflare, Vector DB, AURA settings, Keys | Super Admin |

How it is built:

- `aura_admin/src/lib/nav.ts` is the one list of sections and tabs. The sidebar, the tabs, the
  breadcrumb and the command palette read it.
- Each section with tabs has a layout (`app/(console)/(health)/layout.tsx`, `ai/layout.tsx`,
  `people/layout.tsx`, `platform/layout.tsx`) that draws the tabs above the page
  (`src/components/section-tabs.tsx`). Each page keeps its own heading under the tabs. The pages
  were moved with `git mv`; their data code did not change.
- Health lives in the route group `(health)` so that Overview stays at `/`.
- People: the old Users page (directory, person lookup with role, token limit, each workspace's
  plan) and the old Access page (operators and roles, GDPR forget) are one page. A person's
  workspaces now also show the discount action and a link to that workspace's payments.
- Payments: with no workspace in the address, the tab asks for a workspace ID.
- History (`app/(console)/history/page.tsx`): the audit log pages back as before; the change
  journal (Super Admin) is its last 100 changes. Rows are merged newest first. An Admin sees the
  audit log only, with no filter.
- Platform is the old Settings. Keys now holds every key: provider keys, the Cloudflare account's
  API tokens (no longer repeated on the Cloudflare tab) and the service keys (no longer a tab of
  their own). The Cloudflare tab keeps the connection, usage and R2, and links to Keys and to
  AI stack > Workers AI, where the gateway's Cloudflare providers and the model catalog now are.
- The control center's gate (`src/components/control-gate.tsx`) guards Platform, Health >
  Monitoring and AI stack > Workers AI. The step-up holder moved from the Settings layout to the
  shell, so one five-minute grant serves all three.
- The Approvals count is a read of `GET /admin/approvals?status=pending` on each navigation. A
  failure hides the count and never signs anyone out.
- Logs: deploy and run logs stay where they are, per service, on Platform > Railway and Platform >
  GPU Space. There is no separate Logs tab (follow-up below).

### Old addresses

`aura_admin/src/lib/redirects.ts` is the map; `next.config.ts` turns it into redirects with or
without a base path (Next adds the base path to both sides). Query strings are kept.
`tests/unit/redirects.spec.ts` checks that each one lands on a real page in one hop.

| Old address | New address | Kind |
| --- | --- | --- |
| `/engineer` | `/health/engineer` | permanent (308) |
| `/settings/monitoring` | `/health/monitoring` | permanent |
| `/health` | `/` | temporary (307) |
| `/ai` | `/ai/providers` | temporary |
| `/providers` | `/ai/providers` | permanent |
| `/models` | `/ai/models` | permanent |
| `/prompts` | `/ai/prompts` | permanent |
| `/learning` | `/ai/learning` | permanent |
| `/users` | `/people` | permanent |
| `/access` | `/people` | temporary (merged into People) |
| `/customers` | `/people/workspaces` | permanent |
| `/customers/held` | `/people/held` | permanent |
| `/customers/payments` | `/people/payments` | permanent |
| `/pricing` | `/people/pricing` | permanent |
| `/audit` | `/history` | permanent |
| `/settings/changes` | `/history?source=changes` | temporary (merged into History) |
| `/settings` | `/platform` | permanent |
| `/settings/railway`, `/space`, `/cloudflare`, `/vector`, `/aura`, `/keys` | `/platform/...` (same name) | permanent |
| `/settings/service-keys` | `/platform/keys` | temporary (merged into Keys) |
| `/knowledge`, `/approvals`, `/login`, `/step-up/callback` | unchanged | — |

On a host served from the root, `/console/<old path>` first drops the prefix (308), then follows
the row above: two hops.

### Website: one header

Every page (`desktop-ide/install.html`, `plans/index.html`, `us/index.html`, `404.html`,
`app-missing.html`) carries the same header markup: the AURA logo linking to `/` (the front door,
which nginx sends to `/app/`), then Web app, Plans and prices, Desktop IDE, Policies and contact.
The only per-page difference is `aria-current="page"` on the page's own link. Its rules are in
`desktop-ide/assets/site-header.css`, served by the existing `/desktop-ide/assets/` location, so
nginx did not change. `aura_backend/tests/unit/test_web_site_header.py` keeps the copies identical.

## Manual test checklist

Console at the root (Railway, `NEXT_BASE_PATH` empty):

- [ ] Sign in as the Super Admin: the sidebar shows the seven sections in order; Approvals shows
      the pending count when something is pending.
- [ ] Each section's tabs open their page and mark the active tab; the breadcrumb reads
      "Section › Tab".
- [ ] Health > Monitoring and AI stack > Workers AI: one step-up sign-in covers a write on both and
      on Platform within five minutes.
- [ ] People: find a person; change role, token limit, plan; set a discount; open their payments.
      The operators table, role grants and GDPR forget work below it.
- [ ] People and billing > Payments with no workspace: enter an ID, the history opens.
- [ ] History: Source "Everything", "Audit log", "Settings changes"; the action filter and Load
      more on the audit log.
- [ ] Platform > Keys: provider keys, Cloudflare tokens (when connected) and service keys.
- [ ] Platform > Cloudflare: connection, usage, R2, and the links to Keys and Workers AI.
- [ ] Sign in as an Admin: no Platform; Health shows no Monitoring tab; People shows the operators
      only; `/platform` refuses.
- [ ] Each old address in the table above lands on its new page, signed in and signed out (signed
      out: the login page, then back to the new page after sign-in). Try one with a query string
      (`/customers/payments?workspace=<id>`).
- [ ] `/console/providers` → `/ai/providers`.
- [ ] Arabic: section and tab names, right to left.
- [ ] Phone width (390 px): the sidebar and the tab row scroll, nothing runs off the screen.

Console under `/console` (VPS compose, `NEXT_BASE_PATH=/console`):

- [ ] `/console/` opens Health; every sidebar link and tab stays under `/console`.
- [ ] `/console/customers` → `/console/people/workspaces`; `/console/settings/changes` →
      `/console/history?source=changes`; `/console/audit` → `/console/history`.
- [ ] The Approvals count loads (it reads `/console/api/v3/admin/approvals`).

Website (`docker build -f aura_web/Dockerfile .`, then each page), on a phone and on a desktop:

- [ ] `/desktop-ide/install`, `/plans`, `/us`, a missing page (404) and `/app/` with no build all
      show the same header; the current page's link is filled.
- [ ] The logo opens `/` → `/app/`; every header link opens its page.
- [ ] On a 360 px phone the links wrap under the logo and nothing scrolls sideways.
- [ ] Light and dark colour schemes both read well.
- [ ] No CSP errors in the browser console on any page.

## Follow-ups

- A Logs tab under Health that gathers the Railway and GPU Space logs in one place (today they are
  per service on Platform).
- The Approvals count reads the whole pending list; a count-only gateway route would be lighter.
- Run lint, typecheck, build and the Playwright suite; then a live check on Railway and the VPS.
- The unused dictionary keys `nav.users`, `nav.access`, `nav.audit`, `nav.settings`,
  `nav.customers` and `settings.tab.changes` can go once nothing refers to them.
