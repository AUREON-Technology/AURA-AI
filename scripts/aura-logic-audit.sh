#!/bin/sh
# AURA Logic Auditor: ./scripts/aura-logic-audit.sh --profile full-reasoning-audit [--limit-per-category N]
#
# Runs the auditor against a gateway and model server YOU have started; it never starts or
# changes either, and never edits production code. Everything is local-only: the egress guard
# refuses any non-allowlisted host and telemetry is switched off before anything runs.
#
# Environment (all optional except the secret):
#   AURA_QA_JWT_SECRET        signing secret the gateway under test accepts (required)
#   AURA_LOGIC_GATEWAY_URL    default http://127.0.0.1:8000
#   AURA_LOGIC_DIRECT_URL     OpenAI-compatible baseline endpoint, default http://127.0.0.1:11434
#   AURA_LOGIC_BACKEND_PY     python with the locked backend deps (formal/invariant tests), default python3
#   AURA_LOGIC_VENV           venv holding inspect-ai, z3-solver, pytest, httpx (default qa/logic_audit/.venv)
#   AURA_LOGIC_OUT            output directory (default qa/logic_audit/runs/<timestamp>)
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/.." && pwd)
audit="$root/qa/logic_audit"
venv=${AURA_LOGIC_VENV:-"$audit/.venv"}

if [ -z "${AURA_QA_JWT_SECRET:-}" ]; then
  echo "AURA_QA_JWT_SECRET is not set: the auditor signs its own test tokens and will not guess." >&2
  exit 2
fi

if [ ! -x "$venv/bin/python" ]; then
  command -v uv >/dev/null 2>&1 || { echo "uv not found; create $venv with inspect-ai, z3-solver, pytest, httpx" >&2; exit 2; }
  echo "creating $venv" >&2
  uv venv --python 3.11 "$venv" >&2
  uv pip install --python "$venv/bin/python" --require-hashes -r "$audit/audit-deps.lock" >&2
fi

export AURA_LOGIC_GATEWAY_URL=${AURA_LOGIC_GATEWAY_URL:-http://127.0.0.1:8000}
export AURA_LOGIC_DIRECT_URL=${AURA_LOGIC_DIRECT_URL:-http://127.0.0.1:11434}
export AURA_LOGIC_BACKEND_PY=${AURA_LOGIC_BACKEND_PY:-$(command -v python3)}
export INSPECT_TELEMETRY=0 DO_NOT_TRACK=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1

cd "$audit"
exec "$venv/bin/python" -m aura_logic run "$@" ${AURA_LOGIC_OUT:+--out "$AURA_LOGIC_OUT"}
