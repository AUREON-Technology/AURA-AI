# Plan: plan limits people can live with

**Status 2026-12-28:** built and tested locally (torch not installed), not run on a device, not deployed. Migration
`0072`. Builds on [`context-meter-daily-limits_plan.md`](context-meter-daily-limits_plan.md). No built-in number changes.

## Why

On 2026-12-28 AURA's limits were compared with nine other AI apps and its plan rules run through 63 cases. The rules
that got in people's way, whatever the numbers are:

- One Team member could use the whole team's day; the others were refused until midnight.
- Every Free team brought a fresh allowance, so three teams meant four times the messages.
- With the day set to Cairo, the month still turned at midnight UTC, two or three hours apart.
- A workspace over its storage could not chat at all.
- Coding used the chat tokens, so a few coding tasks could end the month's chat.
- Nothing told a person that an allowance was running out, and the refusal card did not say the count.

## User decisions (do not re-ask)

- 2026-12-28: build the code parts as a draft pull request, with the project's packages installed to test ("Build draft PR").
- 2026-12-28, put to the owner with that plan and not changed: a Team member has their own day and hour, the month stays
  one pool; Free teams share the person's one Free allowance; the month turns in the same zone as the day; coding can have
  its own monthly tokens; a warning at 80%.
- 2026-12-28: a workspace over its **storage** keeps chatting and only uploads stop. **This replaces D-BILL-6** (2026-12-11:
  storage over the limit makes the whole workspace read-only). Merging confirms it. Seats over the limit (D-BILL-5) still
  make the workspace read-only.
- Still the owner's, each on its own yes: the merge, the numbers in the console, `AURA_LIMITS_DAY_TZ`, the AI provider's
  paid tier.

## Server

- `PlanService._account` says whose counters a person's use comes out of. A Free team: the person's personal workspace when
  it is on Free too, else one `free_teams:` count kept there. A Team: the workspace, with the hour and the day counted per
  member (`messages:<user>`). A guest therefore never spends the owner's messages.
- `month()`, `period_for` and `period_resets_at` take the zone of `AURA_LIMITS_DAY_TZ`. Unset: UTC, as before.
- `require_within_limits(upload=True)` is the only place storage refuses. `over_limits` holds seats alone; the new
  `uploads_paused` holds the storage excess.
- `PlanLimits.coding_tokens_per_user_per_month`: `None` (every built-in plan) means coding uses the chat tokens, exactly as
  today; a figure gives it its own count; `0` counts it apart with no limit. The Engineer, or a custom agent built on it,
  decides which count a turn goes to, helpers and queued tasks included. When it is used up an Engineer turn is refused
  (`scope: coding`), an `auto` turn is answered by chat, and held work may still be finished.
- A person's own token limit from the console's Users page still covers chat and coding together.
- `near_limit()` returns what is left once 80% of the hour, day or month is used.
- Migration `0072` adds one nullable column to `aura_plan_limits`; existing rows stay "shares the chat tokens". Down drops it.

## App

- One line above the message box ("5 messages left today", when more come), once for each refill.
- The limit card: the count in the title, when it comes back in the phone's own time, what the next plan gives.
- Files, images and videos say "You've made this month's 20 files", not that the plan has none.
- "New uploads are paused" banner in chat and on the plan page, with **Manage files** for the owner.
- "Coding tokens" line on the usage page when the plan counts them apart. English and Arabic.

## Console

- Plan limits, Edit: "Month ceiling: coding tokens per person". Empty: coding uses the chat tokens.

## Contract (additive)

- `/chat` body and the stream's `done` frame may carry `plan_notice` (`limit`, `window`, `used`, `allowed`, `left`, `resets_at`).
  Turns the server runs on its own (`detach`, cloud sessions) do not carry it.
- 402 `details` may carry `scope: "coding"` and `upgrade: {plan, messages_per_day}`.
- `GET /workspaces/{id}/plan`: `uploads_paused`; for the caller, `messages_per_day_allowed` is their own.
- `GET /me/usage`: `coding_tokens`, `uploads_paused`. `GET /plans`: `coding_tokens_per_user_per_month`.
- `PUT /admin/plans/{plan}/limits` takes the coding figure as an optional field; left out, it stays as it is.
- An older app shows the 402 as it does now, and does not show the notice or the paused line; it no longer shows its
  read-only banner for storage, because the workspace is not read-only.

## Rollout order

1. Merge. The migration runs with the deploy. Counters are not moved: on the day of the deploy a Team member's hour and
   day start at zero, and a person's use in a Free team that month is not added to their own.
2. The AI provider's paid tier with its daily money cap, **before** any number goes up.
3. `AURA_LIMITS_DAY_TZ=Africa/Cairo` on `AURA-AI`, if the owner wants Cairo midnight.
4. The numbers: the built-in defaults since [`recommended-plan-defaults_plan.md`](recommended-plan-defaults_plan.md), or the
   console (People, Plan limits). Put to the owner: Free 25 a day, no hour limit, 100,000 tokens a day,
   500 messages and 1,500,000 tokens a month; Pro and a Team seat 150 a day, 40% an hour, 500,000 tokens a day, 3,000
   messages and 7,000,000 tokens a month.
5. A coding figure only when wanted. One coding task takes about 25,000 tokens (an estimate), so **500,000 a month is about
   20 tasks**: less than the shared 3,000,000 allows today. It suits a paid coding model, not a cheap one.
6. A new app build for phones and Windows. The website has it with the deploy.

## Checks

- Backend: `pytest` (default suite), `tests/unit/test_usable_plan_limits.py`; on Postgres 16 the plan-limit store and the
  migration round trip.
- App: `flutter analyze`, `flutter test`. Console: `npx tsc --noEmit`, `npm run lint`, `npm run build`,
  `tests/e2e/plan-limits.spec.ts`.

## Manual checklist

1. On Free, send messages until 80% of the day is used: one line shows above the box, and not again under the next answer.
2. Use the day up: the title has the count, the time is the phone's, and Pro's daily number is named.
3. Two people in one Team: one uses their day up, the other still chats.
4. A Free person in someone's Free team: their messages there come off their own day.
5. Store more than the plan allows: chat answers; an upload says it is paused; deleting files ends it.
6. Console: give Free a coding figure, run an Engineer task, and see "Coding tokens" on the usage page. Use it up: an
   Engineer turn is refused and says chat goes on; chat answers. Empty the field: the line goes away.
7. Repeat 1, 2 and 5 in Arabic.
8. An older app: chat, limits and uploads work as before.

## Out of scope

- The numbers themselves, prices, and which provider coding goes to first: settings of the owner. Which provider may
  receive private code is a privacy decision.
- Tokens of a failed answer are not given back; several long answers started together can pass the token limit (D-BILL-8).
- A person's "no token limit" still lifts the month only, not the day.
- A cap on how many Free teams a person may make: with one shared allowance they no longer bring messages.
