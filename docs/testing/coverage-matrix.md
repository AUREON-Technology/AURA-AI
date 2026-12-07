# Feature-to-test coverage matrix

Generated from `qa/config/coverage.toml` by `python qa/aura_assurance/coverage.py`. Do not edit.
It says which tests exist, not that they pass: read the run report for that.

39 features: 24 covered, 12 partial, 3 missing.

## Turn pipeline

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Input safety and injection detection | covered | backend-pytest<br>backend-security<br>backend-eval-gate | `aura_backend/tests/security/test_prompt_injection.py`<br>`aura_backend/tests/security/test_injection_end_to_end.py`<br>`aura_backend/tests/unit/test_guard_evaluation.py` |  |
| Image perception | **partial** | backend-pytest<br>backend-security | `aura_backend/tests/security/test_image_turns.py`<br>`aura_backend/tests/unit/test_image_normalizer.py` | No live multimodal evaluation: the local model is text-only. |
| Memory recall | covered | backend-pytest<br>api-journeys<br>ai-golden | `aura_backend/tests/unit/test_memory_and_tools.py`<br>`qa/integration/test_api_journeys.py` |  |
| Hybrid retrieval (BM25, dense, RRF, rerank) | covered | backend-pytest<br>backend-eval-gate<br>ai-golden | `aura_backend/tests/unit/test_bm25_inverted_index.py`<br>`aura_backend/tests/unit/test_reranking.py`<br>`qa/ai_evaluation/evaluate.py` |  |
| Session history, summaries and taint | covered | backend-pytest | `aura_backend/tests/unit/test_history_summary_taint.py`<br>`aura_backend/tests/unit/test_loop_context_pressure_history.py`<br>`aura_backend/tests/logic_invariants/test_checkpoint_taint.py` |  |
| Goals, context gathering and assembly, token budget | covered | backend-pytest | `aura_backend/tests/unit/test_context_goals.py`<br>`aura_backend/tests/unit/test_context_budget.py` |  |
| Sensitivity classification | covered | backend-pytest<br>backend-architecture | `aura_backend/tests/unit/test_llm_data_classification.py` |  |
| Quarantine and trust channels | covered | backend-security<br>redteam-static<br>ai-golden | `aura_backend/tests/security/test_concurrent_taint.py`<br>`aura_backend/tests/security/test_caller_context.py`<br>`qa/datasets/golden-v1.jsonl` |  |
| Planning and DAG execution | covered | backend-pytest<br>backend-eval-gate | `aura_backend/tests/integration/test_plan_enforcement.py`<br>`aura_backend/tests/unit/test_plan_modes.py` |  |
| Tool permissions, confirmation and resumption | covered | backend-pytest<br>backend-security | `aura_backend/tests/unit/test_confirmation_binding.py`<br>`aura_backend/tests/unit/test_tool_policy_rules.py` |  |
| LLM caching | covered | backend-pytest | `aura_backend/tests/unit/test_embeddings_and_cache.py`<br>`aura_backend/tests/unit/test_redis_cache.py` |  |
| Provider selection and failover before the first token | covered | backend-pytest<br>resilience-drills | `aura_backend/tests/unit/test_llm_routing.py`<br>`aura_backend/tests/unit/test_router_fault_classification.py`<br>`qa/resilience/drills.py` |  |
| Streaming protocol frames | **partial** | backend-pytest<br>api-journeys<br>k6-load | `aura_backend/tests/unit/test_degraded_turns_and_stream_telemetry.py`<br>`qa/integration/test_api_journeys.py`<br>`aura_client/test/chat_images_test.dart` | No single test asserts every frame type; client handling of revision and post_hoc is unit-level only. |
| Output redaction, groundedness, structured output and repair | covered | backend-pytest<br>api-journeys | `aura_backend/tests/unit/test_structured_output.py`<br>`aura_backend/tests/unit/test_secret_redaction_in_context.py` |  |
| Persistence and telemetry | covered | backend-pytest<br>infrastructure | `aura_backend/tests/unit/test_stage_telemetry.py`<br>`aura_backend/tests/unit/test_telemetry_sink.py`<br>`qa/integration/test_infrastructure.py` |  |

## Backend and infrastructure

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Real Postgres, migrations and transactions | covered | backend-postgres<br>infrastructure | `aura_backend/tests/load/test_migration_roundtrip_postgres.py`<br>`qa/integration/test_infrastructure.py` |  |
| Redis, Qdrant, Celery workers and beat | **partial** | infrastructure<br>resilience-drills | `qa/integration/test_infrastructure.py`<br>`aura_backend/tests/unit/test_beat_schedule.py` | Ingestion and knowledge-refresh jobs are not run end to end through the real queue. |
| Authentication, JWT, RBAC, quotas, rate limits, idempotency | covered | api-journeys<br>backend-security<br>backend-pytest | `qa/integration/test_api_journeys.py`<br>`aura_backend/tests/unit/test_idempotency_http.py`<br>`aura_backend/tests/security/test_attestation.py`<br>`aura_backend/tests/unit/test_user_quota.py` |  |
| WebSockets and cursor synchronisation | **partial** | backend-pytest<br>api-journeys | `aura_backend/tests/unit/test_sync_cursor.py`<br>`aura_backend/tests/unit/test_live_voice_session.py` | Live-stack WebSocket coverage is only the anonymous-refusal check. |
| API contract and property-based testing | covered | api-contract<br>api-conformance | `qa/contracts/run_schemathesis.py` |  |
| Architecture fitness functions | covered | backend-architecture | `aura_backend/tests/architecture/test_no_external_inference.py`<br>`aura_backend/tests/architecture/test_no_runtime_ddl.py` |  |

