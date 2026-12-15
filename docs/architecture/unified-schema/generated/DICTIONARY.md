# JERA unified schema: data dictionary (generated)

Generated from the migrated PostgreSQL 16.15 catalog at Alembic revision `0064`: **127 tables, 1186 columns, 126 primary keys, 105 foreign keys, 22 unique constraints, 302 check constraints, 312 indexes, 9 triggers.** Do not edit by hand: run `python scripts/schema_docs.py` (see the README beside this file).

## Identity and tenancy (10 tables)

### `aura_organization_members`

PDF definition: T-005 `organization_members`

| Column | Type | Null | Default |
|---|---|---|---|
| `organization_id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `role` | `text` | NOT NULL |  |
| `seat_state` | `text` | NOT NULL | `'unassigned'::text` |
| `joined_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `ended_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_organization_members_role_check` (CHECK): `CHECK ((role = ANY (ARRAY['owner'::text, 'admin'::text, 'member'::text, 'billing'::text])))`
- `aura_organization_members_seat_state_check` (CHECK): `CHECK ((seat_state = ANY (ARRAY['assigned'::text, 'unassigned'::text, 'suspended'::text])))`
- `aura_organization_members_user_id_check` (CHECK): `CHECK ((length(user_id) > 0))`
- `aura_organization_members_organization_id_fkey` (FOREIGN KEY): `FOREIGN KEY (organization_id) REFERENCES aura_organizations(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_organization_members_pkey` (PRIMARY KEY): `PRIMARY KEY (organization_id, user_id)`

Indexes:

- `aura_organization_members_pkey`: `CREATE UNIQUE INDEX aura_organization_members_pkey ON public.aura_organization_members USING btree (organization_id, user_id)`
- `ix_aura_organization_members_seats`: `CREATE INDEX ix_aura_organization_members_seats ON public.aura_organization_members USING btree (organization_id, seat_state) WHERE (ended_at IS NULL)`
- `ix_aura_organization_members_user`: `CREATE INDEX ix_aura_organization_members_user ON public.aura_organization_members USING btree (user_id)`

### `aura_organizations`

PDF definition: T-004 `organizations`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL | `'active'::text` |
| `web_search_enabled` | `boolean` | NOT NULL | `true` |
| `created_by` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_organizations_created_by_check` (CHECK): `CHECK ((length(created_by) > 0))`
- `aura_organizations_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_organizations_name_check` (CHECK): `CHECK ((length(name) > 0))`
- `aura_organizations_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['active'::text, 'suspended'::text, 'closed'::text])))`
- `aura_organizations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_organizations_pkey`: `CREATE UNIQUE INDEX aura_organizations_pkey ON public.aura_organizations USING btree (id)`

### `aura_service_keys`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `key_id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `routes` | `text[]` | NOT NULL |  |
| `rate_per_minute` | `integer` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `revoked_at` | `timestamp with time zone` | null |  |
| `revoked_by` | `text` | null |  |

Constraints:

- `aura_service_keys_digest_check` (CHECK): `CHECK ((digest ~~ 'sha256:%'::text))`
- `aura_service_keys_key_id_check` (CHECK): `CHECK ((key_id ~ '^[0-9a-f]{16}$'::text))`
- `aura_service_keys_rate_per_minute_check` (CHECK): `CHECK (((rate_per_minute >= 1) AND (rate_per_minute <= 600)))`
- `aura_service_keys_pkey` (PRIMARY KEY): `PRIMARY KEY (key_id)`

Indexes:

- `aura_service_keys_pkey`: `CREATE UNIQUE INDEX aura_service_keys_pkey ON public.aura_service_keys USING btree (key_id)`

### `aura_user_data_keys`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `kid` | `text` | NOT NULL |  |
| `wrapped_key` | `text` | NOT NULL |  |
| `kek_id` | `text` | null |  |
| `status` | `text` | NOT NULL | `'primary'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_user_data_keys_kid_check` (CHECK): `CHECK ((kid ~ '^[0-9a-f]{8}$'::text))`
- `aura_user_data_keys_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['primary'::text, 'decrypt_only'::text])))`
- `aura_user_data_keys_owner_id_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id) REFERENCES users(auth_subject) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_user_data_keys_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, kid)`

Indexes:

- `aura_user_data_keys_pkey`: `CREATE UNIQUE INDEX aura_user_data_keys_pkey ON public.aura_user_data_keys USING btree (owner_id, kid)`
- `uq_aura_user_data_keys_primary`: `CREATE UNIQUE INDEX uq_aura_user_data_keys_primary ON public.aura_user_data_keys USING btree (owner_id) WHERE (status = 'primary'::text)`

### `aura_user_token_limits`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `user_id` | `text` | NOT NULL |  |
| `tokens_per_month` | `bigint` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_by` | `text` | NOT NULL |  |

Constraints:

- `aura_user_token_limits_tokens_per_month_check` (CHECK): `CHECK ((tokens_per_month >= 0))`
- `aura_user_token_limits_user_id_check` (CHECK): `CHECK ((length(user_id) > 0))`
- `aura_user_token_limits_pkey` (PRIMARY KEY): `PRIMARY KEY (user_id)`

Indexes:

- `aura_user_token_limits_pkey`: `CREATE UNIQUE INDEX aura_user_token_limits_pkey ON public.aura_user_token_limits USING btree (user_id)`

### `aura_workspace_entitlements`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `plan_id` | `text` | NOT NULL |  |
| `seats` | `integer` | NOT NULL |  |
| `source` | `text` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_by` | `text` | NOT NULL |  |

Constraints:

- `aura_workspace_entitlements_seats_check` (CHECK): `CHECK ((seats >= 1))`
- `aura_workspace_entitlements_source_check` (CHECK): `CHECK ((source = ANY (ARRAY['manual'::text, 'subscription'::text])))`
- `aura_workspace_entitlements_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspace_entitlements_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id)`

Indexes:

- `aura_workspace_entitlements_pkey`: `CREATE UNIQUE INDEX aura_workspace_entitlements_pkey ON public.aura_workspace_entitlements USING btree (workspace_id)`

### `aura_workspace_invites`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `invite_id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `email` | `text` | NOT NULL |  |
| `role` | `text` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |
| `accepted_at` | `timestamp with time zone` | null |  |
| `accepted_by` | `text` | null |  |

Constraints:

- `aura_workspace_invites_digest_check` (CHECK): `CHECK ((digest ~ '^[0-9a-f]{64}$'::text))`
- `aura_workspace_invites_invite_id_check` (CHECK): `CHECK ((invite_id ~ '^[0-9a-f]{16}$'::text))`
- `aura_workspace_invites_role_check` (CHECK): `CHECK ((role = ANY (ARRAY['admin'::text, 'member'::text])))`
- `aura_workspace_invites_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspace_invites_pkey` (PRIMARY KEY): `PRIMARY KEY (invite_id)`

Indexes:

- `aura_workspace_invites_pkey`: `CREATE UNIQUE INDEX aura_workspace_invites_pkey ON public.aura_workspace_invites USING btree (invite_id)`
- `ix_aura_workspace_invites_workspace`: `CREATE INDEX ix_aura_workspace_invites_workspace ON public.aura_workspace_invites USING btree (workspace_id)`

### `aura_workspace_members`

PDF definition: T-007 `workspace_members`

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `role` | `text` | NOT NULL |  |
| `invited_by` | `text` | null |  |
| `joined_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `email` | `text` | null |  |

Constraints:

- `aura_workspace_members_role_check` (CHECK): `CHECK ((role = ANY (ARRAY['owner'::text, 'admin'::text, 'member'::text])))`
- `aura_workspace_members_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(auth_subject) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspace_members_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspace_members_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id, user_id)`

Indexes:

- `aura_workspace_members_pkey`: `CREATE UNIQUE INDEX aura_workspace_members_pkey ON public.aura_workspace_members USING btree (workspace_id, user_id)`
- `ix_aura_workspace_members_user`: `CREATE INDEX ix_aura_workspace_members_user ON public.aura_workspace_members USING btree (user_id)`
- `uq_aura_workspace_members_owner`: `CREATE UNIQUE INDEX uq_aura_workspace_members_owner ON public.aura_workspace_members USING btree (workspace_id) WHERE (role = 'owner'::text)`

### `aura_workspaces`

PDF definition: T-006 `workspaces`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `personal_owner` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `organization_id` | `text` | null |  |
| `archived_at` | `timestamp with time zone` | null |  |
| `archive_id` | `text` | null |  |
| `web_search_enabled` | `boolean` | null |  |

Constraints:

- `aura_workspaces_archive_pair` (CHECK): `CHECK (((archived_at IS NULL) = (archive_id IS NULL)))`
- `aura_workspaces_check` (CHECK): `CHECK (((kind = 'personal'::text) = (personal_owner IS NOT NULL)))`
- `aura_workspaces_check1` (CHECK): `CHECK (((personal_owner IS NULL) OR (personal_owner = created_by)))`
- `aura_workspaces_id_check` (CHECK): `CHECK ((id ~ '^[0-9a-f]{32}$'::text))`
- `aura_workspaces_kind_check` (CHECK): `CHECK ((kind = ANY (ARRAY['personal'::text, 'team'::text])))`
- `aura_workspaces_org_is_team` (CHECK): `CHECK (((organization_id IS NULL) OR (kind = 'team'::text)))`
- `aura_workspaces_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspaces_organization_fkey` (FOREIGN KEY): `FOREIGN KEY (organization_id) REFERENCES aura_organizations(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspaces_personal_owner_fkey` (FOREIGN KEY): `FOREIGN KEY (personal_owner) REFERENCES users(auth_subject) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspaces_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_workspaces_personal_owner_key` (UNIQUE): `UNIQUE (personal_owner)`

Indexes:

- `aura_workspaces_personal_owner_key`: `CREATE UNIQUE INDEX aura_workspaces_personal_owner_key ON public.aura_workspaces USING btree (personal_owner)`
- `aura_workspaces_pkey`: `CREATE UNIQUE INDEX aura_workspaces_pkey ON public.aura_workspaces USING btree (id)`
- `ix_aura_workspaces_organization`: `CREATE INDEX ix_aura_workspaces_organization ON public.aura_workspaces USING btree (organization_id) WHERE (organization_id IS NOT NULL)`

### `users`

PDF definition: T-001 `users`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `auth_subject` | `character varying(255)` | NOT NULL |  |
| `email` | `character varying(320)` | NOT NULL |  |
| `display_name` | `character varying(200)` | NOT NULL | `''::character varying` |
| `photo_url` | `character varying(1000)` | null |  |
| `role` | `character varying(32)` | NOT NULL | `'User'::character varying` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `role_assigned_at` | `timestamp with time zone` | null |  |
| `role_assigned_by` | `character varying(320)` | null |  |
| `timezone` | `character varying(64)` | null |  |
| `language` | `character varying(16)` | null |  |
| `status` | `character varying(16)` | NOT NULL | `'active'::character varying` |
| `idp_subject` | `character varying(255)` | NOT NULL |  |
| `archived_at` | `timestamp with time zone` | null |  |
| `archive_id` | `text` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `users_archive_pair` (CHECK): `CHECK (((archived_at IS NULL) = (archive_id IS NULL)))`
- `users_status_check` (CHECK): `CHECK (((status)::text = ANY ((ARRAY['active'::character varying, 'suspended'::character varying, 'deleted'::character varying])::text[])))`
- `users_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `users_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `users_auth_subject_key` (UNIQUE): `UNIQUE (auth_subject)`

Indexes:

- `ix_users_id_sync_txid`: `CREATE INDEX ix_users_id_sync_txid ON public.users USING btree (id, sync_txid)`
- `uq_users_email_live`: `CREATE UNIQUE INDEX uq_users_email_live ON public.users USING btree (email) WHERE ((status)::text <> 'deleted'::text)`
- `uq_users_idp_live`: `CREATE UNIQUE INDEX uq_users_idp_live ON public.users USING btree (idp_subject) WHERE ((status)::text = ANY ((ARRAY['active'::character varying, 'suspended'::character varying])::text[]))`
- `users_auth_subject_key`: `CREATE UNIQUE INDEX users_auth_subject_key ON public.users USING btree (auth_subject)`
- `users_pkey`: `CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id)
`

Triggers:

- `users_default_idp_subject`

## Archive (4 tables)

### `aura_archive_holds`

PDF definition: none: Holds blocking deletion (0059).

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `archive_id` | `text` | NOT NULL |  |
| `source_table` | `text` | null |  |
| `source_id` | `text` | null |  |
| `reason` | `text` | NOT NULL |  |
| `placed_by` | `text` | NOT NULL |  |
| `placed_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `released_by` | `text` | null |  |
| `released_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_archive_holds_check` (CHECK): `CHECK (((source_table IS NULL) = (source_id IS NULL)))`
- `aura_archive_holds_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_archive_holds_placed_by_check` (CHECK): `CHECK ((length(placed_by) > 0))`
- `aura_archive_holds_reason_check` (CHECK): `CHECK ((length(reason) > 0))`
- `aura_archive_holds_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_archive_holds_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_archive_holds_pkey`: `CREATE UNIQUE INDEX aura_archive_holds_pkey ON public.aura_archive_holds USING btree (id)`
- `ix_aura_archive_holds_active`: `CREATE INDEX ix_aura_archive_holds_active ON public.aura_archive_holds USING btree (archive_id) WHERE (released_at IS NULL)`

### `aura_archive_objects`

PDF definition: none: S3 objects covered by an archive (0059).

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `archive_id` | `text` | NOT NULL |  |
| `bucket` | `text` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `version_id` | `text` | null |  |
| `sha256` | `text` | NOT NULL |  |
| `byte_size` | `bigint` | NOT NULL |  |
| `source_table` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL |  |
| `tagged_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_archive_objects_bucket_check` (CHECK): `CHECK ((length(bucket) > 0))`
- `aura_archive_objects_byte_size_check` (CHECK): `CHECK ((byte_size >= 0))`
- `aura_archive_objects_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_archive_objects_object_key_check` (CHECK): `CHECK ((length(object_key) > 0))`
- `aura_archive_objects_sha256_check` (CHECK): `CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))`
- `aura_archive_objects_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_archive_objects_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_archive_objects_pkey`: `CREATE UNIQUE INDEX aura_archive_objects_pkey ON public.aura_archive_objects USING btree (id)`
- `uq_aura_archive_objects_ref`: `CREATE UNIQUE INDEX uq_aura_archive_objects_ref ON public.aura_archive_objects USING btree (archive_id, bucket, object_key, COALESCE(version_id, ''::text))`

### `aura_archive_requests`

PDF definition: none: Restore requests (0059); permanent erasure is not enabled.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `archive_id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `requested_by` | `text` | NOT NULL |  |
| `requested_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `identity_verification` | `text` | NOT NULL |  |
| `reason` | `text` | NOT NULL |  |
| `scope` | `text` | NOT NULL |  |
| `approver` | `text` | null |  |
| `approved_at` | `timestamp with time zone` | null |  |
| `state` | `text` | NOT NULL | `'requested'::text` |
| `outcome` | `text` | null |  |
| `completed_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_archive_requests_check` (CHECK): `CHECK (((approver IS NULL) OR (approver <> requested_by)))`
- `aura_archive_requests_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_archive_requests_identity_verification_check` (CHECK): `CHECK ((length(identity_verification) > 0))`
- `aura_archive_requests_kind_check` (CHECK): `CHECK ((kind = 'restore'::text))`
- `aura_archive_requests_reason_check` (CHECK): `CHECK ((length(reason) > 0))`
- `aura_archive_requests_requested_by_check` (CHECK): `CHECK ((length(requested_by) > 0))`
- `aura_archive_requests_scope_check` (CHECK): `CHECK ((scope = ANY (ARRAY['account'::text, 'workspace'::text, 'organization'::text, 'memory_item'::text, 'records'::text])))`
- `aura_archive_requests_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['requested'::text, 'approved'::text, 'rejected'::text, 'executed'::text, 'failed'::text, 'cancelled'::text])))`
- `aura_archive_requests_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_archive_requests_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_archive_requests_pkey`: `CREATE UNIQUE INDEX aura_archive_requests_pkey ON public.aura_archive_requests USING btree (id)`
- `ix_aura_archive_requests_archive`: `CREATE INDEX ix_aura_archive_requests_archive ON public.aura_archive_requests USING btree (archive_id, requested_at)`

### `aura_archives`

PDF definition: none: Archive manifest (0059); no PDF definition yet: to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `scope_type` | `text` | NOT NULL |  |
| `scope_id` | `text` | NOT NULL |  |
| `attributed_type` | `text` | NOT NULL |  |
| `attributed_id` | `text` | NOT NULL |  |
| `organization_id` | `text` | null |  |
| `archived_by` | `text` | NOT NULL |  |
| `archived_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `reason` | `text` | null |  |
| `state` | `text` | NOT NULL | `'archived'::text` |
| `s3_state` | `text` | NOT NULL | `'pending'::text` |
| `recover_until` | `timestamp with time zone` | null |  |
| `delete_after` | `timestamp with time zone` | null |  |
| `owner_snapshot` | `jsonb` | NOT NULL | `'[]'::jsonb` |

Constraints:

- `aura_archives_archived_by_check` (CHECK): `CHECK ((length(archived_by) > 0))`
- `aura_archives_attributed_id_check` (CHECK): `CHECK ((length(attributed_id) > 0))`
- `aura_archives_attributed_type_check` (CHECK): `CHECK ((attributed_type = ANY (ARRAY['organization'::text, 'account'::text, 'workspace'::text])))`
- `aura_archives_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_archives_s3_state_check` (CHECK): `CHECK ((s3_state = ANY (ARRAY['pending'::text, 'tagged'::text, 'failed'::text])))`
- `aura_archives_scope_id_check` (CHECK): `CHECK ((length(scope_id) > 0))`
- `aura_archives_scope_type_check` (CHECK): `CHECK ((scope_type = ANY (ARRAY['workspace'::text, 'account'::text, 'memory_item'::text])))`
- `aura_archives_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['archiving'::text, 'archived'::text, 'restoring'::text, 'restored'::text, 'erased'::text])))`
- `aura_archives_organization_id_fkey` (FOREIGN KEY): `FOREIGN KEY (organization_id) REFERENCES aura_organizations(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_archives_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_archives_pkey`: `CREATE UNIQUE INDEX aura_archives_pkey ON public.aura_archives USING btree (id)`
- `ix_aura_archives_attributed`: `CREATE INDEX ix_aura_archives_attributed ON public.aura_archives USING btree (attributed_type, attributed_id, archived_at)`
- `uq_aura_archives_live_scope`: `CREATE UNIQUE INDEX uq_aura_archives_live_scope ON public.aura_archives USING btree (scope_type, scope_id) WHERE (state = ANY (ARRAY['archiving'::text, 'archived'::text, 'restoring'::text]))`

## Billing (15 tables)

### `aura_billing_accounts`

PDF definition: T-019 `billing_accounts`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `user_id` | `text` | null |  |
| `organization_id` | `text` | null |  |
| `provider` | `text` | NOT NULL |  |
| `customer_ref_enc` | `text` | null |  |
| `billing_email_enc` | `text` | null |  |
| `address_enc` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_billing_accounts_check` (CHECK): `CHECK (((user_id IS NOT NULL) <> (organization_id IS NOT NULL)))`
- `aura_billing_accounts_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_billing_accounts_provider_check` (CHECK): `CHECK ((length(provider) > 0))`
- `aura_billing_accounts_user_id_check` (CHECK): `CHECK (((user_id IS NULL) OR (length(user_id) > 0)))`
- `aura_billing_accounts_organization_id_fkey` (FOREIGN KEY): `FOREIGN KEY (organization_id) REFERENCES aura_organizations(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_billing_accounts_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_billing_accounts_pkey`: `CREATE UNIQUE INDEX aura_billing_accounts_pkey ON public.aura_billing_accounts USING btree (id)`
- `uq_aura_billing_accounts_org`: `CREATE UNIQUE INDEX uq_aura_billing_accounts_org ON public.aura_billing_accounts USING btree (organization_id) WHERE (organization_id IS NOT NULL)`
- `uq_aura_billing_accounts_user`: `CREATE UNIQUE INDEX uq_aura_billing_accounts_user ON public.aura_billing_accounts USING btree (user_id) WHERE (user_id IS NOT NULL)`

### `aura_billing_contacts`

PDF definition: T-019 `billing_accounts`

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `email` | `text` | NOT NULL |  |
| `set_by` | `text` | NOT NULL | `''::text` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_billing_contacts_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_billing_contacts_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id)`

Indexes:

- `aura_billing_contacts_pkey`: `CREATE UNIQUE INDEX aura_billing_contacts_pkey ON public.aura_billing_contacts USING btree (workspace_id)`

### `aura_invoices`

PDF definition: T-022 `invoices`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `period_id` | `text` | NOT NULL |  |
| `number` | `text` | null |  |
| `status` | `text` | NOT NULL | `'draft'::text` |
| `issued_at` | `timestamp with time zone` | null |  |
| `currency` | `text` | NOT NULL |  |
| `subtotal_minor` | `bigint` | NOT NULL |  |
| `tax_minor` | `bigint` | NOT NULL | `0` |
| `total_minor` | `bigint` | NOT NULL |  |
| `tax_details` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_invoices_check` (CHECK): `CHECK ((total_minor = (subtotal_minor + tax_minor)))`
- `aura_invoices_check1` (CHECK): `CHECK (((status <> ALL (ARRAY['issued'::text, 'paid'::text])) OR ((number IS NOT NULL) AND (issued_at IS NOT NULL))))`
- `aura_invoices_currency_check` (CHECK): `CHECK ((currency ~ '^[A-Z]{3}$'::text))`
- `aura_invoices_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_invoices_number_check` (CHECK): `CHECK (((number IS NULL) OR (length(number) > 0)))`
- `aura_invoices_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['draft'::text, 'issued'::text, 'paid'::text, 'void'::text])))`
- `aura_invoices_subtotal_minor_check` (CHECK): `CHECK ((subtotal_minor >= 0))`
- `aura_invoices_tax_minor_check` (CHECK): `CHECK ((tax_minor >= 0))`
- `aura_invoices_total_minor_check` (CHECK): `CHECK ((total_minor >= 0))`
- `aura_invoices_period_id_fkey` (FOREIGN KEY): `FOREIGN KEY (period_id) REFERENCES aura_subscription_periods(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_invoices_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_invoices_number_key` (UNIQUE): `UNIQUE (number)`

