"""Opt-in: the kit runs end to end on a tiny random model, on CPU.

    pytest tests/training -m training -s

prepare_data -> train -> evaluate -> merge, through the real scripts. Proves the plumbing and the
merge gate (a failing report is refused, a passing one merges and the merged model loads). The
tiny model answers nothing correctly, so the gates are loosened for the pass case; nothing here
says anything about answer quality, 4-bit loading or a 7B model.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.training

KIT = Path(__file__).resolve().parents[3] / "deploy" / "finetune" / "alexu-cds"
BASE = "hf-internal-testing/tiny-random-gpt2"


def run(*args, **kw):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, **kw)


@pytest.fixture()
def tiny_config(tmp_path):
    pytest.importorskip("peft")
    try:
        from huggingface_hub import HfApi
        sha = HfApi().model_info(BASE).sha
    except Exception as exc:
        pytest.skip(f"cannot reach the Hub: {exc}")
    cfg = yaml.safe_load((KIT / "configs" / "en.yaml").read_text())
    cfg.update(base_model=BASE, base_model_revision=sha, tag="smoke-en")
    cfg["train"].update(quantization="none", bf16=False, gradient_checkpointing=False,
                        lora_rank=4, lora_alpha=8, epochs=1, batch_size=2, grad_accum_steps=2,
                        max_seq_len=96, learning_rate=5e-3)
    cfg["evaluation"] = {"max_new_tokens": 8, "code_timeout_s": 5}
    cfg["gates"] = {"min_primary_gain": -1.0, "max_general_probe_drop": 1.0, "min_language_fidelity": 0.0}
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path


def test_prepare_train_evaluate_merge(tmp_path, tiny_config):
    data, out = tmp_path / "data", tmp_path / "train"
    assert run(KIT / "scripts/prepare_data.py", "--config", tiny_config, "--input",
               KIT / "data/smoke/en.jsonl", "--out", data, "--validation", "0.1", "--test", "0.1",
               "--no-token-stats").returncode == 0
    t = run(KIT / "scripts/train.py", "--config", tiny_config, "--data", data, "--out", out,
            "--cpu-smoke")
    assert t.returncode == 0, t.stdout + t.stderr
    result = json.loads((out / "result.json").read_text())
    assert result["weights_changed"] and "heldout_loss_after" in result["metrics"]
    adapter = Path(result["adapter_dir"])

    report_path = tmp_path / "eval.json"
    e = run(KIT / "scripts/evaluate.py", "--config", tiny_config, "--adapter", adapter, "--tasks",
            KIT / "data/smoke/tasks_en.jsonl", "--general", KIT / "data/smoke/general.jsonl",
            "--out", report_path)
    assert e.returncode == 0, e.stdout + e.stderr
    report = json.loads(report_path.read_text())
    assert report["passed"] and report["adapter_sha256"] == result["adapter_sha256"]

    merged = tmp_path / "merged"
    m = run(KIT / "scripts/merge_and_publish.py", "--config", tiny_config, "--adapter", adapter,
            "--report", report_path, "--out", merged)
    assert m.returncode == 0, m.stdout + m.stderr
    assert (merged / "model.safetensors").exists() and (merged / "README.md").exists()
    from transformers import AutoModelForCausalLM
    AutoModelForCausalLM.from_pretrained(str(merged))  # the merged directory loads on its own

    # a report that did not pass is refused, and nothing is written
    report["passed"] = False
    report_path.write_text(json.dumps(report))
    refused = run(KIT / "scripts/merge_and_publish.py", "--config", tiny_config, "--adapter",
                  adapter, "--report", report_path, "--out", tmp_path / "nope")
    assert refused.returncode == 1 and "Refusing" in refused.stdout
    assert not (tmp_path / "nope").exists()
