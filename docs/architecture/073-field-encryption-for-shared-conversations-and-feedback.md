# ADR-073 — Field encryption for shared conversations and feedback

> **Numbering:** two ADRs are numbered 073. This one is field encryption for shared conversations and
> feedback; the other is `073-remote-control-pairing.md`. Say which when you cite "ADR-073".
> Renumbering is the owner's call, so neither file has been renamed.

**Status:** Proposed (for the owner to accept; nothing in this ADR is built) · **Date:** 2026-12-06 ·
**Ticket:** KAN-84 · **Related:** ADR-004 (memory taxonomy, "Encryption at rest"), ADR-032 (per-user
data keys), ADR-034 (workspaces and team scopes), ADR-008 (feedback loop B)

## Context

`AURA_DATA_ENCRYPTION_KEYS` seals free text in the memory store and the personal-OS records
(`aura_core/adapters/field_crypto.py`, envelope `aura-enc:v1:<key id>:<token>`; staging and
production refuse to start without a key, `settings.validate`). Two tables that hold the same kind
of text are written in the clear:

| Table | Written by | Free text in it | Who reads it |
|---|---|---|---|
| `aura_shared_conversations` (0028) | `PostgresSharingStore` | `title`, `messages` (JSONB: every message's role and text) | every member of the workspace it was shared into |
| `aura_feedback` (0016) | `PostgresFeedbackStore` | `prompt`, `response`, `correction`, `comment` | the learning pipeline (`learning/curation.py`) and, indirectly, fine-tuning datasets |

Neither has an ADR explaining the gap, so it reads as an oversight. It is a real gap: a database
dump, a backup file or read access to the Postgres volume exposes a customer's shared team chats
and the prompts and answers behind every thumbs-up, while the same person's memories in the same
database are ciphertext.

## Threat model

What field encryption here **does** defend against, and what it does not, is the same as for
memory (`field_crypto.py`: *server-side encryption, not end-to-end*):

| Threat | Defended? |
|---|---|
| Stolen backup, leaked dump, snapshot of the Postgres volume, a read-only SQL injection that dumps tables | **Yes** (needs the key as well) |
| A Postgres operator or a Railway/VPS volume-level compromise without the gateway's environment | **Yes** |
| A compromised gateway process, or anyone holding `AURA_DATA_ENCRYPTION_KEYS` | No: the server reads these values by design (recall, sharing, curation) |
| A workspace member reading a conversation shared into their workspace | Not a threat: that is what sharing is for. Authorisation stays in `SharingService`, not in the cipher |
| One tenant reading another tenant's rows | Unchanged: `owner_id` / `workspace_id` scoping, the IDOR gate |

Feedback is the more sensitive of the two: `prompt` and `response` are the user's own words and
the model's answer, including anything private the user typed, copied out of its original
conversation into a table with a different retention story.

## Options

**A. Encrypt both with the existing field cipher (recommended).** Seal `title` and `messages` of
shared conversations and `prompt`, `response`, `correction`, `comment` of feedback with
`FieldCipher`, using the row's identity as the binding `context` so a ciphertext cannot be moved
to another row. Keys and rotation are the ones already operated (`scripts/reencrypt_fields.py`).

- Needs no new secret, no new key custody and no new failure mode: losing the key already loses
  every memory.
- Legacy plaintext rows stay readable (the envelope's own rule), so it can roll out without a
  migration window; the re-encryption script converts them in bulk.
- Columns a query filters, sorts or joins on stay clear: ids, `workspace_id`, `shared_by`,
  `source_id`, `owner_id`, `turn_id`, `rating`, timestamps. `aura_feedback` is queried by
  `owner_id` and `created_at` only, never by its text, and shared conversations are listed by
  workspace and date, so nothing needs text search.

**B. A per-workspace data key (a team analogue of ADR-032).** Adds protection against an operator
holding the global key but not a workspace's, at the price of new key custody, a membership-change
rekey story and a recovery story when a team owner leaves. The team-scope design (ADR-034) did not
need it for knowledge documents, and nothing here changes that argument.
**Not chosen now.** Revisit only if a customer needs it contractually.

**C. Do not encrypt; record the decision.** Defensible only if the tables are short-lived. They
are not: shared conversations are kept until someone deletes them and feedback feeds training
data. A plaintext copy of team chats outliving the encrypted originals is the weaker position.

## Decision (proposed)

Adopt **Option A**, in this order, each step independently shippable:

1. `aura_shared_conversations.title` and `.messages`: seal on write and open on read in
   `PostgresSharingStore`, context `shared-conversation:<id>`. `messages` is JSONB today; the
   sealed value goes in as a JSON string, so no column change is needed and a read that finds a
   JSON array treats it as legacy plaintext.
2. `aura_feedback.prompt`, `.response`, `.correction`, `.comment`: seal on write and open on read
   in `PostgresFeedbackStore`, context `feedback:<id>`. The learning pipeline reads through the
   store, so it gets plaintext and needs no change; a dataset **export** file is a separate
   artefact with its own handling and is out of scope.
3. Extend `scripts/reencrypt_fields.py` to these columns and to bulk-convert existing rows.
4. Add both to the list in ADR-004's "Encryption at rest", and to the architecture fitness test
   that fails when a storage adapter writes a free-text column without the cipher.

Tests it must come with: a stored row is ciphertext on a real Postgres while the store returns
plaintext; a ciphertext copied to another row fails to open; plaintext written before the change
still reads; a rotated key re-seals; and with no key in staging/production the process still
refuses to start (already pinned).

## Consequences

- Leaked dumps and backups no longer expose shared chats or feedback text.
- No protection against the gateway or its key being compromised, and no end-to-end claim may be
  made for these tables. The user guide and any security page must keep saying so.
- Adds one cipher call per row on the sharing and feedback paths; both are low volume.
- Shared-conversation and feedback rows written before the change stay plaintext until re-encrypted
  (step 3), so the change is not complete until that script has run on production.

## Not decided here

- Retention for feedback and shared conversations (KAN-83 covers audit and telemetry purges only).
- Whether feedback text should be excluded from training data on a user's request (privacy, not
  encryption).

## Status of the ticket

KAN-84 offers "encryption with tests **or** an accepted ADR". This is the ADR, **Proposed**: it
becomes *Accepted* when the owner accepts it. If the owner prefers the implementation, steps 1-4
above are the plan.
