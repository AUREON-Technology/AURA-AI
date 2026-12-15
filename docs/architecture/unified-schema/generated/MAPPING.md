# PDF <-> repository mapping (generated)

59 PDF table definitions; 127 repository tables at `0064` (baseline 93 at `0058`).

## PDF definition -> repository

| Ref | PDF table | Disposition | Repository table(s) | New in this change | Note |
|---|---|---|---|---|---|
| T-001 | `users` | retain | `users` | - | Plaintext email/role/profile as in the repository; status, idp_subject and archive columns added in 0059. |
| T-002 | `devices` | split | `aura_push_devices`, `aura_remote_links`, `aura_devices` | `aura_devices` | Push tokens and remote links stay; aura_devices (0061) is the registry with public key. |
| T-003 | `settings` | split | `aura_user_model_settings`, `aura_notification_settings` | - | Two typed plaintext tables instead of one encrypted blob. |
| T-004 | `organizations` | create | `aura_organizations` | `aura_organizations` | 0059. |
| T-005 | `organization_members` | create | `aura_organization_members` | `aura_organization_members` | 0059; seats counted by seat_state. |
| T-006 | `workspaces` | rename | `aura_workspaces` | - | Gains organization_id, archive columns, web-search policy (0059). |
| T-007 | `workspace_members` | rename | `aura_workspace_members` | - |  |
| T-008 | `projects` | retain | `projects`, `aura_code_projects` | `aura_code_projects` | projects keeps its productivity meaning; the PDF's code project is aura_code_projects (0061). |
| T-009 | `files` | create | `aura_files` | `aura_files` | 0061; path sealed, blind index for uniqueness. |
| T-010 | `file_versions` | create | `aura_file_versions` | `aura_file_versions` | 0061; immutable, retention by job. |
| T-011 | `sync_operations` | create | `aura_sync_operations` | `aura_sync_operations` | 0061; idempotent save attempts. |
| T-012 | `ai_actions` | merge | `aura_agent_runs` | - | The run is the durable unit. |
| T-013 | `conversations` | retain | `conversations` | - |  |
| T-014 | `messages` | extend | `messages` | - | Composite FK to conversations added (0061). |
| T-015 | `assets` | create | `aura_assets` | `aura_assets` | 0061. |
| T-016 | `message_assets` | create | `aura_message_assets` | `aura_message_assets` | 0061. |
| T-017 | `memory_items` | merge | `aura_memories`, `memories` | - | Stable item_id, consent and state columns on aura_memories (0059). |
| T-018 | `memory_revisions` | merge | `aura_memories` | - | Revision chain kept in aura_memories (item_id + revision). |
| T-019 | `billing_accounts` | split | `aura_billing_accounts`, `aura_billing_contacts`, `aura_subscriptions` | `aura_billing_accounts` | 0060 adds aura_billing_accounts. |
| T-020 | `plans` | create | `aura_plans` | `aura_plans` | 0060; code remains the fallback. |
| T-021 | `subscriptions` | rename | `aura_subscriptions`, `aura_subscription_periods` | `aura_subscription_periods` | PK workspace_id kept; history in aura_subscription_periods (0060). |
| T-022 | `invoices` | create | `aura_invoices` | `aura_invoices` | 0060; gapless numbering pending finance confirmation. |
| T-023 | `payment_methods` | create | `aura_payment_methods` | `aura_payment_methods` | 0060; tokens only. |
| T-024 | `payment_transactions` | rename | `aura_payments`, `aura_payment_currency_attestations` | `aura_payment_currency_attestations` | Currency, invoice link, refund guard; attestation table for historical currency (0060). |
| T-025 | `billing_webhook_events` | rename | `aura_store_events` | - |  |
| T-026 | `action_events` | rename | `aura_audit_events` | - | workspace_id, request_id, archive_id added (0063). |
| T-027 | `action_approvals` | split | `aura_approvals`, `aura_tool_approvals` | - | Audit links added (0063). |
| T-028 | `analysis_runs` | create | `aura_analysis_runs` | `aura_analysis_runs` | 0062. |
| T-029 | `sources` | rename | `aura_knowledge_sources` | - |  |
| T-030 | `source_snapshots` | create | `aura_source_snapshots` | `aura_source_snapshots` | 0062. |
| T-031 | `documents` | rename | `aura_documents` | - |  |
| T-032 | `knowledge_chunks` | rename | `aura_chunks` | - |  |
| T-033 | `claims` | create | `aura_claims` | `aura_claims` | 0062. |
| T-034 | `claim_evidence` | create | `aura_claim_evidence` | `aura_claim_evidence` | 0062; public-only trigger. |
| T-035 | `knowledge_versions` | create | `aura_knowledge_versions` | `aura_knowledge_versions` | 0062. |
| T-036 | `review_events` | create | `aura_review_events` | `aura_review_events` | 0062. |
| T-037 | `ingestion_jobs` | create | `aura_ingestion_jobs` | `aura_ingestion_jobs` | 0062. |
| T-038 | `refresh_jobs` | create | `aura_refresh_jobs` | `aura_refresh_jobs` | 0062. |
| T-039 | `knowledge_analyses` | create | `aura_knowledge_analyses` | `aura_knowledge_analyses` | 0062. |
| T-040 | `change_events` | create | `aura_change_events` | `aura_change_events` | 0062. |
| T-041 | `training_datasets` | create | `aura_training_datasets` | `aura_training_datasets` | 0063. |
| T-042 | `learning_events` | create | `aura_learning_events` | `aura_learning_events` | 0063. |
| T-043 | `aura_shared_conversations` | extend | `aura_shared_conversations` | - | expires_at, revoked_at, revoked_reason (0059). |
| T-044 | `aura_feedback` | retain | `aura_feedback` | - |  |
| T-045 | `aura_engineer_runs` | retain | `aura_engineer_runs` | - |  |
| T-046 | `aura_agent_steps` | retain | `aura_agent_steps` | - |  |
| T-047 | `aura_store_events` | merge | `aura_audit_events` | - | Audit shape shared with T-026. |
| T-048 | `aura_usage_counters` | retain | `aura_usage_counters` | - |  |
| T-049 | `insights` | retain | `insights` | - |  |
| T-050 | `tasks` | retain | `tasks` | - |  |
| T-051 | `github_identities` | retain | `github_identities` | - |  |
| T-052 | `sync_tombstones` | merge | (no table) | - | No table: deleted_at rows are tombstones; the floor is aura_sync_watermarks. |
| T-053 | `sync_watermarks` | create | `aura_sync_watermarks` | `aura_sync_watermarks` | 0061; monotonic via trigger. |
| T-054 | `outbox_events` | rename | `aura_event_outbox` | - | domain_scope, entity_ref, correlation_id, generated state (0063). |
| T-055 | `device_pairings` | split | `aura_remote_links`, `aura_remote_keys` | - |  |
| T-056 | `device_commands` | merge | `aura_remote_commands` | - |  |
| T-057 | `repository_installations` | create | `aura_repository_installations` | `aura_repository_installations` | 0061. |
| T-058 | `upload_sessions` | create | `aura_upload_sessions` | `aura_upload_sessions` | 0061; 24-hour default window. |
| T-059 | `idempotency_keys` | rename | `aura_idempotency_keys` | - | No DDL. Service callers are stored under service:<key name>; proved on a persisted row (tests/load/test_idempotency_service_principal_postgres.py). |

