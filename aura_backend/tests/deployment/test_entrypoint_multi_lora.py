"""The vLLM Space entrypoint's opt-in multi-LoRA mode, run for real against a stubbed python3.

The entrypoint ends in ``exec python3 -m vllm...``; a stub ``python3`` on PATH records the arguments
it would have started vLLM with, and stands in for the Hub download. Nothing here starts vLLM or
touches the network; it proves what the script decides, not that vLLM accepts the flags.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[3] / "deploy" / "spaces" / "inference-vllm" / "entrypoint.sh"
SHA_AR, SHA_EN = "a" * 40, "b" * 40

STUB = """#!/bin/bash
if [ "$1" = "-m" ]; then printf '%s\\n' "$@" > "$OUT_ARGS"; exit 0; fi
echo "$3 $4" >> "$FETCH_LOG"
[ -n "$STUB_NO_CONFIG" ] || echo '{}' > "$5/adapter_config.json"
"""


def run(tmp_path: Path, **env: str):
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    py = stubs / "python3"
    py.write_text(STUB)
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    full = {"PATH": f"{stubs}:/usr/bin:/bin", "VLLM_API_KEY": "k", "VLLM_MODEL_REVISION": "c" * 40,
            "VLLM_MODEL": "Qwen/Qwen2.5-7B-Instruct", "VLLM_LORA_DIR": str(tmp_path / "lora"),
            "OUT_ARGS": str(tmp_path / "args.txt"), "FETCH_LOG": str(tmp_path / "fetch.txt"), **env}
    proc = subprocess.run(["bash", str(ENTRYPOINT)], env=full, capture_output=True, text=True)
    args = (tmp_path / "args.txt").read_text().splitlines() if (tmp_path / "args.txt").exists() else []
    fetched = (tmp_path / "fetch.txt").read_text().splitlines() if (tmp_path / "fetch.txt").exists() else []
    return proc, args, fetched


def test_default_is_a_plain_single_model_server(tmp_path):
    proc, args, fetched = run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "--enable-lora" not in args and "--lora-modules" not in args and fetched == []
    assert "lora_adapters=0" in proc.stdout


def test_two_pinned_adapters_are_fetched_at_their_revisions_and_served_by_name(tmp_path):
    proc, args, fetched = run(
        tmp_path, VLLM_LORA_MODULES=f"alexu-cds-ar=me/ar@{SHA_AR},alexu-cds-en=me/en@{SHA_EN}")
    assert proc.returncode == 0, proc.stderr
    assert fetched == [f"me/ar {SHA_AR}", f"me/en {SHA_EN}"]
    assert args[args.index("--max-loras") + 1] == "2"
    assert args[args.index("--max-lora-rank") + 1] == "64"
    i = args.index("--lora-modules")
    assert args[i + 1:i + 3] == [f"alexu-cds-ar={tmp_path}/lora/alexu-cds-ar",
                                 f"alexu-cds-en={tmp_path}/lora/alexu-cds-en"]
    assert "--enable-lora" in args and "--enable-lora" not in args[i + 1:i + 3]
    assert "--revision" in args  # the base is still pinned
    assert "lora_adapters=2" in proc.stdout


@pytest.mark.parametrize("modules,why", [
    ("alexu-cds-ar=me/ar", "no @sha"),
    (f"alexu-cds-ar=me/ar@{'a' * 39}", "short sha"),
    ("alexu-cds-ar=me/ar@main", "a branch is not a pin"),
    (f"me/ar@{SHA_AR}", "no name="),
    (f"bad name=me/ar@{SHA_AR}", "space in a name"),
    (f"Qwen/Qwen2.5-7B-Instruct=me/ar@{SHA_AR}", "clashes with the base"),
])
def test_unpinned_or_malformed_adapters_refuse_to_boot_before_any_download(tmp_path, modules, why):
    proc, args, fetched = run(tmp_path, VLLM_LORA_MODULES=modules)
    assert proc.returncode == 1, why
    assert "FATAL" in proc.stderr and args == [] and fetched == []


def test_a_repo_that_is_not_an_adapter_refuses_to_boot(tmp_path):
    proc, args, _ = run(tmp_path, VLLM_LORA_MODULES=f"x=me/ar@{SHA_AR}", STUB_NO_CONFIG="1")
    assert proc.returncode == 1 and "adapter_config.json" in proc.stderr and args == []


def test_lora_rank_must_be_one_vllm_supports(tmp_path):
    proc, args, _ = run(tmp_path, VLLM_LORA_MODULES=f"x=me/ar@{SHA_AR}", VLLM_MAX_LORA_RANK="48")
    assert proc.returncode == 1 and "VLLM_MAX_LORA_RANK" in proc.stderr and args == []
