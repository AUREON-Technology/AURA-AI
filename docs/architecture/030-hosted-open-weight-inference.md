# ADR-030: Hosted open-weight inference as a gated third category

**Status:** Proposed. Phases 1–5 are built and tested, but not deployed and not used: the flag
defaults to off. Phase 6's verification tooling exists; its report does not, so nothing here is
proven (GAP-064).
**Date:** 2026-10-11 · **Plan:** `docs/roadmaps/AURA_FREE_HOSTED_INFERENCE_PLAN.md`
**Amends:** the self-hosting invariant (`tests/architecture/test_no_external_inference.py`,
`aura_core/config/external_inference.py`) · **Related:** ADR-003 (provider routing), ADR-006
(trust channels), ADR-029 (caller context)

## Context

AURA's production model is `qwen2.5:3b-instruct-q4_K_M` on CPU Ollama. It manages about 5–10
tokens/s, and a 700-token plan can take minutes (`aura_core/planning/engine.py`). Several
providers now serve much larger **open-weight** models (gpt-oss-120b, Qwen3, Llama 3.3/4,
Gemma 4) for free. Within daily quotas, they do it over the same OpenAI-compatible protocol
`openai_compatible` already speaks. The plan's §2 has the survey.

The platform refused all of them. Until this ADR, an inference host fell into one of three cases:

| Category | Example | Policy |
| --- | --- | --- |
| Your hardware | `http://ollama:11434` | Allowed |
| Your weights on rented hardware | `*.hf.space`, Cloud Run | Gated by `AURA_ALLOW_REMOTE_INFERENCE` |
| Anything on `EXTERNAL_INFERENCE_HOSTS` | OpenAI, **Groq, OpenRouter** | Banned, no override |

That table treats "a closed vendor's proprietary model" and "a public open-weight model served
by someone else" as the same thing. They share one property: a third party sees the prompt. They
differ on another: an open-weight model can be self-hosted later with identical behaviour, so
using it creates no vendor lock-in and no dependence on a model we could never run. The question
was whether the shared property alone justifies a ban with no override.

## Decision

### 1. A third category, `HOSTED_OPEN_WEIGHT_HOSTS`, gated by its own flag

`aura_core/config/external_inference.py` gains `HOSTED_OPEN_WEIGHT_HOSTS`:

- `api.groq.com`: does not train on customer data.
- `api.cloudflare.com`: Workers AI.
- `openrouter.ai`
- `router.huggingface.co`: HF Inference Providers.
- `integrate.api.nvidia.com`

The list records each host's data terms beside its entry. `api.groq.com` and `openrouter.ai`
move **off** the banned list.

`ProviderConfig._reject_external_base_url` refuses these hosts unless
`AURA_ALLOW_HOSTED_INFERENCE=true`. The refusal message states what the operator accepts by
setting it:

- every prompt, retrieved passage and memory snippet becomes readable by the provider;
- the system stops working without internet.

When the flag permits a hosted provider, a warning is logged on every boot.

The flag is **separate** from `AURA_ALLOW_REMOTE_INFERENCE`, and neither flag implies the other
(both directions are tested). "My weights may run on rented hardware" and "a third party may read
my prompts" are different consents. With one shared flag, granting the first would silently grant
the second.

### 2. Open weights only, enforced by model ID

Several of these keys also reach closed models. OpenRouter serves GPT-5 and Claude. Workers AI's
`/ai/v1` routes `openai/gpt-4.1`. Hugging Face routes to closed partners. A host allowlist alone
would therefore not mean "open weights".

For a hosted provider, `is_open_weight_model()` must accept the model ID or boot fails. It
normalises the ID first: lowercase, strip the `@cf/` / `@hf/` prefix, drop the `:free` /
`:<provider>` suffix. It then requires two things:

- **an anchored publisher+family match.** `openai/gpt-oss-*` passes and `openai/gpt-5` does not;
  `google/gemma-*` passes and `google/gemini-*` does not. An unknown publisher matches nothing.
- **no closed-tier word** (`max`, `plus`, `turbo`). Qwen's `qwen-max` and `qwen3-max` share an
  open family's name but have no released weights.

The check errs toward refusing. Admitting a new family is a reviewed edit to
`OPEN_WEIGHT_MODEL_PATTERNS`.

