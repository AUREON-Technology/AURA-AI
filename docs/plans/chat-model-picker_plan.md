# Plan: choose the model from the chat

Status: first version (2026-12-05) built and merged. **Second version (2026-12-24), any affordable model: built and
tested locally, draft PR, not deployed; see [the section at the end](#second-version-2026-12-24-any-affordable-model).**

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

# Second version (2026-12-24): any affordable model

Branch `claude/model-picker-1798113`, on top of the chat backups ([`chat-backups_plan.md`](chat-backups_plan.md), PR #633),
which it needs: the daily caps are the same ones.

## User decisions (do not re-ask) -- 2026-12-24

1. People may choose **any model they prefer**. High-cost models are **neither shown nor selectable**.
2. **Seven models**: GPT-OSS 120B, GPT-OSS 20B, DeepSeek V4 Flash, Qwen3.8 27B, Amazon Ergo 1.0, Claude Haiku 5.5
   and Claude Sonnet 5.6 ("Build and add Sonnet"). Claude Opus and Claude Fable are not on offer.
3. So the price line is **$2.00 in and $10.00 out per million tokens**: exactly Sonnet's price.
4. The daily caps stay as they are, over all use: OpenRouter $2, Claude $3. Picks may use **at most half** of
   each ($1 and $1.50), so that picks cannot use up what coding and the chat backups need.

## How it works

- **One rule, read in two places.** `llm/choices.py` decides whether a model is on offer. The router refuses by it
  and `GET /models` lists by it, so nothing is shown that would be refused. A model is on offer when nobody hid it,
  its price is known, and both prices are at or under the line. One whose slot is kept to other work also
  needs a daily cap.
- **Models on an account we already have.** `AURA_PICKER_MODELS` names extra models. Each says which provider it is
  set up `LIKE`, and takes its address, key, data rules and extra body from there. Its spending counts towards that
  provider's cap. Such a model answers only a person who picked it: Automatic and the backups never use it. One that
  is set up wrong is left out and named in the console; it cannot stop the server from starting.
- **A pick is kept.** AURA never swaps the model for another. When it cannot answer, a card says why and offers
  "Send with Automatic" or "Pick another model". At the picks' share of a cap the reason is
  `limit_reached` with the time it comes back.
- **Private content.** A chat that uses the person's documents or memories reaches only a model that may read them. A slot
  kept to other work gets plain chats only, whatever its ceiling is for the Engineer. The app says so under the model, and
  answers without them.
- **The line and the hidden list** are in the console (AI, Chat models; Super Admin; audited as `models.choices`) and
  stored in one row (`aura_model_choice_policy`, migration `0069`). Every worker follows a change within 15 seconds.

## Contract (additive)

- `GET /models`: `name`, `maker`, `hosted_by`, `good_for`, `pace`, `reads_documents`, `coding` and `limit.retry_at` per
  model. The list holds only models on offer.
- `POST /chat`, `/chat/stream`: an unknown, hidden or too costly `model` is `409 model_unavailable` with
  `details.reason: not_offered`. The first version answered an unknown one with `422`.
- `GET|PUT /admin/model-choices` (Super Admin).
- An app version from before this shows the shorter list with its old labels, and its usual "model unavailable" card.

## Rollout order

1. Merge #633, then this. Migration `0069` adds one table and changes no data.
2. On Railway, on `AURA-AI`, set Groq's price (without it GPT-OSS 120B leaves the list) and the names, then the five
   models one at a time, with a test message after each. The block is in
   [`control-plane.md`](../deployment/control-plane.md#models-people-can-pick).
3. Build the app for the new screens. The console page comes with the deploy.

To go back: empty `AURA_PICKER_MODELS`, or hide the models in the console. Chats that had picked one say that it is no longer on
offer.

## Checks to do by hand (phone, and once in the browser)

1. Tap the model name in the message box. The seven models show, with no Opus and no Fable.
2. Pick Claude Haiku 5.5 and ask something. The answer names Haiku.
3. Close the app, open that chat again: it still says Haiku. A new chat says Automatic.
4. Turn on "Use for new chats too", start a new chat: it says Haiku.
5. With Haiku picked, ask about a file you uploaded. The answer says that it was written without your documents, or a card
   says that Haiku isn't allowed to read them. Either way a button lets Automatic answer.
6. In the console, hide Haiku, wait 15 seconds and send in that chat: the card says that Haiku is no longer offered
   and the chat is back on Automatic. "Send with Automatic" answers. Show Haiku again.
7. In the console, set the output price to 5: Sonnet leaves the list. Set it back to 10.
8. Switch the app to Arabic and repeat 1 and 2: the list reads right to left.
9. Open an older app version: chats still work.

## Out of scope

Different models per plan; a price shown to people; choosing a model by voice; syncing the choice across devices.
