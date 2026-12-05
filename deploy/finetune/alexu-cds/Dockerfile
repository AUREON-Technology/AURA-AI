# Throwaway GPU training image for the FCDS programming and maths fine-tunes.
# Build from the repository root:
#   docker build -f deploy/finetune/alexu-cds/Dockerfile -t alexu-cds-train .
# Run (GPU, your data mounted read-only, results written to ./runs):
#   docker run --rm --gpus all -v "$PWD/mydata:/data:ro" -v "$PWD/runs:/work/runs" \
#       -e HF_TOKEN alexu-cds-train python scripts/train.py --config configs/en.yaml ...
#
# NOT BUILT OR RUN where this was written (no Docker, no GPU): treat the first build as the test.
# The base is digest-pinned like the backend's images are expected to be (python:3.11-slim-bookworm
# as of 2026-12-05); torch is the CUDA 12.6 wheel of the exact version requirements.lock pins.
FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/work/hf PYTHONPATH=/work/aura_backend AURA_BACKEND_DIR=/work/aura_backend
WORKDIR /work

RUN pip install --index-url https://download.pytorch.org/whl/cu126 torch==2.13.0
COPY aura_backend/requirements-train-gpu.txt aura_backend/requirements-train-gpu.txt
RUN pip install -r aura_backend/requirements-train-gpu.txt

# Only what the kit imports from the backend, plus the kit itself.
COPY aura_backend/aura_core aura_backend/aura_core
COPY deploy/finetune/alexu-cds /work/kit-root
WORKDIR /work/kit-root

RUN useradd --uid 10001 --create-home trainer && mkdir -p /work/runs /work/hf \
    && chown -R trainer /work
USER trainer
CMD ["python", "scripts/train.py", "--help"]
