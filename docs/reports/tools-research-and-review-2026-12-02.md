# Tools: research (KAN-2) and review of the tool surface (KAN-20)

**Date:** 2026-12-02 · **Checked at:** `princess` after `80dfce10` · **Evidence level:** read from the
code, and the registry built and counted by running it. Nothing here was observed on a deployment.

**Open items on this report (KAN-145, 2026-12-03).** (1) **No owner confirmation is recorded** that
the reading of KAN-2 and KAN-20 below is what was meant: KAN-2 has no description beyond "new
tools", and KAN-20's own text is a defect list, not a request for a document. Treat Part 1 as my
interpretation until the owner says otherwise. (2) KAN-2 and KAN-20 do not yet link to this file;
the path is `docs/reports/tools-research-and-review-2026-12-02.md`. (3) Finding 4 originally said
Group B ran in a gateway child process; that was out of date after KAN-201 and is corrected below.

**How to read this.** KAN-2 ("System Tools - Research") has no description beyond "new tools", so
there was no stated scope. I took it to mean *what tools does the platform have, what are they
allowed to do, and what is still wrong*; Part 1 is that, and it is a snapshot of one build, not a
survey of outside tools. KAN-20 ("Review & Edit Your Tools") was written on 2026-11-21 against `main`
at `1671021c`; Part 2 re-checks each of its claims and acceptance criteria against the tree today,
because several have been fixed since and one was never accurate.

## Part 1. The tool surface today (KAN-2)

Counted by building the default container and adding the Engineer tools that need a workspace
manager and a code host (the same set `tests/unit/test_tool_surface.py` builds).

| | Count |
|---|---|
| Tools in a default container | 95 |
| Plus Engineer tools that register only with a workspace manager, code host or files root | 11 more, **106** in total |
| `side_effecting` | 44 |
| `workspace_local` (no per-call confirmation inside a workspace) | 14 |
| Tagged `untrusted_content` (output taints the turn) | 19 |
| Require the `engineer_agent` capability | 32 |
| With an `audit_target` (KAN-204) | 30 |
| Longest description | 702 characters (`apply_plan_feedback`) |

By category: development 56, productivity 23, data 13, knowledge 6, memory 4, utility 3, system 1.
By sensitivity: PERSONAL 80, CONFIDENTIAL 11, SYSTEM 9, PUBLIC 6.

**What is registered by default and what is not.** A plain user sees the personal-data tools, memory,
knowledge and the 18 Group A analysis tools of ADR-036. Everything that reaches outside the gateway
is opt-in and registers only when configured: `list_files`/`read_file` need `AURA_TOOLS_FILES_ROOT`,
`fetch_url` needs `http_allowed_hosts`, `get_weather` needs `weather_enabled` (off by default, audit
T-06), `web_search` needs a SearXNG URL, and the code-running Group B tools need
`AURA_OPEN_EXEC_TOOLS_ENABLED`. A tool being absent from a default build is therefore normal and is
not evidence that it is dead.

**Where each tool family is decided.**

| Family | Decision record |
|---|---|
| Trust channels, confirmation, taint | ADR-006 |
| Desktop Engineer agent, `workspace_local` | ADR-011, ADR-014 |
| `tools/open` analysis classes in three risk tiers | ADR-036 (status reviewed 2026-12-02) |
| Declarative policy, kill switch | ADR-041 |
| Pure, workspace and partial `open` tools | ADR-044, ADR-045, ADR-046 |

**Findings from this pass.**

1. **The tool surface is now checked, not just described.** Every registered description is at most
   800 characters (650 for Engineer tools) and every field is snake_case; Engineer fields use one
   spelling per concept, and `propose_*`/`create_*` spell shared fields identically
   (`tests/unit/test_tool_surface.py`, audit T-18).
2. **Side effects are now audited with the effect and a target.** A side-effecting call writes an
   `attempted` row before it runs and a completion row saying whether the effect `executed`,
   `failed` or is `unknown`, and a result withheld after the tool ran is `executed_withheld`
   (KAN-204). An audit sink that cannot be written logs at warning and counts
   `tool_audit_failures_total`.
3. **The planner prompt is the real cost of adding tools.** The 18 Group A tools alone are 7,558
   characters of planner prompt against a pinned ceiling of 8,500 (it was 7,000 until ADR-046).
   Adding operations to an existing tool is cheaper than adding a tool name. Plan quality and latency
   on the production model have not been measured.
4. **Known open risks, unchanged by this pass:** Group B (`generate_and_run_tests`, `analyze_test_quality`) used to run
   project code in a child process of the gateway; since KAN-201 it runs through `SandboxRunner`
   (a server-side sandbox or the paired desktop) and has not been run live (GAP-066); `dev_server_manager` and
   `browser_subagent` need `aura_hostd` RPCs that do not exist; six `tools/open` modules stay
   unexposed on purpose.
