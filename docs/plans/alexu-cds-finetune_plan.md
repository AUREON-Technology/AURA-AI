# Plan: prepare Qwen2.5-7B-Instruct for two fine-tuning runs (programming and maths, FCDS Alexandria University; Arabic data and English data)

Status: **APPROVED 2026-12-05, built and tested locally on a tiny model on CPU; not run on a GPU, not proven.** Two open questions were answered yes (one merged model served at a time; private Hub repo). Branch `ccr-a0db3f68-rlcytl`, base `81059cfc`.

## Goal

Make the one model we control the weights of ready for two independent LoRA fine-tunes, one on the
Arabic dataset and one on the English dataset, that the owner prepares. Programming and maths for the
Faculty of Computers and Data Science (FCDS), Alexandria University curriculum. "Ready" means: the
data can be validated and split, each run is one command on a rented GPU, the result is measured
against the base model, and a passing result can be merged, published and served by the vLLM Space
that the Railway control plane already routes to as provider `hfspace`.

## What "the model on Railway" means here

Railway runs no model. `hosted1` is a third-party API (no weights). The only self-hosted weights are
the vLLM Hugging Face Space's (`deploy/spaces/inference-vllm/`, default
`Qwen/Qwen2.5-7B-Instruct-AWQ`), reached from Railway as `hfspace`. AWQ cannot be trained, so the
base for training is the full-precision sibling `Qwen/Qwen2.5-7B-Instruct`.

## User decisions (do not re-ask) — 2026-12-05

1. **Base model:** `Qwen/Qwen2.5-7B-Instruct` (full precision, QLoRA 4-bit on one 24 GB GPU).
2. **Two runs, same base, different data:** Arabic data version and English data version. Not one
   bilingual run. Each produces its own adapter, manifest and evaluation.
3. **Training host:** a standalone GPU kit (not the Railway control plane, not `worker-training`).
   The result is imported back into the ADR-008 registry as a CANDIDATE.
4. **Scope:** training prep + evaluation **and** merge-and-serve (publishes the merged model and
   points the Space and `hfspace` at it). This closes GAP-017 in part.
5. **Data format:** ChatML JSONL, one `{"messages":[system?,user,assistant]}` per line (the repo's
   native format). In the Arabic set, explanations are Arabic; code, identifiers and technical terms
   stay English. The owner prepares the data; this work prepares everything around it.
6. Standing rules that apply: ADR-008 human approval at launch and promotion (auto-launch stays
   refused); self-hosting invariant (ADR-030/033); no data leaves the owner's hosts except to the
   owner's own private Hub repo.

## Constraints found in the code (these shape the plan)

- `LocalLoraTrainer` loads the base in full precision onto the device, has no 4-bit, no bf16, no
  gradient checkpointing, no gradient accumulation, no held-out split, and defaults to
  `max_seq_len=512`, `lora_rank=8`, `epochs=1` (`local_lora_trainer.py`, `ports/mlops.py`). A 7B model
  does not fit a 24 GB card with that code, and 512 tokens truncates most worked solutions.
- `finetune_cpu_base_allowlist` and the 4 GB `worker-training` limit are irrelevant to a GPU kit and
  stay untouched.
- The Space entrypoint serves exactly one model and refuses to start without `VLLM_MODEL_REVISION`
  (a commit SHA). The gateway must carry the same SHA in `AURA_PROVIDER_HFSPACE_MODEL_REVISION`.
- The kernel refuses to send a PEFT adapter directory to a provider
  (`AIKernel._servable_model_tag`). A merged, published model is a normal model id, so serving it
  needs no kernel change.
- No programming or maths evaluation exists in `evaluation/suites/`.

## Backend (`aura_backend/`)

**Trainer, additive only** (`aura_core/ports/mlops.py`, `aura_core/adapters/local_lora_trainer.py`)
- New `FineTuneJobSpec` fields, all defaulted so every existing caller and test is unchanged:
  `quantization` (`"none"` | `"4bit"`), `bf16`, `gradient_checkpointing`, `grad_accum_steps`,
  `eval_fraction` / `eval_jsonl` (held-out loss reported in `TrainResult.metrics`),
  `warmup_ratio`, `lr_scheduler` (`"constant"` | `"cosine"`).
