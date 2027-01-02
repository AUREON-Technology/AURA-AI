# Plan: a company's own apps ask its system

Status: **approved by the owner 2027-01-02 ("Build both drafts"), as two draft pull requests: AURA, then VELVET.** Merging, the key
on VELVET's server and VELVET's update are the owner's. Decision record: [ADR-097](../architecture/097-company-questions-from-its-own-apps.md).

## Goal

VELVET's staff ask AURA about VELVET inside VELVET's own app and site admin, and see only what their VELVET role opens.

## User decisions (do not re-ask)

Recorded 2027-01-02.

1. Asking happens in VELVET's apps, through an address of AURA's. There is no company screen in AURA's app for it.
2. Staff and admins only at first. Customers later, with a plan of their own.
3. 20 questions a day a person, 100 a day for all of VELVET. AURA's model accounts pay, within the daily caps they have.
4. VELVET's repository may be changed, as a draft pull request.

## Server (`aura_backend/`)

- `domain/company_ask.py`: what one question may read, and the route a key is made for.
- `adaptation/company_ask.py`: takes a question, counts it, runs it in the background, keeps the answer.
- `adaptation/runtime.py`: every generated read checks the turn's scope again where it runs.
- `api/company_ask.py`: `POST /api/v3/blueprint/{company}/ask`, `GET .../ask/{question_id}?person=`, and for a Super Admin
  `GET /api/v3/admin/companies/{slug}/ask`.
- `domain/service_keys.py`: the new grant, alone on its key. No migration.
- Settings, all with a default: `AURA_COMPANY_ASK_PERSON_DAILY` (20), `_COMPANY_DAILY` (100), `_TIMEOUT_S` (90),
  `_TIMEZONE` (Africa/Cairo), `_WEEK_START` (saturday).
- Since ADR-098: figures reads, lists made for AURA, the company's dates, `replaces` and `counted`.

## Console (`aura_admin/`)

- On a company's page, under its connected system: *Asking from its own apps*: today's count, the address, the keys,
  *Make a key* (shown once) and *Stop*.

## Contract

Additive. A service key's payload gains `company`. Three new routes. Nothing that exists changes its answer.

## Rollout order

1. Merge and deploy AURA. Nobody can ask yet: there is no key.
2. VELVET needs a live blueprint (console: Sources, Blueprints). Until then a question answers `409`.
3. Make a key on VELVET's page in the console.
4. Merge VELVET, put the address and the key on its server, update it.
5. Give the staff who may ask the permission *Can use the AI business assistant* in VELVET.

Back: *Stop* the key. Before going back to an older AURA, stop every such key.

## Manual test

1. Console, VELVET's page: *Make a key*. The key shows once; after a reload only its name does.
2. In VELVET's site admin, as an admin: ask "How many orders came in this week?" An answer with the areas it read.
3. Ask in Arabic. The answer is in Arabic.
4. Ask "and last week?" It is taken as a follow-up.
5. As someone with Orders but not Accounting: ask for cost prices. AURA says it can't see them.
6. As a customer: there is no assistant, and VELVET's address answers 403.
7. *Stop* the key, ask again: VELVET says asking is not available right now.

## Out of scope

Customers, asking by voice, answers that change anything, and other companies' apps (the address works for them too).
