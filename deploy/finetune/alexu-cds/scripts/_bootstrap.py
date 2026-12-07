"""Put the kit and the backend's ``aura_core`` on ``sys.path`` (import this first)."""
import os
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
BACKEND = Path(os.environ.get("AURA_BACKEND_DIR") or KIT.parents[2] / "aura_backend")
for p in (str(KIT), str(BACKEND)):
    if p not in sys.path:
        sys.path.insert(0, p)
