# Plan: system care (AURA checks itself, and the owner approves)

Status: **approved by the owner 2027-01-01 for stages 1 and 2, as two draft pull requests.** Stages 3 to 6
each need the owner's own yes, and so does every merge, every live setting, the new Railway service, any
spending on a model and the GitHub app.

## Goal

AURA looks at its own running code and logs, finds what is failing, plans the fix, and builds it once the
SuperAdmin approves. When nothing serious is open it goes through every module, sub-module and feature,
the screens included, and suggests improvements, with what each model costs and how often it is right.

Two jobs share one runner and one daily allowance:

| Job | Looks for | May start |
| --- | --- | --- |
| **Analysis & Fix** | errors, failed requests, failed checks, slow or unhealthy services | on its schedule or from its button |
| **Upgrade & Improve** | fewer failures, then easier, faster, cheaper | from its button any time; its schedule waits while a critical or high fault is open |

## User decisions (do not re-ask)

Recorded 2027-01-01.

1. The owner merges every change. The system opens draft pull requests and never merges.
2. Both jobs share one daily allowance for models, inside the cap the owner already set for Claude. At the
   limit a run stops and says so.
3. A button always works. The Upgrade & Improve schedule waits while a critical or high fault is open.
4. Changes touch the server, the console and the public web pages first. The app comes after ten clean
   changes, and app changes are collected into one version.
5. Each change runs in a short-lived test copy before the owner sees it.
6. Use of features is counted without names, and the app gets a "Report a problem" button. The privacy page
   says so before either is switched on.
7. Ideas are ordered: fewer failures, then easier, then faster, then cheaper.
8. The schedule of each job is edited in the console: by the hour, day, week or a custom gap. Every time is
   the owner's own time zone.

## Stages

| Stage | What it adds | Uses a model |
| --- | --- | --- |
| 1. True numbers | Money and tokens counted under the model that used them; log lines carry their real level | no |
| 2. Watch only | The runner, the schedules, the Analysis & Fix button, the list of faults, the map of parts | no |
| 3. Plans | A model reads a fault's cleaned evidence and the code, finds the cause and writes a plan | yes |
| 4. Approved fixes | On the SuperAdmin's approval the fix is built and tested in a short-lived copy, as a draft | yes |
| 5. Upgrade & Improve | Every part of the map gets its turn; ideas, screens included | yes |
| 6. Models | The same blind test for each model: right answers, price, speed | yes |

## Rules every stage keeps

- **What is read is data.** A log line, an address, an error message or a web page can hold anyone's words.
  It is cleaned before it is stored, it is shown as text, and it never becomes an instruction.
- **No names.** Mail addresses, phone numbers, IP addresses, IDs, keys and quoted message text are removed
  before a line is stored. A test plants one hundred of them and none may get through.
- **The runner holds little.** It has a read-only view of the logs, of the public repository and of `/health`.
  It reaches no user tool, no kernel and, in stage 2, no model.
- **The SuperAdmin alone** sees and uses it. Every press of a button is in the audit log.
- **Off until the owner switches it on.**

## Stage 1: true numbers

- `ProviderRouter` puts each attempt's cost on its `GenerationTiming`; `Metrics.observe_generation` is the
  only place `llm_tokens_total` and `llm_cost_usd_total` are counted. Before, a whole turn was booked under the
  model that wrote the last answer, so planning by one model was charged to another.
- A stream whose provider reports no usage counts AURA's estimate, which the daily cap does not use.
- Every AURA process writes JSON lines to stdout with their own level: uvicorn (`uvicorn-logging.json`), the
  Celery worker and beat (`setup_logging` in `celery_app.py`), and Python's warnings. The platform labels
  anything on stderr "error", so ordinary notices looked like failures.
- Celery attaches a task's arguments to its own records. Only the task's id, name and running time are kept.
- nginx in front of the web app logs warnings and worse.
- **Not covered:** Postgres and the search engine run other people's images and still write to stderr. Stage 2
  reads the level from the line itself. The dashboards' per-model panels move on the day this is deployed,
  because the numbers before it were booked differently. The hourly model check
  (`AURA_MODEL_MONITOR_ENABLED`) is a live setting and stays the owner's.

## Stage 2: watch only

Decisions and reasons: [ADR-093](../architecture/093-system-care-looks-only.md).

### Backend