- `4bit` loads with `bitsandbytes` (NF4, double quant, bf16 compute) and prepares the model for k-bit
  training; refused with a `ConfigurationError` when no CUDA device exists.
- Default LoRA target modules for the Qwen2 family (`q,k,v,o,gate,up,down`_proj) when the spec leaves
  them empty and the model type matches.
- Imports stay inside methods (the hexagonal fitness tests keep passing). `bitsandbytes` goes in a
  new `requirements-train-gpu.txt` (+ hash lock), never in the gateway lock.
- Tests (default suite, no GPU, no network): spec defaults unchanged; the new fields reach the
  trainer's config; a 4-bit request on a CPU host fails loudly. Opt-in `tests/training` smoke on a
  tiny model for accumulation and the held-out loss.

**Dataset checks** (`aura_core/learning/domain_dataset.py`, stdlib only, used by the kit and by tests)
- ChatML schema (roles, non-empty assistant turn, max length in tokens estimate).
- Exact and near duplicate detection, **train/validation/test split by group** so one problem and its
  paraphrases never straddle splits, deterministic by seed. The split writes a manifest with digests.
- Arabic checks: the share of Arabic script in prose outside code and maths; code fences and
  `$...$` / `\(...\)` maths are left untouched and counted (a block whose delimiters are unbalanced is
  reported). English checks: the reverse, flagging Arabic prose in the English set.
- Reports problems per line; never rewrites the owner's data.
- Output is digest-addressed JSONL that `FileDatasetStore` can import, so a run stays bound to the
  ADR-008 approval digest.

## Training kit (`deploy/finetune/alexu-cds/`, new)

