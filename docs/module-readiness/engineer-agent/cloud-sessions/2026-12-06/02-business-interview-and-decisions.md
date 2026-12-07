# 02 Business interview and decisions

Four material questions were asked (D5 was a later approval of ADR-072's recommendations), one at a time, 2026-12-06. Answers are the user's.

| ID | Question | Options offered | Answer | Source | Affects |
|---|---|---|---|---|---|
| D1 | Which design is the target? | (a) phone spec phase 5 with prerequisites (recommended); (b) older Railway plan only; (c) phase 5 assuming phase 4 exists | **(a)** | USER | Whole scope; server-run turns and session records become part of this work |
| D2 | How do cloud sessions coexist with customer Engineer? | (a) per-caller gate, relax startup refusal (recommended); (b) keep refusal; (c) open to customers (Pro/Team) | **(c)** | USER | **Supersedes spec P6.** Needs per-caller gate, metering, consent, erasure, customer isolation, entitlement checks |
| D3 | What happens to the sandbox while an approval waits? | (a) checkpoint, release, restore on approve (recommended); (b) keep running, shorten hold; (c) keep running 24 h | **(a)** | USER | Approval path, hours metering, resume tests |
| D4 | Retention and protection of session records | (a) encrypted, 30 days after last activity (recommended); (b) 90 days; (c) until user deletes | **(a)** | USER | Purge job, erasure, ADR, consent wording |
| D5 | Approve the three open recommendations in ADR-072 (decisions 1, 4, 5) | approve / change | **Approved** (2026-12-06, "approve the recommendations in ADR-072") | USER | Separate cloud-session table; application-level encryption with an external key; HTTP read of changed files and Undo as a server-side tool call (ADR-006/011 exception). Does **not** approve the ADR as a whole |
| D6 | Use the author's recommendations for the remaining open items and accept ADR-072 | accept / change | **Accepted** (2026-12-06, "use your recommendations for the open items and mark ADR-072 Accepted") | USER | Undo allowed in a quarantined context (user-initiated, session's own changed files, not past a push); cloud/desktop fixed at creation (plan decision 8 superseded for Engineer-tab sessions); the plan's hours/caps/pooling/downgrade defaults adopted as settings; ADR-072 Accepted. Owner steps (consent wording, Railway, GitHub App, model slot, reaper location, customers flag) remain actions, not decisions |

## Inherited decisions (do not re-ask)

From the phone spec (approved 2026-12-04): P5 server runs each session; P7 24 h approval hold for Engineer sessions (Copilot stays 1 h); one open cloud session per repository (call 13); cloud/no-code sessions need no pairing, any signed-in device of the owner may follow and approve (section 11); the existing Engineer consent precedes the first turn.
From the Railway plan (approved 2026-11-25, decisions 1-13): Railway Sandboxes via a private broker; checkpoint when a turn ends; egress allowlist rebuilt in the sandbox or the feature stays off; 2 saved / 1 running workspace per person, 2 vCPU / 2 GB; monthly hours per plan (starting 20 per seat) plus a platform cap; each person connects their own GitHub; 72 h unused deletion, erasure deletes at once; new cloud consent notice.

## Conflicts surfaced

* **P6 vs D2** is resolved by D2 (the spec needs amending; the greyed "customers" copy in the sheet design goes away).
* **Plan decision 8 vs phone spec 6.2:** the plan puts a desktop/cloud switch per conversation (default desktop if paired, locked once files change); the spec chooses "where" in the new-session sheet. Assumption A1: the sheet governs and the choice is fixed at creation. **Unconfirmed.**

## Assumptions (not approved)

* ~~A1 above.~~ **A1 closed by D6** (the sheet chooses at creation; fixed).
* ~~A2: per-seat hours (20), platform cap (200 h/month, 20 running), Team pooling and downgrade rules are the Railway plan's "defaults chosen without asking", not decisions.~~ **A2 closed by D6** (adopted as settings).
* A3: the "session finished/failed/needs approval" alerts built in phase 6 apply unchanged to cloud sessions (spec: cloud sessions alert all of the person's phones).

## Deferred / owner

* Consent notice wording (owner); GitHub App registration (owner); Railway Pro + sandbox project (owner); Engineer model slot on Railway (owner, COMP-001); production reaper/worker (owner); whether `AURA_SANDBOX_CUSTOMERS_ENABLED` is switched on after staff verification (owner, per plan step 6).
* Where these decisions persist: amend the phone spec (P6, section 11.1) and add an ADR covering server-run turns, session records, retention, the 24 h hold and the customer sandbox gate. **Drafted 2026-12-06 (Proposed, not approved): `docs/architecture/072-cloud-sessions.md`; the spec amendment is in the phone spec (P6 superseded, P10-P12 added) and the IDE spec 4.6.**
