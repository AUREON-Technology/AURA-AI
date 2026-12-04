"""Put the evaluation models into the `aura_qa_models` volume, before the isolated run.

    python qa/ai_evaluation/pull_models.py

The only step of the AI profile that uses the network, and it carries no AURA data: it downloads
the models from the Ollama registry with a throwaway server, then removes it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

IMAGE = "ollama/ollama:latest@sha256:9d30908e41144b1f1da89b9d8e33c07e4aeb43ff41a8660241b1686e2cc330ad"
MODELS = (os.environ.get("AURA_QA_MODEL", "qwen2.5:3b-instruct-q4_K_M"),
          os.environ.get("AURA_QA_EMBED_MODEL", "nomic-embed-text"))
NAME = "aura-qa-model-pull"


def docker(*args: str, check: bool = True, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], check=check, timeout=3600, **kwargs)


def main() -> int:
    docker("volume", "create", "aura_qa_models", capture_output=True)
    docker("rm", "-f", NAME, check=False, capture_output=True)
    docker("run", "-d", "--name", NAME, "-v", "aura_qa_models:/root/.ollama", IMAGE, capture_output=True)
    try:
        for _ in range(60):
            if docker("exec", NAME, "ollama", "list", check=False, capture_output=True).returncode == 0:
                break
            time.sleep(2)
        have = docker("exec", NAME, "ollama", "list", capture_output=True, text=True).stdout
        for model in MODELS:
            wanted = model if ":" in model else f"{model}:latest"
            if wanted in have:
                print(f"{model}: already present")
                continue
            print(f"pulling {model}", flush=True)
            docker("exec", NAME, "ollama", "pull", model)
        print(docker("exec", NAME, "ollama", "list", capture_output=True, text=True).stdout)
    finally:
        docker("rm", "-f", NAME, check=False, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
