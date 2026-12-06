# ADR-072 WP-04: customer gate and availability signal (plan)

Scope: decision 2 (per-request eligibility) and decision 7 (`GET /agents` `execution` block) of
ADR-072. Consent, allowance and capacity *data* belong to WP-05; this package defines the small
ports they plug into and ships fail-closed in-memory defaults. No consent routes, no metering.

## Design

1. **Ports** (`aura_core/ports/cloud_gate.py`): `CloudConsentLookup`, `GithubConnectionLookup`,
   `SandboxAllowanceLookup`, `SandboxCapacityLookup`. A plug-in that is not wired reads as
   "not configured" and the gate refuses a **customer** with `cloud_unavailable`, never "allowed".
2. **Gate** (`aura_core/tools/cloud_gate.py`): `CloudGate.evaluate(subject)` returns a
   `CloudDecision` (first failing code, or eligible, plus the facts the client needs);
   `require(subject)` raises `CloudRefusedError`. Order: entitlement, availability (sandbox on;
   customer flag for customers), GitHub (own OAuth identity only), consent, allowance, capacity.
3. **Errors** (`domain/errors.py`): `CloudRefusedError` with the six codes from ADR-072.
4. **Settings**: `SandboxSettings.customers_enabled` (`AURA_SANDBOX_CUSTOMERS_ENABLED`, default
   false). In `AuraSettings.validate`, only the `sandbox.enabled` clause of the
   `AURA_ENGINEER_FOR_CUSTOMERS` refusal is dropped; every other clause stays. Replacement
   rule kept at startup: a customer sandbox needs GitHub OAuth (never the shared token).
5. **Where it is enforced** (a customer must never reach the shared server sandbox because a
   startup switch went away):
   * `admit_turn` marks a turn whose Engineer comes from the *plan* (not a role) with the
     capability `engineer_via_plan`. A role-holder never carries it, so staff behaviour is
     unchanged. The marker is stripped when the plan lacks Engineer.
   * Tool layer: `_WorkspaceResolver.open` and the sandbox session cache's server fallback call
     the gate when the marker is present. A customer's own paired desktop is unaffected.
   * HTTP: `POST /engineering/workspaces` and the engineering lifecycle routes call the gate for
     a caller whose Engineer is plan-only; list/delete stay owner-scoped (not found for others).
6. **`GET /agents`** gains `execution` (additive): `cloud_available`, `reason` (a code or null),
   `consent_required`, `github_connected`, `hours_left` (null until WP-05), `customer`.

## Tests (written first)

* gate matrix: role/plan x flag x GitHub x consent x allowance x capacity, one test per code;
* config: narrowed startup refusal; every other clause still refuses (parametrised);
* cross-tenant: two customers on different plans; free and downgraded refused server-side;
  customer cannot reach operator/desktop paths; another customer's workspace is not found;
  the tool backstop refuses a customer with the flag off and a shared token never counts;
* `/agents` block: shape, additive, older keys untouched.

## Done

Gates green with counts, status entry (BUILT, TESTED locally, not CI-run, not deployed),
reachability doc regenerated, draft PR.
