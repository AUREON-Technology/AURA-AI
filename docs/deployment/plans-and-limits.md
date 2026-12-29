# Plans and limits (SaaS P1-C)

Every workspace has exactly one plan: Free, Pro or Team. The server enforces each plan's limits:
- chat messages per month;
- tokens per member per month;
- the Engineer agent;
- knowledge storage;
- team seats.

Plans follow the workspace, not the person. A Pro user inside someone's team gets that team's
limits there.

## Changing the numbers (no code change)

Every built-in plan includes the Engineer, so every customer can use the desktop IDE (owner
decision 2026-12-15, `docs/plans/desktop-ide-all-plans_plan.md`). If `AURA_PLAN_CATALOGUE` is set
on Railway, it replaces these numbers: set `"engineer": true` on every plan there too, or that
plan's customers are still refused at desktop sign-in.

The built-in numbers (owner decision 2026-12-28, [plan](../plans/recommended-plan-defaults_plan.md)):

| Plan | Messages: day / hour / month | Tokens per member: day / month | Engineer | Storage | Seats | Workspaces |
|---|---|---|---|---|---|---|
| free | 25 / no limit / 500 | 100,000 / 1,500,000 | yes | 25 MiB | 1-3 | personal, team |
| pro | 150 / 60 / 3,000 | 500,000 / 7,000,000 | yes | 1 GiB | 1 | personal |
| team | 150 / 60 per member, 3,000 a seat pooled | 500,000 / 7,000,000 | yes | 5 GiB | 2-50 | team |

The console (People, Plan limits) changes a plan's messages and tokens at once, with no deploy, and its figures win over
the built-in ones. **Use catalogue** there goes back to this table. The environment setting below is for the rest.

To change them, set `AURA_PLAN_CATALOGUE` on the Railway `AURA-AI` service to JSON of the same
shape and redeploy. It must define `free`. A malformed catalogue stops the service at start with a
`ConfigurationError` naming the problem. `tokens_per_user_per_month` is optional: a plan that
leaves it out, or sets 0, has no token limit (tokens are still counted and shown).

```json
{
  "free": {"messages_per_month": 500, "messages_per_day": 25, "messages_pooled_per_seat": false, "engineer": true,
           "storage_bytes": 26214400, "min_seats": 1, "max_seats": 3, "workspace_kinds": ["personal", "team"],
           "tokens_per_user_per_day": 100000, "tokens_per_user_per_month": 1500000},
  "pro":  {"messages_per_month": 3000, "messages_per_day": 150, "hour_share_percent": 40, "messages_pooled_per_seat": false, "engineer": true,
           "storage_bytes": 1073741824, "min_seats": 1, "max_seats": 1, "workspace_kinds": ["personal"],
           "tokens_per_user_per_day": 500000, "tokens_per_user_per_month": 7000000},
  "team": {"messages_per_month": 3000, "messages_per_day": 150, "hour_share_percent": 40, "messages_pooled_per_seat": true, "engineer": true,
           "storage_bytes": 5368709120, "min_seats": 2, "max_seats": 50, "workspace_kinds": ["team"],
           "tokens_per_user_per_day": 500000, "tokens_per_user_per_month": 7000000}
}
```

## The console's Users page (SuperAdmin)

Find a person by the email they sign in with, then, on one page:

- **Role.** User, Developer, Admin or SuperAdmin (the same route as the Access page; a role an env
  list grants is a floor the page cannot lower).
- **Monthly token limit.** Their own limit, in every workspace they work in, replacing each plan's
  per-member allowance. 0 means no limit; "Use the plan's limit" removes it. Takes effect on their
  next turn, audited as `plan.token_limit`, stored in `aura_user_token_limits` (Alembic 0043).
- **Plan.** Each of their workspaces with its plan, seats and their tokens this month; "Change plan"
  sets the plan and seats by hand (the route below), offering only plans that fit the workspace.

Behind it: `GET /api/v3/admin/users/lookup?email=`, `GET /api/v3/admin/users/<subject>/plans`,
`PUT /api/v3/admin/users/<subject>/token-limit` (`{"tokens_per_month": n | null}`), all SuperAdmin.

## Giving a customer a plan by hand (until billing, Plan D)

```bash
curl -X PUT https://api.aureon-ai.tech/api/v3/admin/workspaces/<workspace_id>/plan \
  -H "Authorization: Bearer <a SuperAdmin access token>" -H "Content-Type: application/json" \
  -d '{"plan": "team", "seats": 5}'
```

