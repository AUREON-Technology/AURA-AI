# Plan: choose the model from the chat

Status: **PLAN, awaiting approval (2026-12-05). Nothing built.** Branch `anas/laughing-sagan-89ys6g`.

## Goal

From the chat composer a person can choose, for that conversation, how it is answered: a routing
policy / local-only (what `/me/model-settings` already holds), or a specific named model from
`GET /models`. Today the choice exists only in Account/Settings and `POST /chat` has no field for a
named model (`aura_core/api/models.py` says so on purpose: ADR-030).

## User decisions (do not re-ask) -- 2026-12-05

1. The chat offers **both**: routing policy / require_local, and a named model.
2. The choice applies to **that conversation only**; the saved default in settings is untouched and a
   new chat starts from it.
3. It lives as a **chip in the message composer** (menu on tap).
4. The choice is **remembered per conversation on the device** (local, keyed by session id, not synced).
5. Pinned model **unavailable** (provider down / circuit open): fail before any output, tell the
   user, offer Retry and "Use automatic". Never swap a model the user chose.
6. Pinned model's data ceiling is **below the turn's classification**: ask the user to confirm,
   then route to the selected model. Agreed shape: allowed only when an **operator switch is on
   (off by default)**; the user sees what leaves the system and to which provider; every use is
   audited as a user override; a provider that may train on prompts (`:free`) stays refused.

## Decision that changes an existing rule (needs approval, flagged)

Decision 6 relaxes ADR-030 §4 ("a hosted provider receives only what its ceiling permits") for an
explicit, confirmed, audited, operator-enabled override. That needs: a new ADR amendment (031-style
note under ADR-030), an update to the fitness test that pins the ceiling, and a new setting
(`AURA_ALLOW_USER_MODEL_OVERRIDE`, default false). With the switch off, behaviour is exactly today's.

## Backend (`aura_backend/`)

- `ChatRequest` (`aura_core/api/v3.py`): add `model: str | None` (a catalog `id` from `/models`, max
  64) and `confirm_model_override: bool = False`. Both additive; absent = today's behaviour.
- Router (`aura_core/llm/router.py`): a pinned-provider path in `_exclusion`/selection: when the
  request names a provider, only that provider is eligible. Unknown id -> 422. Circuit open or
  unavailable -> a typed error (`model_unavailable`) before the first token; **no failover** to
  another provider. All other exclusions (modality, tools, context window, `require_local`,
  images/third-party) still apply and are reported by reason.
- Classification: if the only blocker is `data_classification`, return `needs_confirmation`-style
  response (`model_override_required`: provider, its ceiling, the turn's classification and
  reasons) instead of an error. Re-sent with `confirm_model_override: true` and the switch on, the
  turn runs on that provider. Switch off -> 403-style refusal with the reason. `:free`/may-train
  providers: always refused.
- Audit event `chat.model_override` (user, provider, classification, session) via the existing
  audit service.
- `GET /models`: add per-model `ceiling` (already known as `max_data_classification`) and
  `may_train_on_prompts` to `privacy` if not exposed, and an `override_allowed` flag so the client
  knows whether to offer the confirm path.
- Setting + `.env`/compose parity (prod and dev files) for the switch.
- Migration: none (nothing stored server-side).
- Tests: router pin / no failover / unknown id; override off, on, `:free` refused; audit written;
  `tests/architecture` ceiling test updated; API-reachability doc regenerated.
- ADR-030 amendment + `docs/status/BACKEND_STATUS.md`.

## Client (`aura_client/`)

- `chat_repository.sendChatMessage` / `ChatViewModel`: carry optional `model`, `routingPolicy`,
  `requireLocal`, `confirmModelOverride` into the request.
- Per-conversation choice: a Drift table or key-value row keyed by `conversationId`, local only
  (schema bump, `build_runner`), read when the conversation opens, cleared with the conversation.
- Composer chip (`chat_composer.dart`) showing the current choice ("Automatic" by default) and a
  menu: Automatic / policy options with one-line explanations / local only / list from `GET /models`
  (name, local vs hosted, vision/tools, unavailable greyed). Reuse `modelSettingsProvider`'s data
  and the design system.
- Confirmation sheet for `model_override_required` (what leaves, which provider; Cancel / Send
  anyway) and an "unavailable" card with Retry and Use automatic.
- Label which model answered (the response already carries `model`/`provider`).
- Strings in `app_en.arb` and `app_ar.arb`; RTL checked. Web: same code, chip must fit narrow widths.
- Tests: view-model request building, persistence per conversation, confirmation and unavailable
  flows, chip widget; `flutter analyze` + `flutter test`.

## Contract (additive)

Request: `model`, `confirm_model_override`. Response: error `model_unavailable`; confirmation
`model_override_required`. Older clients send neither and are unaffected.

## Rollout order

Backend first (switch off), then client. The override path is dark until an operator turns the
switch on.

## Verification

Backend `pytest` (incl. `tests/architecture`) and legacy `unittest`; client `flutter analyze` and
`flutter test`; then a manual checklist on a device/browser against a stack with at least two
providers. The Docker stack cannot be run in this environment, so the pinned-model path would be
**built and unit-tested, not proven live**.

## Out of scope

Syncing the choice across devices; per-message (rather than per-conversation) model switching;
changing the settings page; admin-side model catalog changes.