5. **Gap found and closed here:** the `write_files` confirmation card (Part 2).

**Not covered, so the research is not complete:** no comparison with other agent tool catalogues or
the MCP ecosystem, no usage data (the per-tool counts in `aura_tool_calls_total` have not been read
from a live deployment), and nothing about tools added to `main` after the base of this branch.

## Part 2. KAN-20 acceptance check

The ticket's model-facing problems and its user-facing problems are separate lists; each line is
checked against the current code.

### Model-facing

| Claim or requirement | State | Evidence |
|---|---|---|
| `edit_file` points to `cat`; `write_file` says nothing about create-only | **Fixed** | Descriptions rewritten (purpose, arguments, return, when not to use); a test fails on `cat` in any description (`test_tool_surface.py`). |
| Two naming conventions for the same fields (T-18) | **Fixed** | One spelling per concept; `destination` became `destination_path`; `propose_*` payload keys stay camelCase on the wire for the shipped app. |
| Planner prompt cost from descriptions | **Bounded, not solved** | Ceilings are pinned (800/650 per description, 8,500 for Group A). The 4.3K–5.2K token figure in the ticket was not re-measured. |
| `remember_fact` "only things the user stated" lives only in its description | **Fixed by refusal** | The kernel passes a `user_stated` predicate in `ToolContext.metadata` and the tool refuses a fact the user's words do not restate (`tools/builtin.py`, `kernel.py::_user_stated`, `tests/unit/test_agent_audit_remaining.py`, `test_remember_fact_grounding.py`). |
| `remember_fact` provenance tag `user_stated` / `model_inferred`, ranked differently at recall | **Not built, and not needed for the criterion** | The acceptance criterion allows "refused *or* stored with `confidence < 0.5` and tagged `model_inferred`"; the tool refuses. A fact the model inferred is never stored, so there is nothing to rank. If inferred memories are ever wanted, that is a new decision. |

### User-facing

| Claim or requirement | State | Evidence |
|---|---|---|
| Chip has icons for tools that are never registered | **Not accurate as written** | The curated icons are for `list_files`, `read_file`, `fetch_url` and `get_weather`. Each is a real tool that registers when its setting is on (see Part 1), so a default build omits them without them being dead. A chip appears for whatever tool name the stream reports. |
| Chips and cards driven by `GET /api/v3/tools`; the app has no caller (T-17) | **Built** | `tool_catalog_repository.dart` calls `/api/v3/tools`; a chip takes its icon from the catalog category and its description as tooltip, and approval-gated tools are marked. Tests: `test/tool_catalog_ui_test.dart`. |
| Confirmation card has no `write_files` case | **Fixed in this change** | New `_WriteFilesSummary` in `engineer_confirmation_card.dart`: a count heading, each whole-file write as a file view, each edit as a diff. New strings `chatConfirmWriteFiles` in `app_en.arb` and `app_ar.arb` (Arabic uses the plural forms the neighbouring strings use), generated files regenerated. |
| Failed Engineer runs shown green | **Fixed** | The tile is tinted and outlined in the danger colour, says "failed" in words with its own icon, and the detail sheet shows the status in red (`engineer_history_page.dart`; group "engineer history: a failed run is red" in `tool_catalog_ui_test.dart`). |

### Acceptance criteria

| Criterion | Result |
|---|---|
| A test asserts every registered description is at most N characters and uses the agreed field names | Met: `tests/unit/test_tool_surface.py`. |
| `remember_fact` with a fact absent from the user message is refused or stored `model_inferred` | Met by refusal (above). |
| Widget test: one chip per registered tool, none for unregistered | **Partly met.** The chip's catalog behaviour is tested; there is no test that a chip is *withheld* for a name the catalog does not list, because the widget deliberately still renders a generic chip for it ("a newly added backend tool never breaks this widget"). That is a design choice the ticket's wording contradicts; I did not change it. |
| Widget test: a `write_files` confirmation card | Met: two tests added to `test/engineer_confirmation_card_test.dart` (a mixed write-and-edit batch, and an argument with no readable operations). |
| Widget test: a failed run shown in red | Met (above). |

## Verification

* `flutter analyze`: no issues. `flutter test` on `engineer_confirmation_card_test.dart`,
  `tool_catalog_ui_test.dart` and `chat_widgets_test.dart`: 54 passed. Flutter 3.44.6 (the CI pin),
  fetched for this run.
* Backend counts in Part 1 are from building the container in the locked virtual environment.
* Full `flutter test` on this change: 1,489 passed, 4 skipped, 0 failed.
* **Not run:** a device or screen-reader check (the host is headless); a live `GET /api/v3/tools`;
  the full backend suite (the backend side of this change is a report only). CI has not run on this
  change.
