#!/usr/bin/env python3
"""Compare the base model with the fine-tuned model on YOUR held-out tasks.

    python scripts/evaluate.py --config configs/ar.yaml --adapter runs/ar/train/alexu-cds-ar-v1/adapter \
        --tasks my_ar_tasks.jsonl --general general.jsonl --out runs/ar/eval.json

Task format is in kit/scoring.py. The tasks must NOT be in the training data: build them from the
test split or from questions you never trained on. Greedy decoding, the config's system prompt,
the same prompts for both models. The report carries the adapter's sha256 (from its training
manifest) so merge_and_publish.py can refuse a report that belongs to a different adapter.
passed=true needs every gate in the config. Run with HF_HUB_OFFLINE=1 and --network none where you
can: the code tasks execute model-written code (see kit/scoring.py).
"""
import _bootstrap  # noqa: F401

import argparse
import json
from pathlib import Path

from kit.config import load_config
from kit.scoring import load_tasks, run_eval


def _generator(cfg, adapter_dir, no_quant=False):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    quant = (cfg.train.get("quantization", "none") == "4bit" and not no_quant
             and torch.cuda.is_available())
    dtype = torch.bfloat16 if ((cfg.train.get("bf16") or no_quant) and torch.cuda.is_available()) \
        else torch.float32
    kw = {"revision": cfg.base_model_revision, "dtype": dtype}
    if quant:
        kw["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype)
        kw["device_map"] = {"": 0}
    tok = AutoTokenizer.from_pretrained(cfg.base_model, revision=cfg.base_model_revision)
    model = AutoModelForCausalLM.from_pretrained(cfg.base_model, **kw)
    if not quant and torch.cuda.is_available():
        model.to("cuda")
    base = model
    tuned = None
    if adapter_dir:
        from peft import PeftModel
        tuned = PeftModel.from_pretrained(model, adapter_dir)
    max_new = int(cfg.evaluation.get("max_new_tokens", 768))

    def make(m, adapter_on):
        def gen(prompt: str) -> str:
            msgs = [{"role": "system", "content": cfg.system_prompt}, {"role": "user", "content": prompt}]
            text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True) \
                if tok.chat_template else f"{cfg.system_prompt}\n\n{prompt}\n"
            ids = tok(text, return_tensors="pt", add_special_tokens=False).to(m.device)
            with torch.no_grad():
                if adapter_on or tuned is None:
                    out = m.generate(**ids, max_new_tokens=max_new, do_sample=False,
                                     pad_token_id=tok.pad_token_id or tok.eos_token_id)
                else:
                    with tuned.disable_adapter():
                        out = tuned.generate(**ids, max_new_tokens=max_new, do_sample=False,
                                             pad_token_id=tok.pad_token_id or tok.eos_token_id)
            return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        return gen

    if tuned is None:
        return make(base, False), None
    return make(tuned, False), make(tuned, True)  # (base = adapter disabled, tuned)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--tasks", required=True, help="math/code tasks held out from training")
    ap.add_argument("--general", help="general-capability probe tasks (type exact), for forgetting")
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-quant", action="store_true",
                    help="load the base in bf16 even if the config trains in 4-bit: evaluate the model "
                         "as it will be served (merged, or multi-LoRA on the bf16 base)")
    ap.add_argument("--limit", type=int, default=0, help="first N tasks only (smoke runs)")
    a = ap.parse_args()

    cfg = load_config(a.config)
    tasks = load_tasks(a.tasks) + (load_tasks(a.general) if a.general else [])
    if a.limit:
        tasks = tasks[:a.limit]
    manifest_path = Path(a.adapter).parent / "training_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    if manifest.get("base_model_revision") and \
            cfg.base_model_revision not in (manifest["base_model_revision"], ""):
        raise SystemExit("config base_model_revision differs from the one the adapter was trained on")

    base_gen, tuned_gen = _generator(cfg, a.adapter, a.no_quant)
    timeout = float(cfg.evaluation.get("code_timeout_s", 10))
    base = run_eval(tasks, base_gen, timeout_s=timeout)
    tuned = run_eval(tasks, tuned_gen, timeout_s=timeout)

    b, t = base["summary"], tuned["summary"]
    g = {"min_primary_gain": 0.0, "max_general_probe_drop": 1.0, "min_language_fidelity": 0.0}
    g.update(cfg.gates)
    checks = {}
    for key in ("math_exact_match", "code_pass_at_1"):
        if b[key] is not None and t[key] is not None:
            checks[f"{key}_gain>={g['min_primary_gain']}"] = round(t[key] - b[key], 4) >= g["min_primary_gain"]
    if b["general_probe"] is not None and t["general_probe"] is not None:
        checks[f"general_probe_drop<={g['max_general_probe_drop']}"] = \
            round(b["general_probe"] - t["general_probe"], 4) <= g["max_general_probe_drop"]
    if t["language_fidelity"] is not None:
        checks[f"language_fidelity>={g['min_language_fidelity']}"] = \
            t["language_fidelity"] >= g["min_language_fidelity"]
    report = {"tag": cfg.tag, "language": cfg.language, "base_model": cfg.base_model,
              "base_model_revision": cfg.base_model_revision,
              "adapter_sha256": manifest.get("adapter_sha256", ""),
              "tasks_file": a.tasks, "base_precision": "bf16" if a.no_quant else cfg.train.get("quantization", "none"), "base": base, "tuned": tuned, "checks": checks,
              "passed": bool(checks) and all(checks.values()),
              "warnings": ([] if checks else ["no gate could be evaluated: no math/code tasks"])
              + ([] if manifest.get("adapter_sha256") else ["no training manifest next to the adapter"])}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"base": b, "tuned": t, "checks": checks, "passed": report["passed"]}, indent=1))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
