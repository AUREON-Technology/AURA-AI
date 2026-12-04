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

The built-in numbers are placeholders until prices are set (spec §8.1):

| Plan | Messages / month | Tokens / member / month | Engineer | Storage | Seats | Workspaces |
|---|---|---|---|---|---|---|
| free | 50 | 200,000 | no | 25 MiB | 1–3 | personal, team |
| pro | 1500 | 3,000,000 | yes | 1 GiB | 1 | personal |
| team | 1500 per seat, pooled | 3,000,000 each | yes | 5 GiB | 2–50 | team |

To change them, set `AURA_PLAN_CATALOGUE` on the Railway `AURA-AI` service to JSON of the same
shape and redeploy. It must define `free`. A malformed catalogue stops the service at start with a
`ConfigurationError` naming the problem. `tokens_per_user_per_month` is optional: a plan that
leaves it out, or sets 0, has no token limit (tokens are still counted and shown).

```json
{
  "free": {"messages_per_month": 50, "messages_pooled_per_seat": false, "engineer": false,
           "storage_bytes": 26214400, "min_seats": 1, "max_seats": 3, "workspace_kinds": ["personal", "team"],
           "tokens_per_user_per_month": 200000},
  "pro":  {"messages_per_month": 1500, "messages_pooled_per_seat": false, "engineer": true,
           "storage_bytes": 1073741824, "min_seats": 1, "max_seats": 1, "workspace_kinds": ["personal"],
           "tokens_per_user_per_month": 3000000},
  "team": {"messages_per_month": 1500, "messages_pooled_per_seat": true, "engineer": true,
           "storage_bytes": 5368709120, "min_seats": 2, "max_seats": 50, "workspace_kinds": ["team"],
           "tokens_per_user_per_month": 3000000}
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
  - One unit per chat turn on `/chat` or `/chat/stream`, counted per UTC calendar month.
  - A turn that fails, or a stream that ends without its `done` frame, is given back.
  - Live voice turns are not metered yet.
- **Tokens.**
  - What the model read and wrote for each turn (prompt + completion), per member per workspace
    per UTC calendar month. Never pooled: one member cannot spend a teammate's share.
  - A turn is refused once the member has reached the allowance; what a turn used is added when it
    finishes, so a member can go over by at most the turn that crossed the line. A delegated
    sub-turn counts against the same member. A turn refused on tokens uses no message.
  - Counted on every plan, limited or not. `GET /workspaces/<id>/plan` returns `tokens`: every
    member's line to owners and admins, only their own to anyone else. `GET /me/usage` returns
    `plan_tokens` for the personal workspace.
- **Engineer.** A turn with `agent: "engineer"` needs a plan that includes it.
- **Storage.**
  - The stored text of each knowledge document. Re-uploading identical content adds nothing.
    Deleting a document gives its bytes back.
  - Not monthly; the count only changes when documents are added or deleted.
- **Seats.** Members plus pending invites. Lowering seats below the current member count keeps
  everyone, but refuses new invites.
- **Unmetered.** Operators (platform role Developer or above) and service keys.

## What a refusal looks like

The status is HTTP **402**:

```json
{"error": "plan_limit", "message": "this workspace has used its messages for the month", "retryable": false,
 "details": {"limit": "messages", "plan": "free", "used": 50, "allowed": 50, "resets_at": "2026-12-01T00:00:00+00:00"}}
```

`limit` is one of `messages`, `tokens`, `engineer`, `storage` or `seats`. The app words each one: when it
resets, which plans include it, how to make room.