*Admitted 2026-12-03:* Amazon Ergo (`amazon/ergo-*`, `Amazon-FMR/Ergo*`), published under the
Amazon Ergo Open-Weights License. The publisher is required, because Amazon's other models
(Nova) are closed. The licence's Model-as-a-Service clause (over US$20M revenue, reselling
inference) is outside how AURA uses it. Plan: `docs/plans/ergo-hosted-slot_plan.md`.

### 3. Providers that train on inputs are not admitted by default

A host is listed only if its default or free tier does not train on API inputs. That excludes
Mistral's Experiment plan and Google AI Studio's free tier, whose hosts stay banned. OpenRouter
is admitted on the condition that the operator keeps prompt training **off** in its privacy
settings. Free endpoints that require training then refuse the request upstream.

**Amended 2026-10-28: training as an explicit, per-slot consent.** On that date, every free
open-weight endpoint on OpenRouter ran under a "free model training" data policy. With training
off, all of them refused (`404 No endpoints found matching your data policy`), so the condition
above meant no free OpenRouter model at all. The owner chose to allow it, under these rules:

- **A consent, per slot:** `AURA_PROVIDER_<SLOT>_ALLOW_PROMPT_TRAINING=true` (default `false`).
  Boot refuses a model ID ending in `:free` without it, because aggregators serve free endpoints
  under exactly this policy. Setting it on a self-hosted provider is refused as a mistake.
