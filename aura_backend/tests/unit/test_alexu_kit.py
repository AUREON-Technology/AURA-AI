"""The domain fine-tuning kit's pure parts: scoring, config, merge gate, data CLI."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[3] / "deploy" / "finetune" / "alexu-cds"
SMOKE = KIT / "data" / "smoke"
sys.path.insert(0, str(KIT))

from kit import scoring  # noqa: E402
from kit.config import load_config  # noqa: E402


def _script(name: str):
    sys.path.insert(0, str(KIT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, KIT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("reply,expected", [
    ("so \\boxed{\\frac{3}{4}} done", "\\frac{3}{4}"),
    ("first \\boxed{1} then \\boxed{2}", "2"),
    ("الإجابة النهائية: ٤٢", "42"),
    ("Final answer: 1,250.", "1,250"),
    ("we get 3 then 17 apples", "17"),
    ("#### 99", "99"),
])
def test_final_answer_extraction(reply, expected):
    assert scoring.extract_final_answer(reply) == expected


@pytest.mark.parametrize("pred,gold,ok", [
    ("0.5", "1/2", True), ("\\frac{3}{4}", "0.75", True), ("1,250", "1250", True),
    ("٤٢", "42", True), ("50%", "50", True), ("41", "42", False),
    ("O(n log n)", "O(n log n)", True), ("O(n)", "O(n^2)", False), ("", "5", False),
])
def test_answers_match(pred, gold, ok):
    assert scoring.answers_match(pred, gold) is ok


def test_code_is_run_against_the_tests_and_failures_are_failures():
    good = "```python\ndef double(n):\n    return 2 * n\n```"
    bad = "```python\ndef double(n):\n    return n + 2\n```"
    tests = "assert double(4) == 8"
    assert scoring.run_code_tests(scoring.extract_code(good), tests)[0] is True
    assert scoring.run_code_tests(scoring.extract_code(bad), tests)[0] is False
    assert scoring.run_code_tests("def f(:\n", "pass")[0] is False


@pytest.mark.skipif(sys.platform == "win32", reason="rlimits are POSIX only")
def test_runaway_and_memory_hungry_code_is_stopped():
    ok, err = scoring.run_code_tests("while True:\n    pass", "", timeout_s=2)
    assert ok is False
    ok, _ = scoring.run_code_tests("x = bytearray(3 * 1024**3)", "", timeout_s=5,
                                   memory_bytes=512 * 1024**2)
    assert ok is False


def test_code_cannot_see_the_parent_environment(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "secret")
    ok, _ = scoring.run_code_tests("import os\nassert 'HF_TOKEN' not in os.environ", "")
    assert ok is True


def test_score_task_and_language_fidelity():
    t = {"id": "m", "type": "math", "lang": "ar", "prompt": "p", "answer": "81"}
    arabic = "نجمع العددين معًا ونحصل على الناتج الصحيح للمسألة. \\boxed{81}"
    english = "We add the two numbers together and obtain the correct result. \\boxed{81}"
    r1, r2 = scoring.score_task(t, arabic), scoring.score_task(t, english)
    assert r1["passed"] and r1["language_ok"] is True
    assert r2["passed"] and r2["language_ok"] is False
    assert scoring.score_task({**t, "lang": "en"}, english)["language_ok"] is True
    assert scoring.score_task(t, "\\boxed{81}")["language_ok"] is None  # nothing to judge


def test_run_eval_summary_with_a_stub_model():
    tasks = scoring.load_tasks(SMOKE / "tasks_en.jsonl") + scoring.load_tasks(SMOKE / "general.jsonl")
    replies = {t["prompt"]: r for t, r in zip(tasks, [
        "40 + 41 = 81. The final answer is \\boxed{81}.",
        "```python\ndef double(n):\n    return 2 * n\n```",
        "It is Paris.",
    ])}
    out = scoring.run_eval(tasks, replies.__getitem__)
    s = out["summary"]
    assert (s["math_exact_match"], s["code_pass_at_1"], s["general_probe"]) == (1.0, 1.0, 1.0)
    assert s["counts"] == {"math": 1, "code": 1, "exact": 1}


def test_bad_task_files_are_rejected(tmp_path):
    for bad in ['{"id":"a","type":"code","prompt":"p"}', '{"id":"a","type":"math","prompt":"p"}',
                '{"id":"a","type":"nope","prompt":"p"}',
                '{"id":"a","type":"exact","prompt":"p","answer":"x"}\n'
                '{"id":"a","type":"exact","prompt":"p","answer":"x"}']:
        f = tmp_path / "t.jsonl"
        f.write_text(bad)
        with pytest.raises(ValueError):
            scoring.load_tasks(f)


def test_configs_load_pin_a_revision_and_differ_only_where_intended():
    en, ar = load_config(KIT / "configs" / "en.yaml"), load_config(KIT / "configs" / "ar.yaml")
    assert len(en.base_model_revision) == 40 and en.base_model_revision == ar.base_model_revision
    assert (en.language, ar.language) == ("en", "ar") and en.tag != ar.tag
    same = lambda k: en.train[k] == ar.train[k]
    differing = {k for k in en.train if not same(k)}
    assert differing == {"max_seq_len"}
    assert en.train["quantization"] == "4bit" and en.train["grad_accum_steps"] * en.train["batch_size"] == 32
    assert any("؀" <= c <= "ۿ" for c in ar.system_prompt)


def test_config_without_a_revision_is_refused(tmp_path):
    src = (KIT / "configs" / "en.yaml").read_text().replace(
        'base_model_revision: "a09a35458c702b33eeacc393d103063234e8bc28"', 'base_model_revision: ""')
    f = tmp_path / "c.yaml"
    f.write_text(src)
    with pytest.raises(ValueError, match="base_model_revision"):
        load_config(f)


def test_config_train_keys_are_all_spec_fields():
    from dataclasses import fields
    from aura_core.ports.mlops import FineTuneJobSpec
    names = {f.name for f in fields(FineTuneJobSpec)}
    for lang in ("en", "ar"):
        assert set(load_config(KIT / "configs" / f"{lang}.yaml").spec_kwargs()) <= names


def _passing_report(cfg, sha="abc"):
    s = {"math_exact_match": 0.5, "code_pass_at_1": 0.5, "general_probe": 1.0,
         "language_fidelity": 1.0}
    return {"passed": True, "adapter_sha256": sha, "base_model_revision": cfg.base_model_revision,
            "tag": cfg.tag, "base": {"summary": s}, "tuned": {"summary": s}}


def _adapter(tmp_path, cfg, sha="abc", revision=None):
    (tmp_path / "adapter").mkdir()
    (tmp_path / "training_manifest.json").write_text(json.dumps(
        {"adapter_sha256": sha, "base_model_revision": revision or cfg.base_model_revision}))
    return tmp_path / "adapter"


def test_merge_gate(tmp_path):
    merge = _script("merge_and_publish")
    cfg = load_config(KIT / "configs" / "ar.yaml")
    adapter = _adapter(tmp_path, cfg)
    assert merge.check_report(cfg, adapter, _passing_report(cfg)) == []
    assert merge.check_report(cfg, adapter, {**_passing_report(cfg), "passed": False})
    assert merge.check_report(cfg, adapter, _passing_report(cfg, sha="other"))
    assert merge.check_report(cfg, adapter, {**_passing_report(cfg), "base_model_revision": "x"})
    assert merge.check_report(cfg, adapter, {**_passing_report(cfg), "tag": "alexu-cds-en-v1"})
    assert merge.check_report(cfg, tmp_path / "nowhere" / "adapter", _passing_report(cfg))
    assert "alexu-cds-ar-v1" in merge.model_card(cfg, _passing_report(cfg), {"adapter_sha256": "abc"})


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_prepare_data_on_the_smoke_fixture(tmp_path, lang):
    out = tmp_path / "data"
    run = subprocess.run(
        [sys.executable, str(KIT / "scripts" / "prepare_data.py"), "--config",
         str(KIT / "configs" / f"{lang}.yaml"), "--input", str(SMOKE / f"{lang}.jsonl"),
         "--out", str(out), "--validation", "0.1", "--test", "0.1", "--no-token-stats"],
        capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    rows = {n: (out / f"{n}.jsonl").read_text().splitlines() for n in ("train", "validation", "test")}
    assert sum(map(len, rows.values())) == 33 and rows["validation"] and rows["test"]
    report = json.loads((out / "report.json").read_text())
    assert report["ok"] and set(report["splits"]) == {"train", "validation", "test"}


def test_prepare_data_refuses_the_wrong_language_file(tmp_path):
    run = subprocess.run(
        [sys.executable, str(KIT / "scripts" / "prepare_data.py"), "--config",
         str(KIT / "configs" / "ar.yaml"), "--input", str(SMOKE / "en.jsonl"),
         "--out", str(tmp_path / "d"), "--no-token-stats"], capture_output=True, text=True)
    assert run.returncode == 1 and "language" in run.stdout
    assert not (tmp_path / "d" / "train.jsonl").exists()


def test_adapter_only_publish_copies_the_adapter_without_loading_a_model(tmp_path):
    cfg = load_config(KIT / "configs" / "ar.yaml")
    adapter = _adapter(tmp_path, cfg)
    (adapter / "adapter_config.json").write_text("{}")
    (adapter / "adapter_model.safetensors").write_bytes(b"x")
    report = tmp_path / "eval.json"
    report.write_text(json.dumps(_passing_report(cfg)))
    out = tmp_path / "out"
    run = subprocess.run(
        [sys.executable, str(KIT / "scripts" / "merge_and_publish.py"), "--config",
         str(KIT / "configs" / "ar.yaml"), "--adapter", str(adapter), "--report", str(report),
         "--out", str(out), "--adapter-only"], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert sorted(p.name for p in out.iterdir()) == ["README.md", "adapter_config.json",
                                                     "adapter_model.safetensors"]
    # the gate applies here too
    report.write_text(json.dumps({**_passing_report(cfg), "passed": False}))
    refused = subprocess.run(
        [sys.executable, str(KIT / "scripts" / "merge_and_publish.py"), "--config",
         str(KIT / "configs" / "ar.yaml"), "--adapter", str(adapter), "--report", str(report),
         "--out", str(tmp_path / "out2"), "--adapter-only"], capture_output=True, text=True)
    assert refused.returncode == 1 and not (tmp_path / "out2").exists()
