# Interview and decision log

Source for D-1 to D-4 is the user, in this session, 2026-12-10. Each was offered with a recommendation.

## Confirmed decisions

| ID | Question | Answer | Recommended? | Affects |
|---|---|---|---|---|
| D-1 | Which PDF use case first? | Agent-written documents | Yes | Where the renderer lives (backend tool), who is the author (an agent) |
| D-2 | Where is the PDF requested and delivered? | Chat turns **and** project tasks | **No** (recommended: project tasks only) | New chat file channel, new endpoint, chat bubble UI, extended task delivery |
| D-3 | Must Arabic render correctly? | Arabic and English both required | Yes | Renderer choice, bundled font, Arabic fixtures, release gate |
| D-4 | Storage and retention? | Durable "my documents" library | **No** (recommended: 7-day expiring store) | Postgres table and migration, list and delete endpoints, quota, client screen, reverses ADR-043 for this feature |

D-2 and D-4 chose the larger option. That is the user's call; the plan in section 05 is sized for it.

## Open decisions

None is blocking discovery. Each blocks implementation of the work package named.

| ID | Decision needed | Recommendation (not approved) | Blocks |
|---|---|---|---|
| OD-1 | Durable store mechanism | Postgres `bytea` with a per-file cap (suggest 10 MB, matching the ZIP cap). No object store or volume exists; adding one is a larger infrastructure change. | WP2 |
| OD-2 | Quotas | Per-user document count and total-bytes cap, with a clear error at the limit. Numbers are the owner's. | WP2, WP5 |
| OD-3 | Encryption at rest | Investigate `adapters/user_data_keys.py` (per-user data keys) before deciding; not investigated here: UNKNOWN. | WP2 |
| OD-4 | Account deletion | Deleting an account must delete its documents; confirm the user-data deletion path covers a new table: UNKNOWN. | WP2 |
| OD-5 | Which personas get the tool | All personas that can answer in chat, plus Engineer and Analyst in tasks. Needs the owner's call. | WP4 |
| OD-6 | Quarantined-context turns | Allow, with `side_effecting=False` (writes only to the owner's own library, like `package_workspace`). Needs sign-off because the PDF may contain untrusted text. | WP4 |
| OD-7 | Shared conversations | A shared conversation does not expose the owner's PDFs. | WP5 |

## Assumptions (not facts)

- "Durable until the user deletes it" means no automatic expiry. If any retention limit is wanted,
  it is a new requirement.
- The model supplies structured content (title, headings, paragraphs, lists, tables) and the server
  renders it. A model never supplies raw PDF bytes or HTML with scripts. This is a recommendation in
  section 03 (FR-001), not a user decision.

## Progress, 2026-12-10 (IMPLEMENT: WP0 to WP2, on the user's "start with the ADR and store work")

The user asked for the ADR and the store; they did **not** separately answer OD-1 to OD-7. Where the build
needed a choice, it took the recommendation above and recorded it in ADR-074 (status **Proposed**), so each
stays reversible until the owner accepts the ADR.

| ID | Where it stands |
|---|---|
| OD-1 | **Accepted (ADR-074 accepted by the owner, 2026-12-10).** Postgres `bytea` (migration `0051`); per-file cap enforced in the store. |
| OD-2 | **Approved 2026-12-10:** 10 MB per file, 100 documents, 200 MB per person. Now read from `GeneratedDocumentsSettings` (`AURA_GENERATED_DOCUMENTS_*`). |
| OD-3 | **Accepted with ADR-074.** `title` and `content` sealed with `FieldCipher`, bound to `owner:id` (new `encrypt_bytes`/`decrypt_bytes`). |
| OD-4 | **Primitive built, wiring unverified.** `delete_all_for_owner` exists. No account-erasure orchestrator was found in `aura_core`, and `SharedConversationStore.delete_by_sharer` has no caller either, so nothing calls it. |
| OD-5 | **Decided 2026-12-10: every persona gets the tool** (owner: "apply it tool all personas"). The grant lands with the tool (WP4); `agents/registry.py` says a broader grant should be deliberate, and this is that decision. |
| OD-6, OD-7 | Open. Not touched. |

New facts found while building: ADR-073 (field encryption) is itself still Proposed; production Redis evicts
(`allkeys-lru`), so the ADR-063 ZIP is not guaranteed for its 7 days; `/me/export` exists and does not yet
list the library.

**2026-12-10, later:** the owner accepted ADR-074 ("accepted", in reply to a request to accept, amend or reject it). That closes OD-1 and OD-3. OD-2 (quota figures) is still unanswered, and OD-4 to OD-7 are unchanged.

**2026-12-10, later:** OD-2 approved as proposed. OD-5 decided: all personas. OD-4 (erasure), OD-6 (quarantined-context turns) and OD-7 (sharing) were not answered and remain open.

**2026-12-10, later still (owner answers, one question at a time):**

| ID | Decision |
|---|---|
| OD-4 | **Decided: yes, a person's documents are erased with their account.** Correction of the earlier note: an erasure flow **does** exist (`POST /api/v3/account/delete` and the operator route `POST /api/v3/admin/users/{subject}/forget`, both calling `erase_account` in `aura_backend/api/admin_platform.py`, one named step per store, `forgotten: false` and the row kept if any step fails). The earlier search covered only `aura_core/`. Work: add a `generated_documents` step (WP2c) with a test. |
| OD-6 | **Decided: allowed in quarantined-context turns, `side_effecting=False`** (writes only to the owner's own library, like `package_workspace`). Recommendation accepted. |
| OD-7 | **Decided: people who open a shared-conversation link CAN see and download PDFs made in that conversation.** This is **not** my recommendation (I recommended owner-only). Consequence: a new read path that is not owner-scoped, so the ADR-074 line "a shared conversation does not expose its owner's documents" is withdrawn and the mechanism needs a design decision before WP5 (see OD-7a). |

**OD-7a (open, to ask next):** how the link grants access: derived from the share itself (anyone holding the link may download PDFs from turns inside the shared range; ends when the link is revoked or expires) or a separate per-document grant. My working recommendation is "derived from the share", with a per-share-token download route that never reveals the owner's library, a document-id check against the shared turns, and no listing of other documents. Not decided; not built.