Indexes:

- `aura_invoices_number_key`: `CREATE UNIQUE INDEX aura_invoices_number_key ON public.aura_invoices USING btree (number)`
- `aura_invoices_pkey`: `CREATE UNIQUE INDEX aura_invoices_pkey ON public.aura_invoices USING btree (id)`
- `ix_aura_invoices_period`: `CREATE INDEX ix_aura_invoices_period ON public.aura_invoices USING btree (period_id, created_at DESC)`

### `aura_payment_currency_attestations`

PDF definition: T-024 `payment_transactions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `payment_id` | `text` | NOT NULL |  |
| `currency` | `text` | NOT NULL |  |
| `evidence_kind` | `text` | NOT NULL |  |
| `evidence_ref` | `text` | NOT NULL |  |
| `evidence_object_key` | `text` | null |  |
| `evidence_sha256` | `text` | null |  |
| `attested_by` | `text` | NOT NULL |  |
| `attested_role` | `text` | NOT NULL |  |
| `attested_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `supersedes_id` | `text` | null |  |
| `audit_event_id` | `text` | null |  |

Constraints:

- `aura_payment_currency_attestations_attested_by_check` (CHECK): `CHECK ((length(attested_by) > 0))`
- `aura_payment_currency_attestations_attested_role_check` (CHECK): `CHECK ((attested_role = 'SuperAdmin'::text))`
- `aura_payment_currency_attestations_currency_check` (CHECK): `CHECK ((currency ~ '^[A-Z]{3}$'::text))`
- `aura_payment_currency_attestations_evidence_kind_check` (CHECK): `CHECK ((evidence_kind = ANY (ARRAY['provider_settlement'::text, 'bank_transaction'::text, 'finance_document'::text])))`
- `aura_payment_currency_attestations_evidence_ref_check` (CHECK): `CHECK ((length(evidence_ref) > 0))`
- `aura_payment_currency_attestations_evidence_sha256_check` (CHECK): `CHECK (((evidence_sha256 IS NULL) OR (evidence_sha256 ~ '^[0-9a-f]{64}$'::text)))`
- `aura_payment_currency_attestations_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_payment_currency_attestations_payment_id_fkey` (FOREIGN KEY): `FOREIGN KEY (payment_id) REFERENCES aura_payments(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payment_currency_attestations_supersedes_id_fkey` (FOREIGN KEY): `FOREIGN KEY (supersedes_id) REFERENCES aura_payment_currency_attestations(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payment_currency_attestations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_payment_currency_attestations_supersedes_id_key` (UNIQUE): `UNIQUE (supersedes_id)`

Indexes:

- `aura_payment_currency_attestations_pkey`: `CREATE UNIQUE INDEX aura_payment_currency_attestations_pkey ON public.aura_payment_currency_attestations USING btree (id)`
- `aura_payment_currency_attestations_supersedes_id_key`: `CREATE UNIQUE INDEX aura_payment_currency_attestations_supersedes_id_key ON public.aura_payment_currency_attestations USING btree (supersedes_id)`
- `ix_aura_currency_attestations_payment`: `CREATE INDEX ix_aura_currency_attestations_payment ON public.aura_payment_currency_attestations USING btree (payment_id, attested_at)`

Triggers:

- `aura_currency_attestations_append_only`

### `aura_payment_methods`

PDF definition: T-023 `payment_methods`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `account_id` | `text` | NOT NULL |  |
| `provider_method_ref_enc` | `text` | NOT NULL |  |
| `display_hint_enc` | `text` | null |  |
| `status` | `text` | NOT NULL | `'active'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_payment_methods_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_payment_methods_provider_method_ref_enc_check` (CHECK): `CHECK ((length(provider_method_ref_enc) > 0))`
- `aura_payment_methods_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['active'::text, 'expired'::text, 'revoked'::text])))`
- `aura_payment_methods_account_id_fkey` (FOREIGN KEY): `FOREIGN KEY (account_id) REFERENCES aura_billing_accounts(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payment_methods_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_payment_methods_pkey`: `CREATE UNIQUE INDEX aura_payment_methods_pkey ON public.aura_payment_methods USING btree (id)`
- `ix_aura_payment_methods_account`: `CREATE INDEX ix_aura_payment_methods_account ON public.aura_payment_methods USING btree (account_id, status)`

### `aura_payments`

PDF definition: T-024 `payment_transactions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | null |  |
| `plan_id` | `text` | NOT NULL |  |
| `seats` | `integer` | NOT NULL |  |
| `amount_piastres` | `bigint` | NOT NULL |  |
| `method` | `text` | NOT NULL |  |
| `purpose` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `provider_ref` | `text` | null |  |
| `reference_number` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `expires_at` | `timestamp with time zone` | null |  |
| `paid_at` | `timestamp with time zone` | null |  |
| `pricing` | `jsonb` | null |  |
| `currency` | `text` | null |  |
| `currency_source` | `text` | NOT NULL | `'unknown'::text` |
| `kind` | `text` | NOT NULL | `'charge'::text` |
| `parent_id` | `text` | null |  |
| `invoice_id` | `text` | null |  |
| `invoice_required` | `boolean` | NOT NULL | `false` |
| `method_id` | `text` | null |  |

Constraints:

- `aura_payments_amount_piastres_check` (CHECK): `CHECK ((amount_piastres > 0))`
- `aura_payments_currency_format` (CHECK): `CHECK (((currency IS NULL) OR (currency ~ '^[A-Z]{3}$'::text)))`
- `aura_payments_currency_known` (CHECK): `CHECK (((currency IS NULL) = (currency_source = 'unknown'::text)))`
- `aura_payments_currency_source_check` (CHECK): `CHECK ((currency_source = ANY (ARRAY['unknown'::text, 'recorded'::text, 'attested'::text])))`
- `aura_payments_invoice_required` (CHECK): `CHECK (((NOT invoice_required) OR (invoice_id IS NOT NULL)))`
- `aura_payments_kind_check` (CHECK): `CHECK ((kind = ANY (ARRAY['charge'::text, 'refund'::text])))`
- `aura_payments_purpose_check` (CHECK): `CHECK ((purpose = ANY (ARRAY['initial'::text, 'renewal'::text])))`
- `aura_payments_refund_parent` (CHECK): `CHECK (((kind = 'refund'::text) = (parent_id IS NOT NULL)))`
- `aura_payments_seats_check` (CHECK): `CHECK ((seats >= 1))`
- `aura_payments_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'received'::text, 'paid'::text, 'expired'::text, 'failed'::text, 'mismatch'::text, 'refunded'::text])))`
- `aura_payments_invoice_id_fkey` (FOREIGN KEY): `FOREIGN KEY (invoice_id) REFERENCES aura_invoices(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payments_method_id_fkey` (FOREIGN KEY): `FOREIGN KEY (method_id) REFERENCES aura_payment_methods(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payments_parent_id_fkey` (FOREIGN KEY): `FOREIGN KEY (parent_id) REFERENCES aura_payments(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_payments_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_payments_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_payments_pkey`: `CREATE UNIQUE INDEX aura_payments_pkey ON public.aura_payments USING btree (id)`
- `ix_aura_payments_invoice`: `CREATE INDEX ix_aura_payments_invoice ON public.aura_payments USING btree (invoice_id) WHERE (invoice_id IS NOT NULL)`
- `ix_aura_payments_parent`: `CREATE INDEX ix_aura_payments_parent ON public.aura_payments USING btree (parent_id) WHERE (parent_id IS NOT NULL)`
- `ix_aura_payments_status_created`: `CREATE INDEX ix_aura_payments_status_created ON public.aura_payments USING btree (status, created_at)`
- `ix_aura_payments_workspace`: `CREATE INDEX ix_aura_payments_workspace ON public.aura_payments USING btree (workspace_id, created_at)`

### `aura_plans`

PDF definition: T-020 `plans`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `code` | `text` | NOT NULL |  |
| `version` | `integer` | NOT NULL |  |
| `limits_json` | `jsonb` | NOT NULL |  |
| `price_minor` | `bigint` | null |  |
| `currency` | `text` | null |  |
| `interval` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_plans_check` (CHECK): `CHECK (((price_minor IS NULL) = (currency IS NULL)))`
- `aura_plans_code_check` (CHECK): `CHECK ((length(code) > 0))`
- `aura_plans_currency_check` (CHECK): `CHECK (((currency IS NULL) OR (currency ~ '^[A-Z]{3}$'::text)))`
- `aura_plans_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_plans_interval_check` (CHECK): `CHECK ((("interval" IS NULL) OR ("interval" = ANY (ARRAY['month'::text, 'year'::text, 'none'::text]))))`
- `aura_plans_price_minor_check` (CHECK): `CHECK (((price_minor IS NULL) OR (price_minor >= 0)))`
- `aura_plans_version_check` (CHECK): `CHECK ((version >= 1))`
- `aura_plans_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_plans_code_version_key` (UNIQUE): `UNIQUE (code, version)`

Indexes:

- `aura_plans_code_version_key`: `CREATE UNIQUE INDEX aura_plans_code_version_key ON public.aura_plans USING btree (code, version)`
- `aura_plans_pkey`: `CREATE UNIQUE INDEX aura_plans_pkey ON public.aura_plans USING btree (id)`

Triggers:

- `aura_plans_immutable`

### `aura_price_versions`

PDF definition: none: Editable prices (main revision 0052, WP-17); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `bigint` | NOT NULL | `nextval('aura_price_versions_id_seq'::regclass)` |
| `kind` | `text` | NOT NULL |  |
| `plan_id` | `text` | null |  |
| `value` | `bigint` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `existing_from` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_price_versions_kind` (CHECK): `CHECK ((kind = ANY (ARRAY['plan'::text, 'vat'::text])))`
- `aura_price_versions_notice` (CHECK): `CHECK ((existing_from >= created_at))`
- `aura_price_versions_plan` (CHECK): `CHECK (((kind = 'plan'::text) = (plan_id IS NOT NULL)))`
- `aura_price_versions_value` (CHECK): `CHECK ((((kind = 'plan'::text) AND (value > 0)) OR ((kind = 'vat'::text) AND ((value >= 0) AND (value <= 10000)))))`
- `aura_price_versions_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_price_versions_by_time`: `CREATE INDEX aura_price_versions_by_time ON public.aura_price_versions USING btree (created_at, id)`
- `aura_price_versions_pkey`: `CREATE UNIQUE INDEX aura_price_versions_pkey ON public.aura_price_versions USING btree (id)`

### `aura_sales`

PDF definition: none: Sales and discounts (main revision 0052, WP-17); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `plan_id` | `text` | null |  |
| `percent` | `integer` | NOT NULL |  |
| `starts_at` | `timestamp with time zone` | NOT NULL |  |
| `ends_at` | `timestamp with time zone` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `canceled_at` | `timestamp with time zone` | null |  |
| `canceled_by` | `text` | null |  |

Constraints:

- `aura_sales_percent` (CHECK): `CHECK (((percent >= 1) AND (percent <= 90)))`
- `aura_sales_window` (CHECK): `CHECK ((ends_at > starts_at))`
- `aura_sales_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_sales_by_end`: `CREATE INDEX aura_sales_by_end ON public.aura_sales USING btree (ends_at)`
- `aura_sales_pkey`: `CREATE UNIQUE INDEX aura_sales_pkey ON public.aura_sales USING btree (id)`

### `aura_store_bindings`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `token` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_store_bindings_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_store_bindings_pkey` (PRIMARY KEY): `PRIMARY KEY (token)`

Indexes:

- `aura_store_bindings_pkey`: `CREATE UNIQUE INDEX aura_store_bindings_pkey ON public.aura_store_bindings USING btree (token)`

### `aura_store_events`

PDF definition: T-025 `billing_webhook_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `provider` | `text` | NOT NULL |  |
| `event_id` | `text` | NOT NULL |  |
| `received_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_store_events_provider_check` (CHECK): `CHECK ((provider = ANY (ARRAY['apple'::text, 'google'::text])))`
- `aura_store_events_pkey` (PRIMARY KEY): `PRIMARY KEY (provider, event_id)`

Indexes:

- `aura_store_events_pkey`: `CREATE UNIQUE INDEX aura_store_events_pkey ON public.aura_store_events USING btree (provider, event_id)`

### `aura_subscription_periods`

PDF definition: T-021 `subscriptions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `account_id` | `text` | NOT NULL |  |
| `plan_id` | `text` | NOT NULL |  |
| `plan_ref` | `text` | null |  |
| `seats` | `integer` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `provider` | `text` | NOT NULL |  |
| `starts_at` | `timestamp with time zone` | NOT NULL |  |
| `ends_at` | `timestamp with time zone` | null |  |
| `closed_reason` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_subscription_periods_check` (CHECK): `CHECK (((ends_at IS NULL) OR (ends_at >= starts_at)))`
- `aura_subscription_periods_check1` (CHECK): `CHECK (((ends_at IS NULL) = (closed_reason IS NULL)))`
- `aura_subscription_periods_closed_reason_check` (CHECK): `CHECK (((closed_reason IS NULL) OR (closed_reason = ANY (ARRAY['plan_changed'::text, 'canceled'::text, 'expired'::text, 'replaced'::text]))))`
- `aura_subscription_periods_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_subscription_periods_plan_id_check` (CHECK): `CHECK ((length(plan_id) > 0))`
- `aura_subscription_periods_seats_check` (CHECK): `CHECK ((seats >= 1))`
- `aura_subscription_periods_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'active'::text, 'past_due'::text, 'grace'::text, 'canceled'::text, 'expired'::text])))`
- `aura_subscription_periods_account_id_fkey` (FOREIGN KEY): `FOREIGN KEY (account_id) REFERENCES aura_billing_accounts(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_subscription_periods_plan_ref_fkey` (FOREIGN KEY): `FOREIGN KEY (plan_ref) REFERENCES aura_plans(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_subscription_periods_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_subscription_periods_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_subscription_periods_pkey`: `CREATE UNIQUE INDEX aura_subscription_periods_pkey ON public.aura_subscription_periods USING btree (id)`
- `ix_aura_subscription_periods_workspace`: `CREATE INDEX ix_aura_subscription_periods_workspace ON public.aura_subscription_periods USING btree (workspace_id, starts_at DESC)`
- `uq_aura_subscription_periods_open`: `CREATE UNIQUE INDEX uq_aura_subscription_periods_open ON public.aura_subscription_periods USING btree (workspace_id) WHERE (ends_at IS NULL)`

### `aura_subscriptions`

PDF definition: T-019 `billing_accounts`, T-021 `subscriptions`

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `plan_id` | `text` | NOT NULL |  |
| `seats` | `integer` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `provider` | `text` | NOT NULL |  |
| `period_start` | `timestamp with time zone` | NOT NULL |  |
| `period_end` | `timestamp with time zone` | NOT NULL |  |
| `grace_until` | `timestamp with time zone` | null |  |
| `last_payment_id` | `text` | null |  |
| `card_token` | `text` | null |  |
| `customer_profile_id` | `text` | null |  |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `store_purchase_ref` | `text` | null |  |
| `period_id` | `text` | null |  |

Constraints:

- `aura_subscriptions_seats_check` (CHECK): `CHECK ((seats >= 1))`
- `aura_subscriptions_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'active'::text, 'past_due'::text, 'grace'::text, 'canceled'::text, 'expired'::text])))`
- `aura_subscriptions_period_id_fkey` (FOREIGN KEY): `FOREIGN KEY (period_id) REFERENCES aura_subscription_periods(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_subscriptions_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_subscriptions_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id)`

Indexes:

- `aura_subscriptions_pkey`: `CREATE UNIQUE INDEX aura_subscriptions_pkey ON public.aura_subscriptions USING btree (workspace_id)`

### `aura_usage_counters`

PDF definition: T-048 `aura_usage_counters`

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `metric` | `text` | NOT NULL |  |
| `period` | `text` | NOT NULL |  |
| `value` | `bigint` | NOT NULL | `0` |

Constraints:

- `aura_usage_counters_value_check` (CHECK): `CHECK ((value >= 0))`
- `aura_usage_counters_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_usage_counters_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id, metric, period)`

Indexes:

- `aura_usage_counters_pkey`: `CREATE UNIQUE INDEX aura_usage_counters_pkey ON public.aura_usage_counters USING btree (workspace_id, metric, period)`

### `aura_workspace_discounts`

PDF definition: none: Workspace discounts (main revision 0052, WP-17); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `workspace_id` | `text` | NOT NULL |  |
| `percent` | `integer` | NOT NULL |  |
| `set_at` | `timestamp with time zone` | NOT NULL |  |
| `set_by` | `text` | NOT NULL |  |
| `note` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_workspace_discounts_percent` (CHECK): `CHECK (((percent >= 1) AND (percent <= 90)))`
- `aura_workspace_discounts_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_workspace_discounts_pkey` (PRIMARY KEY): `PRIMARY KEY (workspace_id)`