- **Capped below `sensitive`:** a slot that may train cannot also be given
  `MAX_DATA_CLASSIFICATION=sensitive`; boot refuses the pair. By default it receives `internal`
  content only (the user's message and an untainted conversation), as every hosted slot does.
- **Visible:** a warning names the consent on every boot. Every audited generation carries
  `may_train_on_prompts`, and `router.stats()` exposes it.
- **Not implied by anything else:** `AURA_ALLOW_HOSTED_INFERENCE` is still required. Closed
  models stay banned with or without it; for example, OpenRouter's `openai/gpt-4o` is refused by
  the open-weight check.

Providers that do not train (Groq, or OpenRouter's paid endpoints pinned with
`"provider": {"data_collection": "deny"}` in `EXTRA_BODY`) need none of this. The
`deploy/.env.example` OpenRouter block shows both setups.

### 4. A hosted provider is never `is_local`

`is_local=true` on a hosted host fails at boot. `is_local` steers `local_first` routing, and
Phase 4 will use it for sensitive-data routing. A mislabelled hosted provider would defeat both.

### 5. Hosted endpoints are configuration, never code

Moving hosts off the banned list also removes them from fitness layer 2's source scan. A new test
fails if any `HOSTED_OPEN_WEIGHT_HOSTS` entry appears in Python source outside the registry. A
hosted endpoint must reach the process only through `AURA_PROVIDER_<NAME>_BASE_URL`.

### 6. Credentials stay vendor-neutral

`BANNED_CREDENTIAL_NAMES` is unchanged, so `GROQ_API_KEY` and `OPENROUTER_API_KEY` still fail
the manifest scan. Hosted keys use the existing slot convention, with
`AURA_PROVIDER_<SLOT>_API_KEY_ENV` pointing at e.g. `AURA_PROVIDER_HOSTED1_API_KEY`. This keeps
the scanner strict and the env templates free of vendor names.

### 7. Closing a proxy route found while doing this

`gateway.ai.cloudflare.com` is added to `EXTERNAL_INFERENCE_HOSTS`. Cloudflare's AI Gateway
forwards to OpenAI, Anthropic and others under one URL shape. Allowing Workers AI without
banning it would have opened a route to closed vendors.

## What stays the same

- The banned list keeps every closed-model vendor, and neither flag unlocks any of them.
- No vendor SDK, no new provider `kind`, no Flutter-side change. `ProviderConfig._KINDS` is still
  exactly `{openai_compatible, ollama, echo}`.
- Embeddings, ASR, TTS, OCR and reranking stay local. This ADR covers chat/planning generation
  only.
- With the flag unset, behaviour is identical to before. Both compose files forward
  `AURA_ALLOW_HOSTED_INFERENCE` with a default of `false` (Phase 5). Turning a slot on is an
  explicit `.env` change.

### 8. Content is classified, and a hosted provider sees only what its ceiling permits (Phase 4)

Every generation has a `DataClassification`: `public`, `internal` or `sensitive`
(`domain/llm.py`). Every provider has a ceiling (`ProviderCapabilities.max_data_classification`):

- `sensitive` (everything) for anything self-hosted, including rented compute;
- `internal` for a hosted open-weight API, unless the operator sets
  `AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION`. Raising it to `sensitive` gets its own warning
  on every boot.

The router excludes a provider whose ceiling is below the request's classification, the same way
it excludes one without tool support. When that leaves nothing, the turn fails; it never sends
the content anyway.

Who classifies (`llm/sensitivity.py`):

- **The kernel** opens a scope for each turn.
  - It starts at `internal`, or at `sensitive` for an Engineer turn or a turn carrying caller
    evidence (ADR-029).
  - It escalates to `sensitive` when the turn's context drew on memory, any retrieved document,
    pinned (CAG) documents, active goals, or a session history that was not clean.
- **The tool registry** escalates to `sensitive` as soon as any tool returns output. That covers
  every generation after it, the agentic loop's re-planning included.
- **Everything else** (session summariser, document extraction, insights, anything added later)
  has no scope and counts as `sensitive`. Fail closed.

Properties the design relies on:

- **Monotonic.** A scope only ever escalates.
- **Shared by reference.** Concurrent child tasks see an escalation.
- **Nested scopes report back.** A delegated sub-turn starts at its parent's level and hands its
  escalations back when it closes.

Sessions: an earlier answer can quote a document, and the history then carries it into later
turns.

- After a turn that stayed `internal`, the kernel writes a positive "clean" marker for the
  session through the `Cache` port. After a `sensitive` turn it deletes the marker.
- A session with history and no marker is `sensitive`. Losing the marker therefore fails closed.
- Deployments where no provider restricts content do no marker I/O at all.

Every generation a third-party provider serves is recorded in the audit log (action
`llm.third_party_generation`). The record holds the provider, model, classification, token
counts and workload. It never holds content.

Known limits:

- **Coarse classification.** Any retrieved chunk counts, shared or owned, because the index does
  not record which documents are safe to send.
- **No per-user opt-in.** Under ADR-019 an install is the tenant, so the provider ceiling is the
  install-wide setting. One exception since 2026-11-17 (ADR-033 amendment): a Claude slot raised
  to `sensitive` for Engineer turns only (`AURA_PROVIDER_<NAME>_WORKLOADS=engineer`), and only for
  a person with a current, server-held consent (`/api/v3/engineering/consent`). On such a
  deployment "sensitive content stays on self-hosted models" is true for everything except
  Engineer turns.
- **Admin UI.** `router.stats()` exposes each provider's ceiling and `third_party` flag, but the
  `aura_admin/` dashboard does not display them yet.

## Consequences

**Gains**

- 20–120B models at hundreds of tokens/s for $0 within quota, as a config change.
- Because the models are open-weight, any of them can later move to the existing GPU Space or a
  self-run vLLM with no behaviour change.

**Costs**

- Whatever a turn sends to a hosted provider leaves infrastructure we control. Phase 4 limits
  that to INTERNAL content by default: the user's message and an untainted conversation.
  Documents, memory, goals, tool output, Engineer workspaces and caller evidence stay local
  unless an operator raises a provider's ceiling (§8).
- Free quotas are small (≈180 turns/day across all providers, plan §4), and free models are
  withdrawn without notice. Hosted-only deployments are discouraged; keep the local provider as
  the last candidate.
- The self-hosting claim in `README.md` becomes "self-hosted by default". A deployment with the
  flag on is not self-hosted, and its boot log says so.
- The open-weight pattern list needs upkeep as families appear. A missing family fails closed.

## Rejected alternatives

- **Remove the ban outright.** This loses the distinction between open and closed models, and
  between consenting and not consenting.
- **Reuse `AURA_ALLOW_REMOTE_INFERENCE`.** Rejected because it conflates two consents (§1).
- **Self-run proxy on a permitted host.** This hides the egress from the in-process checks.
  `external_inference.py` already names this as the case they cannot catch. Doing it on purpose
  would make the policy fiction.
- **Host allowlist without a model check.** Rejected because it reaches closed models through
  mixed catalogs (§2).

## Follow-ups (plan §6)

- **Phase 2:** quota-aware routing (declared RPM/TPM/RPD/TPD, pre-send budget check, a
  `Retry-After` cooldown separate from the circuit breaker). **Built and tested, not proven
  live:** `aura_core/llm/quota.py`, wired through `ProviderRouter` and the container.
- **Phase 3:** per-provider capability truthfulness. **Built and tested, not proven live:**
  decode-speed-aware output sizing (`TOKENS_PER_SECOND`, `preferred_max_output_tokens`),
  `EXTRA_BODY` with reserved fields refused, mid-stream upstream errors raised instead of
  swallowed, and wire contract tests on documented fixtures.
- **Phase 4:** data-sensitivity routing (§8). **Built and tested, not proven live.**
- **Phase 5:** deploy wiring. **Built, inert until enabled:** `x-hosted-providers` in both
  compose files, `hosted{1,2,3}_api_key` secrets, and the `deploy/.env.example` operator block.
- **Phase 6:** a VPS evidence report. **Tooling built, evidence pending:**
  `deploy/scripts/verify-hosted-inference.sh` runs ten scripted checks inside the gateway. The
  `.github/workflows/verify-hosted-inference.yml` runs them from GitHub Actions against the dev
  or prod stack, and returns the report and live wire captures as an artifact. The plan's
  Phase 6 section lists the checks and gives both runbooks. The phase, and with it Phases 1–5, is
  not proven until a passing report is committed to `docs/reports/` (GAP-064).
- Consider also refusing `is_local=true` on `REMOTE_INFERENCE_HOSTS`. That is left out here
  because it could break an existing private deployment config without warning.

## Amendment (2026-12-05): a person may confirm past a ceiling for a model they chose

**Plan:** `docs/plans/chat-model-picker_plan.md`. **Status:** built and unit-tested, not proven live.

§4 says a provider receives only what its ceiling permits, and the router excludes one whose ceiling
is below a request's classification. That stays the rule. The chat model picker adds one narrow,
explicit exception, because a person who names a model for a chat is making a choice the router
should not silently overrule, and refusing outright left them no way to use the model they picked on
their own documents.

What changes, and only this:

- `POST /chat` takes `model` (a catalog id) and `confirm_model_override`. With `model`, **no other
  provider is a candidate and nothing fails over**: an unavailable model is `model_unavailable`.
- If the pinned model's ceiling is below the turn's classification the turn is refused, nothing
  sent, as `409 model_override_required` (details: provider, ceiling, classification,
  `override_allowed`).
- The ceiling is passed only when **all four** hold: the request names that exact provider, the
  person sent `confirm_model_override`, the operator set `AURA_ALLOW_USER_MODEL_OVERRIDE=true`
  (default false), and the provider does **not** declare `may_train_on_prompts`.
- It reaches the generation that writes the answer only. Planning, summarising, retrieval, the
  reasoner and the response cache are not pinned: a pinned turn answers directly and skips the
  cache, so planning over the same content still stays on providers the ceiling allows.
- Each confirmed use is audited (`chat.model_override`), and the router's existing third-party
  audit still records the classification and token counts of every generation a hosted provider serves.

What does not change: with the switch off the ceiling is absolute exactly as before; classification
remains monotonic and fail-closed; an image never goes to a third party (`third_party_image`);
`require_local` still wins (a pinned hosted model with `require_local` is refused as `not_local`).

Known limit: classification can rise during a turn (tool output escalates it). A refusal can
therefore come after a read-only tool already ran, and confirming re-runs the turn from the start.
Whether a side-effecting tool can have run before such a refusal depends on its own confirmation
rules (ADR-006); this change does not alter them, and the case is not covered by a test.

## Amendment 2 (2026-12-14): public-web tool output is held at INTERNAL

**Context.** Phase 4 raised a turn to SENSITIVE after *any* tool output, deliberately without a
list, so a new private tool could not be forgotten. On the production deployment the only
general-purpose provider takes INTERNAL content (the Claude slot is fenced to the Engineer), so a
turn that ran `web_search` or `fetch_url` could never be answered: the step after the search was
refused for content. In a live test (2026-12-14) the Research Agent was asked in Arabic for the
dollar rate and to search the Central Bank of Egypt's site. It never searched -- the planner was
skipped for a short message (fixed separately, `tools/web_intent.py`) -- and with planning on, the
answer after the search would have failed instead.

**Decision.** A tool tagged `public_web_output` (`domain/tools.py::PUBLIC_WEB_OUTPUT_TAG`) raises
the turn to INTERNAL, not SENSITIVE. The tag means the tool returns only what the public web
answered for an address or a query, nothing of the person's own and nothing from a connected
account. Today it is on `web_search`, `fetch_url` and `get_weather`, and
`tests/security/test_public_web_output_tag.py` pins that exact set by reading every `@tool(...)`
declaration. Every other tool, `research_topic` included (it reads the person's documents too),
still raises the turn to SENSITIVE.

**Why INTERNAL is right for these.** A public page is not more private than the person's own
message, which is INTERNAL and already goes to the hosted provider. The address or query that
produced it came from that message or from the model working on it.

**What stays the same.** The tagged tools still carry `untrusted_content` and taint the turn
(ADR-006). Escalation is still monotonic: a turn that is already SENSITIVE (memory, documents,
session history, any other tool's output) stays SENSITIVE. Mixing a web read with a private tool in
one turn is SENSITIVE.

**Accepted risk.** A "capability link" -- a document shared as "anyone with the link" -- read with
`fetch_url` is treated as public, because to this server it is: anyone holding the address can read
it, and the person gave the address in a message that already goes to the hosted provider.

## Amendment 3 (2026-12-24): hosted slots as chat backups

**Context.** Chat had one provider. On 2026-12-24 its key had used up its requests for the day and
every chat failed, although two more hosted slots were configured: both are fenced to the Engineer.

**Decision (owner, 2026-12-24).** The slots named in `AURA_CHAT_BACKUPS` may answer a person's chat
when no ordinary provider can: the hosted open-weight slot first, then Claude (ADR-033), then a small
model AURA runs itself. `llm/backups.py` holds the rules and
[`chat-backups_plan.md`](../plans/chat-backups_plan.md) the owner's words.

- **The fences stay.** `WORKLOADS` and `POOLS` are not edited. Being named in the list is the only
  thing that lets a fenced slot answer a chat, and only the answer: a helper step (which agent, which
  skill, a plan) never reaches a backup.
- **Private content stays out.** For a chat a hosted backup receives at most INTERNAL content, whatever
  ceiling its slot was given for the Engineer. A chat that carries documents, memories or private tool
  output goes to AURA's own model or fails.
- **A daily cap per provider, over all its work.** `AURA_PROVIDER_<NAME>_DAILY_USD` caps what a slot costs
  per UTC day, coding and background work included, counted in the shared cache before each request is sent
  (`llm/spend.py`). A hosted slot without a cap is not a chat backup. Chats divide between the capped slots
  by the share of its cap each has used. A cap that cannot be kept (no price) refuses the provider rather
  than spending uncounted. At its cap a slot is skipped like one that is down, so the ceilings above still
  decide who may take over.

Every generation a backup serves is audited like any other third-party generation (Phase 4).

## Amendment 4 (2026-12-24): people pick any affordable model

**Context.** The picker (amendment of 2026-12-05) listed every configured slot, the costly ones included, and most
of them could not answer a chat because they are fenced to the Engineer.

**Decision (owner, 2026-12-24).** People may pick any model whose price is at or under a line ($2.00 in, $10.00 out per million
tokens). A costlier one is neither listed nor accepted. `llm/choices.py` holds the rule and
[`chat-model-picker_plan.md`](../plans/chat-model-picker_plan.md) the owner's words.

- **A pick is the second thing that lets a fenced slot answer a chat**, after `AURA_CHAT_BACKUPS`. It is held to the same
  conditions: a daily cap, plain chats only, and the answer only. A pick may use at most `AURA_PICKER_CAP_SHARE` of the cap.
- **`AURA_PICKER_MODELS`** adds models on an account that is already configured (`LIKE`). They inherit its data rules, so the
  open-weight allowlist, the training refusal and the provider's own "do not keep prompts" instruction hold for them too. No
  automatic choice ever reaches them.
- **A model without a declared price is not on offer**: nobody can say that it is cheap enough.

Not changed: nothing fails over from a picked model, and every generation a third party serves is audited (Phase 4).
