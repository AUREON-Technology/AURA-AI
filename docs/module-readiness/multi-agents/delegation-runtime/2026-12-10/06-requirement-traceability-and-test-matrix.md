# Requirement traceability and test matrix

Status vocabulary: PASS, GAP, PARTIAL, UNVERIFIABLE, NOT APPLICABLE. No requirement is PASS: nothing was executed against the locked environment, and tests I did not run are not counted as evidence.

| Req | Expected | Current implementation evidence | Status | Gap / risk | Verification needed |
|---|---|---|---|---|---|
| BR-001 | Background children never run side-effecting tools | None. PERSONAL-level writes allowed (`domain/tools.py:253-258`, `tools/records.py:198-205`) | GAP | G-02 | New tests in `test_background_delegation.py` |
| BR-002 | Sync child keeps persona grant, taint still refuses writes | `test_delegation.py`, `test_delegation_inheritance.py` exist (24 and 11 tests) | PARTIAL | Not run in the locked env. Sync-writes-allowed case not pinned | Add the clean-vs-tainted pair, run locked |
| BR-003 | Stop all cancels everything pending (running, queued, scheduled, awaiting approval, plan ready) | `v3.py:2974-3050` has no queue call. `test_task_stop_all.py` covers running only | GAP | G-01 | ASGI test plus two-worker Redis test |
| FR-001 | Per-status counts in the response and the confirm dialog | Neither exists. `agent_stop_all_test.dart` covers the existing dialog | GAP | G-01 | Flutter and backend tests |
| FR-002 | Tasks panel on Windows/Linux | Route excluded (`router.dart:760-782`) | GAP | G-04 | Widget tests, router test, Windows CI, manual desktop run |
| DATA-001 | No unconfirmed 202, no silent drop | Cache errors swallowed, no read-back, record-missing drop (`queue.py:503-507`) | GAP | G-03 | Fault-injection tests, compose parity, Railway check |
| DATA-002 | No 24 h stuck idempotency key | Claim released on in-process exception only | GAP (suspected) | G-09 | Kill-between test |
| SEC-001 | Audit of background refusals | None | GAP | G-02 | With BR-001 |
| SEC-002 | Cancel revokes hold | Not found in code | GAP (suspected) | G-07 | Cancel-then-approve test |
| SEC-003 | Audit of task actions | None in `agent_tasks.py` | GAP | G-06 | Audit assertions |
| SEC-004 | Owner-scoped everything | Owner-keyed stores [V]. `security/test_idor.py:710-759` covers task routes. Handoff via `get_handoff` covered | PARTIAL | `list_handoffs` and pause/resume/redirect cross-user untested. Tests not run by me | Run `test_idor.py`, add the two tests |
| SEC-005 | Run-time membership check | Capabilities only, on approve and retry | GAP (suspected) | G-10 | Remove-member test |
| SEC-006 | Handoff tools tagged | `list_agent_tasks` tagged, handoff tools not | GAP (suspected) | G-15 | Architecture test `test_untrusted_content_tags.py` extension |
| SEC-007 | Encryption decision | OD-03 open | UNVERIFIABLE | G-11 | Decision first |
| INT-001 | Push carries `task_id` and routes | Payload `{type, turn_id, session_id}`. Client routes to a session | GAP | G-05 | Push payload and client tap tests |
| INT-002 | Client uses `unavailable_tools` | No consumer | GAP | G-21 | Client test |
| UX-001 | Confirm, risk flags, consent, localized codes | Detail page confirms. Tile does not. Risk flags unused. Quick-add skips consent | PARTIAL | G-12, G-14, G-19 | Widget tests |
| UX-002 | Live list, no silent cutoff | Detail polls 5 s. List does not. Limit 20 | PARTIAL | G-13 | Widget tests |
| NFR-001 | Flags off at GA, proof set for pilot | Both default off (`settings.py:1390`). The proof set does not exist | PARTIAL | G-02, verification gaps | WP-08 reports |
| NFR-002 | Metrics, parent link | None for system B. No parent run id | GAP | G-17 | Metric tests |
| NFR-003 | Deadline validator | Covers the queue only | GAP | G-18 | Settings test |
| NFR-004 | CAS on queued→running | Plain save (`queue.py:537`) | GAP (suspected) | G-08 | Two-worker race test |
| BR-004 | Depth 1, no custom targets | Behavior holds [V]. No test pins depth above 1, a cycle or custom targets | PARTIAL | G-24 | Pin tests |

## Baseline evidence actually obtained

| Item | Command (from `aura_backend/`) | Result | Caveat |
|---|---|---|---|
| Agent unit and architecture tests | `TESTING=True python -B -m pytest -p no:cacheprovider tests/unit/test_agent_handoff.py tests/unit/test_delegation_controls.py tests/unit/test_agents.py tests/unit/test_agent_tool_integrity.py tests/certification/test_agent_containment.py tests/architecture -rfEs` | 616 passed, 6 deselected, 1 warning, 145 s | Python 3.11.18, installed without `--require-hashes`, `--no-deps`, torch family omitted. Not the locked environment. The 6 deselected are the `cert` tests, **not run** |
| Lock drift check | `scripts/lock_drift.py` | reported no drift for watched packages | Only for the packages installed |

Not run: the full `pytest` suite, the legacy `unittest` tree, the opt-in `-m load` tests, `-m cert` against a live target, `flutter analyze` and `flutter test` (no Flutter SDK in this container), and the admin Playwright tests.