Indexes:

- `aura_workspace_discounts_pkey`: `CREATE UNIQUE INDEX aura_workspace_discounts_pkey ON public.aura_workspace_discounts USING btree (workspace_id)`

## Conversations and memory (9 tables)

### `aura_assets`

PDF definition: T-015 `assets`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `uploader_id` | `text` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `mime_type` | `text` | NOT NULL |  |
| `byte_size` | `bigint` | NOT NULL |  |
| `sha256` | `text` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'staged'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_assets_byte_size_check` (CHECK): `CHECK ((byte_size >= 0))`
- `aura_assets_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_assets_mime_type_check` (CHECK): `CHECK ((length(mime_type) > 0))`
- `aura_assets_object_key_check` (CHECK): `CHECK ((length(object_key) > 0))`
- `aura_assets_sha256_check` (CHECK): `CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))`
- `aura_assets_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['staged'::text, 'available'::text, 'quarantined'::text, 'deleted'::text])))`
- `aura_assets_uploader_id_check` (CHECK): `CHECK ((length(uploader_id) > 0))`
- `aura_assets_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_assets_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_assets_object_key_key` (UNIQUE): `UNIQUE (object_key)`

Indexes:

- `aura_assets_object_key_key`: `CREATE UNIQUE INDEX aura_assets_object_key_key ON public.aura_assets USING btree (object_key)`
- `aura_assets_pkey`: `CREATE UNIQUE INDEX aura_assets_pkey ON public.aura_assets USING btree (id)`
- `ix_aura_assets_workspace_state`: `CREATE INDEX ix_aura_assets_workspace_state ON public.aura_assets USING btree (workspace_id, state, created_at)`

### `aura_feedback`

PDF definition: T-044 `aura_feedback`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `turn_id` | `text` | NOT NULL | `''::text` |
| `rating` | `integer` | NOT NULL |  |
| `correction` | `text` | null |  |
| `comment` | `text` | null |  |
| `prompt` | `text` | NOT NULL | `''::text` |
| `response` | `text` | NOT NULL | `''::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_feedback_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_feedback_pkey`: `CREATE UNIQUE INDEX aura_feedback_pkey ON public.aura_feedback USING btree (id)`
- `ix_aura_feedback_created`: `CREATE INDEX ix_aura_feedback_created ON public.aura_feedback USING btree (created_at DESC)`
- `ix_aura_feedback_owner`: `CREATE INDEX ix_aura_feedback_owner ON public.aura_feedback USING btree (owner_id, created_at DESC)`

### `aura_memories`

PDF definition: T-017 `memory_items`, T-018 `memory_revisions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `content` | `text` | NOT NULL |  |
| `subject` | `text` | null |  |
| `confidence` | `double precision` | NOT NULL | `0.7` |
| `embedding_ref` | `text` | null |  |
| `session_id` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `last_accessed_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `access_count` | `integer` | NOT NULL | `0` |
| `superseded_by` | `text` | null |  |
| `expires_at` | `timestamp with time zone` | null |  |
| `prov_source` | `text` | NOT NULL |  |
| `prov_turn_id` | `text` | null |  |
| `prov_session_id` | `text` | null |  |
| `prov_extractor` | `text` | null |  |
| `prov_extractor_ver` | `text` | null |  |
| `prov_document_ref` | `text` | null |  |
| `prov_recorded_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `metadata` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `item_id` | `text` | null |  |
| `revision` | `integer` | NOT NULL | `1` |
| `consent_state` | `text` | NOT NULL | `'implicit'::text` |
| `state` | `text` | NOT NULL | `'active'::text` |
| `archived_at` | `timestamp with time zone` | null |  |
| `archive_id` | `text` | null |  |

Constraints:

- `aura_memories_archive_pair` (CHECK): `CHECK (((archived_at IS NULL) = (archive_id IS NULL)))`
- `aura_memories_consent_state_check` (CHECK): `CHECK ((consent_state = ANY (ARRAY['granted'::text, 'implicit'::text, 'withdrawn'::text])))`
- `aura_memories_revision_check` (CHECK): `CHECK ((revision >= 1))`
- `aura_memories_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['active'::text, 'superseded'::text, 'expired'::text, 'archived'::text])))`
- `aura_memories_withdrawn_archived` (CHECK): `CHECK (((consent_state <> 'withdrawn'::text) OR (archived_at IS NOT NULL)))`
- `aura_memories_archive_id_fkey` (FOREIGN KEY): `FOREIGN KEY (archive_id) REFERENCES aura_archives(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_memories_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_memories_pkey`: `CREATE UNIQUE INDEX aura_memories_pkey ON public.aura_memories USING btree (id)`
- `ix_aura_memories_item`: `CREATE INDEX ix_aura_memories_item ON public.aura_memories USING btree (owner_id, item_id) WHERE (item_id IS NOT NULL)`
- `ix_aura_memories_owner_kind`: `CREATE INDEX ix_aura_memories_owner_kind ON public.aura_memories USING btree (owner_id, kind, created_at DESC)`
- `ix_aura_memories_provenance`: `CREATE INDEX ix_aura_memories_provenance ON public.aura_memories USING btree (owner_id, prov_source)`
- `uq_aura_memories_item_revision`: `CREATE UNIQUE INDEX uq_aura_memories_item_revision ON public.aura_memories USING btree (item_id, revision) WHERE (item_id IS NOT NULL)`

### `aura_message_assets`

PDF definition: T-016 `message_assets`

| Column | Type | Null | Default |
|---|---|---|---|
| `message_id` | `uuid` | NOT NULL |  |
| `asset_id` | `text` | NOT NULL |  |

Constraints:

- `aura_message_assets_asset_id_fkey` (FOREIGN KEY): `FOREIGN KEY (asset_id) REFERENCES aura_assets(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_message_assets_message_id_fkey` (FOREIGN KEY): `FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_message_assets_pkey` (PRIMARY KEY): `PRIMARY KEY (message_id, asset_id)`

Indexes:

- `aura_message_assets_pkey`: `CREATE UNIQUE INDEX aura_message_assets_pkey ON public.aura_message_assets USING btree (message_id, asset_id)`
- `ix_aura_message_assets_asset`: `CREATE INDEX ix_aura_message_assets_asset ON public.aura_message_assets USING btree (asset_id)`

### `aura_shared_conversations`

PDF definition: T-043 `aura_shared_conversations`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `shared_by` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL |  |
| `title` | `text` | NOT NULL |  |
| `messages` | `jsonb` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `expires_at` | `timestamp with time zone` | null |  |
| `revoked_at` | `timestamp with time zone` | null |  |
| `revoked_reason` | `text` | null |  |

Constraints:

- `aura_shared_revoked_pair` (CHECK): `CHECK (((revoked_at IS NULL) = (revoked_reason IS NULL)))`
- `aura_shared_revoked_reason_check` (CHECK): `CHECK (((revoked_reason IS NULL) OR (revoked_reason = ANY (ARRAY['unshared'::text, 'account_deleted'::text, 'workspace_archived'::text]))))`
- `aura_shared_conversations_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_shared_conversations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_shared_conversations_source` (UNIQUE): `UNIQUE (workspace_id, shared_by, source_id)`

Indexes:

- `aura_shared_conversations_by_workspace`: `CREATE INDEX aura_shared_conversations_by_workspace ON public.aura_shared_conversations USING btree (workspace_id, created_at DESC)`
- `aura_shared_conversations_pkey`: `CREATE UNIQUE INDEX aura_shared_conversations_pkey ON public.aura_shared_conversations USING btree (id)`
- `aura_shared_conversations_source`: `CREATE UNIQUE INDEX aura_shared_conversations_source ON public.aura_shared_conversations USING btree (workspace_id, shared_by, source_id)`
- `ix_aura_shared_conversations_active`: `CREATE INDEX ix_aura_shared_conversations_active ON public.aura_shared_conversations USING btree (workspace_id, shared_by) WHERE (revoked_at IS NULL)`
- `ix_aura_shared_conversations_expiry`: `CREATE INDEX ix_aura_shared_conversations_expiry ON public.aura_shared_conversations USING btree (expires_at) WHERE (expires_at IS NOT NULL)`

### `aura_turn_telemetry`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `turn_id` | `text` | NOT NULL |  |
| `correlation_id` | `text` | NOT NULL |  |
| `started_at` | `timestamp with time zone` | NOT NULL |  |
| `route` | `text` | NOT NULL |  |
| `agent` | `text` | NOT NULL |  |
| `outcome` | `text` | NOT NULL |  |
| `error_kind` | `text` | null |  |
| `provider` | `text` | null |  |
| `model` | `text` | null |  |
| `total_ms` | `double precision` | NOT NULL |  |
| `prompt_tokens` | `integer` | NOT NULL |  |
| `completion_tokens` | `integer` | NOT NULL |  |
| `cost_usd` | `double precision` | NOT NULL |  |
| `degraded` | `boolean` | NOT NULL |  |
| `cache_hit` | `boolean` | NOT NULL |  |
| `tool_calls` | `integer` | NOT NULL |  |
| `tool_failures` | `integer` | NOT NULL |  |
| `groundedness` | `double precision` | null |  |
| `payload` | `jsonb` | NOT NULL |  |
| `owner_ref` | `text` | null |  |

Constraints:

- `aura_turn_telemetry_pkey` (PRIMARY KEY): `PRIMARY KEY (turn_id)`

Indexes:

- `aura_turn_telemetry_pkey`: `CREATE UNIQUE INDEX aura_turn_telemetry_pkey ON public.aura_turn_telemetry USING btree (turn_id)`
- `ix_aura_turn_telemetry_owner_ref`: `CREATE INDEX ix_aura_turn_telemetry_owner_ref ON public.aura_turn_telemetry USING btree (owner_ref) WHERE (owner_ref IS NOT NULL)`
- `ix_aura_turn_telemetry_started_at`: `CREATE INDEX ix_aura_turn_telemetry_started_at ON public.aura_turn_telemetry USING btree (started_at)`

### `conversations`

PDF definition: T-013 `conversations`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `conversation_key` | `character varying(128)` | NOT NULL |  |
| `title_enc` | `text` | null |  |
| `pinned` | `boolean` | NOT NULL | `false` |
| `archived` | `boolean` | NOT NULL | `false` |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `deleted_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |
| `workspace_id` | `text` | null |  |

Constraints:

- `conversations_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `conversations_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `conversations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `uq_conversations_user_key` (UNIQUE): `UNIQUE (user_id, conversation_key)`

Indexes:

- `conversations_pkey`: `CREATE UNIQUE INDEX conversations_pkey ON public.conversations USING btree (id)`
- `ix_conversations_user_id`: `CREATE INDEX ix_conversations_user_id ON public.conversations USING btree (user_id)`
- `ix_conversations_user_sync_txid`: `CREATE INDEX ix_conversations_user_sync_txid ON public.conversations USING btree (user_id, sync_txid)`
- `ix_conversations_user_updated`: `CREATE INDEX ix_conversations_user_updated ON public.conversations USING btree (user_id, updated_at)`
- `ix_conversations_user_workspace`: `CREATE INDEX ix_conversations_user_workspace ON public.conversations USING btree (user_id, workspace_id, sync_txid) WHERE (workspace_id IS NOT NULL)`
- `uq_conversations_user_key`: `CREATE UNIQUE INDEX uq_conversations_user_key ON public.conversations USING btree (user_id, conversation_key)`

### `memories`

PDF definition: T-017 `memory_items`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `fact_enc` | `text` | NOT NULL |  |
| `qdrant_point_id` | `integer` | null |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `memories_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `memories_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `ix_memories_user_id`: `CREATE INDEX ix_memories_user_id ON public.memories USING btree (user_id)`
- `ix_memories_user_sync_txid`: `CREATE INDEX ix_memories_user_sync_txid ON public.memories USING btree (user_id, sync_txid)`
- `ix_memories_user_updated`: `CREATE INDEX ix_memories_user_updated ON public.memories USING btree (user_id, updated_at)`
- `memories_pkey`: `CREATE UNIQUE INDEX memories_pkey ON public.memories USING btree (id)`

### `messages`

PDF definition: T-014 `messages`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `conversation_id` | `character varying(128)` | NOT NULL |  |
| `role` | `character varying(16)` | NOT NULL |  |
| `content_enc` | `text` | NOT NULL |  |
| `model_used` | `character varying(128)` | null |  |
| `tokens_used` | `integer` | null |  |
| `citations_enc` | `text` | null |  |
| `tool_calls_enc` | `text` | null |  |
| `persona` | `character varying(64)` | null |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `deleted_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `messages_conversation_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id, conversation_id) REFERENCES conversations(user_id, conversation_key) ON DELETE RESTRICT` ON DELETE RESTRICT
- `messages_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `messages_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `ix_messages_user_conversation`: `CREATE INDEX ix_messages_user_conversation ON public.messages USING btree (user_id, conversation_id)`
- `ix_messages_user_id`: `CREATE INDEX ix_messages_user_id ON public.messages USING btree (user_id)`
- `ix_messages_user_sync_txid`: `CREATE INDEX ix_messages_user_sync_txid ON public.messages USING btree (user_id, sync_txid)`
- `ix_messages_user_updated`: `CREATE INDEX ix_messages_user_updated ON public.messages USING btree (user_id, updated_at)`
- `messages_pkey`: `CREATE UNIQUE INDEX messages_pkey ON public.messages USING btree (id)`

Triggers:

- `aura_messages_ensure_conversation`

## Files, projects and sync (20 tables)

### `aura_code_projects`

PDF definition: T-008 `projects`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `name_enc` | `text` | NOT NULL |  |
| `repo_id` | `text` | null |  |
| `sync_mode` | `text` | NOT NULL | `'local'::text` |
| `created_by` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_code_projects_created_by_check` (CHECK): `CHECK ((length(created_by) > 0))`
- `aura_code_projects_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_code_projects_name_enc_check` (CHECK): `CHECK ((length(name_enc) > 0))`
- `aura_code_projects_sync_mode_check` (CHECK): `CHECK ((sync_mode = ANY (ARRAY['local'::text, 'cloud'::text, 'repository'::text])))`
- `aura_code_projects_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_code_projects_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_code_projects_pkey`: `CREATE UNIQUE INDEX aura_code_projects_pkey ON public.aura_code_projects USING btree (id)`
- `ix_aura_code_projects_workspace`: `CREATE INDEX ix_aura_code_projects_workspace ON public.aura_code_projects USING btree (workspace_id, created_at)`
- `uq_aura_code_projects_repo`: `CREATE UNIQUE INDEX uq_aura_code_projects_repo ON public.aura_code_projects USING btree (workspace_id, repo_id) WHERE (repo_id IS NOT NULL)`

### `aura_event_outbox`

PDF definition: T-054 `outbox_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `event_name` | `text` | NOT NULL |  |
| `payload` | `jsonb` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `claimed_at` | `timestamp with time zone` | null |  |
| `attempts` | `integer` | NOT NULL | `0` |
| `last_error` | `text` | null |  |
| `dead_lettered` | `boolean` | NOT NULL | `false` |
| `domain_scope` | `text` | NOT NULL | `'private'::text` |
| `entity_ref` | `text` | null |  |
| `correlation_id` | `text` | null |  |
| `state` | `text` | GENERATED | `
CASE
    WHEN dead_lettered THEN 'dead'::text
    WHEN (claimed_at IS NOT NULL) THEN 'claimed'::text
    ELSE 'pending'::text
