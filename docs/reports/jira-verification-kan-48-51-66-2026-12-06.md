# Verification of KAN-48, KAN-51 and KAN-66 against `main` (2026-12-06)

**Why this exists.** KAN-131 and KAN-133 say these three sub-tasks are "already on `main`, status stale".
Their Jira status (In Progress, In Progress, In Review) is therefore a claim nobody had checked. This
report records, per ticket, what the ticket asks for, where it lives in the code, what was run, and
what is still missing, so anyone can re-run it.

**Result in one line:** KAN-48 and KAN-66 meet their criteria. KAN-51 meets half of them: the
`RunRecorder` batching is done, the "per-call audit writes go through the outbox" half is **not**.

**What this does and does not prove.** Everything below ran locally, not in CI, on an interpreter that
drifts from `requirements.lock` (conftest warns about it), so it does not stand for the locked
environment. "Tested locally" is not "proven live" (CLAUDE.md standing rule): nothing here ran against
Railway.

- Tree: branch `anas/intelligent-johnson-2czyv1` at `45197812`, which is `origin/main` `ffc4a5cb` plus the
  planner change of KAN-138 (`planning/engine.py`, `prompts/library.py`). None of the code verified below
  is touched by that change.
- Python 3.13.18, run from `aura_backend/`, `-p no:cacheprovider -W ignore`.

## How "red-green" was checked

A passing test only shows the test passes. For each criterion the fix was disabled by a one-line edit,
the test was run and had to **fail**, then the file was restored from a copy (`git status` clean
afterwards) and the test had to pass again. The edits are listed per ticket so this can be repeated.

---

## KAN-48: stop tool time eating the answer's budget

**Asked (Jira):** planning and tool time must not draw on the answer's generation budget
(`llm/deadline.py`): separate budgets, or the clock paused while tools run. *Test: a chat turn with a 40 s
tool and a 45 s budget still answers.*

**Where it is:** `GenerationBudget.pause/resume` and `paused_generation_budget` in
`aura_core/llm/deadline.py`; used by `ExecutionEngine` around tool dispatch,
`aura_core/execution/engine.py:711`.

**Evidence:**

```bash
cd aura_backend
pytest tests/unit/test_budget_pauses_for_tools.py tests/unit/test_turn_deadlines.py \
       tests/unit/test_execution_deadlines.py tests/unit/test_kernel_tool_budget.py
```

Result: **31 passed.** `test_budget_pauses_for_tools.py::TestEnginePausesDuringToolDispatch` is the ticket's
scenario at 1/100 scale (0.45 s budget, 0.40 s tool) and a second case for overlapping tools sharing one
pause.

**Red-green:** replacing `with paused_generation_budget(self._budget_clock):` (engine.py:711) with
`with contextlib.nullcontext():` made both `TestEnginePausesDuringToolDispatch` tests fail; restored, they pass.

**Verdict: meets the criteria.**

---

## KAN-66: guarded text in history, corrections supersede, empty answers

**Asked (Jira), three criteria:**

1. History and `ReasoningRequest.question` store the guarded text, not `request.message` (test with Unicode
   tag characters).
2. On a near-duplicate memory with different text the new record is stored and the old one marked superseded
   (opt-in real-embedder test: "manager is Sara" then "manager is Omar" recalls Omar).
3. An empty answer in `run` or `stream` returns fallback text with degraded reason `empty_generation`, and no
   empty assistant message is persisted (test).

| # | Where it is | Test |
|---|---|---|
| 1 | `kernel.py` `run` (~737) and `stream` (~1139): `request = replace(request, message=guarded)` | `tests/unit/test_guarded_history.py` (real input guard, real tag-block characters) |
| 2 | `aura_core/memory/engine.py` (`corrects_subject` / `corrects_earlier`) | `tests/unit/test_memory_correction_real_embedder.py` (opt-in) and `tests/unit/test_memory_lifecycle.py` |
| 3 | `kernel.py` ~955-990 (`empty_generation_fallback`, `error_kind="empty_generation"`) | `tests/unit/test_empty_generation.py` |

**Evidence:**

