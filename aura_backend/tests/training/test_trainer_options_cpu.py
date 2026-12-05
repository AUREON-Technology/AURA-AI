"""Opt-in: the large-model trainer options actually run (on CPU, against a tiny random model).

    pytest tests/training -m training -s

Proves the mechanism only: accumulation, cosine schedule, gradient checkpointing and a held-out
split run through ``LocalLoraTrainer`` and leave the adapter changed and the held-out loss
reported. It says nothing about 4-bit loading (needs CUDA) or about a 7B model's memory fit.
"""

from __future__ import annotations

import asyncio
import json
import os

import pytest

from aura_core.adapters.local_lora_trainer import LocalLoraTrainer
from aura_core.ports.mlops import FineTuneJobSpec

pytestmark = pytest.mark.training

BASE = os.environ.get("AURA_TRAIN_TEST_BASE_MODEL", "hf-internal-testing/tiny-random-gpt2")


def _rows(n: int) -> str:
    return "\n".join(json.dumps({"messages": [
        {"role": "user", "content": f"What is {i} plus {i}?"},
        {"role": "assistant", "content": f"{i} plus {i} is {2 * i}."},
    ]}) for i in range(n))


def test_accumulation_cosine_checkpointing_and_heldout(tmp_path):
    pytest.importorskip("peft")
    spec = FineTuneJobSpec(
        job_id="opts", dataset_digest="d", dataset_jsonl=_rows(24), base_model=BASE,
        output_tag="t:v1", epochs=2, batch_size=2, grad_accum_steps=3, learning_rate=5e-3,
        lora_rank=4, lora_alpha=8, lr_scheduler="cosine", warmup_ratio=0.1,
        gradient_checkpointing=True, eval_fraction=0.25, max_seq_len=64, seed=3,
    )
    trainer = LocalLoraTrainer(allow_cpu=True, cpu_base_allowlist=(BASE,), work_dir=tmp_path)
    try:
        result = asyncio.run(trainer.train(spec))
    except OSError as exc:  # model could not be fetched: skip, never pass
        pytest.skip(f"base model unavailable: {exc}")
    assert result.weights_changed, result.notes
    m = result.metrics
    # 18 train rows, batch 2 -> 9 micro-batches/epoch, accum 3 -> 3 optimiser steps/epoch.
    assert m["steps"] == 6.0 and m["examples"] == 18.0
    assert m["heldout_examples"] == 6.0
    assert "heldout_loss_before" in m and "heldout_loss_after" in m
    manifest = json.loads((tmp_path / "opts" / "training_manifest.json").read_text())
    assert manifest["hyperparameters"]["grad_accum_steps"] == 3
    assert manifest["hyperparameters"]["lr_scheduler"] == "cosine"