- `README.md` (runbook: what to put where, the exact commands, expected cost and time on an L4/A10/4090),
  `Dockerfile` (CUDA base, digest-pinned, installs the backend's locked runtime + `requirements-train-gpu`).
- `configs/ar.yaml` and `configs/en.yaml`: identical hyperparameters except data path, output tag
  (`alexu-cds-ar-v1`, `alexu-cds-en-v1`), system prompt, and `max_seq_len`. Starting values:
  QLoRA r=64, alpha=128, dropout 0.05, all linear layers, lr 1e-4 cosine, warmup 3%, 3 epochs,
  max_seq_len 2048 (4096 for Arabic if the token statistics need it), grad accumulation to an
  effective batch of 32, bf16, gradient checkpointing. These are defaults to tune, not claims.
- `prepare_data.sh`: validate, split, tokenise-statistics (length histogram, truncation rate).
- `train.py`: builds a `FineTuneJobSpec` from a config and calls `LocalLoraTrainer` directly (one code
  path with the pipeline); writes the adapter and `training_manifest.json` (base model revision,
  dataset digests, hyperparameters, seed, loss before/after, held-out loss, weight delta).
- `evaluate.py`: runs base vs fine-tuned on the **test split** and on a general-capability probe
  (forgetting check). Metrics: maths exact-match of the final answer (answer extraction documented),
  code pass@1 by running the model's code against the owner's unit tests in a subprocess with a
  timeout and resource limits (kit-local, never in the gateway), Arabic-run language fidelity (reply
  language and untouched code/terms), and held-out loss. Output: one JSON report per run in
  `docs/reports/`.
- Small **smoke fixtures** (a handful of rows per language) exist only to prove the tools run. They are
  labelled as such and are not curriculum content.

## Merge and serve (`deploy/finetune/alexu-cds/`, `deploy/spaces/inference-vllm/`, docs)

- `merge_and_publish.py`: merges the adapter into the full-precision base, saves safetensors, writes a
  model card (base revision, dataset digests, eval report, language, intended use), uploads to the
  **owner's private** Hub repo, prints the commit SHA. Refuses to run without a passing evaluation
  report for that adapter.
- Serving: `VLLM_MODEL=<repo>` and `VLLM_MODEL_REVISION=<sha>` on the Space; the same on the gateway as
  `AURA_PROVIDER_HFSPACE_MODEL` / `_MODEL_REVISION`. The merged model is served in bf16 (7B needs the L4
  to be 24 GB, which is the configured flavour) or re-quantised to AWQ as a separate documented step.
  No gateway or kernel code changes. Rollback is setting the two values back to the previous SHA.
- One Space serves one model, so the two runs are served **one at a time**. Choosing between them per
  request is out of scope (see open questions).
- `docs/guides/mlops-guide.md` gets a section for this path; `docs/production/gap_register.yaml`
  GAP-017 is updated to "partially closed: built, not proven" with the evidence the exit criteria name.

## Contract

No HTTP, schema, database or client contract changes. No migration. Older clients are unaffected.
Additive spec fields only.

## Rollout order

1. Backend trainer and dataset checks + tests, merged to `main` (Railway deploys it, harmlessly: the
   gateway trainer is still `scripted`).
2. Kit and docs.
3. Owner: provide data, run both kits on a GPU, read the two evaluation reports.
4. Owner: publish the winner, set the four variables, run `deploy/scripts/verify-gpu-source` against the
   Space. Not proven until that report is committed.

## Verification

Automated (what I can run here, no GPU):
- `cd aura_backend && pytest` (aura_core suite) and `pytest tests/architecture -q`, plus the legacy
  `TESTING=True python -m unittest discover -p "test_*.py"`.
- New tests above; the opt-in `pytest tests/training -m training` smoke if `torch` and `peft` install.
- Kit scripts run end to end on the smoke fixtures with a tiny model (`hf-internal-testing/tiny-random-*`)
  on CPU, for the data, train, evaluate and merge steps.

Cannot be verified here and will be reported as not run: a real 7B QLoRA run, GPU memory fit,
bitsandbytes on CUDA, vLLM serving the merged model, and any Arabic or maths quality number.

Manual test checklist (owner) is written in Phase 7 once the code exists.

## Out of scope

Preparing or generating the curriculum data; choosing between runs per request or serving both at once
(multi-LoRA); changing the gateway, kernel or any client; DPO/RLHF; Railway service changes (Railway
keeps routing to `hfspace`); fine-tuning `hosted1`.

## Open questions for approval

1. **Serving both:** serve one merged model at a time (planned), or later move the Space to vLLM
   multi-LoRA (`--enable-lora`) so both adapters share one GPU? The latter changes the entrypoint and
   needs per-request model selection in the gateway, so I left it out.
2. **Data privacy of the private Hub repo:** the merged weights carry the curriculum data's influence;
   the plan publishes only to a private repo you own. Confirm that is acceptable, or tell me where else.


## Addendum 2026-12-05 (owner): multi-LoRA, opt-in ("apply multi-LoRA while we need it")

This reverses "served one at a time" and the "multi-LoRA out of scope" line above. Decision: both
adapters share one Space through vLLM multi-LoRA, selected by language; it is opt-in and off by default.

- **Space:** `entrypoint.sh` accepts `VLLM_LORA_MODULES=name=repo@<sha>,...`, downloads each adapter at its
  pinned commit, serves them next to a full-precision `Qwen/Qwen2.5-7B-Instruct` base (not AWQ). Refuses
  unpinned or malformed entries.
- **Gateway:** the kernel now sets the turn's language on the routing hint (`reply_language`); providers
  declaring `AURA_PROVIDER_<NAME>_LANGUAGES` are eligible only for that language. No effect when none
  declares one. Two Railway providers (`hfspace_ar`, `hfspace_en`) share the Space's URL, key and a
  `CAPACITY_GROUP`. A small kernel change, not env-only, because nothing set the hint's language before.
- **Kit:** `merge_and_publish.py --adapter-only` publishes the adapter (still behind the evaluation gate);
  `evaluate.py --no-quant` evaluates on the bf16 base, which is what multi-LoRA serves.
- **Caveat found:** `quality_tier` caps at 3, so an adapter only outranks `hosted1` once `hosted1` is lowered
  to 2 (and `hfspace` to 1) under `quality_first`. That is a routing decision for the owner; see
  `docs/deployment/inference-plane.md` §10.
- **Contract:** no HTTP, schema or client change. Additive hint field populated.
- **Still unproven:** vLLM serving the adapters (flags unverified against the pinned `vllm:v0.29.0` image),
  adapters trained on the 4-bit base then served on bf16 (standard QLoRA practice; evaluate with
  `--no-quant`), memory fit on the L4, and any quality number.