## Repository table -> PDF definition

| Repository table | Group | PDF definition(s) | New in this change |
|---|---|---|---|
| `aura_adaptation_blueprint_active` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_adaptation_blueprints` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_adaptation_twin_elements` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_adaptation_twin_versions` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_agent_runs` | Agents, approvals and audit | T-012 `ai_actions` |  |
| `aura_agent_steps` | Agents, approvals and audit | T-046 `aura_agent_steps` |  |
| `aura_agent_workspaces` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_analysis_runs` | Shared knowledge | T-028 `analysis_runs` | yes |
| `aura_approvals` | Agents, approvals and audit | T-027 `action_approvals` |  |
| `aura_archive_holds` | Archive | none (to be added to the PDF) | yes |
| `aura_archive_objects` | Archive | none (to be added to the PDF) | yes |
| `aura_archive_requests` | Archive | none (to be added to the PDF) | yes |
| `aura_archives` | Archive | none (to be added to the PDF) | yes |
| `aura_assets` | Conversations and memory | T-015 `assets` | yes |
| `aura_audit_events` | Agents, approvals and audit | T-026 `action_events`, T-047 `aura_store_events` |  |
| `aura_billing_accounts` | Billing | T-019 `billing_accounts` | yes |
| `aura_billing_contacts` | Billing | T-019 `billing_accounts` |  |
| `aura_change_events` | Shared knowledge | T-040 `change_events` | yes |
| `aura_chunks` | Shared knowledge | T-032 `knowledge_chunks` |  |
| `aura_claim_evidence` | Shared knowledge | T-034 `claim_evidence` | yes |
| `aura_claims` | Shared knowledge | T-033 `claims` | yes |
| `aura_cloud_consents` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_cloud_sandboxes` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_cloud_sessions` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_code_projects` | Files, projects and sync | T-008 `projects` | yes |
| `aura_connector_credentials` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_connectors` | Adaptation (Track AP) | none (to be added to the PDF) |  |
| `aura_control_changes` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_control_leases` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_control_platforms` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_control_step_up` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_corpus_revisions` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_custom_agents` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_devices` | Devices and remote control | T-002 `devices` | yes |
| `aura_documents` | Shared knowledge | T-031 `documents` |  |
| `aura_engineer_consents` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_engineer_runs` | Agents, approvals and audit | T-045 `aura_engineer_runs` |  |
| `aura_event_outbox` | Files, projects and sync | T-054 `outbox_events` |  |
| `aura_experiment_runs` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_experiments` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_feedback` | Conversations and memory | T-044 `aura_feedback` |  |
| `aura_file_versions` | Files, projects and sync | T-010 `file_versions` | yes |
| `aura_files` | Files, projects and sync | T-009 `files` | yes |
| `aura_finetune_jobs` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_generated_documents` | Files, projects and sync | none (to be added to the PDF) |  |
| `aura_graph_entities` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_entity_aliases` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_entity_provenance` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_entity_types` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_relation_provenance` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_relation_types` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_graph_relations` | Shared knowledge | none (to be added to the PDF) |  |
| `aura_idempotency_keys` | Files, projects and sync | T-059 `idempotency_keys` |  |
| `aura_ingestion_jobs` | Shared knowledge | T-037 `ingestion_jobs` | yes |
| `aura_invoices` | Billing | T-022 `invoices` | yes |
| `aura_knowledge_analyses` | Shared knowledge | T-039 `knowledge_analyses` | yes |
| `aura_knowledge_sources` | Shared knowledge | T-029 `sources` |  |
| `aura_knowledge_versions` | Shared knowledge | T-035 `knowledge_versions` | yes |
| `aura_learning_events` | Learning and model operations | T-042 `learning_events` | yes |
| `aura_memories` | Conversations and memory | T-017 `memory_items`, T-018 `memory_revisions` |  |
| `aura_message_assets` | Conversations and memory | T-016 `message_assets` | yes |
| `aura_model_versions` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_notification_settings` | Devices and remote control | T-003 `settings` |  |
| `aura_notifications` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_organization_members` | Identity and tenancy | T-005 `organization_members` | yes |
| `aura_organizations` | Identity and tenancy | T-004 `organizations` | yes |
| `aura_osv_advisories` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_osv_sync` | Learning and model operations | none (to be added to the PDF) |  |
| `aura_payment_currency_attestations` | Billing | T-024 `payment_transactions` | yes |
| `aura_payment_methods` | Billing | T-023 `payment_methods` | yes |
| `aura_payments` | Billing | T-024 `payment_transactions` |  |
| `aura_personal_os_records` | Files, projects and sync | none (to be added to the PDF) |  |
| `aura_plans` | Billing | T-020 `plans` | yes |
| `aura_price_versions` | Billing | none (to be added to the PDF) |  |
| `aura_prompt_pins` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_push_devices` | Devices and remote control | T-002 `devices` |  |
| `aura_refresh_jobs` | Shared knowledge | T-038 `refresh_jobs` | yes |
| `aura_remote_attempts` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_remote_commands` | Devices and remote control | T-056 `device_commands` |  |
| `aura_remote_events` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_remote_files` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_remote_keys` | Devices and remote control | T-055 `device_pairings` |  |
| `aura_remote_links` | Devices and remote control | T-002 `devices`, T-055 `device_pairings` |  |
| `aura_remote_projects` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_remote_sessions` | Devices and remote control | none (to be added to the PDF) |  |
| `aura_repository_installations` | Files, projects and sync | T-057 `repository_installations` | yes |
| `aura_review_events` | Shared knowledge | T-036 `review_events` | yes |
| `aura_sales` | Billing | none (to be added to the PDF) |  |
| `aura_sandbox_usage` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_service_keys` | Identity and tenancy | none (to be added to the PDF) |  |
| `aura_shared_conversations` | Conversations and memory | T-043 `aura_shared_conversations` |  |
| `aura_skill_proposals` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_source_snapshots` | Shared knowledge | T-030 `source_snapshots` | yes |
| `aura_store_bindings` | Billing | none (to be added to the PDF) |  |
| `aura_store_events` | Billing | T-025 `billing_webhook_events` |  |
| `aura_subscription_periods` | Billing | T-021 `subscriptions` | yes |
| `aura_subscriptions` | Billing | T-019 `billing_accounts`, T-021 `subscriptions` |  |
| `aura_sync_operations` | Files, projects and sync | T-011 `sync_operations` | yes |
| `aura_sync_state` | Files, projects and sync | none (to be added to the PDF) |  |
| `aura_sync_watermarks` | Files, projects and sync | T-053 `sync_watermarks` | yes |
| `aura_tool_approvals` | Agents, approvals and audit | T-027 `action_approvals` |  |
| `aura_tool_usage` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_training_datasets` | Learning and model operations | T-041 `training_datasets` | yes |
| `aura_turn_telemetry` | Conversations and memory | none (to be added to the PDF) |  |
| `aura_upload_sessions` | Files, projects and sync | T-058 `upload_sessions` | yes |
| `aura_usage_counters` | Billing | T-048 `aura_usage_counters` |  |
| `aura_user_data_keys` | Identity and tenancy | none (to be added to the PDF) |  |
| `aura_user_model_settings` | Agents, approvals and audit | T-003 `settings` |  |
| `aura_user_skills` | Agents, approvals and audit | none (to be added to the PDF) |  |
| `aura_user_token_limits` | Identity and tenancy | none (to be added to the PDF) |  |
| `aura_workspace_discounts` | Billing | none (to be added to the PDF) |  |
| `aura_workspace_entitlements` | Identity and tenancy | none (to be added to the PDF) |  |
| `aura_workspace_invites` | Identity and tenancy | none (to be added to the PDF) |  |
| `aura_workspace_members` | Identity and tenancy | T-007 `workspace_members` |  |
| `aura_workspaces` | Identity and tenancy | T-006 `workspaces` |  |
| `calendar_events` | Files, projects and sync | none (to be added to the PDF) |  |
| `conversations` | Conversations and memory | T-013 `conversations` |  |
| `finance_records` | Files, projects and sync | none (to be added to the PDF) |  |
| `github_identities` | Files, projects and sync | T-051 `github_identities` |  |
| `goals` | Files, projects and sync | none (to be added to the PDF) |  |
| `health_records` | Files, projects and sync | none (to be added to the PDF) |  |
| `insights` | Files, projects and sync | T-049 `insights` |  |
| `memories` | Conversations and memory | T-017 `memory_items` |  |
| `messages` | Conversations and memory | T-014 `messages` |  |
| `projects` | Files, projects and sync | T-008 `projects` |  |
| `tasks` | Files, projects and sync | T-050 `tasks` |  |
| `users` | Identity and tenancy | T-001 `users` |  |
