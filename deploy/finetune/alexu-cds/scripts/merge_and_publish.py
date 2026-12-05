#!/usr/bin/env python3
"""Publish a passing adapter, merged into the base or (--adapter-only) as a bare LoRA adapter.

    python scripts/merge_and_publish.py --config configs/ar.yaml \
        --adapter runs/ar/train/alexu-cds-ar-v1/adapter --report runs/ar/eval.json \
        --out runs/ar/merged                       # merge only; nothing leaves this machine
    ... --push --repo <your-namespace>/alexu-cds-ar-v1    # also upload to YOUR private Hub repo

--adapter-only skips the merge and uploads just the adapter (about 1 GB at rank 64): that is the form
the multi-LoRA Space loads (VLLM_LORA_MODULES), so one GPU serves both the Arabic and English runs.

Refuses unless the evaluation report says passed=true AND names this adapter's sha256 AND the base
revision matches. The merge is done in bf16 on the unquantised base (never on the 4-bit copy used
for training). --push needs HF_TOKEN, creates the repo private, and aborts if the repo turns out to
be public. It prints the exact variables to set on the Space and the gateway; nothing is changed
for you. Rollback = set those variables back to the previous model and SHA.
"""
import _bootstrap  # noqa: F401

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

from kit.config import load_config


def check_report(cfg, adapter_dir: Path, report: dict) -> list[str]:
    """Reasons the merge must not proceed (empty = fine). Pure, so it is unit-tested."""
    problems = []
    manifest_path = adapter_dir.parent / "training_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    if not manifest.get("adapter_sha256"):
        problems.append("no training_manifest.json with adapter_sha256 next to the adapter")
    if report.get("passed") is not True:
        problems.append("the evaluation report did not pass every gate")
    if not report.get("adapter_sha256") or report.get("adapter_sha256") != manifest.get("adapter_sha256"):
        problems.append("the evaluation report belongs to a different adapter (sha256 mismatch)")
    if report.get("base_model_revision") != cfg.base_model_revision:
        problems.append("the evaluation report used a different base revision")
    if manifest.get("base_model_revision") and manifest["base_model_revision"] != cfg.base_model_revision:
        problems.append("the adapter was trained on a different base revision than the config")
    if report.get("tag") != cfg.tag:
        problems.append("the evaluation report is for a different run tag")
    return problems


def model_card(cfg, report: dict, manifest: dict) -> str:
    b, t = report["base"]["summary"], report["tuned"]["summary"]
    return f"""---
base_model: {cfg.base_model}
language: [{cfg.language}]
tags: [fine-tuned, lora-merged, programming, mathematics]
---
# {cfg.tag}

Fine-tuned from `{cfg.base_model}` @ `{cfg.base_model_revision}` for programming and mathematics
at the Faculty of Computers and Data Science, Alexandria University ({'Arabic' if cfg.language == 'ar' else 'English'} data).
Private model: not for redistribution.

| metric | base | tuned |
|---|---|---|
| math exact-match | {b['math_exact_match']} | {t['math_exact_match']} |
| code pass@1 | {b['code_pass_at_1']} | {t['code_pass_at_1']} |
| general probe | {b['general_probe']} | {t['general_probe']} |
| language fidelity | {b['language_fidelity']} | {t['language_fidelity']} |

Adapter sha256 `{manifest.get('adapter_sha256', '')}`; training dataset digest in the manifest.
Metrics are on the owner's held-out tasks, greedy decoding. They are evidence for this run only.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--adapter-only", action="store_true",
                    help="publish the LoRA adapter itself, not a merged model (multi-LoRA serving)")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--repo", help="<namespace>/<name> of YOUR private Hub repo (with --push)")
    a = ap.parse_args()

    cfg = load_config(a.config)
    adapter = Path(a.adapter)
    report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    problems = check_report(cfg, adapter, report)
    if problems:
        print("Refusing to merge:\n  - " + "\n  - ".join(problems))
        return 1
    if a.push and not a.repo:
        print("--push needs --repo <namespace>/<name>")
        return 1
    if a.push and not os.environ.get("HF_TOKEN"):
        print("--push needs HF_TOKEN in the environment")
        return 1

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((adapter.parent / "training_manifest.json").read_text())
    if a.adapter_only:
        shutil.copytree(adapter, out, dirs_exist_ok=True)
    else:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        kw = {"revision": cfg.base_model_revision, "dtype": torch.bfloat16}
        base = AutoModelForCausalLM.from_pretrained(cfg.base_model, **kw)
        merged = PeftModel.from_pretrained(base, str(adapter)).merge_and_unload()
        merged.save_pretrained(str(out), safe_serialization=True)
        AutoTokenizer.from_pretrained(cfg.base_model, revision=cfg.base_model_revision).save_pretrained(str(out))
    (out / "README.md").write_text(model_card(cfg, report, manifest), encoding="utf-8")
    digest = hashlib.sha256()
    for f in sorted(p for p in out.rglob("*") if p.is_file()):
        digest.update(f.relative_to(out).as_posix().encode() + b"\0" + f.read_bytes())
    kind = "adapter" if a.adapter_only else "merged model"
    print(f"{kind} written to {out} (content sha256 {digest.hexdigest()[:16]})")

    if not a.push:
        print("Not pushed. Re-run with --push --repo <namespace>/<name> to publish privately.")
        return 0
    from huggingface_hub import HfApi
    api = HfApi(token=os.environ["HF_TOKEN"])
    api.create_repo(a.repo, private=True, exist_ok=True)
    if not api.model_info(a.repo).private:
        print(f"Aborting: {a.repo} is PUBLIC. Make it private on the Hub first.")
        return 1
    info = api.upload_folder(repo_id=a.repo, folder_path=str(out), commit_message=f"{cfg.tag}")
    sha = getattr(info, "oid", None) or api.model_info(a.repo).sha
    if a.adapter_only:
        print(f"""
Published privately (adapter only): {a.repo} @ {sha}

Multi-LoRA Space: add this entry to VLLM_LORA_MODULES (comma-separated with the other run's), keep
VLLM_MODEL on the full-precision base Qwen/Qwen2.5-7B-Instruct at VLLM_MODEL_REVISION={cfg.base_model_revision},
set an HF_TOKEN secret with read access, then restart the Space:
  {cfg.tag}={a.repo}@{sha}
Gateway: declare a provider for it; see docs/deployment/inference-plane.md (multi-LoRA). Its MODEL is
the module name `{cfg.tag}`. Rollback: remove or repin the entry.
Then run deploy/scripts/verify_gpu_source.py; not proven until that report is committed.""")
        return 0
    print(f"""
Published privately: {a.repo} @ {sha}

Space (Settings -> Variables and secrets), then restart it:
  VLLM_MODEL={a.repo}
  VLLM_MODEL_REVISION={sha}
  HF_TOKEN=<a read token for the private repo>   (secret)
Gateway (Railway variables), then redeploy:
  AURA_PROVIDER_HFSPACE_MODEL={a.repo}
  AURA_PROVIDER_HFSPACE_MODEL_REVISION={sha}
Rollback: put the previous model and SHA back in those four places.
Then run deploy/scripts/verify_gpu_source.py against the Space; the change is not proven until that
report is committed.""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