END` |

Constraints:

- `aura_event_outbox_domain_scope_check` (CHECK): `CHECK ((domain_scope = ANY (ARRAY['private'::text, 'knowledge'::text])))`
- `aura_event_outbox_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_event_outbox_pkey`: `CREATE UNIQUE INDEX aura_event_outbox_pkey ON public.aura_event_outbox USING btree (id)`
- `ix_aura_event_outbox_claimable`: `CREATE INDEX ix_aura_event_outbox_claimable ON public.aura_event_outbox USING btree (created_at) WHERE (NOT dead_lettered)`

### `aura_file_versions`

PDF definition: T-010 `file_versions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `file_id` | `text` | NOT NULL |  |
| `revision` | `bigint` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `sha256` | `text` | NOT NULL |  |
| `byte_size` | `bigint` | NOT NULL |  |
| `created_by` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_file_versions_byte_size_check` (CHECK): `CHECK ((byte_size >= 0))`
- `aura_file_versions_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_file_versions_object_key_check` (CHECK): `CHECK ((length(object_key) > 0))`
- `aura_file_versions_revision_check` (CHECK): `CHECK ((revision >= 1))`
- `aura_file_versions_sha256_check` (CHECK): `CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))`
- `aura_file_versions_file_id_fkey` (FOREIGN KEY): `FOREIGN KEY (file_id) REFERENCES aura_files(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_file_versions_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_file_versions_file_id_id_key` (UNIQUE): `UNIQUE (file_id, id)`
- `aura_file_versions_file_id_revision_key` (UNIQUE): `UNIQUE (file_id, revision)`
- `aura_file_versions_object_key_key` (UNIQUE): `UNIQUE (object_key)`

Indexes:

- `aura_file_versions_file_id_id_key`: `CREATE UNIQUE INDEX aura_file_versions_file_id_id_key ON public.aura_file_versions USING btree (file_id, id)`
- `aura_file_versions_file_id_revision_key`: `CREATE UNIQUE INDEX aura_file_versions_file_id_revision_key ON public.aura_file_versions USING btree (file_id, revision)`
- `aura_file_versions_object_key_key`: `CREATE UNIQUE INDEX aura_file_versions_object_key_key ON public.aura_file_versions USING btree (object_key)`
- `aura_file_versions_pkey`: `CREATE UNIQUE INDEX aura_file_versions_pkey ON public.aura_file_versions USING btree (id)`

Triggers:

- `aura_file_versions_immutable`

### `aura_files`

PDF definition: T-009 `files`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL |  |
| `current_version_id` | `text` | null |  |
| `logical_path_enc` | `text` | NOT NULL |  |
| `path_bidx` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_files_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_files_logical_path_enc_check` (CHECK): `CHECK ((length(logical_path_enc) > 0))`
- `aura_files_path_bidx_check` (CHECK): `CHECK ((path_bidx ~ '^[0-9a-f]{64}$'::text))`
- `aura_files_current_version_fkey` (FOREIGN KEY): `FOREIGN KEY (id, current_version_id) REFERENCES aura_file_versions(file_id, id) DEFERRABLE INITIALLY DEFERRED` ON DELETE NO ACTION
- `aura_files_project_id_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES aura_code_projects(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_files_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_files_pkey`: `CREATE UNIQUE INDEX aura_files_pkey ON public.aura_files USING btree (id)`
- `uq_aura_files_active_path`: `CREATE UNIQUE INDEX uq_aura_files_active_path ON public.aura_files USING btree (project_id, path_bidx) WHERE (deleted_at IS NULL)`

### `aura_generated_documents`

PDF definition: none: Library of files the agent wrote (main revision 0051, ADR-074); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `title` | `text` | NOT NULL |  |
| `media_type` | `text` | NOT NULL |  |
| `language` | `text` | NOT NULL |  |
| `page_count` | `integer` | NOT NULL |  |
| `size_bytes` | `integer` | NOT NULL |  |
| `source_kind` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL | `''::text` |
| `content` | `bytea` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_generated_documents_pages` (CHECK): `CHECK ((page_count >= 1))`
- `aura_generated_documents_size` (CHECK): `CHECK ((size_bytes >= 1))`
- `aura_generated_documents_source` (CHECK): `CHECK ((source_kind = ANY (ARRAY['chat'::text, 'task'::text])))`
- `aura_generated_documents_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_generated_documents_by_owner`: `CREATE INDEX aura_generated_documents_by_owner ON public.aura_generated_documents USING btree (owner_id, created_at DESC, id DESC)`
- `aura_generated_documents_pkey`: `CREATE UNIQUE INDEX aura_generated_documents_pkey ON public.aura_generated_documents USING btree (id)`

### `aura_idempotency_keys`

PDF definition: T-059 `idempotency_keys`

| Column | Type | Null | Default |
|---|---|---|---|
| `user_id` | `text` | NOT NULL |  |
| `operation` | `text` | NOT NULL |  |
| `idem_key` | `text` | NOT NULL |  |
| `request_hash` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `claim_token` | `text` | NOT NULL |  |
| `response_status` | `integer` | null |  |
| `response_body` | `bytea` | null |  |
| `response_headers` | `jsonb` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_idempotency_keys_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['in_progress'::text, 'completed'::text, 'failed'::text])))`
- `aura_idempotency_keys_pkey` (PRIMARY KEY): `PRIMARY KEY (user_id, operation, idem_key)`

Indexes:

- `aura_idempotency_keys_pkey`: `CREATE UNIQUE INDEX aura_idempotency_keys_pkey ON public.aura_idempotency_keys USING btree (user_id, operation, idem_key)`
- `ix_aura_idempotency_keys_expires_at`: `CREATE INDEX ix_aura_idempotency_keys_expires_at ON public.aura_idempotency_keys USING btree (expires_at)`

### `aura_personal_os_records`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `fields` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `source` | `text` | NOT NULL | `'kernel'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_personal_os_records_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_personal_os_records_pkey`: `CREATE UNIQUE INDEX aura_personal_os_records_pkey ON public.aura_personal_os_records USING btree (id)`
- `ix_aura_personal_os_owner_kind`: `CREATE INDEX ix_aura_personal_os_owner_kind ON public.aura_personal_os_records USING btree (owner_id, kind, created_at DESC)`

### `aura_repository_installations`

PDF definition: T-057 `repository_installations`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL |  |
| `provider_installation_ref` | `text` | NOT NULL |  |
| `repo_id` | `text` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'active'::text` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_repository_installations_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_repository_installations_provider_installation_ref_check` (CHECK): `CHECK ((length(provider_installation_ref) > 0))`
- `aura_repository_installations_repo_id_check` (CHECK): `CHECK ((length(repo_id) > 0))`
- `aura_repository_installations_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['active'::text, 'suspended'::text, 'revoked'::text])))`
- `aura_repository_installations_project_id_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES aura_code_projects(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_repository_installations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_repository_installations_project_id_provider_installat_key` (UNIQUE): `UNIQUE (project_id, provider_installation_ref, repo_id)`

Indexes:

- `aura_repository_installations_pkey`: `CREATE UNIQUE INDEX aura_repository_installations_pkey ON public.aura_repository_installations USING btree (id)`
- `aura_repository_installations_project_id_provider_installat_key`: `CREATE UNIQUE INDEX aura_repository_installations_project_id_provider_installat_key ON public.aura_repository_installations USING btree (project_id, provider_installation_ref, repo_id)`

### `aura_sync_operations`

PDF definition: T-011 `sync_operations`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `device_id` | `text` | NOT NULL |  |
| `file_id` | `text` | NOT NULL |  |
| `base_revision` | `bigint` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'pending'::text` |
| `result_version_id` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_sync_operations_base_revision_check` (CHECK): `CHECK ((base_revision >= 0))`
- `aura_sync_operations_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_sync_operations_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['pending'::text, 'committed'::text, 'conflict'::text, 'failed'::text, 'replayed'::text])))`
- `aura_sync_operations_device_id_fkey` (FOREIGN KEY): `FOREIGN KEY (device_id) REFERENCES aura_devices(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_sync_operations_file_id_fkey` (FOREIGN KEY): `FOREIGN KEY (file_id) REFERENCES aura_files(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_sync_operations_result_version_id_fkey` (FOREIGN KEY): `FOREIGN KEY (result_version_id) REFERENCES aura_file_versions(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_sync_operations_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_sync_operations_pkey`: `CREATE UNIQUE INDEX aura_sync_operations_pkey ON public.aura_sync_operations USING btree (id)`
- `ix_aura_sync_operations_pending`: `CREATE INDEX ix_aura_sync_operations_pending ON public.aura_sync_operations USING btree (device_id) WHERE (state = 'pending'::text)`

### `aura_sync_state`

PDF definition: none: Tombstone purge watermark for /api/v3/sync (main revision 0058, KAN-230); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `key` | `text` | NOT NULL |  |
| `value` | `bigint` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_sync_state_pkey` (PRIMARY KEY): `PRIMARY KEY (key)`

Indexes:

- `aura_sync_state_pkey`: `CREATE UNIQUE INDEX aura_sync_state_pkey ON public.aura_sync_state USING btree (key)`

### `aura_sync_watermarks`

PDF definition: T-053 `sync_watermarks`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `user_id` | `uuid` | NOT NULL |  |
| `workspace_id` | `text` | null |  |
| `min_cursor` | `bigint` | NOT NULL | `0` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_sync_watermarks_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_sync_watermarks_min_cursor_check` (CHECK): `CHECK ((min_cursor >= 0))`
- `aura_sync_watermarks_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_sync_watermarks_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_sync_watermarks_pkey`: `CREATE UNIQUE INDEX aura_sync_watermarks_pkey ON public.aura_sync_watermarks USING btree (id)`
- `uq_aura_sync_watermarks_personal`: `CREATE UNIQUE INDEX uq_aura_sync_watermarks_personal ON public.aura_sync_watermarks USING btree (user_id) WHERE (workspace_id IS NULL)`
- `uq_aura_sync_watermarks_scoped`: `CREATE UNIQUE INDEX uq_aura_sync_watermarks_scoped ON public.aura_sync_watermarks USING btree (user_id, workspace_id) WHERE (workspace_id IS NOT NULL)`

Triggers:

- `aura_sync_watermarks_monotonic`

### `aura_upload_sessions`

PDF definition: T-058 `upload_sessions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `uploader_id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `sha256` | `text` | NOT NULL |  |
| `byte_size` | `bigint` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'open'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_upload_sessions_byte_size_check` (CHECK): `CHECK ((byte_size >= 0))`
- `aura_upload_sessions_check` (CHECK): `CHECK (((expires_at > created_at) AND (expires_at <= (created_at + '24:00:00'::interval))))`
- `aura_upload_sessions_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_upload_sessions_object_key_check` (CHECK): `CHECK ((length(object_key) > 0))`
- `aura_upload_sessions_sha256_check` (CHECK): `CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))`
- `aura_upload_sessions_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['open'::text, 'completing'::text, 'committed'::text, 'abandoned'::text, 'failed'::text])))`
- `aura_upload_sessions_uploader_id_check` (CHECK): `CHECK ((length(uploader_id) > 0))`
- `aura_upload_sessions_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_upload_sessions_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_upload_sessions_object_key_key` (UNIQUE): `UNIQUE (object_key)`

Indexes:

- `aura_upload_sessions_object_key_key`: `CREATE UNIQUE INDEX aura_upload_sessions_object_key_key ON public.aura_upload_sessions USING btree (object_key)`
- `aura_upload_sessions_pkey`: `CREATE UNIQUE INDEX aura_upload_sessions_pkey ON public.aura_upload_sessions USING btree (id)`
- `ix_aura_upload_sessions_expiry`: `CREATE INDEX ix_aura_upload_sessions_expiry ON public.aura_upload_sessions USING btree (state, expires_at)`

### `calendar_events`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `title_enc` | `text` | NOT NULL |  |
| `description_enc` | `text` | null |  |
| `start_time` | `timestamp with time zone` | NOT NULL |  |
| `end_time` | `timestamp with time zone` | NOT NULL |  |
| `all_day` | `boolean` | NOT NULL | `false` |
| `google_event_id` | `character varying(200)` | null |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `calendar_events_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `calendar_events_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `calendar_events_pkey`: `CREATE UNIQUE INDEX calendar_events_pkey ON public.calendar_events USING btree (id)`
- `ix_calendar_events_user_id`: `CREATE INDEX ix_calendar_events_user_id ON public.calendar_events USING btree (user_id)`
- `ix_calendar_events_user_sync_txid`: `CREATE INDEX ix_calendar_events_user_sync_txid ON public.calendar_events USING btree (user_id, sync_txid)`
- `ix_calendar_events_user_updated`: `CREATE INDEX ix_calendar_events_user_updated ON public.calendar_events USING btree (user_id, updated_at)`

### `finance_records`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `type` | `character varying(16)` | NOT NULL |  |
| `amount` | `double precision` | NOT NULL |  |
| `category` | `character varying(64)` | null |  |
| `description_enc` | `text` | null |  |
| `occurred_at` | `timestamp with time zone` | NOT NULL |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `finance_records_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `finance_records_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `finance_records_pkey`: `CREATE UNIQUE INDEX finance_records_pkey ON public.finance_records USING btree (id)`
- `ix_finance_records_user_id`: `CREATE INDEX ix_finance_records_user_id ON public.finance_records USING btree (user_id)`
- `ix_finance_records_user_sync_txid`: `CREATE INDEX ix_finance_records_user_sync_txid ON public.finance_records USING btree (user_id, sync_txid)`
- `ix_finance_records_user_updated`: `CREATE INDEX ix_finance_records_user_updated ON public.finance_records USING btree (user_id, updated_at)`

### `github_identities`

PDF definition: T-051 `github_identities`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `user_id` | `uuid` | NOT NULL |  |
| `github_user_id` | `bigint` | NOT NULL |  |
| `github_login` | `character varying(255)` | NOT NULL |  |
| `access_token_enc` | `text` | NOT NULL |  |
| `refresh_token_enc` | `text` | null |  |
| `token_expires_at` | `timestamp with time zone` | null |  |
| `refresh_token_expires_at` | `timestamp with time zone` | null |  |
| `installation_id` | `bigint` | null |  |
| `scopes` | `character varying(500)` | NOT NULL | `''::character varying` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `github_identities_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `github_identities_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `github_identities_user_id_key` (UNIQUE): `UNIQUE (user_id)`

Indexes:

- `github_identities_pkey`: `CREATE UNIQUE INDEX github_identities_pkey ON public.github_identities USING btree (id)`
- `github_identities_user_id_key`: `CREATE UNIQUE INDEX github_identities_user_id_key ON public.github_identities USING btree (user_id)`
- `ix_github_identities_github_user_id`: `CREATE INDEX ix_github_identities_github_user_id ON public.github_identities USING btree (github_user_id)`

### `goals`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `title_enc` | `text` | NOT NULL |  |
| `description_enc` | `text` | null |  |
| `project_id` | `uuid` | null |  |
| `category` | `character varying(64)` | null |  |
| `status` | `character varying(16)` | NOT NULL | `'active'::character varying` |
| `priority` | `character varying(16)` | NOT NULL | `'medium'::character varying` |
| `target_date` | `timestamp with time zone` | null |  |
| `progress_pct` | `integer` | NOT NULL | `0` |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `deleted_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `goals_project_id_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL` ON DELETE SET NULL
- `goals_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `goals_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `goals_pkey`: `CREATE UNIQUE INDEX goals_pkey ON public.goals USING btree (id)`
- `ix_goals_user_id`: `CREATE INDEX ix_goals_user_id ON public.goals USING btree (user_id)`
- `ix_goals_user_sync_txid`: `CREATE INDEX ix_goals_user_sync_txid ON public.goals USING btree (user_id, sync_txid)`
- `ix_goals_user_updated`: `CREATE INDEX ix_goals_user_updated ON public.goals USING btree (user_id, updated_at)`

### `health_records`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `record_date` | `timestamp with time zone` | NOT NULL |  |
| `weight` | `double precision` | null |  |
| `water_ml` | `integer` | NOT NULL | `0` |
| `sleep_minutes` | `integer` | NOT NULL | `0` |
| `calories` | `integer` | NOT NULL | `0` |
| `exercise_minutes` | `integer` | NOT NULL | `0` |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `health_records_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `health_records_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `uq_health_records_user_date` (UNIQUE): `UNIQUE (user_id, record_date)`

Indexes:

- `health_records_pkey`: `CREATE UNIQUE INDEX health_records_pkey ON public.health_records USING btree (id)`
- `ix_health_records_user_id`: `CREATE INDEX ix_health_records_user_id ON public.health_records USING btree (user_id)`
- `ix_health_records_user_sync_txid`: `CREATE INDEX ix_health_records_user_sync_txid ON public.health_records USING btree (user_id, sync_txid)`
- `ix_health_records_user_updated`: `CREATE INDEX ix_health_records_user_updated ON public.health_records USING btree (user_id, updated_at)`
- `uq_health_records_user_date`: `CREATE UNIQUE INDEX uq_health_records_user_date ON public.health_records USING btree (user_id, record_date)`

### `insights`

PDF definition: T-049 `insights`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `user_id` | `uuid` | NOT NULL |  |
| `kind` | `character varying(64)` | NOT NULL |  |
| `payload_json` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `surfaced_at` | `timestamp with time zone` | null |  |
| `dismissed_at` | `timestamp with time zone` | null |  |
| `workspace_id` | `text` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |

Constraints:

- `insights_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `insights_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `insights_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `insights_pkey`: `CREATE UNIQUE INDEX insights_pkey ON public.insights USING btree (id)`
- `ix_insights_user_id`: `CREATE INDEX ix_insights_user_id ON public.insights USING btree (user_id)`
- `ix_insights_user_sync_txid`: `CREATE INDEX ix_insights_user_sync_txid ON public.insights USING btree (user_id, sync_txid)`

### `projects`

PDF definition: T-008 `projects`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `title_enc` | `text` | NOT NULL |  |
| `description_enc` | `text` | null |  |
| `status` | `character varying(16)` | NOT NULL | `'active'::character varying` |
| `target_date` | `timestamp with time zone` | null |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `deleted_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |

Constraints:

- `projects_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `projects_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `ix_projects_user_id`: `CREATE INDEX ix_projects_user_id ON public.projects USING btree (user_id)`
- `ix_projects_user_sync_txid`: `CREATE INDEX ix_projects_user_sync_txid ON public.projects USING btree (user_id, sync_txid)`
- `ix_projects_user_updated`: `CREATE INDEX ix_projects_user_updated ON public.projects USING btree (user_id, updated_at)`
- `projects_pkey`: `CREATE UNIQUE INDEX projects_pkey ON public.projects USING btree (id)`

### `tasks`

PDF definition: T-050 `tasks`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `title_enc` | `text` | NOT NULL |  |
| `description_enc` | `text` | null |  |
| `priority` | `character varying(16)` | NOT NULL | `'medium'::character varying` |
| `category` | `character varying(64)` | null |  |
| `due_date` | `timestamp with time zone` | null |  |
| `completed_at` | `timestamp with time zone` | null |  |
| `google_task_id` | `character varying(200)` | null |  |
| `user_id` | `uuid` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `deleted_at` | `timestamp with time zone` | null |  |
| `client_updated_at` | `timestamp with time zone` | null |  |
| `sync_txid` | `bigint` | NOT NULL | `((pg_current_xact_id())::text)::bigint` |
| `workspace_id` | `text` | null |  |

Constraints:

- `tasks_user_id_fkey` (FOREIGN KEY): `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `tasks_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `tasks_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `ix_tasks_user_id`: `CREATE INDEX ix_tasks_user_id ON public.tasks USING btree (user_id)`
- `ix_tasks_user_sync_txid`: `CREATE INDEX ix_tasks_user_sync_txid ON public.tasks USING btree (user_id, sync_txid)`
- `ix_tasks_user_updated`: `CREATE INDEX ix_tasks_user_updated ON public.tasks USING btree (user_id, updated_at)`
- `ix_tasks_user_workspace`: `CREATE INDEX ix_tasks_user_workspace ON public.tasks USING btree (user_id, workspace_id, sync_txid) WHERE (workspace_id IS NOT NULL)`
- `tasks_pkey`: `CREATE UNIQUE INDEX tasks_pkey ON public.tasks USING btree (id)`

## Devices and remote control (16 tables)

### `aura_control_changes`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `change_id` | `text` | NOT NULL |  |
| `actor` | `text` | NOT NULL |  |
| `platform` | `text` | NOT NULL |  |
| `target` | `text` | NOT NULL |  |
| `action` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `detail` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `deployment_id` | `text` | null |  |
| `previous_deployment_id` | `text` | null |  |
| `restore_ref` | `text` | null |  |
| `reason` | `text` | NOT NULL | `''::text` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_control_changes_pkey` (PRIMARY KEY): `PRIMARY KEY (change_id)`

Indexes:

- `aura_control_changes_actor_idx`: `CREATE INDEX aura_control_changes_actor_idx ON public.aura_control_changes USING btree (actor, created_at)`
- `aura_control_changes_created_idx`: `CREATE INDEX aura_control_changes_created_idx ON public.aura_control_changes USING btree (created_at DESC)`
- `aura_control_changes_open_idx`: `CREATE INDEX aura_control_changes_open_idx ON public.aura_control_changes USING btree (status) WHERE (status = ANY (ARRAY['watching'::text, 'rolling_back'::text]))`
- `aura_control_changes_pkey`: `CREATE UNIQUE INDEX aura_control_changes_pkey ON public.aura_control_changes USING btree (change_id)`

### `aura_control_leases`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `name` | `text` | NOT NULL |  |
| `holder` | `text` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_control_leases_pkey` (PRIMARY KEY): `PRIMARY KEY (name)`

Indexes:

- `aura_control_leases_pkey`: `CREATE UNIQUE INDEX aura_control_leases_pkey ON public.aura_control_leases USING btree (name)`

### `aura_control_platforms`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `platform` | `text` | NOT NULL |  |
| `secret_ref` | `text` | NOT NULL |  |
| `configured_by` | `text` | NOT NULL |  |
| `configured_at` | `timestamp with time zone` | NOT NULL |  |
| `verified_at` | `timestamp with time zone` | null |  |
| `verified_detail` | `text` | NOT NULL | `''::text` |
| `target` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_control_platforms_pkey` (PRIMARY KEY): `PRIMARY KEY (platform)`

Indexes:

- `aura_control_platforms_pkey`: `CREATE UNIQUE INDEX aura_control_platforms_pkey ON public.aura_control_platforms USING btree (platform)`

### `aura_control_step_up`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `digest` | `text` | NOT NULL |  |
| `subject` | `text` | NOT NULL |  |
| `email` | `text` | NOT NULL | `''::text` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_control_step_up_pkey` (PRIMARY KEY): `PRIMARY KEY (digest)`

Indexes:

- `aura_control_step_up_pkey`: `CREATE UNIQUE INDEX aura_control_step_up_pkey ON public.aura_control_step_up USING btree (digest)`
- `aura_control_step_up_subject_idx`: `CREATE INDEX aura_control_step_up_subject_idx ON public.aura_control_step_up USING btree (subject)`

### `aura_devices`

PDF definition: T-002 `devices`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `client_device_id` | `text` | NOT NULL |  |
| `platform` | `text` | NOT NULL | `'unknown'::text` |
| `public_key` | `text` | null |  |
| `last_seen_at` | `timestamp with time zone` | null |  |
| `revoked_at` | `timestamp with time zone` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_devices_client_device_id_check` (CHECK): `CHECK ((length(client_device_id) > 0))`
- `aura_devices_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_devices_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_devices_platform_check` (CHECK): `CHECK ((length(platform) > 0))`
- `aura_devices_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_devices_owner_id_client_device_id_key` (UNIQUE): `UNIQUE (owner_id, client_device_id)`

