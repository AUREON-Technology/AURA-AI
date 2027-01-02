# Web console status

**As of 2026-10-28 (evening), `main` at `2337577`.** Covers `aura_admin/`, the Next.js operator console
(Next 15.5.27). On Railway it moves to its own host, `https://console.aureon-ai.tech/`, served
from the root; the VPS stacks keep `/console` (see "Domain move" below). The Flutter client's web
target (`aura_client/web/`) is a different thing: it is built locally but deployed nowhere.
Evidence scale and refresh steps: [README.md](README.md). **Last updated 2027-01-02** (a key for a company's own apps, and today's questions, on its page, BUILT; a company's first tools can be built from the console, and pages name their system, BUILT; Companies: one list of teams with their connected systems in place of Project Factory, Workspaces named Subscriptions, plan [`one-company_plan.md`](../plans/one-company_plan.md), BUILT, lint, type check, build and unit specs pass locally, e2e specs written but not run locally, not deployed; System care: Runs, Faults and Map for a SuperAdmin, plan [`system-care_plan.md`](../plans/system-care_plan.md), stage 2, BUILT, lint, type check, build and unit specs pass locally, e2e specs written but not run locally, not deployed; 2026-12-31, Learning shows rating counts only, and no longer makes, approves or exports a training file, plan [`own-egyptian-model_plan.md`](../plans/own-egyptian-model_plan.md), BUILT, lint, type check and build pass locally, e2e specs written but not run, not deployed; Plan limits: optional coding tokens per person, plan [`usable-plan-limits_plan.md`](../plans/usable-plan-limits_plan.md), BUILT, not deployed; source topics and held-back articles; Chat models page; before that, company switcher, Companies and Members pages; earlier: Project Factory screens, adaptation upgrade tier 3; 2026-12-13 (licence force-add, ADR-078; launch-gap fixes; see the 2026-12-13 update in Summary; then the seven-section console layout, see Changed since 2026-10-01)).

## Domain move to `console.aureon-ai.tech` (2026-11-18)

Plan and user decisions: [`docs/plans/console-subdomain-plan.md`](../plans/console-subdomain-plan.md).

| Step | Status | Evidence |
| --- | --- | --- |
| Image defaults to the root base path; `/console`, `/console/*` → 308 to the unprefixed path when the base path is empty | TESTED locally (2026-11-18), not CI-run | `aura_admin/Dockerfile`, `next.config.ts`; `tests/e2e/legacy-path.spec.ts`; full suite 33 passed; `tsc`, lint, and both builds (root, and `/console` showing `basePath: '/console'` with no redirects) clean |
| VPS prod/dev stacks unchanged at `/console` | BUILT (no change) | Both compose files pass `/console` as build args and runtime env |
| Railway custom domain `console.aureon-ai.tech` on `AURA-Admin` (port 3000) | LIVE 2026-11-18 | Custom domain `a9c3ee6b-…` verified, Let's Encrypt cert valid to 2027-02-15; Hostinger `CNAME console → mdgyf063.up.railway.app` and `TXT _railway-verify.console`. Before the switch, `https://console.aureon-ai.tech/console/login` → 200 and `/login` → 404 |
| Railway variables `NEXT_BASE_PATH` / `NEXT_PUBLIC_BASE_PATH` (`/console`) removed | LIVE 2026-12-05 | Both deleted from `AURA-Admin`, which had not deployed since 2026-11-25, then redeployed from `main` at `8d8327c0` (deployment `96cd5e90`, SUCCESS). Rollback: set both back to `/console` and redeploy |
| Google OAuth Authorized JavaScript origin `https://console.aureon-ai.tech` | OPEN (owner) | Without it the Google sign-in button does not load on the new host |
| Live: `/login` 200, `/console/login` 308 → `/login`, operator sign-in | PARTLY PROVEN 2026-12-05 | curl on the live host: `/login` 200, `/customers` 307 → `/login` (signed out), `/console/login` 308 → `/login`, `/console/customers` 308 → `/customers`. Operator sign-in and the Customers page with data are not yet confirmed by anyone signed in |

**Re-read against commit:** `b2e14c4` (2026-11-08) for every row dated 2026-11-07 or later (their live checks came first; the re-read confirmed that tree holds what they describe); older rows carry the commit they were checked at. Refresh this line whenever a row is re-verified (audit FSA-120).

## Settings becomes the Super-Admin control center (stage 1 2026-11-21, stages 2-5 2026-11-22)

Plan and user decisions: [`docs/plans/console-control-center-plan.md`](../plans/console-control-center-plan.md);
design: [ADR-037](../architecture/037-console-control-center.md); gap: GAP-067. Stage 1 merged
(#275, #276, live at `85258222`); stages 2-4 merged as #278 (live at `6aab72f7`); stage 5 on branch `anas/laughing-hamilton-glfevj`, unmerged.

| Step | Status | Evidence |
| --- | --- | --- |
| Settings is Super-Admin-only: no nav item or command-palette entry below SuperAdmin; the page renders a refusal and makes no control call | TESTED locally 2026-11-21, not CI-run (CB-44) | `src/lib/nav.ts` (`superAdminOnly`), `app/(console)/settings/layout.tsx`; `tests/e2e/control-center.spec.ts` |
| Overview: release, open changes, one card per platform (Railway, HF Space, Grafana, Qdrant, Cloudflare) with Connect / Replace token / Disconnect | TESTED locally, mock gateway only | `settings/page.tsx`; e2e checks that a typed token never appears in the page or comes back from the gateway |
| Step-up: a fresh Google sign-in in a popup (`prompt=login`, `max_age`), a five-minute grant held in memory, a typed confirmation on every write; sign-out revokes the grant | TESTED locally against the mock. First live try 2026-11-21: `redirect_uri_mismatch` (fixed by registering `/console/step-up/callback`, since the console still runs under `/console`), then refused because Google sends no `auth_time` (fixed in #276: falls back to `iat`; live at `85258222`) | `src/lib/control.ts`, `app/step-up/callback/page.tsx`, `app/api/auth/logout/route.ts`. Redirect URIs to register: `/console/step-up/callback` now, `/step-up/callback` after the domain move |
| AURA settings (catalog of every `AURA_*` variable: value, default, range, secret set or not, protected); stage 2: edited through the gateway's own Railway variables once Railway is connected, with a "next deploy" marker | TESTED locally, mock gateway only | `settings/aura/page.tsx`, `src/components/change-tray.tsx` |
| Railway tab (stage 2): services and status, variables (secrets write-only; protected, provided and reference rows locked), a pending-changes tray (check, then apply behind the service name), deployments with rollback, deploy/build logs with secrets masked, redeploy and restart | TESTED locally 2026-11-22, mock gateway only, not CI-run | `settings/railway/page.tsx`; 8 Railway tests in `tests/e2e/control-center.spec.ts` |
| Changes journal | TESTED locally, mock gateway only | `settings/changes/page.tsx` |
| Egyptian Arabic, right to left | TESTED locally (one e2e) | 58 `settings.*` keys in `src/lib/i18n/{en,ar}.ts`; not reviewed by a native speaker |
| GPU Space tab (stage 3): stage, hardware and sleep time; pause/resume, restart, rebuild; hardware with a billing warning; variables through the shared tray (watched 20 minutes); write-only secrets that warn they cannot be undone; run and build logs | TESTED locally 2026-11-22, mock gateway only, not CI-run | `settings/space/page.tsx`; 7 GPU Space tests in `tests/e2e/control-center.spec.ts` |
| Keys tab (stage 4): each provider slot with its key variable, set or not, and health; Replace (write-only), Rotate both sides (GPU Space), Create new key (Workers AI); Cloudflare tokens with the one in use marked and only the others revocable | TESTED locally 2026-11-22, mock gateway only, not CI-run | `settings/keys/page.tsx`; 4 Keys tests in `tests/e2e/control-center.spec.ts` check no key value reaches the page |
| Monitoring tab (stage 5): alert rule groups with Apply setup and each group's result; the scrape job and two uptime checks as exact values with live state; firing alerts; unreadable status shown as such | TESTED locally 2026-11-22, mock gateway only, not CI-run | `settings/monitoring/page.tsx` |
| Vector DB tab (stage 5): health, collections, snapshots, restore that keeps the replaced state | TESTED locally 2026-11-22, mock gateway only, not CI-run | `settings/vector/page.tsx`; 4 stage-5 tests in `tests/e2e/control-center.spec.ts` |
| Cloudflare tab, Usage and R2 views (stage 6, C3): today's Workers AI requests and neurons against the 10,000-neuron free-plan allowance (a bar, with "not for billing" and the plan caveat), requests only when Cloudflare names no neuron field; the R2 buckets with lock rules where known; a clear state for no permission, Cloudflare unreachable and "R2 is not enabled on this account" | BUILT, TESTED locally 2026-11-23, mock gateway only, not CI-run, **not proven** | `src/components/cloudflare/{usage,r2}-panel.tsx`; 6 tests at the end of `tests/e2e/control-center.spec.ts` (usage ok, no permission, no neuron figure and outage, R2 not enabled, R2 list, Arabic right to left). Nothing has run against real Cloudflare; the neuron field name is unconfirmed |
| Live: Super Admin opens Settings, Admin refused; a real step-up; a token saved and verified; one change rolled back automatically after a forced unhealthy deploy | OPEN | GAP-067 exit condition |
| Route-level error page for every console page, a loading state on `/users`, and a light / dark / device theme switch in the header (UX-17) | BUILT 2026-12-11, not run: no `npm ci` in the environment it was written in, so `tsc`, lint and Playwright were not run locally | `app/(console)/error.tsx` (a route-level `loading.tsx` was tried and removed: it delayed each page's first data fetch, so a sign-out in the live suite raced the page's own redirect to `/login`), `src/components/theme-toggle.tsx`, `src/lib/theme.ts`, the generated theme-choice block in `app/globals.css` (`design/tokens/build.mjs --check` clean); `tests/e2e/theme.spec.ts` |

Local checks: on 2026-11-21 (stage 1), `tsc --noEmit`, `npm run lint` and `npm run build` were clean
and Playwright gave 72 passed. On 2026-11-22 (stage 2), the same checks were clean and Playwright
gave 80 passed, 17 of them in `control-center.spec.ts`. With stage 3 the same checks were clean
and Playwright gave 87 passed, 24 of them in `control-center.spec.ts`. With stage 4 the same checks
were clean and Playwright gave 91 passed, 28 of them in `control-center.spec.ts`. With stage 5 the
same checks were clean and Playwright gave 95 passed, 32 of them in `control-center.spec.ts`.

## Summary

**Update 2026-12-24, Knowledge: topics and held-back articles (branch `claude/chat-sources-relevance`, draft PR; plan [`chat-sources-relevance_plan.md`](../plans/chat-sources-relevance_plan.md); checked by CI only, not deployed).** A Wikipedia source shows the topics it reads, and a Super Admin edits them. "Held back for adult content" lists the public articles hidden from every search; a Super Admin allows one, holds it again, or removes a stored one after typing the word. An Admin sees the list only.

**Update 2026-12-24, Chat models page (branch `claude/model-picker-1798113`, draft PR; plan [`chat-model-picker_plan.md`](../plans/chat-model-picker_plan.md); BUILT; typecheck, lint and build pass locally; its browser test `tests/e2e/chat-models.spec.ts` runs in CI, no browser was available locally).** AI, Chat models (`/ai/chat-models`, Super Admin): the price line, each model with "Shown" or the reason it is not, Hide and Show, and what picks have spent of each provider's cap today. The dialog names the models a new line would add or remove before it is saved.

**Update 2026-12-20, Plan limits page (branch `context-meter-daily-limits`, draft PR; plan [`context-meter-daily-limits_plan.md`](../plans/context-meter-daily-limits_plan.md); BUILT; typecheck, lint and build pass locally; the Playwright spec `plan-limits.spec.ts` was not run here (no browser download), not deployed).** People and billing > Plan limits (Super Admin): each plan's messages and tokens per day, the share one hour may use, and the month ceiling, with a preview, "Use catalogue" to go back. EN and AR.

**Update 2026-12-13 (launch-gap fixes for the console and the public site `aura_web`, branch
`claude/console-site-launch-gaps`; written for the docs PR that merges after it; evidence is in that
PR, nothing re-run for this note, not seen live).** DS-1 a darker brand gradient so white text
reaches at least 6.29:1, in the console and the site; ADM-2 sign-in returns to `?next=` with
open-redirect checks; ADM-1 the approval dialog names the item and takes an optional reason (note);
ADM-4 local dates with zone names, sale windows labelled with their zone; ADM-14 a console
not-found page; ADM-22 sign-in pending/error states and step-up callback states. Site: WEB-2 a plan
CTA button; WEB-3 the header wraps; WEB-6 the download button is honest off Windows and when there is
no build; WEB-7 a generic 404 and a plain app-missing page. **Still open:** WEB-4 (Arabic public
pages, out of scope).

The console is built: 10 pages (11 with the Customers page, merged with PR #246 on 2026-11-18; 27 `page.tsx` routes counting each Settings tab, the Customers sub-pages, `/login` and `/step-up/callback`, as of 2026-12-11), Google sign-in for Developer+ roles, and a same-origin proxy that
turns a cookie into a Bearer token against `/api/v3/admin/*`. It is wired into both compose files
and both nginx server blocks. None of it is proven:
- It is **not served anywhere reachable today**: `aureon-ai.tech/console/login` returns 404 on
  Railway, the VPS takes no deploys, and the dev domain no longer resolves. *Update
  2026-11-18:* the Railway `AURA-Admin` service serves it on its generated host
  (`aura-admin-production-03530311.up.railway.app/console/login` → 200), and it is moving to
  `console.aureon-ai.tech` (table above).
- Admin CI has **never run**.
- The Track AP Project Factory screens (AP9) are built (2026-12-21) but have not been opened against a live gateway or a real source.

## Capabilities

| Area / page | Status | Evidence |
| --- | --- | --- |
| Login (Google ID token → `POST /api/v3/auth/web/token`, Developer+, httpOnly SameSite=strict cookies) | TESTED (backend side only) | `app/api/auth/login/route.ts`; `tests/unit/test_web_token.py`, `test_console_operator_bootstrap.py` |
| `/api/v3/*` proxy and refresh rotation | BUILT; F-35 fix TESTED locally (2026-10-30), not CI-run | Single-flight refresh keyed by refresh token (`src/lib/refresh.ts`); `tests/e2e/refresh.spec.ts` against a mock gateway that enforces single-use refresh tokens fails without it (`[200, 401, 401]`); `tests/unit/refresh.spec.ts`. Dedupes within one server process only; the state lives on `globalThis` so the proxy and `middleware.ts` share it |
| Session gate (layout, plus nginx `auth_request` for Grafana) | BUILT; refresh-on-render TESTED locally (2026-10-30), not CI-run | `middleware.ts` (Node.js runtime) refreshes before a console page renders when the access cookie is missing or its JWT `exp` is within 30 s, through the same single-flight refresh as the proxy, sets the rotated cookies and forwards them to `app/(console)/layout.tsx` on the same request; a failed refresh clears both cookies and redirects to `/login`. `tests/e2e/session-gate.spec.ts` (4 tests: reload and sidebar navigation after expiry, an expired-`exp` cookie, an invalid refresh token, and a page render plus a proxied request sharing one refresh) — the first three fail without the middleware, the fourth fails if the refresh state is module-local. The sharing was also checked against `next build` + `next start`: 0 replays |
| Overview | BUILT; heading asserted in e2e | `tests/e2e/admin.spec.ts` |
| Settings (Super-Admin control center, ADR-037) | Stage 1 TESTED locally 2026-11-21, not CI-run, unmerged | See "Settings becomes the Super-Admin control center" above |
| Providers (breaker state, circuit reset) | BUILT; e2e spec, never run in CI | `providers/page.tsx` |
| Providers: ADR-030 ceiling, `third_party`, `may_train_on_prompts` | OPEN | `router.stats()` emits them, but `src/lib/types.ts` `ProviderRow` lacks the fields |
| Prompts (pin version) | BUILT; e2e spec | `prompts/page.tsx` |
| Approvals (any kind, including `blueprint_deployment`) | BUILT; e2e spec | `approvals/page.tsx`; `admin.py` |
| Customers (SaaS P1-F3: subscribed workspaces, plan, status, last payment; SuperAdmin-only "Extend grace" for Fawry subscriptions behind on payment) | BUILT; TESTED locally 2026-11-18 (lint, build, e2e 40 passed incl. 5 in `customers.spec.ts`), not CI-run, merged with PR #246 on 2026-11-18. Payment history per workspace and the held-payments queue (WP-11, FR-052) added on branch `Anas/billing-wp11-12-payments` | `customers/page.tsx`, `customers/payments/page.tsx`, `customers/held/page.tsx`; `aura_core/api/billing.py` `/admin/customers`, `/admin/customers/{id}/extend-grace`. Not proven against a real gateway: the mock enforces the same gates and refusals as `BillingService.extend_grace` |
| Customers: add customer and record an offline payment, Users directory, sign-in invitation (SaaS P1-G) | BUILT; TESTED locally 2026-12-04 (type check, lint, Playwright 140 passed on the mock gateway incl. 6 in `offline-payments.spec.ts`; 2026-12-05 "Void payment" added, suite 139 passed after rebasing on `main`, 7 in that spec), not CI-run, not deployed, not tried against a real gateway or real Google step-up | `record-payment-panel.tsx`, `invite-to-sign-in.tsx`, `customers/page.tsx`, `users/page.tsx` |
| Access (operators, roles, session revoke, GDPR forget, last-SuperAdmin guard) | BUILT; e2e spec; backend TESTED at `dc87beb` | `access/page.tsx`; `tests/unit/test_admin_platform.py`. #188 (`3e4e0f5`, `0e27c51`): grant/remove roles, shows who granted each, and assignments now take effect in role resolution — needs migration `0015`, which production lacks (CB-43); not CI-run (CB-44) |
| Knowledge, Models, Learning, Audit | BUILT; no spec | `knowledge/`, `models/`, `learning/`, `audit/` pages |
| One company in AURA: Companies, one company's page, Connect and New company | BUILT 2027-01-01; lint, `tsc`, `next build` and the unit specs pass locally; `tests/e2e/companies.spec.ts` written, not run locally (no browser there); not deployed | Branch `claude/one-company-console`, plan [`one-company_plan.md`](../plans/one-company_plan.md), [ADR-094](../architecture/094-one-company-two-lists-joined.md). Super Admin only. `/companies` (every team, and the systems with no company), `/companies/{id}` (system, plan and usage, people), `/companies/lists/{slug}` (a loose system's email list). Connecting, changing who may use a system and disconnecting show who keeps, loses and gains access first. Takes Project Factory's place in the sidebar; Sources, Blueprints and Drift inbox are its other tabs. Needs the server part (migration 0075). |
| A company's first tools: the steps from its first snapshot to live, and pages that name their system | BUILT 2027-01-02; lint, `tsc`, `next build` and the unit specs pass locally; browser specs in `tests/e2e/project-factory.spec.ts`, `companies.spec.ts` and `approvals.spec.ts` written, not run locally (no browser) | Console only, `claude/company-first-tools`, draft PR. Blueprints shows five steps with the next button while nothing is live, and finds running checks again; the system picker moved from the menu to above Sources, Blueprints and Drift inbox; Approvals name the system. Not tried against the live gateway. Plan: [`one-company_plan.md`](../plans/one-company_plan.md) |
| Asking from a company's own apps: today's questions, the address, *Make a key* (shown once) and *Stop*, on the company's page | BUILT 2027-01-02; lint, `tsc`, `next build` and the unit specs pass locally; browser spec in `tests/e2e/companies.spec.ts` written, not run locally (no browser) | `src/components/companies/ask-keys.tsx`, branch `claude/ask-from-company-apps`, draft PR, [ADR-097](../architecture/097-company-questions-from-its-own-apps.md). Shown only when a system is connected. Needs the server part of the same PR. |
| Blueprint companies: switcher in the shell, Companies and Members pages (the two pages were replaced on 2027-01-01, row above) | BUILT 2026-12-23; lint and `next build` pass locally; Admin CI (with Playwright, `tests/e2e/companies.spec.ts`) passed on #619; not deployed, not opened against a live gateway | Branch `claude/blueprint-companies` (joins #619), plan [`blueprint-companies_plan.md`](../plans/blueprint-companies_plan.md), [ADR-086](../architecture/086-blueprint-companies.md). Super Admin only. `/adaptation/companies` (create, turn off or on), `/adaptation/members` (add or remove an email). Every Project Factory screen now acts on the chosen company, so the console needs the company routes to be live. |
| Track AP Project Factory (connectors, twin, blueprint evaluate / approve / deploy / rollback, drift inbox) | BUILT; lint, `tsc` and `next build` pass locally 2026-12-21; e2e spec written (`tests/e2e/project-factory.spec.ts`), **not run** (no Playwright browser here); not CI-run, not deployed | Adaptation upgrade tier 3 (branch `claude/adaptation-upgrade`, plan [`adaptation-upgrade_plan.md`](../plans/adaptation-upgrade_plan.md)). Super Admin only: `/adaptation` (sources, overview, background jobs), `/adaptation/blueprints` (review with data read, hidden columns, checks, approve, deploy, go back), `/adaptation/drift`. |
| System care, Faults: plain names and meanings, a check's last run, and the harmless notes of the last look with their reasons (ADR-093, amended) | BUILT 2027-01-01; lint and type check pass locally; e2e specs written, not run locally; not seen on a screen | `care/faults/page.tsx`; `tests/e2e/care.spec.ts` |
| Service keys, scorecard, CAG pin | OPEN | Backend routes exist with no console caller |
| Egyptian Arabic, right to left (Arabic plan stage 3) | BUILT; TESTED locally 2026-11-17 (lint, tsc, build, e2e 32 passed), not CI-run (CB-44), branch `anas/kind-rubin-dpm0sq`, unmerged | `src/lib/i18n/{en,ar}.ts` (207 keys each), cookie `aura_console_lang` sets `<html lang dir>` on the server, EN / ع toggle in the header, logical CSS properties, Cairo via `next/font/local`; `tests/e2e/arabic.spec.ts`. Translations not yet reviewed by a native speaker |

## Deployment and verification

- **Production domain (Railway):** serves the backend only. `/console/login` returns 404 and
  `docs/deployment/` never mentions the console.
- **VPS (prod stack):** the `console` service is defined (`docker-compose.prod.yml`, Grafana embed
  on), but no deploy has reached the VPS in weeks, so what runs there is unknown. The last live
  test (2026-09-27, `AURA_REAL_PRODUCTION_TEST_REPORT.md` §28) found `/console` unreachable.
- **Dev stack:** `aura-dev-console` is defined (`docker-compose.dev.yml`). `dev.aureon-ai.tech` no
  longer resolves in DNS. The VPS Dev Ops workflow (`console_only` option) has never run.
- **Admin CI** (`admin-ci.yml`): has never run. **Rewired 2026-10-30 (F-37), not CI-run (CB-44).**
  - **Triggers:** `pull_request` and `push` to `main` on `aura_admin/**`, plus `workflow_dispatch`
    with an optional `base_url`. The dead `workflow_run`-of-VPS-Dev-Ops path (dev domain) is gone.
  - **Steps:** `npm ci`, `tsc --noEmit`, `npm run build`, `playwright install --with-deps
    chromium`, `npm run test:e2e` against the mock gateway the config starts itself.
  - **Lint:** deliberately not a step. There is no ESLint config, so `next lint` stops at its setup
    prompt; it gets wired in once a config is committed.
- **Playwright:** 4 e2e specs (`admin.spec.ts`, `superadmin.spec.ts`, `refresh.spec.ts`,
  `session-gate.spec.ts`) against `tests/e2e/mock-gateway.mjs`, plus `tests/unit/refresh.spec.ts`.
  They cover about 6 of 10 pages. Run locally on 2026-10-30 (`CI=1 npx playwright test`): 10
  passed, 0 failed. The `admin.spec.ts` heading locator now asks for `level: 1` (it matched both
  an `h1` and an `h2`). Ports are overridable (`MOCK_GATEWAY_PORT`, `PLAYWRIGHT_APP_PORT`) so two
  checkouts can run the suite on one host.

## Open issues (most severe first)

1. **Not served anywhere reachable.** Railway has no console, the VPS is unreachable for deploys,
   and the dev domain is gone. The owner should decide where the console lives now that the domain
   is on Railway.
2. **AP9 / GAP-058 / CB-39: no Project Factory UI.** This is the critical-path blocker for Track AP
   MVP-1; every adaptation route is reachable only through the raw API.
3. **GAP-007 / CB-30 / F-37: Admin CI has never run.** It now triggers on PRs and runs e2e against
   the mock gateway (2026-10-30), but no runner has executed it (CB-44). Locally the suite is green.
   Lint is still absent (no ESLint config).
4. **F-38 / SEC-08:** role grants from the email lists never check `email_verified`, and console
   login trusts those lists. This becomes Critical if Firebase email/password sign-in is enabled.
5. **Session refresh is tested only locally.** F-35 (the proxy) and the session gate's
   refresh-on-render (`middleware.ts`) both pass against the mock gateway, but neither has run in
   CI or against the real gateway. An access cookie that is present, not a JWT, and rejected by the
   gateway still goes to `/login` (the middleware leaves non-JWT tokens to the gateway).
6. **ADR-030 §8:** provider data ceiling and training consent are not displayed.
7. **Others.**
   - A postcss advisory whose fix needs Next 16.
   - SEC-14: the secret-scan test does not cover `aura_admin/`.
   - CLAUDE.md still calls the console "lightly used".
8. **WEB-4 (public site):** Arabic public pages, left out of the 2026-12-13 launch-gap work.

## Changed since 2026-10-01

- 2026-12-14, `claude/knowledge-force-all` (draft PR, not deployed): Knowledge screen's Sources card gains a Super Admin "Force all" button with a reason and typed confirmation (ADR-078 amendment).
- 2026-12-13, `claude/knowledge-licence-force-add` (draft PR, not deployed): Knowledge screen gains a force checkbox and reason on Register and Provenance, a "forced" licence badge and a "Forced by" line (ADR-078).
- `1732618` (2026-10-11): `npm audit fix`, Next 15.5.23 → 15.5.27. Self-approvals are now
  recorded in the audit log.
- `feb32d6` (2026-10-12): the Dockerfile installs with `npm ci` from the lockfile.
- 2026-12-13, `claude/console-site-launch-gaps`: DS-1, ADM-1/2/4/14/22, WEB-2/3/6/7 (see the
  2026-12-13 update in Summary).
- 2026-12-13, `claude/simpler-admin-web-layout`: the console sidebar is seven sections with tabs
  (Health, AI stack, Knowledge, People and billing, Approvals, History, Platform; Settings is now
  Platform, Audit and Settings > Changes are one History list), every old page address redirects
  (`aura_admin/src/lib/redirects.ts`), and every public site page shares one header. BUILT, not run
  (no lint, typecheck, build or e2e run on this branch yet). Plan and URL map:
  [`docs/plans/simpler-admin-web-layout_plan.md`](../plans/simpler-admin-web-layout_plan.md).

## Next steps

1. Decide where the console is served (Railway service, the VPS once deploys work, or both), and
   confirm `/console/login` returns 200 there.
2. **Finish Admin CI.** PR/push triggers and mock-gateway e2e are in (2026-10-30). Still to do:
   - fix the `admin.spec.ts` heading locator so the gate can go green;
   - add an ESLint config, then a lint step;
   - link one green run (GAP-007, the M0 exit).
3. Do the Firebase email/password check, then add the `email_verified` and `sign_in_provider`
   gate (F-38).
4. Build AP9 `/console/adaptation`:
   - connectors, twin, and blueprint evaluate / approve / deploy / rollback;
   - typed-confirm dialogs;
   - mock-gateway specs;
   - a live pilot report.
6. Show the ADR-030 provider fields. Write specs for the remaining pages (M14).

## Unverified

- Whether any console container is running on the VPS.
- Whether `npm run build` and the Playwright specs pass in CI (only run locally, 2026-10-30:
  build and `tsc --noEmit` clean; Playwright as above).
- Whether the rewired Admin CI behaves on a real runner as it does locally (CB-44: no runners).
- The Firebase sign-in providers (SEC-08).
