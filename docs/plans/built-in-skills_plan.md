# Plan: popular built-in skills

Status: **approved by the owner 2026-12-21** ("Build with these picks") and built on branch
`claude/built-in-skills`. Base: `main` @ `dd60054`. Designs: the "AURA built-in skills: plan and
screens" canvas (phone English and Arabic, skill details, chat with a picked skill, web/desktop, flow).

## Goal

AURA ships 32 built-in skills instead of 4, grouped by the agent they serve, with Arabic names, and
the person can browse them and pick one for a chat.

## User decisions (do not re-ask)

- 2026-12-21 **1**: all 28 proposed skills are added (10 everyday, 3 research, 6 code, 2 planning,
  2 money, 3 decisions, 1 health, 1 product). Skill texts are written for AURA, not copied.
- 2026-12-21 **2**: every skill is on every plan (Free, Pro, Team). Plan limits on files, pictures
  and searches still apply through the tools.
- 2026-12-21 **3**: a skill names the agents it is for (`agents:` frontmatter); only those agents'
  turns can match it. Everyday skills, and the four older skills, stay open to every agent.
- 2026-12-21 **4**: every skill has an Arabic name, description and Arabic match words
  (`name_ar`, `description_ar`, `tags_ar`), shown in the Arabic app.
- 2026-12-21 **5**: the Skills page is grouped with search and group chips; a skill opens a details
  sheet (phone) or side panel (wide window) with Use this skill.
- 2026-12-21 **6**: Use this skill keeps the skill on the chat until the person removes it (chip
  above the message box), and moves the turn to the skill's first agent unless the chosen agent is
  one of its agents.
- 2026-12-21 **7**: the matcher's shortlist grows from 8 to 12.

## Backend (`aura_backend/aura_core`)

- `domain/skills.py`: `Skill` gains `agents`, `group`, `name_ar`, `description_ar` and
  `fits_agent()`; `summary()` adds `name_ar`; `SkillDecision.method` may be `picked`.
- `skills/library.py`: reads the new frontmatter for library skills only (a project's or approved
  skill's frontmatter cannot scope itself); `tags_ar` joins the match words.
- `skills/library/*/SKILL.md`: 28 new skills; the old four gain Arabic text and a group.
- `skills/matcher.py`: shortlist 12; common words (and, the, write, make ...) never match on their
  own; the Arabic name is matched and shown to the model beside the English one.
- `skills/service.py`: `candidates(..., agent=)` filters the library; `decide(..., agent=, pinned=)`;
  `picked()` resolves a library id or the person's own approved uuid.
- `kernel/kernel.py`: `TurnRequest.pinned_skill`; the skill step passes the turn's agent and pick;
  the step says "(you picked it)".
- `api/v3.py`: `ChatRequest.skill_id` (pattern `^[A-Za-z0-9._-]+$`); a picked library skill with
  agents sets the turn's agent. `api/skills.py`: library rows carry the new fields.
- No migration, no new setting, no Railway change.
- Tests: `tests/unit/test_built_in_skills.py`.

## Client (`aura_client`)

- `core/ai/skills_client.dart`: `SkillInfo` reads the new fields (defaults for an older server).
- `core/ai/chat_skill_choice.dart`: per-chat picked skill on the device, like the repo choice;
  `sse_agent_client.dart` sends it as `skill_id`.
- `features/skills/presentation/`: `skills_page.dart` (groups, search, chips, side panel when
  wide), `skill_detail.dart` (details, Use in a new chat, Use in this chat), `skill_labels.dart`.
- `features/chat/presentation/widgets/chat_skill_chip.dart` above the composer field.
- Strings in `app_en.arb` and `app_ar.arb`; generated l10n re-run.
- Tests: `test/features/skills/built_in_skills_test.dart`.

## Contract (all additive)

- `ChatRequest.skill_id` (optional). `GET /skills` library rows: `group`, `agents`, `name_ar`,
  `description_ar`. `done.skill` / step `detail`: `name_ar`, `method: "picked"`.
- An older app sends no `skill_id` and reads the first five library fields only.

## Rollout

Backend and client in one PR; the backend change is safe for older apps. Merging to `main` deploys
the backend on Railway. No settings to change.

## Out of scope

- Per-plan gating of skills, a per-person on/off switch for a library skill, a console page to
  turn library skills off.
