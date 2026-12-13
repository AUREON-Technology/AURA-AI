# Plan: close the production gaps that code can close (2026-12-13)

Base: main @ 22c8e8b. Source: read-only audit of server, phone/web app, desktop IDE, operator console,
public site, CI and the nightly Assurance run (task notes in the project folder). Draft PRs only; the owner merges.

## Goal
Fix every launch gap that is pure engineering, so what is left for launch is owner actions
(accounts, keys, Railway services, money and legal decisions), listed at the end.

## Decisions
User decisions (2026-12-13, owner said "Build it" to all three picks; do not re-ask):
- Tasks: follow the recorded owner decision F-8 (2026-12-10, Tasks back this release) by giving the
  existing Tasks screen a route and menu entry, so tasks Copilot saves are visible.
- Legal links: default the app's terms/privacy/refund links to the live policy page
  https://web.aureon-ai.tech/us (#terms, #privacy, #refund) and show them in Settings too.
- Replies: add an output guard that makes active HTML (`<script>`, `on*=` handlers, `javascript:` links)
  inert outside code blocks, and widen the jailbreak patterns (still flag only, no new blocking).

## PR 1 - Server: privacy and security (aura_backend)
- Account erasure also deletes the person's skills, skill proposals (0055) and tool usage (0056); add steps,
  update the NOT_ERASED disclosure, tests.
- CSP on the GitHub callback pages; Cross-Origin-Resource-Policy: same-site in default headers and the nginx template.
- /health/ready: run the background and replica checks in parallel instead of one after the other.
- Retrieval: English light stemming + question-word stopwords in the heuristic reranker so the correct passage
  clears the 0.35 gate (ai-golden rag-meals, recall@5). Regression test + calibration tests.
- Output guard for active HTML in replies; wider jailbreak patterns (if decided).

## PR 2 - Assurance harness (qa/, workflows)
- k6 runs as the runner's own user so result.json can be rewritten (4 false k6 errors).
- Pinned setup-uv for logic-audit-self; QA stack gets dummy GitHub OAuth config so ZAP tests real 400 paths;
  memory cap on the Schemathesis container.
- The four never-run suites (mobile, desktop journeys, staging, VPS workspaces) still block: needs owner infra.

## PR 3 - Phone and web app (aura_client)
- Tasks route + menu entry; command palette and first-run suggestion stop pointing at removed /life pages.
- Legal links in Settings and passed in every build (release-apk.yml, web-app-main-channel.yml, desktop).
- Firebase start-up failure shown instead of a silent app with no sign-in; Android release build fails when
  signing secrets are missing instead of using the debug key.
- Sign-in form keeps what was typed after an error; empty password says "required" (MOB-4).
- Onboarding copy matches Home, Chats, Code, Settings and says "this device" on web (MOB-6).
- "Connected desktops" title; "Ask Aura" pill on the file view (redesign leftovers).
- Small fixes: Add-memory tooltip (MOB-3), plain error text for voice and automations (MOB-8/9), hint-text
  contrast (MOB-11), Goals/Projects app bar (MOB-12), Usage page themed with retry (MOB-7).
- Account deletion also deletes the Firebase sign-in record; Apple token revoke where Apple sign-in is used.

## PR 4 - Desktop IDE (aura_client/lib/desktop)
- Monospace font instead of 'Courier' (22 uses); unsent prompt kept when the panel closes; bottom panel
  clamped; Ctrl+P works by keyboard; IDE chat uses the full approval card; clearer Remote Control errors and
  a confirm before Unlink.

## PR 5 - Operator console and public site (aura_admin, aura_web)
- Button contrast (white on #6366F1 fails AA) in console and site; return to the page you were on after
  sign-in (ADM-2); approve/reject dialog names the item and takes a reason (ADM-1); local dates (ADM-4);
  not-found page; sign-in pending/error states; plans CTA button; header pills wrap on phones; download
  button off on non-Windows.

## PR 6 - Docs
- Status docs and CLAUDE.md: CI runs again, web app is live, push on Android, what is left for launch.

## Verification
flutter analyze + flutter test (client), dart test (hostd if touched), pytest full + legacy unittest +
tests/architecture (server), npm run lint/build + e2e (console), qa/tests (harness). Then one combined
branch with all PRs, the same suites on it, and CI on every draft.

## Delivered (2026-12-13)
Five code PRs, then this docs PR (`claude/production-gaps`) merges last.
- `claude/server-launch-gaps` (PR 1): erasure also deletes skills, skill proposals and tool-usage counts;
  strict CSP on the GitHub callback pages; `Cross-Origin-Resource-Policy: same-site` on the header floor and
  nginx templates; concurrent background/replica reads in /health/ready; reranker stemming and question-word
  stopwords (rag-meals passes the 0.35 gate; docs MRR 0.50 to 0.59); more role-play jailbreak phrasings,
  flag only (recall 0.60 to 0.73, precision 1.0); new `ActiveContentGuard` output guard (streaming cleaned via
  the `output_guard_redaction` revision frame).
- `claude/assurance-harness-fixes` (PR 2): k6 runs as the invoking user; setup-uv for logic-audit-self in
  nightly and release; dummy GitHub OAuth settings on the QA gateway-open stack; optional per-suite memory cap,
  api-conformance at 6g.
- `claude/app-launch-gaps` (PR 3): Tasks routed (F-8) with menu, rail, Settings row and palette; calendar
  palette results removed; legal links to https://web.aureon-ai.tech/us and a Legal section in Settings;
  Firebase start-up failure on login; Android release fails without signing secrets
  (`AURA_REQUIRE_RELEASE_SIGNING`, AAB step only); Firebase user deleted and Apple tokens revoked after account
  deletion; MOB-3/4/6/7/8/9/11/12; Ask Aura pill on the Engineer file view; "Connected desktops" title.
- `claude/ide-launch-gaps` (PR 4): IDE-3, IDE-4, IDE-6, IDE-7, IDE-8, IDE-15.
- `claude/console-site-launch-gaps` (PR 5): DS-1, ADM-1, ADM-2, ADM-4, ADM-14, ADM-22, WEB-2, WEB-3, WEB-6, WEB-7.

Still open after these: the four never-run required Assurance suites (mobile-journeys, desktop-journeys,
deployment-staging, engineer-workspaces-vps); ai-golden recall@5 and rag-leave beyond the reranker change;
the out-of-scope items below.

### Not verified here
- This docs branch re-ran no suite; each fix's evidence is in its own PR.
- The status files describe the five PRs as merged; until they are, they describe branches, not `main`.
- Nothing was deployed or seen live, on a device, on Windows or in CI from this branch.
- api-conformance may still error under the 6g cap if Schemathesis needs more memory.

## Owner actions that code cannot close (not in these PRs)
Sensitive-content model provider live (hfspace 503); Railway worker/cron services (outbox, retention purge,
billing cycle); database backups + restore drill; metrics token, Grafana scrape, alert contact; rotate the
exposed prod Postgres password and old Google OAuth secret; billing prices/VAT/provider test purchases;
email provider; FCM credentials; iOS Firebase file, Google ids, Apple sign-in, Apple team; Android upload key
+ Play SHA-1; desktop signing certificate + update key; device test runs; branch protection on test jobs;
a staging target for the release gate; lawyer review of the policy page; Grafana readiness timeout 10s.

## Out of scope
Arabic public pages (WEB-4), macOS desktop build, Linux packages, Engineer for customers (consent text is the
owner's), keyboard tree model for the IDE explorer (IDE-5), terminal screen-reader output (IDE-12).
