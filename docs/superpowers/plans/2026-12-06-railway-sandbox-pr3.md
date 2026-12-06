# Railway sandbox "PR 3": consent, hours, per-person capacity, erasure, save on turn end

**Package:** ADR-072 WP-05 · **Spec:** ADR-072 decision 6 and "Decisions closed at acceptance" item 4;
`docs/plans/railway-sandboxes-plan.md` ("As built: PR 2", "Still missing", "Contract", "Verification") ·
**Readiness:** BR-006, FR-003, FR-009, NFR-001, NFR-002, DATA-002 (part); gaps G-10, G-11, G-13.
**Status:** approved by the owner with ADR-072; this plan is a working record, not a gate.

Everything ships **off**: `AURA_SANDBOX_ENABLED=false`, `AURA_SANDBOX_PROVIDER=docker`,
`AURA_SANDBOX_CUSTOMERS_ENABLED=false`. Nothing here sets `AURA_SANDBOX_PROVIDER=railway`.

## Design in one page

| Need | Where it lives |
|---|---|
| Error codes `cloud_consent_required`, `sandbox_hours_exhausted`, `sandbox_capacity` | `domain/cloud_sandbox.py`: three `AuraError` kinds (also `ToolExecutionError`, so a tool body can raise them) |
| Consent store (revocable, versioned) | port `CloudConsentStore`; in-memory + Postgres (`aura_cloud_consents`); routes `GET/POST/DELETE /engineering/cloud-consent` |
| Hours metering | port `SandboxUsageStore` (spans: owner, scope, key, started, ended); `MeteredCloudSandboxStore` wraps any `CloudSandboxStore` and opens a span at `attach`, closes it at `detach`/`delete` = boot-to-destroy |
| Allowance, caps | `CloudAllowance` (`tools/cloud_limits.py`): the one object WP-04 calls: `consent_on_record`, `hours_left`, `capacity_available`, and `admit` which raises the three errors |
| Per-person capacity | `WorkspaceManager` for a cloud provider: per-person limits, per-user lock, never touches another person's row; platform running cap refuses (`sandbox_capacity`) instead of evicting |
| Save on turn end | `WorkspaceManager.end_turn(user_id, repos)` + `_WorkspaceResolver.finish_turn(correlation_id)`; a failed save leaves the sandbox running (runner rule) and is reported, never destroyed |
| Reaper / sweeper | `CloudSandboxJanitor.run_once()` idempotent: stale-hot saves, 72 h expiry, orphan sweep, span close; callable, no new infrastructure |
| Erasure | `erase_account` gets a `cloud_sandboxes` step (+ consent + usage rows); a failure keeps the account row, as every other step |
| Migration | `0047`: `aura_cloud_consents`, `aura_sandbox_usage`, `aura_cloud_sandboxes.owner_id`/`scope_id` |

Decisions taken here (flag in the PR): the allowance is a **setting** (`AURA_SANDBOX_MONTHLY_HOURS_PER_SEAT`),
not a plan-catalogue column (no plans migration); it applies to plans that include `engineer`.
Admission is a check, not a reservation: two workers can overshoot a cap by the number of opens racing
in one window (documented, bounded by the per-person running limit).

## Tasks (one commit each)

1. **Domain, ports, in-memory stores, `CloudAllowance`** + tests (consent lifecycle, hours, platform
   hours, platform running cap, staff, Team pooled, mid-command semantics).
2. **Migration 0047 + Postgres adapters** + shared store cases run against both (Postgres half is opt-in `-m load`).
3. **Metering wrapper, owner on sandbox rows, per-person capacity in `WorkspaceManager`** + two-user test.
4. **Save on turn end, janitor, orphan sweeper, erasure** against the stand-in broker.
5. **Routes, settings, container wiring, docs, status entry, api-reachability.**

## Not in this PR (deliberate)

Consent wording (owner), the customer gate on routes (WP-04), server-run turns (WP-02), session record
(WP-03), a scheduler for the janitor (owner decision, see the deployment note), the live broker proof.
