# Plan: live agent steps and prompt-to-skill matching

Status: **approved by the owner 2026-12-12 and built** in three draft PRs. Changes made while building are noted inline as "Built:".
Base: `main` @ `9a5bbd3`.

## Goal

1. Every surface that shows an agent run shows its steps live as they happen, then the answer as
   it does today.
2. Before a turn runs, AURA reads the prompt, compares it with the skills it has, and uses the best
   match. When nothing matches, it looks for a skill in the sources the owner listed, asks the owner
   to approve what it found, and then runs the request again with that skill.

## User decisions (do not re-ask)

- 2026-12-12 **1a**: live steps are added where they are missing today: cloud sessions and the phone's
  view of an IDE session (Remote Control). They use today's step rows. The design's tool rows
  ("Edited server.js +9 −2") are left to the Engineer redesign work.
- 2026-12-12 **2a**: "system skills" are a new AURA skill library on the server **plus** each project's
  own skill files (`.aura/`, `.agents/`, `.claude/`, `skills/`) in Engineer sessions.
- 2026-12-12 **3b**: a prompt is matched with a short model call on each turn, not word matching
  alone. This reverses ADR-057 for skill matching only (new ADR-076); the planning gate keeps its
  patterns.
- 2026-12-12 **4a**: a skill found online comes only from sources the owner lists. It is shown to the
  user, who approves it; it is saved as text only, its code is never fetched or run, and it is used
  from the next run on.
- 2026-12-12 **5a**: the matched skill shows as its own step ("Using skill: Code review").

## Backend (`aura_backend/aura_core`)

### A. Live steps in the phone's view of an IDE session (PR 1)
- `api/remote_control.py` `EventsRequest`: optional `step_id` and `status`
  (`running|succeeded|failed|skipped|blocked`) on `step` events. Additive: an event without them is
  accepted as today.
- Built: no migration. `step_id` and `status` ride in the event's existing `blocks` JSON as a
  `step_state` block, and `as_dict` returns them as top-level fields, so PR 1 and PR 2 do not race
  for migration numbers.
- Tests: `tests/unit/test_remote_control.py` (step fields accepted, validated, returned; old shape
  still works).

### B. Skill layer (PR 2)
- **Domain** `domain/skills.py`: `Skill` (id, name, description, body, origin
  `library|project|approved`, source), `SkillMatch`, `SkillProposal` (pending/approved/dismissed).