- `aura_core/care/`: `words` and `cleaner` (what a stored line may hold), `findings` (grouping and seriousness),
  `parts` (the map), `service` (the console's side, phone alerts), `runner` (the look, the schedule, the alarm).
- `aura_core/ports/care.py`, `adapters/care_store.py`, `adapters/postgres_care_store.py`, `adapters/care_sources.py`
  (Railway's logs and failed requests, GitHub's checks and file list, `/health/ready`).
- `care_service.py`: the process. `api/admin_care.py`: the routes.
- Migration 0074: `aura_care_schedules`, `aura_care_runs`, `aura_care_faults`, `aura_care_state`. Additive.

### Settings (all empty or off)

| Setting | On | What it is |
| --- | --- | --- |
| `AURA_CARE_ENABLED` | gateway and runner | switches it on |
| `AURA_CARE_RAILWAY_TOKEN` | runner only | a project token, for the logs and the failed requests |
| `AURA_CARE_GITHUB_REPO` | runner | `owner/name`, for the checks and the map |
| `AURA_CARE_GATEWAY_URL` | runner | AURA's public address, for the health look and the alarm |

### Contract (`/api/v3/admin/care`, SuperAdmin only, new routes only)

`GET ""`, `PUT /schedule`, `POST /schedule/preview`, `PUT /paused`, `GET|POST /runs`, `GET /faults`,
`POST /faults/{id}/set-aside`, `POST /faults/{id}/reopen`, `GET /map`, `PUT /alerts`. A schedule is
`interval_minutes`, or `times` and `weekdays` (0 is Monday), in `timezone`. Editing one that changed meanwhile
answers 409.

### Console

System care, for a SuperAdmin: Runs (button, schedule, history, phone alerts), Faults, Map. English and Egyptian
Arabic. The Upgrade & Improve card says that it comes later.

### Switching it on (the owner's, after both drafts are live)

1. Create the service `aura-care` as `deploy/railway/services.json` records it, and set its variables.
2. Set `AURA_CARE_ENABLED=true` on the gateway.
3. Console, System care: the line about the service goes away. Press **Analysis & Fix now**.
4. Expect: the run ends as Finished and names what it could not read, if anything. Faults lists what is failing, and
   no line of it holds a name, an address or a number.
5. Edit schedule: Hour, Day, Week and Custom each show their next runs. Save one and see it on the card.
6. Press **Leave it** on one fault, find it under Set aside, and open it again.
7. Switch the console to Arabic and repeat step 5.
8. Sign in as an Admin: System care is not in the menu, and its address shows one line.

To stop it: pause the schedule, or remove the service. Nothing else depends on it.

## After the first look (2027-01-01)

The first look worked and showed two things to fix. The owner saw the plan and the new screens, and said "Build all of them".

1. **The knowledge graph lost updates every night** (branch `claude/knowledge-map-turns`): ADR-005, "Writers take turns".
2. **The Faults list hid what matters** (branch `claude/system-care-clear-faults`): 16 rows by our count, of which 5 were
   worth the owner's time. ADR-093, "Amended 2027-01-01".

Decisions (do not re-ask):

- Known faults have a fixed seriousness and a plain name and meaning, in English and Egyptian Arabic.
- A fault that comes on 3 different days goes one step up, to High at most. Critical stays for AURA being down, sign-in and
  payments, and only that alerts a phone.
- One cause is one row. A check on GitHub says when it last ran.
- Harmless notes are counted beside the list and can be opened. A note needs a written reason in the code. A line AURA does
  not know is always shown.
- The first look with new rules moves the old rows to Gone. What the owner set aside stays aside where the fault is the same.
- Web search identifies itself with AURA's public GitHub page (`SEARXNG_CONTACT_URL` on the search service), not with the
  contact page, which shows personal details.

Trying it, in the console, after the merge: press **Analysis & Fix now**, open Faults, and expect plain names, the old rows
under Gone, and the line about harmless notes with **See them**. Switch to Arabic and look again.

## Rollout

1. Draft 1 (stage 1), then draft 2 (stage 2). Each deploys by itself when the owner merges it.
2. Stage 2 does nothing until its settings are set and its runner is created as a service of its own.
3. To go back: revert the merge. Stage 1 has no migration and no setting.

## Verification

- `pytest` in `aura_backend`, the legacy suite, `tests/architecture`.
- Stage 1: `tests/unit/test_model_money_by_model.py`, `tests/unit/test_log_levels.py`.
- Stage 2: `tests/unit/test_care_*.py`, `tests/architecture/test_care_stays_apart.py`,
  `tests/load/test_care_postgres.py` (a real Postgres), and in `aura_admin` `tests/unit/care-schedule.spec.ts` and
  `tests/e2e/care.spec.ts`.
- After stage 1 is live: the day's per-model cost in `/metrics` against each provider's own bill, and the count
  of lines labelled error per service before and after.
