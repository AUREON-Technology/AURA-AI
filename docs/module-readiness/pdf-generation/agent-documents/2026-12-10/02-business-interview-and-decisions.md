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
