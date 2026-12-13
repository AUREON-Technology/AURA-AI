# Plan: tool chips with outcomes, and a Tools screen (WP-TL-10, WP-TL-11)

Status: **approved and built on 2026-12-13**. Tested locally; the device check below is still open.
Scope: `aura_client` only. The server half is on `main` (`22c8e8b1`, PR #538).
Sources: `docs/module-readiness/tools/full-audit/2026-12-10/` (UX-TL-01, 02, 03, 05; decision R16).

## Goal

A tool chip appears only for a call the server ran or held, and says what became of it. Settings gets a
screen listing the tools AURA can use for the signed-in person, and where it asks first.

## User decisions (do not re-ask), 2026-12-13

1. Code (Engineer) rows show the same states as chat chips, with text, icon and screen-reader label.
2. A failed, refused or waiting Code row shows the action without a file name or command. No server change.
3. A call that never got a result (stream dropped, Stop) reads **Not finished**, with no pulse.
4. A daily-limit refusal reads "Daily limit reached. Resets at 00:00 UTC (… your time)".

## Proposed by the plan (change these at approval if wrong)

- **Answered approvals.** The reply that asked keeps its chip, but once the person approves or denies,
  "Awaiting approval" is removed and it becomes a plain neutral chip. The new reply carries the real outcome.
  Without this the old chip would claim to be waiting forever.
- **Retries and replans.** Each dispatched call gets its own chip, so a retried call can read
  "Failed" then "Done". A replan can reuse a failed step's id, so chips are not matched by id alone.
- **Step list.** The existing step log under a reply is unchanged, although it lists the same calls.
- **Names.** The app's existing form stays ("Create Task"), not the spec example's "Create task".
- **Desktop app.** The Tools row shows there too.

## Changes to the plan made while building (2026-12-13)

- The frame rules are in their own file, `features/chat/data/tool_chips.dart`, not in `turn_meta.dart`.
- Revising a held plan also takes "Awaiting approval" off the calls the new plan dropped.
- The call state's words, icons and refusal reasons are shared by chips and Code rows in `tool_call_state.dart`.

## Client changes

### 1. Parsing and chip entries

- `features/chat/data/turn_meta.dart`
  - `TurnStep` also reads `tool`, `outcome`, `error_kind`, `path`, `added`, `removed`, and the command from a
    `command` block. Old stored JSON still decodes.
  - A pure function that applies one step frame to the chip list:
    - `running` frame: new entry (or update of the running one with the same step id and tool).
    - final frame: update that running entry, or add one if there was none.
    - frame for the same id **without** `tool`: `failed` marks the running chip Failed; `skipped` removes it.
      The server sends such frames when a step cannot start or raises.
- Entry stored in the existing `toolCallsJson` (no Drift schema change):
  `{id, name, outcome, error_kind?, settled, arguments?: {path?, command?}, added?, removed?}`.
  `name`, `settled` and `arguments` are kept so older app versions that sync the message still read it.
- `features/chat/data/chat_repository.dart`
  - `tool_calls` frames no longer create chips (UX-TL-02).
  - `step` frames update the entries; `done` no longer flips every `settled`.
  - Answering a held call removes `outcome` from its entry and syncs it.
- The client has no non-stream `/api/v3/chat` call, so `tool_outcomes` needs no code.

### 2. Chips (`tool_call_chip.dart`, `message_bubble.dart`)

| Entry | Icon | Text | Border |
|---|---|---|---|
| `running`, reply streaming | small spinner (static icon with reduce-motion) | Running | brand |
| `running`, reply not streaming | dash-circle | Not finished | neutral |
| `done` | check | Done | neutral |
| `failed` | warning | Failed | error |
| `refused` | block | Refused | warning |
| `awaiting_approval` | shield | Awaiting approval | brand |
| no outcome (old or answered) | tool icon, as today | name only | neutral |

- Visible label "Name · State"; `Semantics` label "Name, state". The tool's category icon stays; the state
  icon is added.
- The pulse applies only to a running call in a streaming reply, so it stops when that call's result arrives.
- Tooltip: the summary, the existing approval note, and for `refused`: `policy_denied` → "Not allowed for your
  account"; `daily_cap_reached` → the limit sentence with the next UTC midnight also in local time.
- The KAN-20 catalog filter and the approval marker are unchanged (the marker is hidden on an
  "Awaiting approval" chip, which already shows the shield).

### 3. Code rows (`engineer_tool_row.dart`)

Optional state (and refusal tooltip) with the same words and icons. `engineer_remote_session_page.dart`, which
builds rows without it, looks as before. `engineer_sessions.dart` keeps reading the last command from the entry.

### 4. Tools screen

- `tool_catalog_repository.dart`: `ToolInfo` reads `approval` and `available`. Older server: `available` true,
  `approval` = `always` if `requires_confirmation`, else `never`. A second provider for the screen that
  **surfaces errors** (today's `toolCatalogProvider` turns a failure into an empty list and stays as it is).
- New `features/settings/presentation/tools_page.dart`: available tools only, grouped by category in the
  server's order (unknown → "Other"), name, summary, approval marker; loading, error with "Try again", empty.
- `settings_page.dart`: "Tools" row in "Your AURA". `router.dart`: `/tools`, also in `_desktopScreens`.

### 5. Strings

`app_en.arb` and `app_ar.arb`: six state words, two refusal sentences, row title and subtitle, screen title,
empty and error text, ten category names, two approval markers. Regenerate `lib/l10n/generated/`.

## Tests to add or change

- Widget test per state (six) asserting the Semantics label, for chips and for Code rows.
- Repository test: a stream with only a `tool_calls` frame draws **no chip**.
- Unit tests for the frame rules: retry, replan id reuse, id without `tool`, skipped, answered approval.
- Refusal tooltips, pulse stops on its own result, reduce-motion, old entry renders neutral.
- Tools screen: groups, markers, unavailable hidden, error then retry, empty; settings row and route.
- `chat_widgets_test.dart` / `tool_catalog_ui_test.dart`: update cases that expect a pulse from `settled: false`.

## Verification

`flutter pub get`, `dart run build_runner build --delete-conflicting-outputs`, `flutter gen-l10n`,
`flutter analyze` (zero issues), `flutter test` (compared with a baseline run before the first edit).
TEMP on E: (C: is nearly full).

Then by hand on a device, against the live backend: a successful, failed, refused and held call; approve and
deny; Stop during a tool call; an old conversation; the Tools screen in English and Arabic; TalkBack or
VoiceOver on each chip state. The screen-reader check cannot be done headless.

## Close-out

Update WP-TL-10/11 status in `05-implementation-plan.md` and TL-003/TL-008 in the gap register, and the client
status files, saying what is tested and what is not checked on a device.

## Known limits and out of scope

- Tool names and descriptions are English only, from the server.
- The `extract` tool enforces its own daily cap and reports it as a failure, so it reads "Failed" with no
  limit sentence.
- Against a server without outcome frames there are no new chips.
- UX-TL-04 (tainted pre-approved runs) stays blocked on WP-TL-03.
