# Desktop Engineer for customers: setup (SaaS P1-E)

With this switched on, every customer, on any plan (Free, Pro or Team), can run the Engineer agent
on their own computer: sign in to the desktop app, pair `aura_hostd`, and ask the Engineer to work
in folders they granted it (owner decision 2026-12-15: every built-in plan includes the Engineer,
`docs/plans/desktop-ide-all-plans_plan.md`). A plan that `AURA_PLAN_CATALOGUE` sets to
`"engineer": false`, and a workspace that is read-only because it is over its seats,
are still refused. The design and threat model are in ADR-011, section
"Customers".

## Before turning it on

Startup refuses `AURA_ENGINEER_FOR_CUSTOMERS=true` together with any of these:

| Setting | Must be | Why |
|---|---|---|
| `AURA_SANDBOX_CUSTOMERS_ENABLED` or `AURA_SANDBOX_TEST_ACCOUNTS` without `AURA_GITHUB_OAUTH_ENABLED` | not set | A customer's cloud session uses their own GitHub (ADR-072). `AURA_SANDBOX_ENABLED` itself is **no longer refused** here: whether a customer may use the server sandbox is decided on every request (below). |
| `AURA_GITHUB_ENABLED` without `AURA_GITHUB_OAUTH_ENABLED` | not set | One shared operator token would be every customer's. With OAuth, each person connects their own GitHub. |
| `AURA_MCP_ENABLED` | `false` | MCP servers are the operator's. |
| `AURA_TOOLS_REQUIRE_CONFIRMATION` | `true` (default) | Per-call confirmation stays mandatory. |
| `AURA_ENGINEER_AGENT_ROLES` | must not contain `User` | That grant would give every account the Engineer, plan or not. |
| `AURA_OPS_LOKI_URL`, `AURA_OPS_PROMETHEUS_URL`, `AURA_OPS_TEMPO_URL`, `AURA_OPS_RAILWAY_*` | not set | They register `query_telemetry`, which reads the operator's logs and metrics with the operator's token. Those hold every other customer's data. Since TL-001 these tools need the separate `ops_read` capability (`AURA_OPS_READ_ROLES`, default SuperAdmin and Developer, never the Engineer's roles), so a customer is no longer offered them on any persona. The refusal stays as a second lock: a build that serves customers should not hold the operator's telemetry at all. |
| `AURA_OPEN_EXEC_TOOLS_ENABLED` | `false` (default) | `generate_and_run_tests` runs code in a child of the gateway process, as the gateway's user, with its environment in reach. |
| `AURA_TOOLS_FILES_ROOT` | not set (default) | `list_files`, `read_file` and the workspace readers would show every customer the one operator directory. |

The first five are met by the Railway target unless one was changed by hand. **Check the last
three on the Railway service before turning the switch on, and before deploying a build that
contains these refusals**: if the switch is already on and any of them is set, the gateway will
refuse to start. (`AURA_OPS_PLATFORM_ORIGINS`, which only probes the platform's public
`/health/*` endpoints, is not affected.) The operator's own telemetry and exec tools belong on a
deployment that does not serve customers' Engineers.

## Turn it on

1. Set `AURA_ENGINEER_FOR_CUSTOMERS=true` on the Railway service `AURA-AI` and redeploy.
2. Check that a Free and a Pro test account can each:
   - sign in to the desktop app;
   - pair `aura_hostd` (`aura_hostd pair`, then approve the code in the app);
   - run an Engineer turn that lists a granted folder.
3. Only if `AURA_PLAN_CATALOGUE` turns the Engineer off for a plan: check that an account on
   that plan gets "The desktop Engineer needs a Pro or Team plan" at desktop sign-in and when
   approving a pairing code.

## What customers get, and what limits them

- Their desktop session is always a plain `User` session. It can never open the console.
- **Rate limits:**
  - 10 desktop sign-ins and 10 pairing starts a minute per address;
  - 5 wrong pairing codes an hour per person;
  - at most 10 paired desktops per person (revoke one in Settings to add more);
  - the 10 newest app sign-ins per person (older ones are signed out).

  These limits are per worker process.
- **Downgrade.** Within about 15 minutes the desktop session stops refreshing, and within about a
  minute the paired daemon disconnects. The Engineer is also gone from every new turn. Paired
  devices stay listed, and upgrading again works without re-pairing.

## Desktop sign-in with Apple or email (WP12)

The desktop app has two ways to sign in:
- **Google**, through the app's own loopback flow. This works as before.
- **Continue in your browser**, which offers Google, Apple and email through the web app's
  Firebase sign-in. The design is in ADR-011's 2026-11-18 amendment.

The second needs:

| What | Where | Why |
|---|---|---|
| The web app served at `APP_BASE_URL` | hosting, for example `https://app.aureon-ai.tech` | The browser opens `{APP_BASE_URL}/desktop-sign-in`, and the web build must serve `index.html` for that path, as it does for `/invite`. |
| `--dart-define=APP_BASE_URL=…` in the **desktop** builds | `desktop-package.yml`, or a local build | The desktop app shows the button only when it knows where the web app is. |
| Firebase sign-in providers on, and the web app's domain in Firebase's authorized domains | Firebase console | The same setup as customer web sign-in (`docs/deployment/customer-sign-in.md`). |
| `AURA_REDIS_URL` | Railway | The one-time code may be issued by one worker and redeemed by another. Without Redis it lives in one worker's memory, and a sign-in that lands on another worker fails with "Sign-in code is invalid, expired, or already used". |

An operator still needs a **Google** identity to be recognised as an operator. An operator's
address used with Apple or email/password signs in as a customer, or is refused (SEC-08).

## Not covered

- Server-side Engineer workspaces for customers are **built, off by default, not proven** (ADR-072,
  WP-04). With `AURA_SANDBOX_ENABLED=true` they still stay closed to customers until
  `AURA_SANDBOX_CUSTOMERS_ENABLED=true`, which is the owner's separate decision after staff
  verification, except the accounts named in `AURA_SANDBOX_TEST_ACCOUNTS` (default: nobody), which skip
  that flag and nothing else. Staff (Engineer by role) are never governed by that flag. Each request then needs:
  the Engineer by plan, the flag, a plan with cloud sessions (Pro, Team), the person's **own** GitHub, cloud consent, hours left and
  capacity, and each refusal has its own code (`engineer_not_entitled`, `cloud_unavailable`, `cloud_not_in_plan`,
  `github_not_connected`, `cloud_consent_required`, `sandbox_hours_exhausted`, `sandbox_capacity`).
  Consent, hours and capacity come from the Railway limits package (WP-05); until it plugs in,
  the gate answers `cloud_unavailable` to a customer rather than guess. `GET /agents` carries an
  `execution` block so the app offers only what the server will accept.