- **Ports** `ports/skills.py`: `SkillStore` (a user's approved skills and proposals).
  In-memory adapter + Postgres adapter; migration `0055_user_skills` (built) (two tables,
  `aura_user_skills`, `aura_skill_proposals`, owner-scoped; `downgrade()` drops them).
- **Library** `aura_core/skills/library/<name>/SKILL.md`, read with the existing frontmatter parser
  (`tools/open/skills_rules_workflows_loader.py`). Seed set (reviewed in the PR like any code):
  code review, debugging a failure, writing an implementation plan, summarising research.
- **Matcher** `aura_core/skills/matcher.py`:
  1. Shortlist up to 8 candidates by the existing word overlap (library + the user's approved skills
     + the project's skill files when the turn has an Engineer workspace).
  2. One short model call: the prompt plus each candidate's name and description; the model answers
     one candidate id or `none`. `max_output_tokens` ≈ 40, timeout `AURA_SKILL_MATCH_TIMEOUT_S`
     (default 6 s) so it finishes even at the VPS CPU model's 5–10 tokens/s.
  3. On timeout or an unparseable answer it falls back to the word match, and says so in the step.
  - It runs inside the turn's data scope (ADR-030 Phase 4), so it reaches only providers the turn
    itself may use.
  - `AURA_SKILL_MATCH=model|words|off` (default `model`).
- **Kernel** (`kernel/kernel.py`, after the input guard, before planning): run the matcher, emit a
  `step` frame with `step_id: "skill"`, `kind: "skill"`:
  "Using skill: X" / "No skill matched" / "Searching your skill sources" / "Found a skill: X, waiting
  for your approval". Then:
  - **Library skill**: its body joins the system prompt (SYSTEM channel; it is repo-reviewed code).
  - **Project skill file / approved online skill**: its body goes in on the DATA channel, fenced, as
    today's `load_project_skills` output does. It never gives instructions with SYSTEM authority, and a
    side-effecting tool after it needs confirmation (ADR-006 taint rules, unchanged).
  - `done` gains `skill: {id, name, origin}` and, when one was found online, `skill_proposal:
    {id, name, description, source, preview}`. Both are additive.
- **Online search** `aura_core/skills/sources.py` (off until the owner lists sources):
  - `AURA_SKILL_SOURCES`: comma-separated GitHub `owner/repo[/path]` entries. Nothing else is
    searched. Empty (the default) = no online search.
  - The server lists `SKILL.md` files under each path through the GitHub API (public repos, read
    only), caches the index for an hour, and shortlists with the same matcher. Built: by folder
    name only, since a file's description is unknown until it is fetched; the code is
    `adapters/github_skill_source.py`.
  - It fetches **only** the chosen `SKILL.md`, capped at 64 KB. Scripts, other files and links inside
    it are never fetched or run. No install, no package, no command.
  - The proposal is stored as pending; nothing is used until the user approves it.
- **API** (`api/skills.py`, v3, owner-scoped): `GET /api/v3/skills` (library + mine),
  `GET /api/v3/skills/proposals`, `POST /api/v3/skills/proposals/{id}/approve`,
  `POST /api/v3/skills/proposals/{id}/dismiss`, `DELETE /api/v3/skills/{id}` (mine only).
- **ADR-076** "A short model call matches prompts to skills": records 3b, amends ADR-045 ("nothing
  activates a skill on its own" no longer holds for the library and approved skills) and ADR-057
  (skill matching only).
- Tests (`tests/unit/`): matcher with the `echo` provider (pick, `none`, timeout fallback, off);
  kernel emits the skill step and `done.skill`; DATA-channel fencing of project and approved skills;
  sources (allowlist only, size cap, only `SKILL.md` fetched, cache) with a fake GitHub client;
  proposals API (approve, dismiss, owner isolation); store contract on the in-memory adapter.
  Architecture suite must stay green (no vendor imports outside adapters).
- Docs: `docs/guides/api-reference.md` (new `done` fields, `kind: "skill"` step, skills routes),
  `deploy/.env.example` (three settings).

## Client (`aura_client`)

### A. Live steps (PR 1)
- `cloud_session_page.dart` `_apply`: handle `step` frames with the same `upsertStep` logic as chat
  and show them with `StepLogPanel(live: true)` under the reply.
- `desktop/remote/remote_session_publisher.dart`: `publishStep(sessionId, step)` sends a `step` event
  with `step_id` and `status` on each change. Built: the bridge's 3-second poll feeds it from each
  reply's stored steps, so the agent panel needed no change; step ids are prefixed with the reply's
  id because they repeat across turns.
- `engineer_remote_session_page.dart` `_eventTile`: a step row with the status icon (spinner while
  running), one row per `step_id`, updated in place.
- Tests: `cloud_session_page_test.dart`, `remote_session_publisher_test.dart`,
  `remote_sessions_test.dart`.

### B. Skills (PR 3)
- The skill step needs no new widget: it is a step row. The `kind: "skill"` icon is added to
  `StepLogPanel`.
- `SkillProposalCard` under the reply when `done.skill_proposal` is present: name, source, short
  description, the full text behind "Show skill", and **Approve and run again** / **Dismiss**.
  Approve calls the API, then resends the same message, so the request is retried with the skill.
- Settings → Skills (the design overhaul replaces the You tab with Settings; follow that work's
  Settings screen): a list of the skills you approved, each with Remove. Library skills are listed
  read-only.
- New API client `core/ai/skills_client.dart` (same auth headers as the others).
- Strings in `app_en.arb` and `app_ar.arb`, generated l10n re-run; RTL checked. Hardcoded-text
  ceiling stays at 27 or lower.
- Tests: proposal card (approve resends, dismiss hides), skills page, Arabic parity.

## Contract (all additive)
- Remote events: `step_id`, `status` on `step` events.
- Stream `step` frame: new `kind: "skill"` value (older clients show it as a plain step).
- `done`: `skill`, `skill_proposal` (ignored by older clients).
- New `/api/v3/skills*` routes.

## Rollout order
1. PR 1 (live steps). 2. PR 2 (backend skills, off-safe: no sources = no online search). 3. PR 3
   (client). Backend PRs deploy on merge to `main` (Railway), so merge order is 1 → 2 → 3, and
   `alembic upgrade head` runs in Railway's pre-deploy step.
- To turn on online search the owner sets `AURA_SKILL_SOURCES` on Railway.

## Overlap with open work
- #534, #537 touch `chat_repository.dart` and the ARB files; #536 touches
  `engineer_remote_session_page.dart`, `remote_session_bridge.dart` and ARBs. Whichever merges second
  rebases; ARB conflicts are append-only.
- The Engineer redesign (tool rows, approval card) restyles the rows PR 1 uses; PR 1 changes data
  flow, not the row's look.

## Verification
- Backend: `pytest` (default suite), `pytest tests/architecture -q`,
  `TESTING=True python -m unittest discover -p "test_*.py"`.
- Client: `flutter analyze`, `flutter test`.
- Manual checklist (after PRs exist): cloud session shows steps live; phone joined to an IDE session
  shows steps with spinners; "review this diff" shows "Using skill: Code review"; with a source set,
  an unmatched request shows a proposal card, Approve reruns it with the skill; Arabic layout.

## Out of scope
- The design's tool rows and approval card restyle (Engineer redesign work).
- An admin console page for skills.
- Running any code a skill contains.
- Merging or deploying.