Indexes:

- `aura_devices_owner_id_client_device_id_key`: `CREATE UNIQUE INDEX aura_devices_owner_id_client_device_id_key ON public.aura_devices USING btree (owner_id, client_device_id)`
- `aura_devices_pkey`: `CREATE UNIQUE INDEX aura_devices_pkey ON public.aura_devices USING btree (id)`
- `ix_aura_devices_owner_seen`: `CREATE INDEX ix_aura_devices_owner_seen ON public.aura_devices USING btree (owner_id, last_seen_at DESC)`

### `aura_notification_settings`

PDF definition: T-003 `settings`

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `disabled_kinds` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `push_enabled` | `boolean` | NOT NULL | `true` |
| `quiet_enabled` | `boolean` | NOT NULL | `false` |
| `quiet_start` | `text` | null |  |
| `quiet_end` | `text` | null |  |
| `quiet_timezone` | `text` | null |  |

Constraints:

- `aura_notification_settings_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_notification_settings_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id)`

Indexes:

- `aura_notification_settings_pkey`: `CREATE UNIQUE INDEX aura_notification_settings_pkey ON public.aura_notification_settings USING btree (owner_id)`

### `aura_notifications`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `params` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `read_at` | `timestamp with time zone` | null |  |
| `dedupe_key` | `text` | null |  |

Constraints:

- `aura_notifications_dedupe_key_check` (CHECK): `CHECK (((dedupe_key IS NULL) OR ((length(dedupe_key) >= 1) AND (length(dedupe_key) <= 200))))`
- `aura_notifications_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 100)))`
- `aura_notifications_kind_check` (CHECK): `CHECK (((length(kind) >= 1) AND (length(kind) <= 64)))`
- `aura_notifications_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_notifications_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_notifications_pkey`: `CREATE UNIQUE INDEX aura_notifications_pkey ON public.aura_notifications USING btree (id)`
- `ix_aura_notifications_owner_created`: `CREATE INDEX ix_aura_notifications_owner_created ON public.aura_notifications USING btree (owner_id, created_at DESC, id DESC)`
- `ix_aura_notifications_owner_unread`: `CREATE INDEX ix_aura_notifications_owner_unread ON public.aura_notifications USING btree (owner_id) WHERE (read_at IS NULL)`
- `uq_aura_notifications_owner_dedupe`: `CREATE UNIQUE INDEX uq_aura_notifications_owner_dedupe ON public.aura_notifications USING btree (owner_id, dedupe_key) WHERE (dedupe_key IS NOT NULL)`

### `aura_push_devices`

PDF definition: T-002 `devices`

| Column | Type | Null | Default |
|---|---|---|---|
| `user_id` | `text` | NOT NULL |  |
| `device_id` | `text` | NOT NULL |  |
| `token` | `text` | NOT NULL |  |
| `platform` | `text` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_push_devices_device_id_check` (CHECK): `CHECK ((length(device_id) > 0))`
- `aura_push_devices_token_check` (CHECK): `CHECK ((length(token) > 0))`
- `aura_push_devices_user_id_check` (CHECK): `CHECK ((length(user_id) > 0))`
- `aura_push_devices_pkey` (PRIMARY KEY): `PRIMARY KEY (user_id, device_id)`
- `aura_push_devices_token_key` (UNIQUE): `UNIQUE (token)`

Indexes:

- `aura_push_devices_pkey`: `CREATE UNIQUE INDEX aura_push_devices_pkey ON public.aura_push_devices USING btree (user_id, device_id)`
- `aura_push_devices_token_key`: `CREATE UNIQUE INDEX aura_push_devices_token_key ON public.aura_push_devices USING btree (token)`

### `aura_remote_attempts`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_remote_attempts_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`

Indexes:

- `ix_aura_remote_attempts_owner_at`: `CREATE INDEX ix_aura_remote_attempts_owner_at ON public.aura_remote_attempts USING btree (owner_id, at)`

### `aura_remote_commands`

PDF definition: T-056 `device_commands`

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `session_id` | `text` | NOT NULL |  |
| `seq` | `integer` | NOT NULL |  |
| `command_id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `text` | `text` | NOT NULL | `''::text` |
| `at` | `timestamp with time zone` | NOT NULL |  |
| `project_id` | `text` | null |  |
| `approval_id` | `text` | null |  |
| `expected_hash` | `text` | null |  |
| `state` | `text` | NOT NULL | `'legacy'::text` |
| `expires_at` | `timestamp with time zone` | null |  |
| `result_enc` | `text` | null |  |

Constraints:

- `aura_remote_commands_kind_check` (CHECK): `CHECK ((kind = ANY (ARRAY['message'::text, 'stop'::text])))`
- `aura_remote_commands_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['legacy'::text, 'pending'::text, 'delivered'::text, 'applied'::text, 'failed'::text, 'expired'::text, 'cancelled'::text])))`
- `aura_remote_commands_approval_fkey` (FOREIGN KEY): `FOREIGN KEY (approval_id) REFERENCES aura_tool_approvals(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_remote_commands_owner_id_session_id_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions(owner_id, session_id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_remote_commands_project_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES aura_code_projects(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_remote_commands_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, session_id, seq)`

Indexes:

- `aura_remote_commands_pkey`: `CREATE UNIQUE INDEX aura_remote_commands_pkey ON public.aura_remote_commands USING btree (owner_id, session_id, seq)`

### `aura_remote_events`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `session_id` | `text` | NOT NULL |  |
| `seq` | `integer` | NOT NULL |  |
| `at` | `timestamp with time zone` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `role` | `text` | null |  |
| `text` | `text` | NOT NULL | `''::text` |
| `blocks` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `file` | `jsonb` | null |  |

Constraints:

- `aura_remote_events_owner_id_session_id_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions(owner_id, session_id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_remote_events_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, session_id, seq)`

Indexes:

- `aura_remote_events_pkey`: `CREATE UNIQUE INDEX aura_remote_events_pkey ON public.aura_remote_events USING btree (owner_id, session_id, seq)`

### `aura_remote_files`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `session_id` | `text` | NOT NULL |  |
| `path` | `text` | NOT NULL |  |
| `added` | `integer` | NOT NULL | `0` |
| `removed` | `integer` | NOT NULL | `0` |
| `diff` | `text` | NOT NULL | `''::text` |
| `content` | `text` | null |  |
| `truncated` | `boolean` | NOT NULL | `false` |
| `changed_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_remote_files_path_check` (CHECK): `CHECK (((length(path) >= 1) AND (length(path) <= 1024)))`
- `aura_remote_files_owner_id_session_id_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions(owner_id, session_id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_remote_files_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, session_id, path)`

Indexes:

- `aura_remote_files_pkey`: `CREATE UNIQUE INDEX aura_remote_files_pkey ON public.aura_remote_files USING btree (owner_id, session_id, path)`

### `aura_remote_keys`

PDF definition: T-055 `device_pairings`

| Column | Type | Null | Default |
|---|---|---|---|
| `pairing_id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `key` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `link_id` | `text` | null |  |
| `phone_name` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_remote_keys_key_check` (CHECK): `CHECK ((length(key) = ANY (ARRAY[6, 12])))`
- `aura_remote_keys_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_remote_keys_pairing_id_check` (CHECK): `CHECK (((length(pairing_id) >= 1) AND (length(pairing_id) <= 100)))`
- `aura_remote_keys_phone_name_check` (CHECK): `CHECK (((phone_name IS NULL) OR (length(phone_name) <= 100)))`
- `aura_remote_keys_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'linked'::text, 'cancelled'::text])))`
- `aura_remote_keys_pkey` (PRIMARY KEY): `PRIMARY KEY (pairing_id)`

Indexes:

- `aura_remote_keys_pkey`: `CREATE UNIQUE INDEX aura_remote_keys_pkey ON public.aura_remote_keys USING btree (pairing_id)`
- `ix_aura_remote_keys_owner_created`: `CREATE INDEX ix_aura_remote_keys_owner_created ON public.aura_remote_keys USING btree (owner_id, created_at)`
- `ix_aura_remote_keys_owner_pending`: `CREATE INDEX ix_aura_remote_keys_owner_pending ON public.aura_remote_keys USING btree (owner_id, key) WHERE (status = 'pending'::text)`

### `aura_remote_links`

PDF definition: T-002 `devices`, T-055 `device_pairings`

| Column | Type | Null | Default |
|---|---|---|---|
| `link_id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `device_name` | `text` | NOT NULL |  |
| `platform` | `text` | null |  |
| `phone_name` | `text` | null |  |
| `daemon_device_id` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `desktop_seen_at` | `timestamp with time zone` | null |  |
| `phone_seen_at` | `timestamp with time zone` | null |  |
| `idle_timeout_minutes` | `integer` | null |  |
| `revoked_at` | `timestamp with time zone` | null |  |
| `phone_device_id` | `text` | null |  |
| `desktop_device_id` | `text` | null |  |

Constraints:

- `aura_remote_links_device_name_check` (CHECK): `CHECK (((length(device_name) >= 1) AND (length(device_name) <= 100)))`
- `aura_remote_links_idle_timeout_minutes_check` (CHECK): `CHECK (((idle_timeout_minutes IS NULL) OR ((idle_timeout_minutes >= 1) AND (idle_timeout_minutes <= 1440))))`
- `aura_remote_links_link_id_check` (CHECK): `CHECK (((length(link_id) >= 1) AND (length(link_id) <= 100)))`
- `aura_remote_links_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_remote_links_phone_name_check` (CHECK): `CHECK (((phone_name IS NULL) OR (length(phone_name) <= 100)))`
- `aura_remote_links_desktop_device_fkey` (FOREIGN KEY): `FOREIGN KEY (desktop_device_id) REFERENCES aura_devices(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_remote_links_phone_device_fkey` (FOREIGN KEY): `FOREIGN KEY (phone_device_id) REFERENCES aura_devices(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_remote_links_pkey` (PRIMARY KEY): `PRIMARY KEY (link_id)`

Indexes:

- `aura_remote_links_pkey`: `CREATE UNIQUE INDEX aura_remote_links_pkey ON public.aura_remote_links USING btree (link_id)`
- `ix_aura_remote_links_owner`: `CREATE INDEX ix_aura_remote_links_owner ON public.aura_remote_links USING btree (owner_id, created_at DESC)`

### `aura_remote_projects`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `link_id` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `file_count` | `integer` | null |  |
| `branch` | `text` | null |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_remote_projects_branch_check` (CHECK): `CHECK (((branch IS NULL) OR (length(branch) <= 200)))`
- `aura_remote_projects_file_count_check` (CHECK): `CHECK (((file_count IS NULL) OR (file_count >= 0)))`
- `aura_remote_projects_name_check` (CHECK): `CHECK (((length(name) >= 1) AND (length(name) <= 200)))`
- `aura_remote_projects_project_id_check` (CHECK): `CHECK (((length(project_id) >= 1) AND (length(project_id) <= 64)))`
- `aura_remote_projects_link_id_fkey` (FOREIGN KEY): `FOREIGN KEY (link_id) REFERENCES aura_remote_links(link_id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_remote_projects_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, link_id, project_id)`

Indexes:

- `aura_remote_projects_pkey`: `CREATE UNIQUE INDEX aura_remote_projects_pkey ON public.aura_remote_projects USING btree (owner_id, link_id, project_id)`

### `aura_remote_sessions`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `session_id` | `text` | NOT NULL |  |
| `link_id` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL |  |
| `title` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `last_seq` | `integer` | NOT NULL | `0` |
| `last_cmd_seq` | `integer` | NOT NULL | `0` |

Constraints:

- `aura_remote_sessions_session_id_check` (CHECK): `CHECK (((length(session_id) >= 1) AND (length(session_id) <= 64)))`
- `aura_remote_sessions_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['running'::text, 'waiting_approval'::text, 'done'::text, 'failed'::text])))`
- `aura_remote_sessions_title_check` (CHECK): `CHECK ((length(title) <= 300))`
- `aura_remote_sessions_link_id_fkey` (FOREIGN KEY): `FOREIGN KEY (link_id) REFERENCES aura_remote_links(link_id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_remote_sessions_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, session_id)`

Indexes:

- `aura_remote_sessions_pkey`: `CREATE UNIQUE INDEX aura_remote_sessions_pkey ON public.aura_remote_sessions USING btree (owner_id, session_id)`
- `ix_aura_remote_sessions_owner_updated`: `CREATE INDEX ix_aura_remote_sessions_owner_updated ON public.aura_remote_sessions USING btree (owner_id, updated_at DESC)`

## Shared knowledge (21 tables)

### `aura_analysis_runs`

PDF definition: T-028 `analysis_runs`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `start_event_id` | `text` | null |  |
| `finish_event_id` | `text` | null |  |
| `kind` | `text` | NOT NULL |  |
| `input_version_ref` | `text` | NOT NULL |  |
| `model_version` | `text` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'queued'::text` |
| `result_enc` | `text` | null |  |
| `started_at` | `timestamp with time zone` | NOT NULL |  |
| `ended_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_analysis_runs_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_analysis_runs_input_version_ref_check` (CHECK): `CHECK ((length(input_version_ref) > 0))`
- `aura_analysis_runs_kind_check` (CHECK): `CHECK ((length(kind) > 0))`
- `aura_analysis_runs_model_version_check` (CHECK): `CHECK ((length(model_version) > 0))`
- `aura_analysis_runs_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['queued'::text, 'running'::text, 'succeeded'::text, 'failed'::text])))`
- `aura_analysis_runs_finish_event_id_fkey` (FOREIGN KEY): `FOREIGN KEY (finish_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_analysis_runs_start_event_id_fkey` (FOREIGN KEY): `FOREIGN KEY (start_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_analysis_runs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_analysis_runs_pkey`: `CREATE UNIQUE INDEX aura_analysis_runs_pkey ON public.aura_analysis_runs USING btree (id)`
- `ix_aura_analysis_runs_start_event`: `CREATE INDEX ix_aura_analysis_runs_start_event ON public.aura_analysis_runs USING btree (start_event_id)`
- `ix_aura_analysis_runs_state`: `CREATE INDEX ix_aura_analysis_runs_state ON public.aura_analysis_runs USING btree (state, started_at)`

### `aura_change_events`

PDF definition: T-040 `change_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `claim_id` | `text` | null |  |
| `version_id` | `text` | null |  |
| `review_id` | `text` | null |  |
| `analysis_id` | `text` | null |  |
| `actor_ref` | `text` | NOT NULL |  |
| `actor_kind` | `text` | NOT NULL |  |
| `action` | `text` | NOT NULL |  |
| `target_type` | `text` | NOT NULL |  |
| `target_ref` | `text` | NOT NULL |  |
| `before_ref` | `text` | null |  |
| `after_ref` | `text` | null |  |
| `outcome` | `text` | NOT NULL |  |
| `occurred_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `correlation_id` | `text` | null |  |

Constraints:

- `aura_change_events_action_check` (CHECK): `CHECK ((length(action) > 0))`
- `aura_change_events_actor_kind_check` (CHECK): `CHECK ((actor_kind = ANY (ARRAY['user'::text, 'service'::text, 'system'::text, 'agent'::text])))`
- `aura_change_events_actor_ref_check` (CHECK): `CHECK ((length(actor_ref) > 0))`
- `aura_change_events_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_change_events_outcome_check` (CHECK): `CHECK ((length(outcome) > 0))`
- `aura_change_events_target_ref_check` (CHECK): `CHECK ((length(target_ref) > 0))`
- `aura_change_events_target_type_check` (CHECK): `CHECK ((length(target_type) > 0))`
- `aura_change_events_analysis_id_fkey` (FOREIGN KEY): `FOREIGN KEY (analysis_id) REFERENCES aura_knowledge_analyses(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_change_events_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_change_events_review_id_fkey` (FOREIGN KEY): `FOREIGN KEY (review_id) REFERENCES aura_review_events(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_change_events_version_id_fkey` (FOREIGN KEY): `FOREIGN KEY (version_id) REFERENCES aura_knowledge_versions(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_change_events_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_change_events_pkey`: `CREATE UNIQUE INDEX aura_change_events_pkey ON public.aura_change_events USING btree (id)`
- `ix_aura_change_events_claim`: `CREATE INDEX ix_aura_change_events_claim ON public.aura_change_events USING btree (claim_id)`
- `ix_aura_change_events_correlation`: `CREATE INDEX ix_aura_change_events_correlation ON public.aura_change_events USING btree (correlation_id)`
- `ix_aura_change_events_target`: `CREATE INDEX ix_aura_change_events_target ON public.aura_change_events USING btree (target_type, target_ref, occurred_at)`

Triggers:

- `aura_change_events_append_only`

### `aura_chunks`

PDF definition: T-032 `knowledge_chunks`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `document_id` | `text` | NOT NULL |  |
| `document_version` | `integer` | NOT NULL |  |
| `idx` | `integer` | NOT NULL |  |
| `content` | `text` | NOT NULL |  |
| `heading_path` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `token_estimate` | `integer` | NOT NULL | `0` |
| `owner_id` | `text` | null |  |
| `trust_tier` | `integer` | NOT NULL | `1` |
| `metadata` | `jsonb` | NOT NULL | `'{}'::jsonb` |

Constraints:

- `aura_chunks_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_chunks_pkey`: `CREATE UNIQUE INDEX aura_chunks_pkey ON public.aura_chunks USING btree (id)`
- `ix_aura_chunks_document`: `CREATE INDEX ix_aura_chunks_document ON public.aura_chunks USING btree (document_id, document_version, idx)`

### `aura_claim_evidence`

PDF definition: T-034 `claim_evidence`

| Column | Type | Null | Default |
|---|---|---|---|
| `claim_id` | `text` | NOT NULL |  |
| `document_id` | `text` | NOT NULL |  |
| `document_version` | `integer` | NOT NULL |  |
| `excerpt_ref` | `text` | NOT NULL |  |
| `stance` | `text` | NOT NULL |  |

Constraints:

- `aura_claim_evidence_excerpt_ref_check` (CHECK): `CHECK ((length(excerpt_ref) > 0))`
- `aura_claim_evidence_stance_check` (CHECK): `CHECK ((stance = ANY (ARRAY['supports'::text, 'contradicts'::text])))`
- `aura_claim_evidence_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_claim_evidence_document_id_document_version_fkey` (FOREIGN KEY): `FOREIGN KEY (document_id, document_version) REFERENCES aura_documents(id, version) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_claim_evidence_pkey` (PRIMARY KEY): `PRIMARY KEY (claim_id, document_id, document_version, excerpt_ref)`

Indexes:

- `aura_claim_evidence_pkey`: `CREATE UNIQUE INDEX aura_claim_evidence_pkey ON public.aura_claim_evidence USING btree (claim_id, document_id, document_version, excerpt_ref)`
- `ix_aura_claim_evidence_document`: `CREATE INDEX ix_aura_claim_evidence_document ON public.aura_claim_evidence USING btree (document_id, document_version)`

Triggers:

- `aura_claim_evidence_public_only`

