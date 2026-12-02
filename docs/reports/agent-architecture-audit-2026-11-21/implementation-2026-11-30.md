# Audit implementation pass, 2026-11-30

Branch `claude/audit-implementation`, from `origin/main` at `a71d4195`. Every row says what the code
was found to do **before** this pass (read from the code or reproduced, not taken from the audit's
own status table), and what was done. **Nothing here is proven live**: GitHub Actions cannot start
jobs on this account (billing), so every result below is a local run, and the Evaluation gate was
run locally too.

Classification: **PRESENT** (confirmed and still there), **FIXED-BEFORE** (already fixed on `main`;
verified, not redone), **BLOCKED** (needs infrastructure or a decision), **SUSPECTED** (reasoned, not
reproduced).

## Phase 1: planning and action reliability

| Item | Found | Done | Evidence |
|---|---|---|---|
| Short direct reads plan | PRESENT (`what tasks do I have today?`, `what's on my to-do list`, `how many steps did I log`, `اعرض سجلاتي الصحية` did not) | patterns added (`tools/personal_os.py`) | `tests/unit/test_planning_gate_acceptance.py` |
| Arabic imperatives, five per `propose_*` tool | PRESENT (event, expense, income, health-log phrasings missed) | patterns added; ambiguous words kept narrow | same file, 5 phrases per tool |
| Multi-step requests still supported | FIXED-BEFORE | unchanged | existing planning tests |
| Follow-ups use the previous reply; "Yes, add it", "نعم أضفها" | FIXED-BEFORE; PRESENT for Egyptian Arabic ("أيوه ضيفها" / "تحب أضيف") | offer pattern extended | same file |
| Finance / Health / Task personas reach `list_finance_records` / `list_health_records` / `list_tasks` | FIXED-BEFORE (grants present) | kernel-level tests run the real tool for each | same file |
| Approach: patterns vs classifier | decision | **patterns**, ADR-057 | `docs/architecture/057-*` |
| Action-claim validation | PRESENT (any succeeded tool, even a read, backed "I added the task") | only a successful side-effecting step or a pending confirmation backs a claim; run and stream | `tests/unit/test_unbacked_claim_side_effects.py` |

## Phase 2: tool registry and permission integrity