- The call needs a SuperAdmin and is audited (`plan.set`).
- It refuses a plan that doesn't fit the workspace (Pro on a team, Team on a personal workspace),
  and seats outside the plan's range.
- It takes effect on the workspace's next request.
- Members can see their plan and usage at `GET /api/v3/workspaces/<id>/plan`.

## What counts

- **Messages.**
  - One unit per chat turn on `/chat` or `/chat/stream`, counted per clock hour, day and calendar month, all
    in the zone of `AURA_LIMITS_DAY_TZ` (UTC when unset).
  - On a Team the month is one pool of seats x messages; each member has their own hour and day.
  - On Free a person has one allowance: what they send in a Free team comes off their own, not the team owner's.
  - A turn that fails, or a stream that ends without its `done` frame, is given back.
  - Live voice turns are not metered yet.
- **Tokens.**
  - What the model read and wrote for each turn (prompt + completion), per member per workspace
    in the same hour, day and month. Never pooled: one member cannot spend a teammate's share.
  - A turn is refused once the member has reached the allowance; what a turn used is added when it
    finishes, so a member can go over by at most the turn that crossed the line. A delegated
    sub-turn counts against the same member. A turn refused on tokens uses no message.
  - **The token limit is soft** (owner decision D-BILL-8): a turn that starts under it finishes, so
    several turns started together can each finish above it. The message limit is exact.
  - **Replanning** (`/chat/plan-feedback`) counts its tokens and is refused like a turn, but takes no
    message: it continues one request (D-BILL-7).
  - Counted on every plan, limited or not. `GET /workspaces/<id>/plan` returns `tokens`: every
    member's line to owners and admins, only their own to anyone else. `GET /me/usage` returns
    `plan_tokens` for the personal workspace.
- **Coding tokens.** Off until a plan has a figure (console, People, Plan limits, or
  `coding_tokens_per_user_per_month` in the catalogue): coding then uses only these and never the chat tokens. Empty:
  coding uses the chat tokens. When they are used up, coding waits for the next month and chat goes on. One coding task
  takes about 25,000 tokens (an estimate), so 500,000 is about 20 tasks.
- **Engineer.** A turn with `agent: "engineer"` needs a plan that includes it.
- **Storage.**
  - The stored text of each knowledge document. Re-uploading identical content adds nothing.
    Deleting a document gives its bytes back.
  - Not monthly; the count only changes when documents are added or deleted.
- **Seats.** Members plus pending invites. Lowering seats below the current member count keeps
  everyone, but refuses new invites, and the workspace becomes read-only (below).
- **Unmetered.** Operators (platform role Developer or above) and service keys.

## Read-only: over the plan's seats

Owner decision D-BILL-5. A workspace whose **members** exceed its seat limit is read-only. Typically a Team plan
lapsed to Free; nothing is deleted.

- **Still allowed for everyone:** reading conversations, documents and history.
- **Refused for everyone, the Owner included:** chat and agent turns, replanning, uploads, and
  pairing the desktop Engineer.
- **Always allowed for the Owner:** paying or renewing, removing members, revoking invites and
  deleting documents.

The state is not stored. It is worked out from the member count on every request. `GET /workspaces/<id>/plan` returns
`over_limits`: `{}` within the limits, otherwise the seats used and allowed, so the app can show the Owner's next step.

## Uploads paused: over the plan's storage

Since 2026-12-28 (it replaces D-BILL-6, which made the workspace read-only). A workspace that stores more than its plan
allows keeps chatting; only new uploads are refused, until the Owner deletes documents or changes the plan.
`GET /workspaces/<id>/plan` and `GET /me/usage` return the excess as `uploads_paused`, or `null`.

## What a refusal looks like

The status is HTTP **402**:

```json
{"error": "plan_limit", "message": "this workspace has used its messages for the month", "retryable": false,
 "details": {"limit": "messages", "plan": "free", "used": 50, "allowed": 50, "resets_at": "2026-12-01T00:00:00+00:00"}}
```

`limit` is one of `messages`, `tokens`, `engineer`, `storage`, `seats`, `over_seats` or
`over_storage`. The app words each one: when it resets, which plans include it, and how to make room.

For the last two `used` and `allowed` are members or bytes: `over_seats` is the read-only state, `over_storage` a refused
upload. `window` names the hour, day or month; `scope: "coding"` marks the coding tokens; `upgrade` says what a day of the
next plan gives.

## The warning before a limit

When an answer brings a person to 80% or more of an hour, a day or a month, `/chat` and the stream's `done` frame carry
`plan_notice` with what is left and when it refills. The app shows it once for each refill.