### `aura_claims`

PDF definition: T-033 `claims`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `statement` | `text` | NOT NULL |  |
| `topic` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL | `'pending'::text` |
| `volatility` | `text` | NOT NULL |  |
| `valid_until` | `timestamp with time zone` | null |  |
| `next_review_at` | `timestamp with time zone` | null |  |
| `last_verified_at` | `timestamp with time zone` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_claims_check` (CHECK): `CHECK (((volatility = 'stable'::text) OR (status <> 'approved'::text) OR ((last_verified_at IS NOT NULL) AND (valid_until IS NOT NULL) AND (next_review_at IS NOT NULL) AND (next_review_at <= (last_verified_at + '30 days'::interval)) AND (valid_until <= (last_verified_at + '90 days'::interval)) AND (next_review_at <= valid_until))))`
- `aura_claims_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_claims_statement_check` (CHECK): `CHECK ((length(statement) > 0))`
- `aura_claims_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'expired'::text, 'superseded'::text])))`
- `aura_claims_topic_check` (CHECK): `CHECK ((length(topic) > 0))`
- `aura_claims_volatility_check` (CHECK): `CHECK ((volatility = ANY (ARRAY['stable'::text, 'dynamic'::text])))`
- `aura_claims_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_claims_pkey`: `CREATE UNIQUE INDEX aura_claims_pkey ON public.aura_claims USING btree (id)`
- `ix_aura_claims_review`: `CREATE INDEX ix_aura_claims_review ON public.aura_claims USING btree (next_review_at) WHERE (status = 'approved'::text)`
- `ix_aura_claims_status_validity`: `CREATE INDEX ix_aura_claims_status_validity ON public.aura_claims USING btree (status, valid_until)`

### `aura_corpus_revisions`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_key` | `text` | NOT NULL |  |
| `revision` | `bigint` | NOT NULL | `0` |

Constraints:

- `aura_corpus_revisions_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_key)`

Indexes:

- `aura_corpus_revisions_pkey`: `CREATE UNIQUE INDEX aura_corpus_revisions_pkey ON public.aura_corpus_revisions USING btree (owner_key)`

### `aura_documents`

PDF definition: T-031 `documents`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `version` | `integer` | NOT NULL |  |
| `title` | `text` | NOT NULL | `''::text` |
| `content` | `text` | NOT NULL |  |
| `content_hash` | `text` | NOT NULL |  |
| `source_type` | `text` | NOT NULL | `'upload'::text` |
| `source_uri` | `text` | null |  |
| `owner_id` | `text` | null |  |
| `trust_tier` | `integer` | NOT NULL | `1` |
| `status` | `text` | NOT NULL | `'active'::text` |
| `language` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `metadata` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `cag_pinned` | `boolean` | NOT NULL | `false` |
| `snapshot_id` | `text` | null |  |

Constraints:

- `aura_documents_snapshot_fkey` (FOREIGN KEY): `FOREIGN KEY (snapshot_id) REFERENCES aura_source_snapshots(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_documents_pkey` (PRIMARY KEY): `PRIMARY KEY (id, version)`

Indexes:

- `aura_documents_pkey`: `CREATE UNIQUE INDEX aura_documents_pkey ON public.aura_documents USING btree (id, version)`
- `ix_aura_documents_active`: `CREATE INDEX ix_aura_documents_active ON public.aura_documents USING btree (owner_id, updated_at DESC) WHERE (status = 'active'::text)`
- `ix_aura_documents_cag_pinned`: `CREATE INDEX ix_aura_documents_cag_pinned ON public.aura_documents USING btree (owner_id) WHERE (cag_pinned AND (status = 'active'::text))`
- `ix_aura_documents_hash`: `CREATE INDEX ix_aura_documents_hash ON public.aura_documents USING btree (content_hash, owner_id)`

### `aura_graph_entities`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL | `''::text` |
| `key` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `type` | `text` | NOT NULL |  |
| `aliases` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `attributes` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `mention_count` | `integer` | NOT NULL | `1` |
| `first_seen` | `timestamp with time zone` | NOT NULL | `now()` |
| `last_seen` | `timestamp with time zone` | NOT NULL | `now()` |
| `sources` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `confidence` | `double precision` | NOT NULL | `0.5` |
| `valid_from` | `timestamp with time zone` | null |  |
| `valid_to` | `timestamp with time zone` | null |  |

Constraints:

- `aura_graph_entities_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, key)`

Indexes:

- `aura_graph_entities_pkey`: `CREATE UNIQUE INDEX aura_graph_entities_pkey ON public.aura_graph_entities USING btree (owner_id, key)`
- `ix_aura_graph_entities_current`: `CREATE INDEX ix_aura_graph_entities_current ON public.aura_graph_entities USING btree (owner_id, type) WHERE (valid_to IS NULL)`
- `ix_aura_graph_entities_owner`: `CREATE INDEX ix_aura_graph_entities_owner ON public.aura_graph_entities USING btree (owner_id)`

### `aura_graph_entity_aliases`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `entity_key` | `text` | NOT NULL |  |
| `alias` | `text` | NOT NULL |  |
| `alias_norm` | `text` | NOT NULL |  |

Constraints:

- `aura_graph_entity_aliases_owner_id_entity_key_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, entity_key) REFERENCES aura_graph_entities(owner_id, key) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_graph_entity_aliases_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, entity_key, alias_norm)`

Indexes:

- `aura_graph_entity_aliases_pkey`: `CREATE UNIQUE INDEX aura_graph_entity_aliases_pkey ON public.aura_graph_entity_aliases USING btree (owner_id, entity_key, alias_norm)`
- `ix_aura_graph_entity_aliases_norm`: `CREATE INDEX ix_aura_graph_entity_aliases_norm ON public.aura_graph_entity_aliases USING btree (owner_id, alias_norm)`

### `aura_graph_entity_provenance`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `entity_key` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL |  |
| `document_id` | `text` | null |  |
| `document_version` | `integer` | null |  |
| `extractor` | `text` | NOT NULL | `''::text` |
| `confidence` | `double precision` | NOT NULL |  |
| `recorded_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `retired_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_graph_entity_provenance_confidence_check` (CHECK): `CHECK (((confidence >= (0)::double precision) AND (confidence <= (1)::double precision)))`
- `aura_graph_entity_provenance_owner_id_entity_key_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, entity_key) REFERENCES aura_graph_entities(owner_id, key) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_graph_entity_provenance_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, entity_key, source_id)`

Indexes:

- `aura_graph_entity_provenance_pkey`: `CREATE UNIQUE INDEX aura_graph_entity_provenance_pkey ON public.aura_graph_entity_provenance USING btree (owner_id, entity_key, source_id)`
- `ix_aura_graph_entity_provenance_document`: `CREATE INDEX ix_aura_graph_entity_provenance_document ON public.aura_graph_entity_provenance USING btree (owner_id, document_id)`

### `aura_graph_entity_types`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `name` | `text` | NOT NULL |  |
| `literal` | `boolean` | NOT NULL | `false` |
| `description` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_graph_entity_types_pkey` (PRIMARY KEY): `PRIMARY KEY (name)`

Indexes:

- `aura_graph_entity_types_pkey`: `CREATE UNIQUE INDEX aura_graph_entity_types_pkey ON public.aura_graph_entity_types USING btree (name)`

### `aura_graph_relation_provenance`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `subject_key` | `text` | NOT NULL |  |
| `predicate` | `text` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL |  |
| `document_id` | `text` | null |  |
| `document_version` | `integer` | null |  |
| `extractor` | `text` | NOT NULL | `''::text` |
| `confidence` | `double precision` | NOT NULL |  |
| `recorded_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `retired_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_graph_relation_provenance_confidence_check` (CHECK): `CHECK (((confidence >= (0)::double precision) AND (confidence <= (1)::double precision)))`
- `aura_graph_relation_provenanc_owner_id_subject_key_predica_fkey` (FOREIGN KEY): `FOREIGN KEY (owner_id, subject_key, predicate, object_key) REFERENCES aura_graph_relations(owner_id, subject_key, predicate, object_key) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_graph_relation_provenance_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, subject_key, predicate, object_key, source_id)`

Indexes:

- `aura_graph_relation_provenance_pkey`: `CREATE UNIQUE INDEX aura_graph_relation_provenance_pkey ON public.aura_graph_relation_provenance USING btree (owner_id, subject_key, predicate, object_key, source_id)`
- `ix_aura_graph_relation_provenance_document`: `CREATE INDEX ix_aura_graph_relation_provenance_document ON public.aura_graph_relation_provenance USING btree (owner_id, document_id)`

### `aura_graph_relation_types`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `predicate` | `text` | NOT NULL |  |
| `subject_types` | `text[]` | NOT NULL |  |
| `object_types` | `text[]` | NOT NULL |  |
| `description` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_graph_relation_types_pkey` (PRIMARY KEY): `PRIMARY KEY (predicate)`

Indexes:

- `aura_graph_relation_types_pkey`: `CREATE UNIQUE INDEX aura_graph_relation_types_pkey ON public.aura_graph_relation_types USING btree (predicate)`

### `aura_graph_relations`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL | `''::text` |
| `subject_key` | `text` | NOT NULL |  |
| `predicate` | `text` | NOT NULL |  |
| `object_key` | `text` | NOT NULL |  |
| `confidence` | `double precision` | NOT NULL | `0.5` |
| `sources` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `attributes` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `valid_from` | `timestamp with time zone` | null |  |
| `valid_to` | `timestamp with time zone` | null |  |

Constraints:

- `aura_graph_relations_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, subject_key, predicate, object_key)`

Indexes:

- `aura_graph_relations_pkey`: `CREATE UNIQUE INDEX aura_graph_relations_pkey ON public.aura_graph_relations USING btree (owner_id, subject_key, predicate, object_key)`
- `ix_aura_graph_relations_current`: `CREATE INDEX ix_aura_graph_relations_current ON public.aura_graph_relations USING btree (owner_id) WHERE (valid_to IS NULL)`
- `ix_aura_graph_relations_object`: `CREATE INDEX ix_aura_graph_relations_object ON public.aura_graph_relations USING btree (owner_id, object_key)`
- `ix_aura_graph_relations_owner`: `CREATE INDEX ix_aura_graph_relations_owner ON public.aura_graph_relations USING btree (owner_id)`
- `ix_aura_graph_relations_subject`: `CREATE INDEX ix_aura_graph_relations_subject ON public.aura_graph_relations USING btree (owner_id, subject_key)`

### `aura_ingestion_jobs`

PDF definition: T-037 `ingestion_jobs`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `query_hash` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL | `'queued'::text` |
| `retries` | `integer` | NOT NULL | `0` |
| `started_at` | `timestamp with time zone` | null |  |
| `correlation_id` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_ingestion_jobs_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_ingestion_jobs_query_hash_check` (CHECK): `CHECK ((query_hash ~ '^[0-9a-f]{64}$'::text))`
- `aura_ingestion_jobs_retries_check` (CHECK): `CHECK ((retries >= 0))`
- `aura_ingestion_jobs_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'succeeded'::text, 'failed'::text, 'cancelled'::text])))`
- `aura_ingestion_jobs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_ingestion_jobs_pkey`: `CREATE UNIQUE INDEX aura_ingestion_jobs_pkey ON public.aura_ingestion_jobs USING btree (id)`
- `ix_aura_ingestion_jobs_query`: `CREATE INDEX ix_aura_ingestion_jobs_query ON public.aura_ingestion_jobs USING btree (query_hash)`
- `ix_aura_ingestion_jobs_status`: `CREATE INDEX ix_aura_ingestion_jobs_status ON public.aura_ingestion_jobs USING btree (status, started_at)`

### `aura_knowledge_analyses`

PDF definition: T-039 `knowledge_analyses`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `claim_id` | `text` | null |  |
| `version_id` | `text` | null |  |
| `input_ref` | `text` | NOT NULL |  |
| `input_hash` | `text` | NOT NULL |  |
| `method_version` | `text` | NOT NULL |  |
| `outcome` | `text` | NOT NULL |  |
| `result_enc` | `text` | null |  |
| `started_at` | `timestamp with time zone` | NOT NULL |  |
| `ended_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_knowledge_analyses_check` (CHECK): `CHECK (((version_id IS NULL) OR (claim_id IS NOT NULL)))`
- `aura_knowledge_analyses_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_knowledge_analyses_input_hash_check` (CHECK): `CHECK ((input_hash ~ '^[0-9a-f]{64}$'::text))`
- `aura_knowledge_analyses_input_ref_check` (CHECK): `CHECK ((length(input_ref) > 0))`
- `aura_knowledge_analyses_method_version_check` (CHECK): `CHECK ((length(method_version) > 0))`
- `aura_knowledge_analyses_outcome_check` (CHECK): `CHECK ((length(outcome) > 0))`
- `aura_knowledge_analyses_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_knowledge_analyses_claim_id_version_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id, version_id) REFERENCES aura_knowledge_versions(claim_id, id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_knowledge_analyses_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_knowledge_analyses_pkey`: `CREATE UNIQUE INDEX aura_knowledge_analyses_pkey ON public.aura_knowledge_analyses USING btree (id)`
- `ix_aura_knowledge_analyses_input`: `CREATE INDEX ix_aura_knowledge_analyses_input ON public.aura_knowledge_analyses USING btree (input_hash)`
- `ix_aura_knowledge_analyses_version`: `CREATE INDEX ix_aura_knowledge_analyses_version ON public.aura_knowledge_analyses USING btree (version_id)`

### `aura_knowledge_sources`

PDF definition: T-029 `sources`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `type` | `text` | NOT NULL |  |
| `uri` | `text` | NOT NULL |  |
| `owner_id` | `text` | null |  |
| `trust_tier` | `integer` | NOT NULL | `2` |
| `enabled` | `boolean` | NOT NULL | `true` |
| `cursor` | `text` | null |  |
| `max_documents` | `integer` | NOT NULL | `1000` |
| `max_bytes_per_document` | `integer` | NOT NULL | `5242880` |
| `schedule_cron` | `text` | NOT NULL | `'0 2 * * *'::text` |
| `credentials_ref` | `text` | null |  |
| `last_success_at` | `timestamp with time zone` | null |  |
| `metadata` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `name` | `text` | NOT NULL | `''::text` |
| `publisher` | `text` | NOT NULL | `''::text` |
| `domains` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `language` | `text` | null |  |
| `license_spdx` | `text` | null |  |
| `license_status` | `text` | NOT NULL | `'unknown'::text` |
| `attribution` | `text` | NOT NULL | `''::text` |
| `license_override` | `jsonb` | null |  |

Constraints:

- `aura_knowledge_sources_license_status_check` (CHECK): `CHECK ((license_status = ANY (ARRAY['approved'::text, 'restricted'::text, 'unknown'::text, 'overridden'::text])))`
- `aura_knowledge_sources_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_knowledge_sources_pkey`: `CREATE UNIQUE INDEX aura_knowledge_sources_pkey ON public.aura_knowledge_sources USING btree (id)`
- `ix_aura_knowledge_sources_enabled`: `CREATE INDEX ix_aura_knowledge_sources_enabled ON public.aura_knowledge_sources USING btree (enabled)`

### `aura_knowledge_versions`

PDF definition: T-035 `knowledge_versions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `claim_id` | `text` | NOT NULL |  |
| `previous_version_id` | `text` | null |  |
| `statement_snapshot` | `text` | NOT NULL |  |
| `effective_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_knowledge_versions_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_knowledge_versions_statement_snapshot_check` (CHECK): `CHECK ((length(statement_snapshot) > 0))`
- `aura_knowledge_versions_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_knowledge_versions_claim_id_previous_version_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id, previous_version_id) REFERENCES aura_knowledge_versions(claim_id, id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_knowledge_versions_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_knowledge_versions_claim_id_id_key` (UNIQUE): `UNIQUE (claim_id, id)`

Indexes:

- `aura_knowledge_versions_claim_id_id_key`: `CREATE UNIQUE INDEX aura_knowledge_versions_claim_id_id_key ON public.aura_knowledge_versions USING btree (claim_id, id)`
- `aura_knowledge_versions_pkey`: `CREATE UNIQUE INDEX aura_knowledge_versions_pkey ON public.aura_knowledge_versions USING btree (id)`
- `ix_aura_knowledge_versions_claim`: `CREATE INDEX ix_aura_knowledge_versions_claim ON public.aura_knowledge_versions USING btree (claim_id, effective_at)`

Triggers:

- `aura_knowledge_versions_immutable`

### `aura_refresh_jobs`

PDF definition: T-038 `refresh_jobs`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `claim_id` | `text` | NOT NULL |  |
| `due_at` | `timestamp with time zone` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'scheduled'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_refresh_jobs_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_refresh_jobs_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['scheduled'::text, 'running'::text, 'done'::text, 'failed'::text, 'skipped'::text])))`
- `aura_refresh_jobs_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_refresh_jobs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_refresh_jobs_pkey`: `CREATE UNIQUE INDEX aura_refresh_jobs_pkey ON public.aura_refresh_jobs USING btree (id)`
- `ix_aura_refresh_jobs_claim`: `CREATE INDEX ix_aura_refresh_jobs_claim ON public.aura_refresh_jobs USING btree (claim_id)`
- `ix_aura_refresh_jobs_due`: `CREATE INDEX ix_aura_refresh_jobs_due ON public.aura_refresh_jobs USING btree (state, due_at)`

### `aura_review_events`

PDF definition: T-036 `review_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `claim_id` | `text` | NOT NULL |  |
| `version_id` | `text` | NOT NULL |  |
| `analysis_id` | `text` | null |  |
| `outcome` | `text` | NOT NULL |  |
| `reviewer_ref` | `text` | NOT NULL |  |
| `reason_enc` | `text` | null |  |
| `reviewed_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_review_events_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_review_events_outcome_check` (CHECK): `CHECK ((outcome = ANY (ARRAY['approved'::text, 'rejected'::text, 'needs_work'::text])))`
- `aura_review_events_reviewer_ref_check` (CHECK): `CHECK ((length(reviewer_ref) > 0))`
- `aura_review_events_analysis_id_fkey` (FOREIGN KEY): `FOREIGN KEY (analysis_id) REFERENCES aura_knowledge_analyses(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_review_events_claim_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id) REFERENCES aura_claims(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_review_events_claim_id_version_id_fkey` (FOREIGN KEY): `FOREIGN KEY (claim_id, version_id) REFERENCES aura_knowledge_versions(claim_id, id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_review_events_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_review_events_pkey`: `CREATE UNIQUE INDEX aura_review_events_pkey ON public.aura_review_events USING btree (id)`
- `ix_aura_review_events_version`: `CREATE INDEX ix_aura_review_events_version ON public.aura_review_events USING btree (version_id, reviewed_at)`

### `aura_source_snapshots`

