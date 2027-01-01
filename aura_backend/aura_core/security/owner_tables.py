"""Which Postgres tables hold a person's data, and what happens to each when they leave (KAN-227).

The ``aura_*`` tables key on a plain ``owner_id`` / ``user_id`` text column with **no foreign key to
``users``**, so deleting the ``users`` row reaches only the few that have one (migrations 0019 and
0020). Every other table needs its own erase step, and a table added later without one used to
pass review silently: "Delete my account" answered ``forgotten: true`` while a person's
workspace checkout, push token or invite stayed behind.

This module is the single list. ``tests/architecture/test_owner_tables_registry.py`` enumerates
every table with an owner-like column from the migrations (and, opt-in, from a real migrated
Postgres) and fails unless the table is here, with either the ``_erase_core`` step that removes it,
the cascade that does, or a written reason it stays. KAN-229 reuses the same list for
``/me/export``.

Only data: the stdlib, so the fitness tests can import it without a container.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "OWNER_COLUMNS", "ATTRIBUTION_COLUMNS", "OwnerTable", "OWNER_TABLES", "ERASE_CASCADE",
    "ERASE_STEP", "ERASE_RETAINED", "EXPORT_SECTION", "EXPORT_EXCLUDED", "erase_steps",
    "export_sections",
]

#: Columns that say "this row belongs to one person".
OWNER_COLUMNS = frozenset({
    "owner_id", "user_id", "owner_ref", "owner_key", "shared_by", "personal_owner",
})
#: Columns that only say who did something to a row. A table with one of these and none of the
#: above is still listed, so its retention is a decision on record rather than an oversight.
ATTRIBUTION_COLUMNS = frozenset({
    "created_by", "invited_by", "accepted_by", "registered_by", "pinned_by", "set_by",
    "updated_by", "activated_by", "decided_by", "actor",
})

ERASE_STEP = "step"          # removed by a named ``_erase_core`` step
ERASE_CASCADE = "cascade"    # removed by ``ON DELETE CASCADE`` from the ``users`` row
ERASE_RETAINED = "retained"  # stays, for the written reason

EXPORT_SECTION = "section"   # included in ``/me/export`` as the named bundle section
EXPORT_EXCLUDED = "excluded"  # left out of the export, for the written reason


@dataclass(frozen=True, slots=True)
class OwnerTable:
    table: str
    erase: str            # ERASE_STEP | ERASE_CASCADE | ERASE_RETAINED
    erase_detail: str     # step name, FK description, or the reason it is retained
    export: str = EXPORT_EXCLUDED
    export_detail: str = "not yet classified"


def _t(table: str, erase: str, erase_detail: str, export: str = EXPORT_EXCLUDED,
       export_detail: str = "not yet classified") -> OwnerTable:
    return OwnerTable(table, erase, erase_detail, export, export_detail)


_USERS_FK = "users.auth_subject / users.id foreign key, ON DELETE CASCADE"
_OPERATOR = ("operator or billing attribution: an opaque auth subject on a platform record, no "
             "profile or content; the record belongs to the team or the platform, not the person")

OWNER_TABLES: dict[str, OwnerTable] = {t.table: t for t in (
    # -- aura_core stores with their own erase step --------------------------------------
    _t("aura_memories", ERASE_STEP, "memories"),
    _t("aura_documents", ERASE_STEP, "documents"),
    _t("aura_chunks", ERASE_STEP, "documents"),
    _t("aura_graph_entities", ERASE_STEP, "documents"),
    _t("aura_graph_entity_aliases", ERASE_STEP, "documents"),
    _t("aura_graph_entity_provenance", ERASE_STEP, "documents"),
    _t("aura_graph_relations", ERASE_STEP, "documents"),
    _t("aura_graph_relation_provenance", ERASE_STEP, "documents"),
    _t("aura_knowledge_sources", ERASE_STEP, "knowledge_sources"),
    _t("aura_personal_os_records", ERASE_STEP, "personal_os_records"),
    _t("aura_agent_runs", ERASE_STEP, "agent_runs"),
    _t("aura_agent_steps", ERASE_STEP, "agent_runs"),
    _t("aura_engineer_runs", ERASE_STEP, "agent_runs"),
    _t("aura_agent_workspaces", ERASE_STEP, "cloud_sandboxes"),
    _t("aura_cloud_sandboxes", ERASE_STEP, "cloud_sandboxes"),
    _t("aura_cloud_sessions", ERASE_STEP, "cloud_sessions"),
    _t("aura_cloud_consents", ERASE_STEP, "cloud_consent"),
    _t("aura_engineer_consents", ERASE_STEP, "engineer_consent"),
    _t("aura_sandbox_usage", ERASE_STEP, "sandbox_usage"),
    _t("aura_custom_agents", ERASE_STEP, "custom_agents"),
    _t("aura_agent_schedules", ERASE_STEP, "agent_schedules"),
    _t("aura_agent_schedule_occurrences", ERASE_STEP, "agent_schedules"),
    _t("aura_chat_files", ERASE_STEP, "chat_files"),
    _t("aura_notifications", ERASE_STEP, "notifications"),
    _t("aura_notification_settings", ERASE_STEP, "notification_settings"),
    _t("aura_user_model_settings", ERASE_STEP, "model_settings"),
    _t("aura_tool_approvals", ERASE_STEP, "tool_approvals"),
    _t("aura_push_devices", ERASE_STEP, "push_devices"),
    _t("aura_remote_attempts", ERASE_STEP, "remote_control"),
    _t("aura_remote_commands", ERASE_STEP, "remote_control"),
    _t("aura_remote_events", ERASE_STEP, "remote_control"),
    _t("aura_remote_files", ERASE_STEP, "remote_control"),
    _t("aura_remote_keys", ERASE_STEP, "remote_control"),
    _t("aura_remote_links", ERASE_STEP, "remote_control"),
    _t("aura_remote_projects", ERASE_STEP, "remote_control"),
    _t("aura_remote_sessions", ERASE_STEP, "remote_control"),
    _t("aura_user_token_limits", ERASE_STEP, "token_limits"),
    _t("aura_generated_documents", ERASE_STEP, "generated_documents"),
    _t("aura_generated_file_reports", ERASE_STEP, "generated_documents"),
    _t("aura_user_skills", ERASE_STEP, "skills"),
    _t("aura_skill_proposals", ERASE_STEP, "skills"),
    _t("aura_tool_usage", ERASE_STEP, "tool_usage"),
    _t("aura_tool_preapprovals", ERASE_STEP, "tool_preapprovals"),
    _t("aura_permission_rules", ERASE_STEP, "permission_rules"),
    _t("aura_permission_settings", ERASE_STEP, "permission_rules"),
    _t("aura_feedback", ERASE_STEP, "feedback_deidentified"),
    _t("aura_idempotency_keys", ERASE_STEP, "idempotency_keys"),
    _t("aura_turn_telemetry", ERASE_STEP, "telemetry_owner_turns"),
    _t("aura_shared_conversations", ERASE_STEP, "shared_chats"),
    _t("aura_audit_events", ERASE_STEP, "audit_events_pseudonymised"),
    _t("aura_workspace_invites", ERASE_STEP, "team_memberships_and_invites"),
    _t("aura_workspace_members", ERASE_STEP, "team_memberships_and_invites"),
    # -- removed with the users row ------------------------------------------------------
    _t("aura_user_data_keys", ERASE_CASCADE, _USERS_FK),
    _t("aura_workspaces", ERASE_CASCADE,
       "personal_owner -> users.auth_subject ON DELETE CASCADE; a team workspace is never owned by "
       "an erased sole owner (erase_account refuses with owns_team_workspaces)"),
    _t("tasks", ERASE_CASCADE, _USERS_FK), _t("calendar_events", ERASE_CASCADE, _USERS_FK),
    _t("finance_records", ERASE_CASCADE, _USERS_FK), _t("health_records", ERASE_CASCADE, _USERS_FK),
    _t("memories", ERASE_CASCADE, _USERS_FK), _t("insights", ERASE_CASCADE, _USERS_FK),
    _t("messages", ERASE_CASCADE, _USERS_FK), _t("conversations", ERASE_CASCADE, _USERS_FK),
    _t("projects", ERASE_CASCADE, _USERS_FK), _t("goals", ERASE_CASCADE, _USERS_FK),
    _t("github_identities", ERASE_CASCADE, _USERS_FK),
    _t("users", ERASE_CASCADE, "the row erase_account deletes last"),
    # -- attribution only: kept, with the reason -----------------------------------------
    _t("aura_adaptation_blueprints", ERASE_RETAINED,
       "project-scoped (project_id), platform data; created_by is an operator subject"),
    _t("aura_adaptation_twin_versions", ERASE_RETAINED,
       "project-scoped (project_id), platform data; created_by is an operator subject"),
    _t("aura_adaptation_blueprint_active", ERASE_RETAINED,
       "project-scoped (project_id), platform data; activated_by is an operator subject"),
    _t("aura_adaptation_jobs", ERASE_RETAINED,
       "project-scoped (project_id), platform data; requested_by is an operator subject"),
    _t("aura_adaptation_drift", ERASE_RETAINED,
       "project-scoped (project_id), platform data; decided_by is an operator subject"),
    _t("aura_connectors", ERASE_RETAINED,
       "project-scoped (project_id), platform data; registered_by is an operator subject"),
    _t("aura_adaptation_companies", ERASE_RETAINED,
       "platform data: a named blueprint project, and the id of the team it belongs to (ADR-094); "
       "created_by is an operator subject"),
    _t("aura_adaptation_company_members", ERASE_RETAINED,
       "operator-managed access list: the email is one a Super Admin typed, not tied to the person's "
       "account, and is removed by a Super Admin; kept but unused while the company belongs to a team "
       "(ADR-094); added_by is an operator subject"),
    _t("aura_prompt_pins", ERASE_RETAINED, "operator prompt rollback pins; pinned_by is an operator"),
    _t("aura_approvals", ERASE_RETAINED, "operator approval ledger; decided_by is an operator"),
    _t("aura_control_changes", ERASE_RETAINED, "control-plane change log; actor is an operator"),
    _t("aura_control_step_up", ERASE_RETAINED, "operator step-up challenges, short-lived"),
    _t("aura_price_versions", ERASE_RETAINED, _OPERATOR),
    _t("aura_sales", ERASE_RETAINED, _OPERATOR),
    _t("aura_service_keys", ERASE_RETAINED, "customer API keys belong to the workspace; created_by is an opaque subject"),
    _t("aura_store_bindings", ERASE_RETAINED, _OPERATOR),
    _t("aura_workspace_discounts", ERASE_RETAINED, _OPERATOR),
    _t("aura_billing_contacts", ERASE_RETAINED, "team billing contact; set_by is an opaque subject"),
    _t("aura_workspace_entitlements", ERASE_RETAINED, _OPERATOR),
    _t("aura_plan_tool_caps", ERASE_RETAINED, _OPERATOR),
    _t("aura_plan_limits", ERASE_RETAINED, _OPERATOR),
    _t("aura_client_min_builds", ERASE_RETAINED, _OPERATOR),
    _t("aura_model_choice_policy", ERASE_RETAINED, _OPERATOR),
    _t("aura_care_schedules", ERASE_RETAINED, _OPERATOR),
    _t("aura_care_faults", ERASE_RETAINED, _OPERATOR),
    _t("aura_corpus_revisions", ERASE_RETAINED,
       "one integer revision counter per owner key, read by workers to refresh their lexical "
       "shards; it holds no content, and erasing documents advances it so every worker drops the index"),
)}


_S = EXPORT_SECTION
_X = EXPORT_EXCLUDED
_DERIVED = "derived from the person's documents and rebuilt from them; no content of its own"
_OPS = "operator or platform record, not the person's own data"

#: ``/me/export`` classification of every table above (KAN-229): the bundle section that carries it,
#: or the reason it is left out. ``tests/architecture/test_export_covers_owner_tables.py`` fails when
#: a table is missing here, names a section the bundle does not have, or is excluded without a reason.
_EXPORT: dict[str, tuple[str, str]] = {
    "aura_memories": (_S, "memories"),
    "aura_documents": (_S, "knowledge_documents"),
    "aura_chunks": (_X, "the document text, served by /knowledge/documents/{id}; chunks are its pieces"),
    "aura_graph_entities": (_X, _DERIVED), "aura_graph_entity_aliases": (_X, _DERIVED),
    "aura_graph_entity_provenance": (_X, _DERIVED), "aura_graph_relations": (_X, _DERIVED),
    "aura_graph_relation_provenance": (_X, _DERIVED),
    "aura_knowledge_sources": (_S, "knowledge_sources"),
    "aura_personal_os_records": (_X, "legacy table drained into the synced tables (ADR-032); exported from there"),
    "aura_agent_runs": (_X, "Engineer run ledger (tool calls and outcomes): shown in the app's Engineer tab, not yet in the bundle"),
    "aura_agent_steps": (_X, "steps of the Engineer run ledger above"),
    "aura_engineer_runs": (_X, "Engineer run ledger: shown in the app's Engineer tab, not yet in the bundle"),
    "aura_agent_workspaces": (_S, "agent_workspaces"),
    "aura_cloud_sandboxes": (_X, "runtime handle of a workspace at the sandbox vendor; no personal content (the workspace is exported)"),
    "aura_cloud_sessions": (_S, "cloud_sessions"),
    "aura_cloud_consents": (_S, "consents"),
    "aura_engineer_consents": (_S, "consents"),
    "aura_sandbox_usage": (_X, "usage figures: GET /me/usage"),
    "aura_custom_agents": (_S, "custom_agents"),
    "aura_agent_schedules": (_S, "agent_schedules"),
    "aura_agent_schedule_occurrences": (_S, "agent_schedules"),
    "aura_chat_files": (_X, "text read from files the person attached to a chat; the person keeps "
                        "the files themselves, and the chat's messages are exported from the "
                        "app"),
    "aura_notifications": (_S, "notifications"),
    "aura_notification_settings": (_S, "notification_settings"),
    "aura_user_model_settings": (_S, "model_settings"),
    "aura_tool_approvals": (_S, "approvals"),
    "aura_push_devices": (_S, "push_devices"),
    **{t: (_X, "pairing keys and command history of remote control: key material and device telemetry; the paired phones are listed in the app")
       for t in ("aura_remote_attempts", "aura_remote_commands", "aura_remote_events", "aura_remote_files",
                 "aura_remote_keys", "aura_remote_links", "aura_remote_projects", "aura_remote_sessions")},
    "aura_user_token_limits": (_X, "an operator-set limit, not the person's data; limits are shown with /me/usage"),
    "aura_generated_documents": (_S, "generated_documents"),
    "aura_generated_file_reports": (_X, "review records of made files (a report or a safety refusal); the files themselves are in generated_documents"),
    "aura_user_skills": (_S, "skills"),
    "aura_skill_proposals": (_S, "skill_proposals"),
    "aura_tool_preapprovals": (_S, "tool_preapprovals"),
    "aura_permission_rules": (_S, "permission_rules"),
    "aura_permission_settings": (_S, "permission_rules"),
    "aura_tool_usage": (_X, "per-day call counters, no content: usage is GET /me/usage"),
    "aura_feedback": (_S, "feedback"),
    "aura_idempotency_keys": (_X, "replay cache for retried requests; holds copies of responses that are in other sections, and expires"),
    "aura_turn_telemetry": (_X, "pseudonymous usage telemetry keyed by an HMAC reference, not by the person's id"),
    "aura_shared_conversations": (_S, "shared_chats"),
    "aura_audit_events": (_X, "security record kept for accountability; available through the operator, not self-service"),
    "aura_workspace_invites": (_X, "holds other people's email addresses (the invitee's)"),
    "aura_workspace_members": (_S, "team_memberships"),
    "aura_user_data_keys": (_X, "key material: a key inside a download would defeat the sealing it provides"),
    "aura_workspaces": (_S, "team_memberships"),
    "tasks": (_S, "synced_tasks"), "calendar_events": (_S, "synced_calendar_events"),
    "finance_records": (_S, "synced_finance_records"), "health_records": (_S, "synced_health_records"),
    "memories": (_S, "synced_memories"), "insights": (_S, "synced_insights"),
    "messages": (_S, "synced_messages"), "conversations": (_S, "synced_conversations"),
    "projects": (_S, "synced_projects"), "goals": (_S, "synced_goals"),
    "github_identities": (_X, "OAuth tokens (secrets); the linked GitHub login is shown in Settings"),
    "users": (_S, "account"),
}
_EXPORT.update({
    t: (_X, _OPS) for t in (
        "aura_adaptation_blueprints", "aura_adaptation_twin_versions", "aura_adaptation_blueprint_active",
        "aura_adaptation_jobs", "aura_adaptation_drift", "aura_connectors", "aura_adaptation_companies",
        "aura_adaptation_company_members", "aura_prompt_pins", "aura_approvals", "aura_control_changes",
        "aura_control_step_up", "aura_price_versions", "aura_sales", "aura_service_keys",
        "aura_store_bindings", "aura_workspace_discounts", "aura_billing_contacts",
        "aura_workspace_entitlements", "aura_plan_tool_caps", "aura_plan_limits", "aura_client_min_builds",
        "aura_care_schedules", "aura_care_faults",
        "aura_model_choice_policy", "aura_corpus_revisions",
    )
})

OWNER_TABLES = {
    name: OwnerTable(t.table, t.erase, t.erase_detail, *_EXPORT.get(name, (EXPORT_EXCLUDED, "not yet classified")))
    for name, t in OWNER_TABLES.items()
}


def export_sections() -> frozenset[str]:
    """Every bundle section the registry says carries a table."""
    return frozenset(t.export_detail for t in OWNER_TABLES.values() if t.export == EXPORT_SECTION)


def erase_steps() -> frozenset[str]:
    """Every ``_erase_core`` step name the registry relies on."""
    return frozenset(t.erase_detail for t in OWNER_TABLES.values() if t.erase == ERASE_STEP)
