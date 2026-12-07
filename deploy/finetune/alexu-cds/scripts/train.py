#!/usr/bin/env python3
"""Train one run (a LoRA adapter) with the backend's own LocalLoraTrainer.

    python scripts/train.py --config configs/ar.yaml --data runs/ar/data --out runs/ar/train

Reads data/train.jsonl and data/validation.jsonl (from prepare_data.py). The validation rows are
held out: the trainer reports loss on them before and after, and never trains on them.
Output: <out>/<tag>/adapter/ and <out>/<tag>/training_manifest.json (base revision, hyperparameters,
adapter sha256, losses), plus <out>/result.json. --cpu-smoke allows a CPU run for a tiny test model.
"""
import _bootstrap  # noqa: F401

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from aura_core.adapters.local_lora_trainer import LocalLoraTrainer
from aura_core.ports.mlops import FineTuneJobSpec
from kit.config import load_config


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cpu-smoke", action="store_true",
                    help="allow CPU training of the configured (tiny) base model; for tests only")
    a = ap.parse_args()

    cfg = load_config(a.config)
    data = Path(a.data)
    train = (data / "train.jsonl").read_text(encoding="utf-8")
    validation = (data / "validation.jsonl").read_text(encoding="utf-8") \
        if (data / "validation.jsonl").exists() else ""
    digest = hashlib.sha256(train.encode()).hexdigest()[:32]
    spec = FineTuneJobSpec(
        job_id=cfg.tag, dataset_digest=digest, dataset_jsonl=train, base_model=cfg.base_model,
        base_model_revision=cfg.base_model_revision, output_tag=cfg.tag,
        eval_jsonl=validation, allow_cpu=a.cpu_smoke, **cfg.spec_kwargs(),
    )
    trainer = LocalLoraTrainer(allow_cpu=a.cpu_smoke,
                               cpu_base_allowlist=(cfg.base_model,) if a.cpu_smoke else (),
                               work_dir=a.out)
    result = asyncio.run(trainer.train(spec))
    summary = {"tag": cfg.tag, "language": cfg.language, "weights_changed": result.weights_changed,
               "adapter_dir": result.artefact_uri, "adapter_sha256": result.artefact_digest,
               "base_model_revision": result.base_model_revision, "metrics": dict(result.metrics),
               "notes": result.notes, "train_dataset_digest": digest}
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "result.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0 if result.weights_changed else 2


if __name__ == "__main__":
    raise SystemExit(main())