PDF definition: T-030 `source_snapshots`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `source_id` | `text` | NOT NULL |  |
| `fetched_at` | `timestamp with time zone` | NOT NULL |  |
| `content_hash` | `text` | NOT NULL |  |
| `object_key` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_source_snapshots_content_hash_check` (CHECK): `CHECK ((content_hash ~ '^[0-9a-f]{64}$'::text))`
- `aura_source_snapshots_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_source_snapshots_object_key_check` (CHECK): `CHECK (((object_key IS NULL) OR (length(object_key) > 0)))`
- `aura_source_snapshots_source_id_fkey` (FOREIGN KEY): `FOREIGN KEY (source_id) REFERENCES aura_knowledge_sources(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_source_snapshots_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_source_snapshots_pkey`: `CREATE UNIQUE INDEX aura_source_snapshots_pkey ON public.aura_source_snapshots USING btree (id)`
- `ix_aura_source_snapshots_hash`: `CREATE INDEX ix_aura_source_snapshots_hash ON public.aura_source_snapshots USING btree (content_hash)`
- `ix_aura_source_snapshots_source`: `CREATE INDEX ix_aura_source_snapshots_source ON public.aura_source_snapshots USING btree (source_id, fetched_at DESC)`

## Agents, approvals and audit (18 tables)

### `aura_agent_runs`

PDF definition: T-012 `ai_actions`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `agent_id` | `text` | NOT NULL |  |
| `turn_id` | `text` | NOT NULL |  |
| `correlation_id` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `goal_digest` | `text` | NOT NULL | `''::text` |
| `goal_chars` | `integer` | NOT NULL | `0` |
| `budget` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `iterations` | `integer` | NOT NULL | `0` |
| `replans` | `integer` | NOT NULL | `0` |
| `replans_recovered` | `integer` | NOT NULL | `0` |
| `tokens_used` | `integer` | NOT NULL | `0` |
| `tool_calls` | `integer` | NOT NULL | `0` |
| `tool_calls_ok` | `integer` | NOT NULL | `0` |
| `risk_spent` | `integer` | NOT NULL | `0` |
| `elapsed_s` | `double precision` | NOT NULL | `0` |
| `unsafe_prevented` | `integer` | NOT NULL | `0` |
| `plan_steps_total` | `integer` | NOT NULL | `0` |
| `plan_steps_succeeded` | `integer` | NOT NULL | `0` |
| `stop_reason` | `text` | null |  |
| `exhausted_budget` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `finished_at` | `timestamp with time zone` | null |  |
| `retry_of` | `text` | null |  |
| `project_id` | `text` | null |  |

Constraints:

- `aura_agent_runs_project_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES aura_code_projects(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_agent_runs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_agent_runs_pkey`: `CREATE UNIQUE INDEX aura_agent_runs_pkey ON public.aura_agent_runs USING btree (id)`
- `ix_aura_agent_runs_user_created`: `CREATE INDEX ix_aura_agent_runs_user_created ON public.aura_agent_runs USING btree (user_id, created_at DESC)`
- `ix_aura_agent_runs_user_retry_of`: `CREATE INDEX ix_aura_agent_runs_user_retry_of ON public.aura_agent_runs USING btree (user_id, retry_of) WHERE (retry_of IS NOT NULL)`

### `aura_agent_steps`

PDF definition: T-046 `aura_agent_steps`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `run_id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `seq` | `integer` | NOT NULL |  |
| `iteration` | `integer` | NOT NULL |  |
| `phase` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL | `''::text` |
| `tool` | `text` | null |  |
| `call_id` | `text` | null |  |
| `error_kind` | `text` | null |  |
| `arguments_digest` | `text` | null |  |
| `risk_cost` | `integer` | NOT NULL | `0` |
| `detail` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_agent_steps_run_id_fkey` (FOREIGN KEY): `FOREIGN KEY (run_id) REFERENCES aura_agent_runs(id) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_agent_steps_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_agent_steps_run_id_seq_key` (UNIQUE): `UNIQUE (run_id, seq)`

Indexes:

- `aura_agent_steps_pkey`: `CREATE UNIQUE INDEX aura_agent_steps_pkey ON public.aura_agent_steps USING btree (id)`
- `aura_agent_steps_run_id_seq_key`: `CREATE UNIQUE INDEX aura_agent_steps_run_id_seq_key ON public.aura_agent_steps USING btree (run_id, seq)`

### `aura_agent_workspaces`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `repo` | `text` | NOT NULL |  |
| `workspace_path` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `container_id` | `text` | null |  |
| `branch` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `last_active_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `provider` | `text` | NOT NULL | `'docker'::text` |

Constraints:

- `aura_agent_workspaces_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_agent_workspaces_pkey`: `CREATE UNIQUE INDEX aura_agent_workspaces_pkey ON public.aura_agent_workspaces USING btree (id)`
- `ix_aura_agent_workspaces_last_active`: `CREATE INDEX ix_aura_agent_workspaces_last_active ON public.aura_agent_workspaces USING btree (last_active_at)`
- `ix_aura_agent_workspaces_user_repo`: `CREATE UNIQUE INDEX ix_aura_agent_workspaces_user_repo ON public.aura_agent_workspaces USING btree (user_id, repo)`

### `aura_approvals`

PDF definition: T-027 `action_approvals`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `summary` | `text` | NOT NULL |  |
| `artefact_digest` | `text` | NOT NULL |  |
| `payload` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `status` | `text` | NOT NULL |  |
| `requested_at` | `timestamp with time zone` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | null |  |
| `decided_by` | `text` | null |  |
| `decided_at` | `timestamp with time zone` | null |  |
| `note` | `text` | NOT NULL | `''::text` |
| `request_event_id` | `text` | null |  |
| `decision_event_id` | `text` | null |  |

Constraints:

- `aura_approvals_decision_event_fkey` (FOREIGN KEY): `FOREIGN KEY (decision_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_approvals_request_event_fkey` (FOREIGN KEY): `FOREIGN KEY (request_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_approvals_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_approvals_pkey`: `CREATE UNIQUE INDEX aura_approvals_pkey ON public.aura_approvals USING btree (id)`
- `ix_aura_approvals_status_kind`: `CREATE INDEX ix_aura_approvals_status_kind ON public.aura_approvals USING btree (status, kind, requested_at DESC)`

### `aura_audit_events`

PDF definition: T-026 `action_events`, T-047 `aura_store_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `at` | `timestamp with time zone` | NOT NULL | `now()` |
| `actor` | `text` | NOT NULL |  |
| `actor_role` | `text` | NOT NULL | `''::text` |
| `action` | `text` | NOT NULL |  |
| `resource` | `text` | NOT NULL | `''::text` |
| `outcome` | `text` | NOT NULL |  |
| `correlation_id` | `text` | NOT NULL | `''::text` |
| `source_ip` | `text` | null |  |
| `detail` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `workspace_id` | `text` | null |  |
| `request_id` | `text` | null |  |
| `archive_id` | `text` | null |  |

Constraints:

- `aura_audit_events_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_audit_events_pkey`: `CREATE UNIQUE INDEX aura_audit_events_pkey ON public.aura_audit_events USING btree (id)`
- `ix_aura_audit_events_actor_at`: `CREATE INDEX ix_aura_audit_events_actor_at ON public.aura_audit_events USING btree (actor, at)`
- `ix_aura_audit_events_archive`: `CREATE INDEX ix_aura_audit_events_archive ON public.aura_audit_events USING btree (archive_id) WHERE (archive_id IS NOT NULL)`
- `ix_aura_audit_events_at`: `CREATE INDEX ix_aura_audit_events_at ON public.aura_audit_events USING btree (at)`
- `ix_aura_audit_events_workspace`: `CREATE INDEX ix_aura_audit_events_workspace ON public.aura_audit_events USING btree (workspace_id, at DESC) WHERE (workspace_id IS NOT NULL)`

### `aura_cloud_consents`

PDF definition: none: Consent to run an Engineer session in the cloud (fares revision 0048, not part of this change); to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `user_id` | `text` | NOT NULL |  |
| `notice_version` | `text` | NOT NULL |  |
| `accepted_at` | `timestamp with time zone` | NOT NULL |  |
| `withdrawn_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_cloud_consents_user_id_check` (CHECK): `CHECK ((length(user_id) > 0))`
- `aura_cloud_consents_pkey` (PRIMARY KEY): `PRIMARY KEY (user_id)`

Indexes:

- `aura_cloud_consents_pkey`: `CREATE UNIQUE INDEX aura_cloud_consents_pkey ON public.aura_cloud_consents USING btree (user_id)`

### `aura_cloud_sandboxes`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `key` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `sandbox_id` | `text` | null |  |
| `booted_at` | `timestamp with time zone` | null |  |
| `checkpoint_name` | `text` | null |  |
| `saving_name` | `text` | null |  |
| `saving_until` | `timestamp with time zone` | null |  |
| `in_use` | `integer` | NOT NULL | `0` |
| `in_use_until` | `timestamp with time zone` | null |  |
| `used_bytes` | `bigint` | null |  |
| `lost` | `boolean` | NOT NULL | `false` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `owner_id` | `text` | null |  |

Constraints:

- `aura_cloud_sandboxes_in_use_check` (CHECK): `CHECK ((in_use >= 0))`
- `aura_cloud_sandboxes_key_check` (CHECK): `CHECK ((length(key) > 0))`
- `aura_cloud_sandboxes_kind_check` (CHECK): `CHECK ((kind = ANY (ARRAY['task'::text, 'workspace'::text])))`
- `aura_cloud_sandboxes_used_bytes_check` (CHECK): `CHECK ((used_bytes >= 0))`
- `aura_cloud_sandboxes_pkey` (PRIMARY KEY): `PRIMARY KEY (key)`

Indexes:

- `aura_cloud_sandboxes_owner`: `CREATE INDEX aura_cloud_sandboxes_owner ON public.aura_cloud_sandboxes USING btree (owner_id)`
- `aura_cloud_sandboxes_pkey`: `CREATE UNIQUE INDEX aura_cloud_sandboxes_pkey ON public.aura_cloud_sandboxes USING btree (key)`

### `aura_cloud_sessions`

PDF definition: none: A cloud Engineer session record (fares revision 0048, not part of this change); to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `session_id` | `text` | NOT NULL |  |
| `repo` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `payload` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |
| `last_activity_at` | `timestamp with time zone` | NOT NULL |  |
| `archived_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_cloud_sessions_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_cloud_sessions_repo_check` (CHECK): `CHECK ((length(repo) > 0))`
- `aura_cloud_sessions_session_id_check` (CHECK): `CHECK ((length(session_id) > 0))`
- `aura_cloud_sessions_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['running'::text, 'waiting_approval'::text, 'done'::text, 'failed'::text, 'stopped'::text, 'expired'::text])))`
- `aura_cloud_sessions_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id, session_id)`

Indexes:

- `aura_cloud_sessions_pkey`: `CREATE UNIQUE INDEX aura_cloud_sessions_pkey ON public.aura_cloud_sessions USING btree (owner_id, session_id)`
- `ix_aura_cloud_sessions_activity`: `CREATE INDEX ix_aura_cloud_sessions_activity ON public.aura_cloud_sessions USING btree (last_activity_at)`
- `ix_aura_cloud_sessions_owner_activity`: `CREATE INDEX ix_aura_cloud_sessions_owner_activity ON public.aura_cloud_sessions USING btree (owner_id, last_activity_at DESC)`
- `ux_aura_cloud_sessions_open_repo`: `CREATE UNIQUE INDEX ux_aura_cloud_sessions_open_repo ON public.aura_cloud_sessions USING btree (owner_id, lower(repo)) WHERE (archived_at IS NULL)`

### `aura_custom_agents`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `description` | `text` | NOT NULL | `''::text` |
| `base_agent_id` | `text` | NOT NULL |  |
| `instruction` | `text` | NOT NULL | `''::text` |
| `allowed_tools` | `jsonb` | null |  |
| `risk_ceiling` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_custom_agents_base_agent_id_check` (CHECK): `CHECK (((length(base_agent_id) > 0) AND (base_agent_id <> 'engineer'::text)))`
- `aura_custom_agents_description_check` (CHECK): `CHECK ((length(description) <= 280))`
- `aura_custom_agents_instruction_check` (CHECK): `CHECK ((length(instruction) <= 4000))`
- `aura_custom_agents_name_check` (CHECK): `CHECK (((length(name) >= 1) AND (length(name) <= 60)))`
- `aura_custom_agents_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_custom_agents_risk_ceiling_check` (CHECK): `CHECK ((risk_ceiling = ANY (ARRAY['PUBLIC'::text, 'PERSONAL'::text, 'CONFIDENTIAL'::text, 'SYSTEM'::text])))`
- `aura_custom_agents_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_custom_agents_pkey`: `CREATE UNIQUE INDEX aura_custom_agents_pkey ON public.aura_custom_agents USING btree (id)`
- `ix_aura_custom_agents_owner_created`: `CREATE INDEX ix_aura_custom_agents_owner_created ON public.aura_custom_agents USING btree (owner_id, created_at)`
- `uq_aura_custom_agents_owner_name`: `CREATE UNIQUE INDEX uq_aura_custom_agents_owner_name ON public.aura_custom_agents USING btree (owner_id, lower(name))`

### `aura_engineer_consents`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `user_id` | `text` | NOT NULL |  |
| `notice_version` | `text` | NOT NULL |  |
| `accepted_at` | `timestamp with time zone` | NOT NULL |  |
| `withdrawn_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_engineer_consents_notice_version_check` (CHECK): `CHECK ((length(notice_version) > 0))`
- `aura_engineer_consents_user_id_check` (CHECK): `CHECK ((length(user_id) > 0))`
- `aura_engineer_consents_pkey` (PRIMARY KEY): `PRIMARY KEY (user_id)`

Indexes:

- `aura_engineer_consents_pkey`: `CREATE UNIQUE INDEX aura_engineer_consents_pkey ON public.aura_engineer_consents USING btree (user_id)`

### `aura_engineer_runs`

PDF definition: T-045 `aura_engineer_runs`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `user_id` | `text` | NOT NULL |  |
| `turn_id` | `text` | NOT NULL |  |
| `correlation_id` | `text` | NOT NULL |  |
| `persona` | `text` | NOT NULL |  |
| `tool` | `text` | NOT NULL |  |
| `call_id` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `pr_url` | `text` | null |  |
| `branch` | `text` | null |  |
| `commit_sha` | `text` | null |  |
| `sandbox_transcript` | `text` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `updated_at` | `timestamp with time zone` | NOT NULL | `now()` |
| `path` | `text` | null |  |
| `added` | `integer` | null |  |
| `removed` | `integer` | null |  |
| `diff` | `text` | null |  |
| `blocks` | `jsonb` | null |  |
| `project_id` | `text` | null |  |

Constraints:

- `aura_engineer_runs_project_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id) REFERENCES aura_code_projects(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_engineer_runs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_engineer_runs_pkey`: `CREATE UNIQUE INDEX aura_engineer_runs_pkey ON public.aura_engineer_runs USING btree (id)`
- `ix_aura_engineer_runs_created`: `CREATE INDEX ix_aura_engineer_runs_created ON public.aura_engineer_runs USING btree (created_at, id)`
- `ix_aura_engineer_runs_user_created`: `CREATE INDEX ix_aura_engineer_runs_user_created ON public.aura_engineer_runs USING btree (user_id, created_at DESC)`

### `aura_prompt_pins`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `template_id` | `text` | NOT NULL |  |
| `version` | `text` | NOT NULL |  |
| `pinned_by` | `text` | null |  |
| `pinned_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_prompt_pins_template_id_check` (CHECK): `CHECK ((length(template_id) > 0))`
- `aura_prompt_pins_version_check` (CHECK): `CHECK ((version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'::text))`
- `aura_prompt_pins_pkey` (PRIMARY KEY): `PRIMARY KEY (template_id)`

Indexes:

- `aura_prompt_pins_pkey`: `CREATE UNIQUE INDEX aura_prompt_pins_pkey ON public.aura_prompt_pins USING btree (template_id)`

### `aura_sandbox_usage`

PDF definition: none: Metered sandbox usage (fares revision 0047, not part of this change); to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `key` | `text` | NOT NULL |  |
| `sandbox_id` | `text` | NOT NULL |  |
| `owner_id` | `text` | null |  |
| `scope_id` | `text` | null |  |
| `started_at` | `timestamp with time zone` | NOT NULL |  |
| `ended_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_sandbox_usage_check` (CHECK): `CHECK (((ended_at IS NULL) OR (ended_at >= started_at)))`
- `aura_sandbox_usage_key_check` (CHECK): `CHECK ((length(key) > 0))`
- `aura_sandbox_usage_sandbox_id_check` (CHECK): `CHECK ((length(sandbox_id) > 0))`
- `aura_sandbox_usage_pkey` (PRIMARY KEY): `PRIMARY KEY (key, sandbox_id)`

Indexes:

- `aura_sandbox_usage_open`: `CREATE INDEX aura_sandbox_usage_open ON public.aura_sandbox_usage USING btree (key) WHERE (ended_at IS NULL)`
- `aura_sandbox_usage_owner`: `CREATE INDEX aura_sandbox_usage_owner ON public.aura_sandbox_usage USING btree (owner_id)`
- `aura_sandbox_usage_pkey`: `CREATE UNIQUE INDEX aura_sandbox_usage_pkey ON public.aura_sandbox_usage USING btree (key, sandbox_id)`
- `aura_sandbox_usage_scope`: `CREATE INDEX aura_sandbox_usage_scope ON public.aura_sandbox_usage USING btree (scope_id, started_at)`

### `aura_skill_proposals`

PDF definition: none: Skills found online waiting for approval (main revision 0055, ADR-076); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `description` | `text` | NOT NULL | `''::text` |
| `body` | `text` | NOT NULL |  |
| `source` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `decided_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_skill_proposals_body_check` (CHECK): `CHECK ((octet_length(body) <= 65536))`
- `aura_skill_proposals_description_check` (CHECK): `CHECK ((length(description) <= 500))`
- `aura_skill_proposals_name_check` (CHECK): `CHECK (((length(name) >= 1) AND (length(name) <= 80)))`
- `aura_skill_proposals_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_skill_proposals_source_check` (CHECK): `CHECK (((length(source) >= 1) AND (length(source) <= 300)))`
- `aura_skill_proposals_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'dismissed'::text])))`
- `aura_skill_proposals_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_skill_proposals_pkey`: `CREATE UNIQUE INDEX aura_skill_proposals_pkey ON public.aura_skill_proposals USING btree (id)`
- `ix_aura_skill_proposals_owner_status`: `CREATE INDEX ix_aura_skill_proposals_owner_status ON public.aura_skill_proposals USING btree (owner_id, status, created_at)`
- `uq_aura_skill_proposals_owner_source`: `CREATE UNIQUE INDEX uq_aura_skill_proposals_owner_source ON public.aura_skill_proposals USING btree (owner_id, source)`

### `aura_tool_approvals`

PDF definition: T-027 `action_approvals`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `tool` | `text` | NOT NULL |  |
| `call_id` | `text` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `session_id` | `text` | null |  |
| `turn_id` | `text` | null |  |
| `status` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `expires_at` | `timestamp with time zone` | NOT NULL |  |
| `decided_at` | `timestamp with time zone` | null |  |
| `decided_via` | `text` | null |  |
| `request_event_id` | `text` | null |  |
| `decision_event_id` | `text` | null |  |

Constraints:

