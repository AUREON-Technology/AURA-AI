# ADR-076 — Each turn is matched to a skill, with one short model call

**Status:** Proposed 2026-12-12. **Built and TESTED locally** (not CI-run, not deployed). ·
**Amends:** ADR-045 (a skill is no longer only something the model asks for), ADR-057 (a model
call before the answer, for skill matching only; the planning gate keeps its patterns) · **Reads
with:** ADR-006 (DATA channel, taint), ADR-030 (data scope), ADR-031 (vision step)

## Context

The owner asked for a prompt analysis layer: read the prompt, compare it with the skills the system
has, use the one that fits, and when none fits, look online for one and continue.

Before this, AURA's skills were only the project files `load_project_skills` reads (ADR-045), and
only when the model chose to call that tool. Nothing matched a prompt to a skill, and AURA shipped
no skills of its own.

The owner's choices (2026-12-12): skills are a new AURA library plus each project's own skill
files; matching uses a short model call on each turn (this reverses ADR-057's "no classifier call"
for skill matching only); the online search reads only sources the operator lists, shows what it
finds and waits for approval, stores it as text only, and uses it from the next turn; the match
shows as its own step.

## Decision

1. **Candidates.** Three kinds, read for each turn by `skills/service.py`:
   - **Library** (`aura_core/skills/library/<name>/SKILL.md`): repository files, reviewed like
     code. The only trusted kind.
   - **Approved**: skills the person approved from the online search, stored per person
     (`aura_user_skills`, migration 0055).
   - **Project**: `SKILL.md` files under `.aura/skills/`, `.agents/skills/` or `.claude/skills/` in
     the turn's server workspace (`AURA_TOOLS_FILES_ROOT`, per user when `files_per_user` is on).
     Only on Engineer turns, at most 40 files of 64 KiB, and only files that resolve inside the
     workspace (a link out of it is skipped). Desktop sessions run their files on the person's
     computer, which the server cannot read, so their project skills are not matched yet.
2. **Matching** (`skills/matcher.py`, `AURA_SKILL_MATCH`):
   - `model` (default): a word-overlap shortlist of 8, then one call with the person's message and
     each candidate's name and description, answered with a number (0 for none). Temperature 0, at
     most 40 output tokens, `AURA_SKILL_MATCH_TIMEOUT_S` (default 6). The call runs inside the turn's
     data scope, so it reaches only providers the turn may use. No skill text, history or retrieved
     content goes into it. A failure, timeout or unreadable answer falls back to the word match
     (`words_fallback`), and the step says which was used.
   - `words`: the word match alone, no call.
   - `off`: no skill step at all; the turn is exactly as before.
3. **Using a skill.**
   - A library skill is appended under the persona's prompt, framed as a method that cannot lift
     the rules above it.
   - An approved or project skill is **DATA**: fenced with the turn's nonce, put through the
     context guards like retrieved text, and it **taints the turn** (ADR-006), so a side-effecting
     tool still needs confirmation. It is never added to the system prompt. Like other caller
     context it is dropped whole, not clipped, when the prompt budget has no room for it.
4. **Online search** (`AURA_SKILL_SOURCES`, empty by default = no search):
   - Entries are `owner/repo` or `owner/repo/path`, at most 10, checked at start-up.
   - Only when nothing matched. The listed repositories' git trees are read once an hour through
     `api.github.com` (no token, no redirects followed) and only `SKILL.md` files under the path are
     considered. The matcher picks one by folder name; only that file is fetched, as raw text,
     refused over 64 KiB. Nothing a skill mentions (scripts, other files, links) is ever fetched,
     and nothing fetched is run.
   - What is found is stored as a **pending proposal** and is **not used in that turn**. The step
     says "Found a skill online: <name>. It waits for your approval", and the `done` frame carries
     `skill_proposal` with the full text so the app can show it before the person decides.
   - Approve stores the text the person saw as an approved skill (one transaction); it is a
     candidate from the next turn. Dismiss marks it dismissed. A source is proposed to a person
     once, whatever they decided.
5. **Step and result.** A streamed turn gets a `step` frame with `step_id: "skill"`,
   `kind: "skill"`: `running`, then `succeeded` (a skill was used or one was found) or `skipped`
   (nothing). `done` and the non-streaming `/chat` carry `skill` (`{id, name, origin, method}`)
   and `skill_proposal`. A resumed (approved) turn and a delegated sub-turn skip matching.
6. **API** (`api/skills.py`): `GET /skills`, `GET /skills/proposals`,
   `POST /skills/proposals/{id}/approve`, `POST /skills/proposals/{id}/dismiss`,
   `DELETE /skills/{id}`. Owner-scoped; a service key has no skills.

## Consequences

- Every turn with matching on costs one short generation on top of the answer. On a CPU model that
  is seconds; `words` removes it, `off` removes the step.
- The library is four skills to start with (code review, debugging, implementation plan, research
  summary). Adding one is a reviewed file under `skills/library/`.
- Skills from the internet never reach a model without the person's approval, and after approval
  they are still untrusted DATA.
- Account erasure does not yet remove skills (`SkillStore.delete_for_owner` exists, as it does for
  custom agents, but the erasure path calls neither). Follow-up.
- When the only enabled provider is the `echo` test provider, `model` falls back to `words`: echo
  has no model to ask, and in a scripted run (the evaluation gate) the question would take a turn
  written for the planner. `GET /api/v3/skills` reports the mode in effect.
- The test suite runs with `AURA_SKILL_MATCH=off`, because the matcher's call would take scripted
  echo turns meant for the answer; `tests/unit/test_skill_matching.py` turns it on.