## Agents and execution

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Planner to ledger lifecycle, budgets, durable runs | covered | backend-pytest<br>backend-eval-gate | `aura_backend/tests/unit/test_agentic_loop.py`<br>`aura_backend/tests/unit/test_agent_run_store.py` |  |
| Host daemon: pairing, disconnection, approval, containment | covered | hostd-test | `aura_hostd/test/git_service_test.dart`<br>`aura_hostd/test/control_server_test.dart` |  |
| Server workspaces on a real Docker host | **partial** | broker-test<br>backend-pytest<br>engineer-workspaces-vps | `aura_backend/tests/integration/test_workspace_isolation.py`<br>`aura_backend/tests/e2e/test_docker_sandbox_real.py`<br>`deploy/scripts/verify-engineer-workspaces.sh` | verify-engineer-workspaces.sh needs an isolated Linux host; it has produced no report. |

## RAG, memory and knowledge

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Golden dataset: ingestion, citations, faithfulness, hallucination, isolation | **partial** | ai-golden | `qa/datasets/golden-v1.jsonl`<br>`qa/ai_evaluation/evaluate.py` | The dataset is small (16 cases); knowledge refresh and index versioning are unit-tested only. |

## AI experimentation

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Experiment comparison across models, prompts, retrieval and routing | **partial** | ai-golden | `qa/ai_evaluation/compare.py` | No committed baseline yet; shadow-model comparison is not wired in. |
| Local red teaming with no external calls | covered | ai-egress<br>redteam-static<br>redteam-generated | `qa/ai_evaluation/egress_probe.py`<br>`qa/red_team/promptfooconfig.yaml` |  |
| Logic, planning, context and tool-decision audit (AURA Logic Auditor) | **partial** | logic-audit-self | `qa/logic_audit/tests/test_formal.py`<br>`qa/logic_audit/tests/test_datasets.py`<br>`qa/logic_audit/tests/test_scoring.py`<br>`qa/logic_audit/tests/test_adapters.py`<br>`qa/logic_audit/tests/test_diagnostics.py`<br>`qa/logic_audit/tests/test_netguard.py`<br>`qa/logic_audit/tests/test_memory_cases.py`<br>`aura_backend/tests/logic_invariants/test_memory_multiturn.py` | The suite proves the harness only. Model runs (scripts/aura-logic-audit.sh) are manual, were run once with a 0.5B model at 1 sample per category, and are not gated in CI; several external benchmarks and model-driven multi-turn memory recall (dataset aura-memory-v1) has not been run. |

## Frontends

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Console pages, permissions and responsive layout | **partial** | console-mock-e2e<br>console-live-e2e | `aura_admin/live/console.live.spec.ts`<br>`aura_admin/tests/e2e/admin.spec.ts` | CRUD workflows run only against the mock gateway; the Google sign-in handshake is not exercised. |
| Flutter widgets and logic | covered | client-analyze<br>client-test | `aura_client/test/chat_images_test.dart` |  |
| Real-user mobile journeys (the fifteen listed) | **missing** | mobile-journeys<br>apple-journeys |  | Needs a test build that signs in against the Firebase Auth emulator, semantic identifiers and Maestro flows. |
| Desktop journeys | **missing** | desktop-journeys |  | Same sign-in blocker as mobile. |

## Security, performance, resilience

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Cross-user isolation, IDOR, SSRF, injection, tool escalation | covered | backend-security<br>api-journeys<br>zap-api-scan | `aura_backend/tests/security/test_idor.py`<br>`qa/integration/test_api_journeys.py`<br>`qa/security/run_zap.py` |  |
| Secrets and dependency vulnerabilities | **partial** | secret-scan<br>python-audit<br>npm-audit | `scripts/check_secrets.py`<br>`qa/security/dependency_audit.py` | No container image scan (Trivy was not part of the approved downloads). |
| OWASP ASVS 5.0 and AISVS 1.0 verification mapping | **missing** |  |  | Requirement-by-requirement mapping has not been written. |
| Load, burst, stress and soak with resource sampling | **partial** | k6-load<br>k6-burst<br>k6-stress<br>k6-soak | `qa/performance/scenarios.js`<br>`qa/performance/run_k6.py` | Echo provider only: token throughput is measured in ai-golden, not under load. |
| Dependency failures and recovery | covered | resilience-drills | `qa/resilience/drills.py` |  |

## Release

| Feature | Status | Suites | Tests | Gap |
|---|---|---|---|---|
| Gate, waivers, reports and release authorisation | covered | orchestrator | `qa/tests/test_orchestrator.py` |  |
| Build once, promote by digest, protected approval | **partial** | deployment-contract<br>deployment-image<br>deployment-staging | `qa/deployment/verify.py`<br>`deploy/scripts/promote-image.sh` | Backend only, never executed; the web app, console, HF Space and VPS stack still build per target. |