```bash
cd aura_backend
pytest tests/unit/test_guarded_history.py tests/unit/test_empty_generation.py \
       tests/unit/test_kernel_degradation.py tests/unit/test_memory_lifecycle.py   # 101 passed
# criterion 2 is opt-in and downloads the production embedder (needs sentence-transformers):
AURA_TEST_REAL_EMBEDDER=1 pytest tests/unit/test_memory_correction_real_embedder.py   # 4 passed
```

Without the opt-in the four real-embedder tests are skipped (101 passed, 4 skipped). Running them with
`intfloat/multilingual-e5-small` (the model the code documents and ships): **4 passed**, including
`test_manager_is_sara_then_omar_recalls_omar`, `test_an_additional_fact_is_not_mistaken_for_a_correction`,
`test_arabic_correction` and `test_without_saying_so_a_correction_is_not_guessed`.

**Red-green:**

- Criterion 1: replacing `request = replace(request, message=message)` (kernel.py:737) with `pass`: 3 of
  `test_guarded_history.py` failed; restored, they pass.
- Criterion 3: replacing `if not answer.strip():` (kernel.py:957) with `if False:`: 4 of
  `test_empty_generation.py` failed; restored, `test_empty_generation.py` plus `test_guarded_history.py` give
  16 passed.
- Criterion 2 was not mutated; its evidence is the real-embedder run above.

**Verdict: meets all three criteria.** The ticket is In Review, so closing it needs a human reviewer.

---

## KAN-51: batch execution-path writes

**Asked (Jira):** `RunRecorder` and Engineer-run writes batched into one per pass, **and** the per-call audit
and event writes go through the outbox. *Test with a counting fake store: at most 3 awaited writes per
execution pass.*

### Half 1: run recording, **done**

`RunRecorder.flush` (`aura_core/execution/run_recorder.py:147`) writes the run row and then all buffered
steps in one `append_steps` call: two awaited writes however many steps.

```bash
cd aura_backend
pytest tests/unit/test_run_recording_writes.py tests/unit/test_agent_run_store.py tests/unit/test_event_outbox.py
```

Result: **27 passed, 10 skipped.** `test_run_recording_writes.py` counts awaited writes on a real in-memory
store: `test_at_most_three_awaited_writes_per_pass` and
`test_a_single_pass_costs_the_same_writes_for_one_tool_or_eight`.

**Red-green:** making `flush` fall back to one `append_step` per step (`append_steps = None`) failed 2 of the 3
tests in `test_run_recording_writes.py`; restored, all 3 pass.

**Not covered:** the 10 skipped tests are the real-Postgres ones (`AURA_TEST_POSTGRES_URL` unset), including
`append_steps` on Postgres. The batching is proven on the in-memory store only; CLAUDE.md asks for a
real-Postgres check for Postgres adapters.

### Half 2: audit and events through the outbox, **not done**

- Every tool call writes its audit record with a direct awaited call: `await self._audit.record(...)` in
  `aura_core/tools/registry.py:830`.
- `PostgresAuditSink.record` (`aura_core/adapters/postgres_audit.py:44`) acquires a connection and runs one
  `INSERT` per event. There is no batching and no outbox on this path.
- The outbox that exists (`container.event_outbox`, `DurableEventBus`) only wraps event types listed in
  `DURABLE_EVENT_TYPES`; it is not where per-call audit rows go.
- Nothing counts audit writes in the "at most 3 per pass" test, so a pass with k tool calls still performs
  k awaited audit inserts.

**Verdict: half met.** Suggested split: close the `RunRecorder` part, and file the audit/outbox part as its
own task with acceptance "a pass with k tool calls performs at most N awaited audit/event writes" (counting
fake sink).

---

## Reproducing all of it

```bash
cd aura_backend
pytest tests/unit/test_budget_pauses_for_tools.py tests/unit/test_turn_deadlines.py \
       tests/unit/test_execution_deadlines.py tests/unit/test_kernel_tool_budget.py \
       tests/unit/test_guarded_history.py tests/unit/test_empty_generation.py \
       tests/unit/test_kernel_degradation.py tests/unit/test_memory_lifecycle.py \
       tests/unit/test_run_recording_writes.py tests/unit/test_agent_run_store.py \
       tests/unit/test_event_outbox.py
```

For the opt-in checks: `AURA_TEST_REAL_EMBEDDER=1` (KAN-66 criterion 2) and a throwaway Postgres in
`AURA_TEST_POSTGRES_URL` (KAN-51's Postgres cases, not run here).
