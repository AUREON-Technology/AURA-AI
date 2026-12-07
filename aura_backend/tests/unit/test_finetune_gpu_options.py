"""The large-model options on ``FineTuneJobSpec`` and ``LocalLoraTrainer`` (no GPU, no model).

Everything here is the pure part: defaults that keep old callers unchanged, boundary coercion and
refusal, the held-out split, the learning-rate schedule. A real 4-bit/bf16 run needs a GPU and is
not something the default suite can do; ``tests/training`` covers the CPU-runnable mechanism.
"""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace

import pytest

from aura_core.adapters import local_lora_trainer as t
from aura_core.domain.errors import ConfigurationError, ValidationError
from aura_core.learning.finetune import _spec_hyperparameters
from aura_core.ports.mlops import FineTuneJobSpec


def _spec(**kw) -> FineTuneJobSpec:
    base = dict(job_id="j", dataset_digest="d", dataset_jsonl='{"prompt":"a","completion":"b"}',
                base_model="org/model", output_tag="x:v1")
    base.update(kw)
    return FineTuneJobSpec(**base)


def test_new_fields_default_to_the_old_behaviour():
    s = _spec()
    assert (s.quantization, s.bf16, s.gradient_checkpointing) == ("none", False, False)
    assert (s.grad_accum_steps, s.warmup_ratio, s.lr_scheduler) == (1, 0.0, "constant")
    assert (s.eval_jsonl, s.eval_fraction) == ("", 0.0)
    assert (s.lora_rank, s.max_seq_len, s.epochs) == (8, 512, 1)


def test_parameters_are_coerced_at_the_boundary():
    out = _spec_hyperparameters({
        "quantization": "4bit", "bf16": "true", "gradient_checkpointing": "false",
        "grad_accum_steps": "16", "warmup_ratio": "0.03", "lr_scheduler": "cosine",
        "eval_fraction": "0.1",
    })
    assert out["bf16"] is True
    assert out["gradient_checkpointing"] is False  # bool("false") would be True
    assert out["grad_accum_steps"] == 16 and out["warmup_ratio"] == 0.03
    assert out["quantization"] == "4bit" and out["lr_scheduler"] == "cosine"
    with pytest.raises(ValidationError):
        _spec_hyperparameters({"bf16": "maybe"})


@pytest.mark.parametrize("kw", [
    {"quantization": "8bit"}, {"lr_scheduler": "linear"}, {"grad_accum_steps": 0},
    {"warmup_ratio": 1.0}, {"eval_fraction": 1.0}, {"eval_fraction": -0.1},
])
def test_nonsense_options_are_refused_before_any_model_loads(kw):
    with pytest.raises(ValidationError):
        t._validate_options(_spec(**kw))


def test_split_is_deterministic_disjoint_and_never_empties_training():
    rows = [[{"role": "user", "content": str(i)}, {"role": "assistant", "content": "a"}]
            for i in range(50)]
    train, held = t._split_train_eval(rows, 0.1, seed=7)
    train2, held2 = t._split_train_eval(rows, 0.1, seed=7)
    assert (train, held) == (train2, held2)
    assert len(held) == 5 and len(train) == 45
    assert not {r[0]["content"] for r in train} & {r[0]["content"] for r in held}
    other = t._split_train_eval(rows, 0.1, seed=8)[1]
    assert other != held  # the seed matters
    assert t._split_train_eval(rows, 0.0, seed=7) == (rows, [])
    tiny, held_tiny = t._split_train_eval(rows[:2], 0.99, seed=1)
    assert len(tiny) == 1 and len(held_tiny) == 1


def test_lr_schedule_warms_up_then_decays_to_zero():
    f = lambda s: t._lr_factor(s, 100, 0.1, "cosine")
    assert f(0) == pytest.approx(0.1) and f(9) == pytest.approx(1.0)
    assert f(10) == pytest.approx(1.0)
    assert f(55) == pytest.approx(0.5, abs=0.02)
    assert f(99) < 0.01
    assert t._lr_factor(50, 100, 0.0, "constant") == 1.0
    assert all(math.isfinite(f(s)) for s in range(100))


def test_4bit_on_a_host_without_cuda_fails_loudly(monkeypatch):
    fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
    monkeypatch.setattr(t, "_import_training_stack",
                        lambda: {"torch": fake_torch, "transformers": None, "peft": None})
    trainer = t.LocalLoraTrainer(allow_cpu=True, cpu_base_allowlist=("org/*",))
    with pytest.raises(ConfigurationError, match="4bit"):
        asyncio.run(trainer.train(_spec(quantization="4bit")))