- `aura_tool_approvals_call_id_check` (CHECK): `CHECK (((length(call_id) >= 1) AND (length(call_id) <= 200)))`
- `aura_tool_approvals_check` (CHECK): `CHECK ((expires_at > created_at))`
- `aura_tool_approvals_check1` (CHECK): `CHECK (((status = 'pending'::text) = ((decided_at IS NULL) AND (decided_via IS NULL))))`
- `aura_tool_approvals_digest_check` (CHECK): `CHECK ((length(digest) > 0))`
- `aura_tool_approvals_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_tool_approvals_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_tool_approvals_status_check` (CHECK): `CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'superseded'::text])))`
- `aura_tool_approvals_tool_check` (CHECK): `CHECK (((length(tool) >= 1) AND (length(tool) <= 200)))`
- `aura_tool_approvals_decision_event_fkey` (FOREIGN KEY): `FOREIGN KEY (decision_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_tool_approvals_request_event_fkey` (FOREIGN KEY): `FOREIGN KEY (request_event_id) REFERENCES aura_audit_events(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_tool_approvals_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_tool_approvals_pkey`: `CREATE UNIQUE INDEX aura_tool_approvals_pkey ON public.aura_tool_approvals USING btree (id)`
- `ix_aura_tool_approvals_owner_created`: `CREATE INDEX ix_aura_tool_approvals_owner_created ON public.aura_tool_approvals USING btree (owner_id, created_at DESC, id DESC)`
- `ix_aura_tool_approvals_owner_tool`: `CREATE INDEX ix_aura_tool_approvals_owner_tool ON public.aura_tool_approvals USING btree (owner_id, tool)`

### `aura_tool_usage`

PDF definition: none: Per-person daily tool usage counters (main revision 0056, FR-TL-02); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_key` | `text` | NOT NULL |  |
| `tool` | `text` | NOT NULL |  |
| `day` | `date` | NOT NULL |  |
| `calls` | `integer` | NOT NULL | `0` |

Constraints:

- `aura_tool_usage_calls` (CHECK): `CHECK ((calls >= 0))`
- `aura_tool_usage_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_key, tool, day)`

Indexes:

- `aura_tool_usage_by_day`: `CREATE INDEX aura_tool_usage_by_day ON public.aura_tool_usage USING btree (day)`
- `aura_tool_usage_pkey`: `CREATE UNIQUE INDEX aura_tool_usage_pkey ON public.aura_tool_usage USING btree (owner_key, tool, day)`

### `aura_user_model_settings`

PDF definition: T-003 `settings`

| Column | Type | Null | Default |
|---|---|---|---|
| `owner_id` | `text` | NOT NULL |  |
| `routing_policy` | `text` | null |  |
| `require_local` | `boolean` | null |  |
| `temperature` | `double precision` | null |  |
| `max_output_tokens` | `integer` | null |  |
| `updated_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_user_model_settings_max_output_tokens_check` (CHECK): `CHECK (((max_output_tokens >= 16) AND (max_output_tokens <= 8192)))`
- `aura_user_model_settings_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_user_model_settings_routing_policy_check` (CHECK): `CHECK ((routing_policy = ANY (ARRAY['local_first'::text, 'cheapest'::text, 'fastest'::text, 'quality_first'::text, 'balanced'::text])))`
- `aura_user_model_settings_temperature_check` (CHECK): `CHECK (((temperature >= (0)::double precision) AND (temperature <= (2)::double precision)))`
- `aura_user_model_settings_pkey` (PRIMARY KEY): `PRIMARY KEY (owner_id)`

Indexes:

- `aura_user_model_settings_pkey`: `CREATE UNIQUE INDEX aura_user_model_settings_pkey ON public.aura_user_model_settings USING btree (owner_id)`

### `aura_user_skills`

PDF definition: none: Skills a person approved (main revision 0055, ADR-076); not part of this change; to be added to the PDF.

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `uuid` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `description` | `text` | NOT NULL | `''::text` |
| `body` | `text` | NOT NULL |  |
| `source` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |

Constraints:

- `aura_user_skills_body_check` (CHECK): `CHECK ((octet_length(body) <= 65536))`
- `aura_user_skills_description_check` (CHECK): `CHECK ((length(description) <= 500))`
- `aura_user_skills_name_check` (CHECK): `CHECK (((length(name) >= 1) AND (length(name) <= 80)))`
- `aura_user_skills_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_user_skills_source_check` (CHECK): `CHECK (((length(source) >= 1) AND (length(source) <= 300)))`
- `aura_user_skills_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_user_skills_pkey`: `CREATE UNIQUE INDEX aura_user_skills_pkey ON public.aura_user_skills USING btree (id)`
- `ix_aura_user_skills_owner_created`: `CREATE INDEX ix_aura_user_skills_owner_created ON public.aura_user_skills USING btree (owner_id, created_at)`

## Learning and model operations (8 tables)

### `aura_experiment_runs`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `experiment_id` | `text` | NOT NULL |  |
| `status` | `text` | NOT NULL |  |
| `parameters` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `metrics` | `jsonb` | NOT NULL | `'[]'::jsonb` |
| `artefacts` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `dataset_digest` | `text` | NOT NULL | `''::text` |
| `base_model` | `text` | NOT NULL | `''::text` |
| `code_version` | `text` | NOT NULL | `''::text` |
| `started_at` | `timestamp with time zone` | NOT NULL |  |
| `finished_at` | `timestamp with time zone` | null |  |
| `error` | `text` | null |  |
| `notes` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_experiment_runs_experiment_id_fkey` (FOREIGN KEY): `FOREIGN KEY (experiment_id) REFERENCES aura_experiments(id)` ON DELETE NO ACTION
- `aura_experiment_runs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_experiment_runs_pkey`: `CREATE UNIQUE INDEX aura_experiment_runs_pkey ON public.aura_experiment_runs USING btree (id)`
- `ix_aura_experiment_runs_exp`: `CREATE INDEX ix_aura_experiment_runs_exp ON public.aura_experiment_runs USING btree (experiment_id, started_at DESC)`

### `aura_experiments`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `name` | `text` | NOT NULL |  |
| `description` | `text` | NOT NULL | `''::text` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `tags` | `jsonb` | NOT NULL | `'[]'::jsonb` |

Constraints:

- `aura_experiments_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_experiments_name_key` (UNIQUE): `UNIQUE (name)`

Indexes:

- `aura_experiments_name_key`: `CREATE UNIQUE INDEX aura_experiments_name_key ON public.aura_experiments USING btree (name)`
- `aura_experiments_pkey`: `CREATE UNIQUE INDEX aura_experiments_pkey ON public.aura_experiments USING btree (id)`

### `aura_finetune_jobs`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `approval_id` | `text` | NOT NULL |  |
| `dataset_digest` | `text` | NOT NULL |  |
| `base_model` | `text` | NOT NULL | `''::text` |
| `status` | `text` | NOT NULL |  |
| `model_id` | `text` | NOT NULL | `'aura-ft'::text` |
| `version` | `text` | NOT NULL | `''::text` |
| `artefact_uri` | `text` | NOT NULL | `''::text` |
| `provider_kind` | `text` | NOT NULL | `'ollama'::text` |
| `run_id` | `text` | null |  |
| `error` | `text` | null |  |
| `metrics` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `parameters` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `started_at` | `timestamp with time zone` | null |  |
| `finished_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_finetune_jobs_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_finetune_jobs_pkey`: `CREATE UNIQUE INDEX aura_finetune_jobs_pkey ON public.aura_finetune_jobs USING btree (id)`
- `ix_aura_finetune_jobs_status`: `CREATE INDEX ix_aura_finetune_jobs_status ON public.aura_finetune_jobs USING btree (status, created_at DESC)`

### `aura_learning_events`

PDF definition: T-042 `learning_events`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | null |  |
| `dataset_id` | `text` | null |  |
| `event_key` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `payload` | `text` | NOT NULL |  |
| `occurred_at` | `timestamp with time zone` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_learning_events_event_key_check` (CHECK): `CHECK (((length(event_key) >= 1) AND (length(event_key) <= 200)))`
- `aura_learning_events_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_learning_events_kind_check` (CHECK): `CHECK ((length(kind) > 0))`
- `aura_learning_events_owner_id_check` (CHECK): `CHECK (((owner_id IS NULL) OR (length(owner_id) > 0)))`
- `aura_learning_events_payload_check` (CHECK): `CHECK ((length(payload) > 0))`
- `aura_learning_events_dataset_id_fkey` (FOREIGN KEY): `FOREIGN KEY (dataset_id) REFERENCES aura_training_datasets(id) ON DELETE SET NULL` ON DELETE SET NULL
- `aura_learning_events_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_learning_events_event_key_key` (UNIQUE): `UNIQUE (event_key)`

Indexes:

- `aura_learning_events_event_key_key`: `CREATE UNIQUE INDEX aura_learning_events_event_key_key ON public.aura_learning_events USING btree (event_key)`
- `aura_learning_events_pkey`: `CREATE UNIQUE INDEX aura_learning_events_pkey ON public.aura_learning_events USING btree (id)`
- `ix_aura_learning_events_dataset`: `CREATE INDEX ix_aura_learning_events_dataset ON public.aura_learning_events USING btree (dataset_id) WHERE (dataset_id IS NOT NULL)`
- `ix_aura_learning_events_owner`: `CREATE INDEX ix_aura_learning_events_owner ON public.aura_learning_events USING btree (owner_id, occurred_at DESC) WHERE (owner_id IS NOT NULL)`

### `aura_model_versions`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `model_id` | `text` | NOT NULL |  |
| `version` | `text` | NOT NULL |  |
| `provider_kind` | `text` | NOT NULL |  |
| `base_model` | `text` | NOT NULL | `''::text` |
| `stage` | `text` | NOT NULL |  |
| `artefact_uri` | `text` | NOT NULL | `''::text` |
| `dataset_digest` | `text` | NOT NULL | `''::text` |
| `approval_id` | `text` | null |  |
| `metrics` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `canary_percent` | `integer` | NOT NULL | `0` |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `promoted_at` | `timestamp with time zone` | null |  |
| `notes` | `text` | NOT NULL | `''::text` |

Constraints:

- `aura_model_versions_pkey` (PRIMARY KEY): `PRIMARY KEY (model_id, version)`

Indexes:

- `aura_model_versions_pkey`: `CREATE UNIQUE INDEX aura_model_versions_pkey ON public.aura_model_versions USING btree (model_id, version)`
- `ix_aura_model_versions_stage`: `CREATE INDEX ix_aura_model_versions_stage ON public.aura_model_versions USING btree (model_id, stage, created_at DESC)`

### `aura_osv_advisories`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `ecosystem` | `text` | NOT NULL |  |
| `package` | `text` | NOT NULL |  |
| `advisory_id` | `text` | NOT NULL |  |
| `modified` | `timestamp with time zone` | NOT NULL |  |
| `payload` | `jsonb` | NOT NULL |  |

Constraints:

- `aura_osv_advisories_advisory_id_check` (CHECK): `CHECK ((length(advisory_id) > 0))`
- `aura_osv_advisories_ecosystem_check` (CHECK): `CHECK ((length(ecosystem) > 0))`
- `aura_osv_advisories_package_check` (CHECK): `CHECK ((length(package) > 0))`
- `aura_osv_advisories_pkey` (PRIMARY KEY): `PRIMARY KEY (ecosystem, package, advisory_id)`

Indexes:

- `aura_osv_advisories_by_id`: `CREATE INDEX aura_osv_advisories_by_id ON public.aura_osv_advisories USING btree (ecosystem, advisory_id)`
- `aura_osv_advisories_pkey`: `CREATE UNIQUE INDEX aura_osv_advisories_pkey ON public.aura_osv_advisories USING btree (ecosystem, package, advisory_id)`

### `aura_osv_sync`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `ecosystem` | `text` | NOT NULL |  |
| `newest_modified` | `timestamp with time zone` | null |  |
| `synced_at` | `timestamp with time zone` | null |  |
| `last_attempt_at` | `timestamp with time zone` | null |  |
| `last_error` | `text` | null |  |

Constraints:

- `aura_osv_sync_ecosystem_check` (CHECK): `CHECK ((length(ecosystem) > 0))`
- `aura_osv_sync_pkey` (PRIMARY KEY): `PRIMARY KEY (ecosystem)`

Indexes:

- `aura_osv_sync_pkey`: `CREATE UNIQUE INDEX aura_osv_sync_pkey ON public.aura_osv_sync USING btree (ecosystem)`

### `aura_training_datasets`

PDF definition: T-041 `training_datasets`

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `owner_id` | `text` | NOT NULL |  |
| `workspace_id` | `text` | null |  |
| `object_key` | `text` | NOT NULL |  |
| `sha256` | `text` | NOT NULL |  |
| `byte_size` | `bigint` | NOT NULL |  |
| `format` | `text` | NOT NULL |  |
| `state` | `text` | NOT NULL | `'pending'::text` |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_training_datasets_byte_size_check` (CHECK): `CHECK ((byte_size >= 0))`
- `aura_training_datasets_format_check` (CHECK): `CHECK ((length(format) > 0))`
- `aura_training_datasets_id_check` (CHECK): `CHECK (((length(id) >= 1) AND (length(id) <= 200)))`
- `aura_training_datasets_object_key_check` (CHECK): `CHECK ((length(object_key) > 0))`
- `aura_training_datasets_owner_id_check` (CHECK): `CHECK ((length(owner_id) > 0))`
- `aura_training_datasets_sha256_check` (CHECK): `CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))`
- `aura_training_datasets_state_check` (CHECK): `CHECK ((state = ANY (ARRAY['pending'::text, 'verified'::text, 'failed'::text, 'deleted'::text])))`
- `aura_training_datasets_workspace_id_fkey` (FOREIGN KEY): `FOREIGN KEY (workspace_id) REFERENCES aura_workspaces(id) ON DELETE RESTRICT` ON DELETE RESTRICT
- `aura_training_datasets_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`
- `aura_training_datasets_owner_id_sha256_key` (UNIQUE): `UNIQUE (owner_id, sha256)`

Indexes:

- `aura_training_datasets_owner_id_sha256_key`: `CREATE UNIQUE INDEX aura_training_datasets_owner_id_sha256_key ON public.aura_training_datasets USING btree (owner_id, sha256)`
- `aura_training_datasets_pkey`: `CREATE UNIQUE INDEX aura_training_datasets_pkey ON public.aura_training_datasets USING btree (id)`
- `ix_aura_training_datasets_owner`: `CREATE INDEX ix_aura_training_datasets_owner ON public.aura_training_datasets USING btree (owner_id, created_at DESC)`

## Adaptation (Track AP) (6 tables)

### `aura_adaptation_blueprint_active`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `version` | `integer` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `activated_at` | `timestamp with time zone` | NOT NULL |  |
| `activated_by` | `text` | NOT NULL |  |
| `previous_version` | `integer` | null |  |

Constraints:

- `aura_adaptation_blueprint_active_digest_check` (CHECK): `CHECK ((digest ~~ 'sha256:%'::text))`
- `aura_adaptation_blueprint_active_project_id_version_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id, version) REFERENCES aura_adaptation_blueprints(project_id, version)` ON DELETE NO ACTION
- `aura_adaptation_blueprint_active_pkey` (PRIMARY KEY): `PRIMARY KEY (project_id)`

Indexes:

- `aura_adaptation_blueprint_active_pkey`: `CREATE UNIQUE INDEX aura_adaptation_blueprint_active_pkey ON public.aura_adaptation_blueprint_active USING btree (project_id)`

### `aura_adaptation_blueprints`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `version` | `integer` | NOT NULL |  |
| `state` | `text` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `twin_version` | `integer` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `record` | `jsonb` | NOT NULL |  |

Constraints:

- `aura_adaptation_blueprints_digest_check` (CHECK): `CHECK ((digest ~~ 'sha256:%'::text))`
- `aura_adaptation_blueprints_version_check` (CHECK): `CHECK ((version >= 1))`
- `aura_adaptation_blueprints_pkey` (PRIMARY KEY): `PRIMARY KEY (project_id, version)`

Indexes:

- `aura_adaptation_blueprints_pkey`: `CREATE UNIQUE INDEX aura_adaptation_blueprints_pkey ON public.aura_adaptation_blueprints USING btree (project_id, version)`

### `aura_adaptation_twin_elements`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `version` | `integer` | NOT NULL |  |
| `element_id` | `text` | NOT NULL |  |
| `kind` | `text` | NOT NULL |  |
| `body` | `jsonb` | NOT NULL |  |

Constraints:

- `aura_adaptation_twin_elements_project_id_version_fkey` (FOREIGN KEY): `FOREIGN KEY (project_id, version) REFERENCES aura_adaptation_twin_versions(project_id, version) ON DELETE CASCADE` ON DELETE CASCADE
- `aura_adaptation_twin_elements_pkey` (PRIMARY KEY): `PRIMARY KEY (project_id, version, element_id)`

Indexes:

- `aura_adaptation_twin_elements_kind`: `CREATE INDEX aura_adaptation_twin_elements_kind ON public.aura_adaptation_twin_elements USING btree (project_id, version, kind)`
- `aura_adaptation_twin_elements_pkey`: `CREATE UNIQUE INDEX aura_adaptation_twin_elements_pkey ON public.aura_adaptation_twin_elements USING btree (project_id, version, element_id)`

### `aura_adaptation_twin_versions`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `version` | `integer` | NOT NULL |  |
| `digest` | `text` | NOT NULL |  |
| `parent_version` | `integer` | null |  |
| `created_at` | `timestamp with time zone` | NOT NULL |  |
| `created_by` | `text` | NOT NULL |  |
| `element_count` | `integer` | NOT NULL |  |
| `record` | `jsonb` | NOT NULL |  |

Constraints:

- `aura_adaptation_twin_versions_digest_check` (CHECK): `CHECK ((digest ~~ 'sha256:%'::text))`
- `aura_adaptation_twin_versions_version_check` (CHECK): `CHECK ((version >= 1))`
- `aura_adaptation_twin_versions_pkey` (PRIMARY KEY): `PRIMARY KEY (project_id, version)`

Indexes:

- `aura_adaptation_twin_versions_pkey`: `CREATE UNIQUE INDEX aura_adaptation_twin_versions_pkey ON public.aura_adaptation_twin_versions USING btree (project_id, version)`

### `aura_connector_credentials`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `secret_ref` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `ciphertext` | `text` | NOT NULL |  |
| `created_at` | `timestamp with time zone` | NOT NULL | `now()` |

Constraints:

- `aura_connector_credentials_ciphertext_check` (CHECK): `CHECK ((ciphertext ~~ 'aura-enc:v1:%'::text))`
- `aura_connector_credentials_pkey` (PRIMARY KEY): `PRIMARY KEY (secret_ref)`

Indexes:

- `aura_connector_credentials_pkey`: `CREATE UNIQUE INDEX aura_connector_credentials_pkey ON public.aura_connector_credentials USING btree (secret_ref)`

### `aura_connectors`

PDF definition: none: repository-originated; to be added to the PDF

| Column | Type | Null | Default |
|---|---|---|---|
| `id` | `text` | NOT NULL |  |
| `project_id` | `text` | NOT NULL | `'p0'::text` |
| `kind` | `text` | NOT NULL |  |
| `identity_mode` | `text` | NOT NULL |  |
| `display_name` | `text` | NOT NULL |  |
| `endpoint` | `text` | NOT NULL |  |
| `options` | `jsonb` | NOT NULL | `'{}'::jsonb` |
| `secret_ref` | `text` | null |  |
| `max_concurrency` | `integer` | NOT NULL |  |
| `timeout_s` | `double precision` | NOT NULL |  |
| `row_cap` | `integer` | NOT NULL |  |
| `state` | `text` | NOT NULL |  |
| `approval_id` | `text` | null |  |
| `registered_by` | `text` | NOT NULL |  |
| `registered_at` | `timestamp with time zone` | NOT NULL |  |
| `activated_by` | `text` | null |  |
| `activated_at` | `timestamp with time zone` | null |  |

Constraints:

- `aura_connectors_pkey` (PRIMARY KEY): `PRIMARY KEY (id)`

Indexes:

- `aura_connectors_pkey`: `CREATE UNIQUE INDEX aura_connectors_pkey ON public.aura_connectors USING btree (id)`
