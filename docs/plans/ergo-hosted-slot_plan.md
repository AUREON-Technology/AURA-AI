# Plan: add Amazon Ergo as a hosted open-weight slot (Engineer only)

**Status:** built and enabled on Railway as `hosted2` (2026-12-03). **Not proven**: see "As deployed" below. Background:
`docs/deployment/amazon-ergo-evaluation.md`. Governing ADR: `docs/architecture/030-hosted-open-weight-inference.md`.

## Goal

Make Ergo available to the AURA gateway at the lowest cost that exists. The request was for a
free provider; none hosts Ergo (checked 2026-12-03: OpenRouter has no `:free` variant and every
Hugging Face router provider is paid), so the target is the cheapest paid endpoint.

## User decisions (do not re-ask)

- **Provider:** OpenRouter (`openrouter.ai`), model `amazon/ergo-1.0`, pinned to **InferenceNet**
  ($0.90 in / $2.70 out per million tokens, cached input $0.027; ~10% under Amazon's $1 / $3).
- **Workload:** Engineer only. `POOLS=coder`, `WORKLOADS=engineer`. Not the complexity-routed
  reasoning pool, and not a general fallback.
- **Routing priority (2026-12-03):** quality tier **2**, so `claude1` (tier 3) stays the primary
  Engineer provider and Ergo is the cheaper fallback under `quality_first`.
- **Slot:** `hosted2`, confirmed free on Railway (no `AURA_PROVIDER_HOSTED2_*` variables, not in
  `AURA_LLM_PROVIDERS`). `hosted1` (Groq), `hfspace`, `claude1` and a partly configured `hosted3`
  (Workers AI, no API key variable) are in use.
- **Spend protection:** cost values plus a global daily token cap and a per-user daily cap.

## Backend (`aura_backend`)

1. **Admit the family.** `aura_core/config/external_inference.py`: add
   `r"(amazon/|amazon-fmr/)?ergo-"` to `OPEN_WEIGHT_MODEL_PATTERNS`. Anchored on the publisher so
   `amazon/nova-*` (closed) stays refused. A reviewed edit, per ADR-030 §2.
2. **Tests** (`tests/architecture/test_no_external_inference.py`): add `amazon/ergo-1.0`,
   `Amazon-FMR/Ergo` and `amazon/ergo-1.0:free` to the recognised list. Add `amazon/nova-pro-v1`,
   `amazon/nova-2-lite-v1` and `amazon/ergo` (no version) to the not-recognised list.
   `Amazon-FMR/Ergo` has no hyphen after "ergo", so the pattern must accept `ergo` at end of ID
   as well. Write the failing tests first.
3. **ADR-030 note:** one line in the family list that Ergo was admitted, with the licence's
   Model-as-a-Service clause and the date.
4. **No migration, no API change, no client change.** Additive: a new family and a new slot only.

## Configuration (the slot; no code)

Slot `hosted2`. Also add it to `AURA_LLM_PROVIDERS` (currently `hosted1,hfspace,claude1, hosted3`).
Proposed values; numbers are for you to adjust:

| Variable | Value | Why |
|---|---|---|
| `AURA_ALLOW_HOSTED_INFERENCE` | `true` (already set for `hosted1`) | gate |
| `…_KIND` / `…_BASE_URL` | `openai_compatible` / `https://openrouter.ai/api/v1` | ADR-030 |
| `…_MODEL` | `amazon/ergo-1.0` | |
| `…_API_KEY` | OpenRouter key, via the `hostedN_api_key` secret | never in env text |
| `…_CONTEXT_WINDOW` | `131072` | well under Ergo's 1M; bounds cost |
| `…_MAX_OUTPUT_TOKENS` | `8192` | includes hidden reasoning tokens |
| `…_MAX_PROMPT_TOKENS` | `100000` | |
| `…_SUPPORTS_TOOLS` / `…_SUPPORTS_REASONING` | `true` / `true` | reasoning is mandatory in Ergo |
| `…_TIMEOUT_S` | `120` | ~180 tok/s measured by HF; 8k tokens ≈ 45 s, margin for queueing |
| `…_POOLS` / `…_WORKLOADS` | `coder` / `engineer` | the fence |
| `…_COST_INPUT` / `…_COST_OUTPUT` | `0.0009` / `0.0027` | USD per **1,000** tokens ($0.90 / $2.70 per million). Corrected 2026-12-24: this row said 0.9 / 2.7, 1,000 times too high |
| `…_TPD` | `5000000` | global cap |
| `…_USER_TPD` | `500000` | per-person cap, shared through Redis |
| `…_MAX_DATA_CLASSIFICATION` | `internal` | a third party reads prompts; not `sensitive` |
| `…_ALLOW_PROMPT_TRAINING` | `false` | |
| `…_QUALITY_TIER` | `2` | below `claude1`'s 3 |
| `…_EXTRA_BODY` | `{"provider":{"order":["InferenceNet"],"allow_fallbacks":false,"data_collection":"deny"},"reasoning":{"effort":"low"}}` | pin the cheap endpoint, refuse training/retention, bound reasoning |

Worst-case spend at the global cap: 5M tokens a day. If all of it were output, that is about
$13.50 a day (~$405 a month); realistically input-heavy and several times lower.

**Open question, to be checked before enabling:** whether OpenRouter accepts exactly that
`provider` and `reasoning` shape for this model, and whether `data_collection: "deny"` leaves
InferenceNet eligible. If it does not, the request fails closed, which is the safe outcome but
means the pin has to be dropped and the price becomes $1 / $3 on whichever provider answers.

## Rollout order

1. Merge the code change (pattern + tests). It changes behaviour for no existing slot.
2. Read the Railway service variables; choose a free slot; set the variables above; put the key
   in the slot's secret. Railway restarts the service.
3. Check `/health/ready` shows the slot healthy, then run one Engineer turn.

## Verification

- `cd aura_backend && pytest tests/architecture -q` and `pytest` (aura_core suite), and the legacy
  `TESTING=True python -m unittest discover -p "test_*.py"`. Quote counts; CI is not reliable
  (CB-44), so these local runs are the evidence.
- Live check: a real completion through the gateway with the slot, reporting the provider that
  answered, tokens used and cost. Until that report exists the slot is **built, not proven**.

## Manual test (for you, after deploy)

1. `/health/ready` lists the Ergo slot as healthy.
2. An Engineer turn on a small task is answered by Ergo and the audit record names the slot.
3. A normal chat turn is **not** routed to it.
4. Push a user past `USER_TPD`: the next Engineer turn falls back or refuses, not an unbounded spend.
5. The OpenRouter activity page shows InferenceNet as the provider and the expected token counts.

## Out of scope

Self-hosting Ergo; a free provider (none exists); the complexity-routed `reasoning` pool;
general chat routing; client changes.

## As deployed (2026-12-03)

- Code merged in PR #346 (`fdc5e0f`); slot `hosted2` enabled in `AURA_LLM_PROVIDERS`.
- **Pin dropped (owner decision).** The InferenceNet pin was tried first: OpenRouter accepted it but
  InferenceNet's shared Ergo pool answered 429 on every attempt, and `allow_fallbacks:false` made
  each call fail. The slot now uses
  `{"provider":{"allow_fallbacks":true,"data_collection":"deny"},"reasoning":{"effort":"low"}}`.
  A direct probe with that body was answered by Reka: 53 prompt + 20 completion tokens (17 of them
  reasoning), cost $0.000113, i.e. exactly $1 / $3 per million. `COST_INPUT`/`COST_OUTPUT` are
  therefore `0.001` / `0.003` (the settings are USD per 1,000 tokens), not the pinned
  0.0009 / 0.0027. Price depends on whichever provider answers. *Corrected 2026-12-24:* this said
  `1.0` / `3.0`, which AURA reads as $1,000 / $3,000 per million. Check the live values.
- **Chat backup (2026-12-24):** the owner made this slot the first chat backup
  ([`chat-backups_plan.md`](chat-backups_plan.md)). It keeps `POOLS=coder`, `WORKLOADS=engineer`.
- **Lesson:** enabling the slot before the merged code was deployed made the gateway refuse to
  boot (`amazon/ergo-1.0` not yet recognised as open-weight). Deploy the code first.
- **Still unproven:** a real Engineer turn through the gateway. `/health/ready` shows the slot
  healthy, which only checks the model list.
