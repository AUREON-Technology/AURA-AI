#!/bin/sh
# AURA Assurance: ./scripts/aura-test.sh --profile full
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python=$(command -v python3 || command -v python) || { echo "python not found" >&2; exit 2; }
exec "$python" "$here/aura-test.py" "$@"
