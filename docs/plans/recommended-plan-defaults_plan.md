# Plan: the recommended limits as the built-in defaults

**Status 2026-12-28:** built and tested locally (torch not installed), not deployed. No migration, no app build needed.

## User decision (do not re-ask)

- 2026-12-28: "make the catalogue limits (defaults) as your recommended ones." The recommendation is the table put to the
  owner that day, after comparing AURA with nine other AI apps and running its plan rules through 63 cases.

| | Free | Pro | Team, per person |
|---|---|---|---|
| Messages an hour | 4 -> no limit | 24 -> 60 | 24 -> 60 |
| Messages a day | 10 -> 25 | 80 -> 150 | 80 -> 150 |
| Messages a month | 150 -> 500 | 1,500 -> 3,000 | 1,500 -> 3,000 a seat, pooled |
| Tokens a day | 40,000 -> 100,000 | 200,000 -> 500,000 | 200,000 -> 500,000 |
| Tokens a month | 600,000 -> 1,500,000 | 3,000,000 -> 7,000,000 | 3,000,000 -> 7,000,000 |

Unchanged: storage, made files, images and videos, seats, the Engineer, and coding, which keeps using the chat tokens.

## Change

- `DEFAULT_CATALOGUE` in `aura_core/domain/plans.py`. The console's **Use catalogue** goes back to these figures, and
  `GET /plans` and the public plans page show them.
- The tests of the plan rules use their own fixed figures (`tests/plan_figures.py`), so the next change of numbers touches
  only the tests that pin the numbers.

## What it does not change

- A plan with figures set in the console keeps the console's: press **Use catalogue** on that plan to take these.
- `AURA_PLAN_CATALOGUE`, when set, replaces the whole table. It was not set on `AURA-AI` on 2026-12-28.

## Before the merge

- The AI provider's paid tier and its daily money cap must be live first (the owner upgraded on 2026-12-28, cap $2 a day).

## Checks

- Backend: `pytest` (default suite). `tests/unit/test_plans_domain.py` pins the figures.
- By hand after the deploy: the console's Plan limits page shows them with the source "Plan catalogue"; a Free account's
  usage page says 25 messages today and shows no hour line.

## Rollback

Set the old figures in the console (at once), or revert the commit.