| Item | Found | Done |
|---|---|---|
| Grants advertise unavailable tools; `/api/v3/agents` | PRESENT (published the grant) | `available_tools`, `allowed_tools` filtered for restricted personas, `unavailable_tools` with the condition |
| Conditional tools | PRESENT (unclassified: 7 for research, 36 for engineer in a default container) | `CONDITIONAL_TOOLS` in `agents/registry.py`; each documented condition was **confirmed by registering the tool** |
| `fetch_url` | conditional on `AURA_TOOLS_HTTP_ALLOWED_HOSTS` | stays opt-in (no default allowlist, on purpose); not advertised by default |
| `generate_and_run_tests`, `analyze_test_quality` | conditional on `AURA_OPEN_EXEC_TOOLS_ENABLED` (default false) | classified |
| Research Agent risk ceiling | PRESENT (`CONFIDENTIAL`; every tool it can hold, with all opt-ins on, is `PERSONAL` or lower, `fetch_url` is `PUBLIC`) | `PERSONAL` |
| Ceilings valid or waived | not enforced | test: ceiling covers the tools and is exact, or is in `RISK_CEILING_WAIVERS` (the orchestrator) |
| Orchestrator reaches Engineer tools | PRESENT (94 tools visible, on an `interactive` turn with none of the Engineer's consent, workload, memory scope or budget) | **option A**: persona-bound capabilities are withheld from every other persona (not advertised, refused by policy). ADR-058 compares A and B |

## Phase 3: telemetry

`TurnTelemetry.agent` was the *requested* name. Now `agent` is the resolved persona and
`requested_agent` the requested one, on run, stream and error paths. Fallbacks tested: Engineer
without `engineer_agent`, and an unknown id, both resolving to the orchestrator.

## Phase 4: prompts and delegation

- `user_profile` (never supplied): removed from `system.orchestrator` 1.3.0. `1.2.0` stays
  registered for the pin lever.
- Delegation guidance: placed in the **`delegate_to_agent` description**, not the pinned
  orchestrator prompt. A first attempt in the prompt broke four tests at the 400-token default cap
  (pinned text is reserved before packing) and was in the wrong place anyway: the planner chooses
  tools.
- Four unused templates (`task.intent_classification`, `task.memory_extraction`,
  `task.query_expansion`, `task.reflection`): no consumer in code, tests, docs or clients. Removed.
  Query expansion is already implemented inline in `rag/expansion.py`; model-written memory
  extraction does not exist and audit B5 argues against it; intent classification was rejected in
  ADR-057.
- Delegated writes that need confirmation are unsupported: documented in the developer guide, the
  tool description, and ADR-058.
- Deadline and metering, verified by test (`test_delegation_controls.py`): a sub-turn is charged to the
  turn that started it, the deadline comes from `delegation_deadline_s`, and a sub-turn aimed at the
  Engineer still needs consent. Grant intersection, depth cap, ceiling and taint were already tested.

## Phase 5: memory and history

- B3 (guarded text in history): **FIXED-BEFORE**, but its test only simulated a redaction. New tests
  send real Unicode tag-block characters through the real input guard, on run and stream, and check
  the replayed history and the reasoner's question.
- B4 (corrections): **PRESENT**. Measured with the production embedder (multilingual-e5-small), a
  correction scores 0.90 to 0.94 and an additional fact 0.87 to 0.92. The ranges overlap and neither
  reliably reaches the 0.94 duplicate threshold, so no similarity rule can separate them. A
  correction is now said, not guessed: `corrects_subject` (engine, API) / `corrects_earlier`
  (`remember_fact`), bound by the existing trust order. The opt-in test
  (`AURA_TEST_REAL_EMBEDDER=1`) runs "manager is Sara" then "manager is Omar" and recalls Omar only.

## Phase 6: empty generation

`TurnOutcome.DEGRADED` with `error_kind="empty_generation"` when the model returns nothing and no
tool result or pending confirmation backs the turn. The fallback reply is still delivered (HTTP
200), is not cached, and nothing is stored as the assistant's answer. The established degraded reason
`empty_generation_fallback` is unchanged for the client.

## Phase 7: evaluation and production verification

- `persona_tasks` gate: 27 cases, three or more for each of the eight specialists (the read-only
  `analyst` persona arrived from `main` after the first 24 cases, and the gate requires coverage
  for every persona, so its three cases were added), plus fallback cases; run on `/chat/stream`; asserts the **resolved** agent (`agent_resolution_rate`, zero
  tolerance). It runs on echo, so it checks routing and the round trip, not answer quality.
- GAP-025 and GAP-026: **BLOCKED**. See `../gap-025-026-verification-attempt-2026-11-30.md`.

## Phase 8: cleanup

- `coding_agent`: prompt and description now say what it can do (analysis tools over text it is
  given; no files, commands, tests or repository; the Engineer for that). Previous prompt kept
  registered.
- Client `AgentConfigRepository` and the Drift `agent_configurations` table (F13): **PRESENT, now
  removed**. Checked first: the class, its four methods and both providers have no caller outside
  their own file; nothing in the backend, the sync models or the docs depends on the table. The file
  also held `ActiveAgent` (imported in 12 places), which moved to `active_agent.dart`. Schema 17
  drops the table (`m.deleteTable`); **upgrading deletes any rows in it**, which nothing read.
  Verified with the pinned toolchain (Flutter 3.44.6 / Dart 3.12.2): codegen, `flutter analyze` (no
  issues), and `flutter test` 1481 passed, 4 skipped (baseline 1479 passed, plus the 2 new migration
  tests, which build a real version-16 database).

## Remaining suspected issues

1. **Background delegation metering**: foreground delegation charges the parent's turn budget
   (tested). A *background* delegation runs as a task after the parent turn may have ended; which
   budget it is charged to was not verified.
2. **`docs_corpus_answer` gate is red on `origin/main`** ("groundedness is in the baseline but was
   not measured by this run"), independent of this branch. Three unit tests also fail on `main`:
   `test_model_monitor` (2) and `test_usage_and_run_history::TestRunSearch` (1).
3. A correction made in chat cannot supersede a fact the person saved themselves through the
   memory endpoint (trust order); it needs the person to correct it there.
4. `degraded` is a new `outcome` label on `aura_turns_total`. Alerts count `outcome="error"`, so they
   are unaffected; any success-rate panel built on `outcome="success"` alone will not include these
   turns.
5. Pattern coverage of the planning gate is what someone wrote down; `unbacked_action_claim` is the
   backstop and the signal to extend it.

## Follow-up: Execution Lifecycle ticket (2026-11-30)

- **Status of the lifecycle work:** the five PRs (#307 scheduling, #308 deadlines, #309 answer budget,
  #310 planner prompt, #311 writes) and #317 (telemetry) are already in `main` (merge commits
  `2ee20f0f`, `7932e1d3`, `79c41d7c`, `1889129b`, `8b5985b9`, `b32b115c`); every branch tip is an ancestor
  of `origin/main`. `claude/exec-lifecycle-integration` is a stale combination branch (541 commits behind
  `main`) with nothing left to merge. The audit branch contains all of it and merges into current
  `main` without conflicts (`git merge-tree`).
- **Problem 8** (one tool semaphore shared by all users): fixed by ADR-061, `AURA_TOOLS_USER_MAX_PARALLEL`
  (default `0` = off; the value is an open decision). Tests: `tests/unit/test_per_user_tool_concurrency.py`.
