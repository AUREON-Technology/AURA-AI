# Context meter per chat, and daily and hourly plan limits

Owner request 2026-12-20: show how full each chat's context window is, and change plan limits so a big
part of the allowance refills every day and the day is split into parts that refill every hour.
Designs (screens EN/AR, console page, workflows before and after) were approved with "Build it" on
2026-12-20 (private design canvas in the owner's Claude account).

## User decisions (do not re-ask)

1. The monthly limit stays as an outer ceiling. The day is the main allowance. A month of 0 with a daily
   limit means "no monthly ceiling" (a month of 0 with no daily limit still means no messages, as before).
2. One clock hour may use at most `hour_share_percent` of the day (Free 40%, Pro and Team 30%). What an hour
   leaves unused stays in the day's total. A share of 0 or 100 means no hourly limit.
3. Days refill at midnight in `AURA_LIMITS_DAY_TZ`, UTC by default (2:00 AM Cairo), the same day the web
   tools' caps use. The apps show refill times in local time.
4. Hours are clock hours (14:00 to 15:00), not 60 minutes from the first message.
5. Messages (per workspace, pooled per seat on Team) and tokens (per person) get days and hours. Storage,
   seats and the web tools' daily caps are unchanged.
6. The meter shows what the last reply actually packed against that turn's prompt budget, plus an estimate
   (about four characters a token) for the draft. Files attached to the chat are their own part
   (`files`), shared with the attachments-in-context plan.
7. Placeholder figures until the owner sets real ones: Free 10 messages and 40,000 tokens a day, month 150
   and 600,000; Pro and Team 80 messages and 200,000 tokens a day, month 1,500 and 3,000,000. All editable
   in the console (People and billing > Plan limits) or `AURA_PLAN_CATALOGUE`.

## Backend (`aura_backend/aura_core`)

- `domain/plans.py`: `PlanLimits` gains `messages_per_day`, `tokens_per_user_per_day`, `hour_share_percent`
  (all default 0, so an older `AURA_PLAN_CATALOGUE` has no windows). Period helpers `day_period`,
  `hour_period`, `day_resets_at`, `hour_resets_at`, `hour_allowance`, `limits_tz`. `PlanLimitOverride` and
  `PLAN_LIMIT_FIELDS`. `PlanLimitError` details gain `window` (`hour`, `day`, `month`).
- `plans/service.py`: `admit_message` reserves one message in the hour, the day and the month together and
  gives the others back when one is full; `Reservation.extra_periods` carries the hour and day so `release`
  (and a queued task's stored reservation, `container._TaskReservations`) gives all three back.
  `admit_tokens` checks hour, day, month; `record_tokens` adds to all three (hour and day from the clock at
  record time). `windows()` for the usage page. Console limits (`plan_limits` store, cached like tool caps)
  replace the catalogue's figures through `effective_plan`, used by `entitlement()`, so every check sees them.
- Storage: no counter migration (the hour `2026-12-20T14` and day `2026-12-20` live in
  `aura_usage_counters` under their own period text). Migration `0062_plan_limits` adds `aura_plan_limits`
  (one row per plan set in the console; drop on downgrade, guarded). Classified in `security/owner_tables.py`
  as operator configuration.
- Routes: `GET /me/usage` adds `windows`; `GET /plans` and `/public/plans` add the three new fields and show
  console figures; `GET /admin/plans/limits`, `PUT|DELETE /admin/plans/{plan}/limits` (Super Admin, audited
  `plan.limits`).
- Context meter: `context/engine.py` `context_snapshot()` on every `AssembledContext` (counts only: used,
  budget, window, reply reserve, percent, parts, history kept/summarized/left out). The kernel adds it with
  provider and model to the stream's `done` frame and `TurnResult.context`; `POST /chat` returns it as
  `context`.
- Setting `AURA_LIMITS_DAY_TZ` (`TenancySettings.limits_day_tz`).

## Client (`aura_client`)

- `features/chat/data/context_snapshot.dart`, `TurnMeta.contextSnapshot` (stored with the reply).
- `features/chat/presentation/widgets/context_meter.dart`: ring in the chat top bar (phone and desktop),
  breakdown sheet with "Start a new chat", warning above the message box from 80% with the draft estimate.
- `core/account/account_client.dart` `UsageWindow`; the account Usage card shows This hour and Today with
  refill times, the hour-share note, then the month as before.
- `core/network/aura_failure.dart`: a 402 with `window` hour or day says which and the refill time.
- EN and AR strings appended to the ARB files; `flutter gen-l10n` re-run (additions only).

## Console (`aura_admin`)

- `app/(console)/people/plan-limits/page.tsx`, tab "Plan limits" under People and billing (Super Admin),
  edit dialog with a plain preview, "Use catalogue" to reset. EN and AR strings. Mock gateway routes and
  `tests/e2e/plan-limits.spec.ts`.

## Contract (additive)

- 402 `plan_limit` keeps `limit` `messages`/`tokens` and adds `window`; `resets_at` is that window's refill.
  Older apps still show their monthly wording with the right `resets_at`.
- `/me/usage.windows`, `/plans[].messages_per_day|tokens_per_user_per_day|hour_share_percent`,
  `done.context`, `POST /chat` `context`: new keys only.

## Rollout

1. Merge; the pre-deploy runs migration `0062`; check `/health/ready` shows revision `0062`.
2. The built-in figures change on deploy (Free's month goes from 50 to 150 messages, with 10 a day and 4 an
   hour). Set real figures on the console's Plan limits page or in `AURA_PLAN_CATALOGUE`.
3. The apps and console ship in the same merge; an older app keeps working.

## Verification

- `pytest tests/unit/test_plan_windows.py tests/unit/test_plan_limit_store.py tests/unit/test_context_meter.py
  tests/integration/test_plan_routes.py` plus the plan suites; Postgres store cases run with
  `AURA_TEST_DATABASE_URL` (`tests/load/test_plan_limits_postgres.py`).
- `flutter analyze`, `flutter test test/chat/context_meter_test.dart test/plan_limit_failure_test.dart
  test/features/account/account_sections_test.dart`.
- Console: `npx tsc --noEmit`, `npm run lint`, `npm run build`, `npx playwright test tests/e2e/plan-limits.spec.ts`.
- Manual: send 5 messages on Free in one hour (the 5th is refused until the next hour with the refill time);
  watch the ring in a long chat; set a plan's limits in the console and see the app's Usage card change.

## Out of scope

Rollover of unused days, buying extra messages for a day, an automatic "start a new chat with a summary",
per-model budgets beyond what the router reports, and an estimate for attachments before they reach the
chat's context (the attachments plan adds the `files` part).
