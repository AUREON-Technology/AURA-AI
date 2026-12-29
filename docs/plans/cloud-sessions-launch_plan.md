# Plan: cloud sessions, the parts missing before launch

**Status 2026-12-29:** merged, and the Railway settings below are on since 2026-12-29 00:01 UTC. No session has been
opened yet: every website sign-in is a customer's, and customers stay out. The test accounts list (below) is what lets
the owner run the live test. Design: [ADR-072](../architecture/072-cloud-sessions.md) and its amendment of this date.

## Why

A check on 2026-12-28 found that nobody can use cloud sessions: the server has no address or token for the sandbox
broker, the session switches are off, the notice was a placeholder nobody may agree to, the app had no way to approve a
held action, and nothing scheduled the clean-up. This change builds the parts that need code.

## User decisions (do not re-ask)

- 2026-12-28: build this as a draft pull request ("Build draft PR").
- 2026-12-28, picks put to the owner with the plan and not changed: cloud sessions are for **Pro and Team only** (Free
  keeps the Engineer on the person's own computer); the platform starts at **30 hours a month and 2 at once**.
- The notice wording is a draft the owner reviews in the pull request. **Merging it approves it.**
- 2026-12-29: turn the settings on for staff ("Turn on for staff"), then build a list of test accounts as a draft pull
  request ("Build draft PR"), because the website never gives anyone a staff role.
- Still the owner's, each on its own yes: the merge, the Railway settings, a paid live test, opening it to customers.

## Server

- `PlanLimits.cloud_sessions`: false for Free, true for Pro and Team. An `AURA_PLAN_CATALOGUE` that does not name it gives
  it to nobody.
- New refusal `cloud_not_in_plan` (403), after `cloud_unavailable` and before GitHub and the notice. The gate and the
  workspace manager ask the same question (`Container._sandbox_scope`), so they cannot disagree. It looks at **any**
  workspace of the person's, as desktop sign-in does: someone in a Team uses the Team's hours whichever workspace is open.
- The notice has a version, `2026-12-28`, and is no longer a placeholder.
- `scripts/cloud_sandbox_janitor.py` also runs the 30-day deletion, so one scheduled job keeps both promises of the
  notice. The deletion runs even when the sandbox is off.
- Denying a held call moves the session off "needs your approval".
- The one-line description of a several-line command says how many lines follow.

## App

- The notice in English and Arabic; a row in Settings (Code) that withdraws it, shown only to someone who agreed.
- The approval card on a cloud session's page: what would run, that it runs on AURA's server, when it expires, Approve and
  Deny. Approve is offered only when the page can say what would run.
- "Delete session" in the session's menu, because the notice says the person can.
- Free sees "Cloud sessions come with Pro and Team".

## Test accounts (2026-12-29)

A website sign-in is always the `User` role, on purpose: it has no device check, so an operator's role never comes with it
(`services/rbac.py`). That stays. So "test it as staff" cannot work on the website, and the switch that keeps customers out
kept the owner out too.

- `AURA_SANDBOX_TEST_ACCOUNTS`: account ids, separated by commas. Empty (the default) is nobody.
- An account on the list skips **one** refusal, "customers are off". It stays a customer: it still needs the Engineer, a
  Pro or Team plan, its own GitHub, the notice, hours and room, sees only its own sessions, and gets no role.
- One check in `CloudGate.evaluate`, so the cloud routes, the workspace routes, the Engineer's tools and code-made files
  (when that setting is on) all follow it.
- Ids and not emails: an id cannot change hands or be claimed by a new sign-up, and no address sits in a setting. Startup
  refuses an entry that is not an id (an email, `*`, quotes) and does not repeat it; Railway then keeps the running version.
- Startup also refuses the list without `AURA_GITHUB_OAUTH_ENABLED`, as for customers.
- To take an account out, remove its id: new sessions stop at the restart. What it already owns can still be read, stopped
  and deleted, as after a downgrade.

**To name an account:** in the console open People and billing, People. Find the person by email and press Open: the id is beside
their email, and their workspaces' plans are listed under it (Change plan sets Pro or Team). Put the ids in
`AURA_SANDBOX_TEST_ACCOUNTS` on AURA-AI, which restarts it once.

## Contract (additive)

- `GET /agents` `execution.reason` and every cloud refusal may be `cloud_not_in_plan`. An older app shows its general
  "not available right now".
- An older app carries notice version `placeholder-0`, so it asks for an update instead of offering Agree.
- No new route, no migration.

## Rollout (Railway settings, after the merge)

1. AURA-AI: `AURA_SANDBOX_ENABLED=true`, `AURA_SANDBOX_PROVIDER=railway`,
   `AURA_SANDBOX_BROKER_URL=http://aura-sandbox-broker.railway.internal:8080`, `AURA_SANDBOX_BROKER_TOKEN` by reference to the
   broker's own variable, `AURA_CLOUD_SESSIONS_ENABLED=true`, `AURA_SERVER_RUN_TURNS_ENABLED=true`,
   `AURA_APPROVAL_HOLD_ENABLED=true`, `AURA_SANDBOX_PLATFORM_MONTHLY_HOURS=30`, `AURA_SANDBOX_PLATFORM_MAX_RUNNING=2`,
   `AURA_CLOUD_RETENTION_ENABLED=true`, `AURA_CLOUD_RETENTION_DRY_RUN=false`. If `AURA_PLAN_CATALOGUE` is set there, add
   `"cloud_sessions": true` to its paid plans.
2. A cron service with the same variables, every 5 minutes: `python scripts/cloud_sandbox_janitor.py`.
3. Broker: watch paths (it restarts on every merge today) and the `/health` check.
4. Name the owner's account in `AURA_SANDBOX_TEST_ACCOUNTS` (above), then a paid live test with it (under $1). Customers stay
   out until `AURA_SANDBOX_CUSTOMERS_ENABLED=true`.

**The clean-up job and the two retention settings must be on before anyone is asked to agree to the notice**: it promises
them.

## Faults found in the first live session (Dec 29, 2026)

- **The copy said "interrupted when the server restarted", and nothing had restarted.** AURA-AI runs two worker processes and
  each knew only its own copies, so a progress check that reached the other one ended a healthy copy, and Retry started a second
  one that collided with it. The session record is now what the workers share: the one running a copy writes it at least every
  10 seconds, it reads as interrupted only after 60 seconds of silence, and every write is a compare-and-set
  (`CloudSessionStore.update(if_updated_at=...)`), so two starts give one copy. After a real restart the page therefore shows
  "Copying" for up to a minute before it says the copy was interrupted.
- **The website said the server can't run turns in the background, while it was running one.** A browser hides response headers
  the server doesn't list. `X-Run-Id` is now in `expose_headers` (`aura_service.py`).
- **A turn wasn't told its session's repository.** Its tools opened the last workspace the person had used, or an empty one. The
  server now reads the repository from the caller's own session (`v3.py`, `session_repo`) and the workspace tools use it when a
  call names none.

No setting, migration or app change: the fixes work on the website as soon as the server is live.

## Fault found in the second live session (Dec 29, 2026)

The copy, the messages, plan approval and saving held. Then one command read several documents, one of which names the
turn markers of a chat model in a table. The output guard withheld the whole result, which ends a run by rule, and the page
said "Finished" with a failed step.

- The output guard now leaves out only the lines that read like instructions, for the workspace's own text
  (ADR-006 amendment 2). A lone marker is shown in other brackets and stops nothing.
- A turn that gives its plan up reads **Stopped early** in the session and in the list, with how many steps weren't done and
  why, and **Carry on without it** where a result was left out. The stored status stays `done` (no migration), with
  `stopped_early` beside it, so older apps read what they always did.

The phone alert for such a turn still says that the session has finished. Phones and Windows need a new app build.

## Faults found in the third live session (Dec 29, 2026)

The commands, the messages and saving held, and every sandbox closed. The page then called unfinished answers finished.

- **The allowance ran out.** With no model left to plan, a backup model answered as if it had read the repository. A coding
  turn that can't be planned because the person's daily allowance is used up now runs no step and asks no model. It is
  refused with `user_quota_exhausted`, as when no model is left at all, and the session shows it as **Stopped early** with
  the time the allowance resets (`stopped_early: allowance`).
- **Answers stopped mid-sentence.** Coding answers get 4,096 tokens instead of 1,024, and a cut answer is carried on, two
  times at most. If that is not enough, the turn reads **Stopped early** with **Carry on** (`stopped_early: cut`).
- **Tables lost code.** A `|` inside code no longer ends a cell; `<br>` breaks the line; a code block inside a cell is shown
  as one. The Engineer is also told to keep code out of tables.
- **Steps.** A check that had nothing to do is not counted, and the steps card keeps its distance from the text.
- **Markers.** The person sees `<|name|>` as it is in the file; the model and the history keep the other brackets.

Not covered: a finished message that read "working" for a minute, whose cause is not known, and a step refused after its
approval because its time limit was over the sandbox's.

## Manual test (after the settings)

The website works now. Phones and Windows need a new app build.

0. Sign in with a test account on Pro or Team. In a new session, if Cloud says to connect GitHub, press **Connect GitHub**, then
   **Check again**.
1. New session, Cloud: the notice opens with six points. Not now closes it and nothing is recorded.
2. Open it again in Arabic: the text reads right to left and says the same.
3. I agree, pick a small repository, ask for a one-line change: the copy runs, then the steps, then the answer.
4. Ask it to push: the page shows "Needs your approval" with what it would push and where it runs.
5. Lock the phone, open the session again: the same card is there. Deny: "You said no. Nothing was run."
6. Ask again and Approve: the push runs once and the page follows it. On GitHub there is one new branch.
7. Approve on a second phone while the first shows the card, then press Deny on the first: it says it was approved elsewhere.
8. Settings, Code, withdraw: the row goes, and a new cloud session asks for the notice again.
9. Delete the session from its menu: it leaves the list. The repository on GitHub is untouched.
10. On a test account with a Free plan: Cloud says "Cloud sessions come with Pro and Team".
11. On an account that is not on the list: Cloud says "Cloud sessions are switched off on this server right now".

## Out of scope

The settings themselves, the live test, opening to customers, a push notification that opens the card, and following a turn
that was already running when the page opened.
