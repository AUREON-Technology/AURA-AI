# FCDS programming and maths fine-tuning kit (Arabic run and English run)

Two independent LoRA fine-tunes of `Qwen/Qwen2.5-7B-Instruct` (the Hugging Face repo the vLLM Space's
AWQ model comes from; AWQ itself cannot be trained). Same hyperparameters, different data:

| | Arabic run | English run |
|---|---|---|
| config | `configs/ar.yaml` | `configs/en.yaml` |
| tag | `alexu-cds-ar-v1` | `alexu-cds-en-v1` |
| data | your Arabic ChatML JSONL | your English ChatML JSONL |
| differs in | Arabic system prompt, `max_seq_len` 3072 | English system prompt, `max_seq_len` 2048 |

Plan and decisions: `docs/plans/alexu-cds-finetune_plan.md`. **Status: built, not proven.** The tools run
end to end on a tiny random model on CPU (`pytest tests/training -m training`). Nothing here has been
run on a GPU, on the 7B model, or with real data; no quality number exists yet.

## 1. Your data

ChatML JSONL, one object per line, UTF-8:

```json
{"messages": [
  {"role": "system", "content": "optional"},
  {"role": "user", "content": "..."},
  {"role": "assistant", "content": "..."}]}
```

- Turns alternate user, assistant; the last turn is the assistant's answer (that is what is trained on).
- **Arabic set:** explanations in Arabic; code, identifiers and technical terms (`array`, `recursion`,
  `O(n log n)`) stay English; maths in `$...$` / `\(...\)` / `$$...$$`; a final result at the end.
- Optional `"group"` field (any string): rows with the same group, and near-duplicates, always land in
  the same split. Give paraphrases of one problem the same group.
- Keep **evaluation tasks out of the training data**. Write them separately (below).
- The files in `data/smoke/` are synthetic fixtures that only prove the tools run. Do not train on them.

Evaluation tasks (JSONL, see `kit/scoring.py`):

```json
{"id": "m1", "type": "math", "lang": "ar", "prompt": "...", "answer": "81"}
{"id": "c1", "type": "code", "lang": "en", "prompt": "write f(n)...", "tests": "assert f(2) == 4"}
{"id": "g1", "type": "exact", "lang": "en", "prompt": "capital of France?", "answer": "Paris"}
```

`math` and `code` tasks measure the gain; `exact` tasks are a small general-knowledge probe that
catches forgetting. Aim for at least 100 math and 100 code tasks per language before trusting a
difference; with fewer, a 2-point gain is noise.

## 2. Setup (one GPU, 24 GB is enough: L4, A10, 4090)

```bash
docker build -f deploy/finetune/alexu-cds/Dockerfile -t alexu-cds-train .     # from the repo root
docker run --rm -it --gpus all -v "$PWD/mydata:/data:ro" -v "$PWD/runs:/work/runs" \
    -e HF_TOKEN alexu-cds-train bash
```

The Dockerfile has not been built where this was written (no Docker); the first build is its test. The
same scripts run in any Python 3.11 environment with `aura_backend/requirements-train-gpu.txt` and a CUDA
build of torch 2.13.0.

## 3. Run (repeat with `ar` and `en`)

```bash
L=ar    # or en
python scripts/prepare_data.py --config configs/$L.yaml --input /data/$L.jsonl --out /work/runs/$L/data
#   Read report.json: errors, the truncation_rate (raise max_seq_len above ~2%), split sizes.
python scripts/train.py --config configs/$L.yaml --data /work/runs/$L/data --out /work/runs/$L/train
python scripts/evaluate.py --config configs/$L.yaml \
    --adapter /work/runs/$L/train/alexu-cds-$L-v1/adapter \
    --tasks /data/tasks_$L.jsonl --general /data/general.jsonl --out /work/runs/$L/eval.json
```

Expected time on one L4 for ~10k rows of ~600 tokens, 3 epochs: on the order of 10-20 hours. That is an
estimate, not a measurement; the first run's `duration_s` in `result.json` replaces it. Start with
`max_steps` small (add `max_steps: 20` under `train:`) to confirm memory and speed before the full run.

`evaluate.py` exits 0 only if every gate in the config's `gates:` passes (maths and code each gain at
least 2 points over the base, the general probe drops at most 5 points, language fidelity >= 95%). The
gates are starting values; set them before you look at results, not after. Code tasks execute
model-written code in a child process with CPU, memory and file limits, nothing more: run evaluation in
the throwaway container, and with `HF_HUB_OFFLINE=1` (after the models are cached) and
`docker run --network none` if you can.

## 4. Merge and publish (only a passing adapter)

```bash
python scripts/merge_and_publish.py --config configs/$L.yaml \
    --adapter /work/runs/$L/train/alexu-cds-$L-v1/adapter --report /work/runs/$L/eval.json \
    --out /work/runs/$L/merged                                  # merge only
HF_TOKEN=... python scripts/merge_and_publish.py ... --push --repo <your-namespace>/alexu-cds-$L-v1
```

It refuses a report that did not pass, that names a different adapter, or a different base revision.
`--push` creates the repo **private** and aborts if it is public. It then prints the four values to set:

- the Space: `VLLM_MODEL`, `VLLM_MODEL_REVISION`, and an `HF_TOKEN` secret (read access to the private repo);
- the gateway on Railway: `AURA_PROVIDER_HFSPACE_MODEL`, `AURA_PROVIDER_HFSPACE_MODEL_REVISION`.

**A merged model is one model:** serve the Arabic or the English merge, not both. To serve both on one
GPU, publish adapters instead (next section). The merged model
is bf16 (about 15 GB), which fits the 24 GB L4 at the default `VLLM_MAX_MODEL_LEN`. Rollback: put the
previous model and SHA back in the same four places. Then run `deploy/scripts/verify_gpu_source.py`
against the Space; serving is not proven until that report is committed (`docs/deployment/inference-plane.md`).

## 5. Both runs on one Space (multi-LoRA, opt-in)

```bash
HF_TOKEN=... python scripts/merge_and_publish.py --config configs/$L.yaml --adapter ... --report ... \
    --out /work/runs/$L/adapter-out --adapter-only --push --repo <your-namespace>/alexu-cds-$L-v1
```

Evaluate with `--no-quant` first (the Space serves the bf16 base, not the 4-bit one you trained on).
The script prints the `VLLM_LORA_MODULES` entry; put both runs' entries in the Space and add the two
gateway providers. Everything, including the routing caveat on `quality_tier`, is in
`docs/deployment/inference-plane.md` §10. Built, not proven.

## What this does not do

- It does not create an ADR-008 approval or a model-registry entry: a kit run is not a "promoted" model.
- It does not fetch, generate or translate your data.
- It does not make the evaluation trustworthy by itself: the tasks, their count and their separation
  from the training data are yours.
