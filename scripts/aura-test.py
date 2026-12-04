#!/usr/bin/env python3
"""AURA Assurance entry point. Usage: python scripts/aura-test.py --profile full

Needs only the standard library (Python 3.11+); each suite brings its own tools.
"""

import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("AURA Assurance needs Python 3.11 or newer")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))

from aura_assurance.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
