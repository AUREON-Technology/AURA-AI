"""Which tools a deployment actually registers, and which persona grants name a tool that is not.

Most tools register only when the service they need is configured (`default_tools`,
`Container._build_tools`), and an absent dependency drops the tool without an error. This boots the
container from the environment it is run in (so pass the same ``AURA_*`` values as the target) and
prints, read-only:

  1. every registered tool with its group, sensitivity and required capability;
  2. every persona grant that names a tool this configuration does not register.

Usage: ``python scripts/tool_inventory.py [--json]``. Starts no server and makes no network call
(adapters connect lazily). With no ``AURA_*`` set it describes the in-memory default profile.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("AURA_ENVIRONMENT", "local")
os.environ.setdefault("AURA_LOG_LEVEL", "WARNING")
os.environ.setdefault("AURA_METRICS_ENABLED", "false")


def inventory() -> dict:
    from aura_core.config import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    tools = container.tools.describe()
    registered = {t["name"] for t in tools}
    personas = []
    specs = {a.id: a for a in container.agents}
    for agent_id, spec in specs.items():
        if spec.allowed_tools is None:
            named: list[str] = []
            missing: list[str] = []
        else:
            named = sorted(spec.allowed_tools)
            missing = [n for n in named if n not in registered]
        personas.append({
            "agent": agent_id,
            "unrestricted": spec.allowed_tools is None,
            "prefixes": sorted(spec.allowed_tool_prefixes),
            "named": len(named),
            "granted_but_not_registered": missing,
        })
    restricted = [a for a in specs.values() if a.allowed_tools is not None]
    unreachable = sorted(
        t["name"] for t in tools
        if not any(a.permits_tool(t["name"]) for a in restricted)
    )
    return {"registered": tools, "personas": personas,
            "registered_but_no_named_persona_grants_it": unreachable}


def main() -> int:
    data = inventory()
    if "--json" in sys.argv:
        print(json.dumps(data, indent=2, default=str))
        return 0
    print(f"{len(data['registered'])} tools registered")
    for t in data["registered"]:
        cap = f" [{t['required_capability']}]" if t["required_capability"] else ""
        print(f"  {t['name']:<34}{t['sensitivity']:<10}{cap}")
    print("\npersona grants naming a tool this configuration does not register:")
    for p in data["personas"]:
        if p["granted_but_not_registered"]:
            print(f"  {p['agent']}: {', '.join(p['granted_but_not_registered'])}")
    print("\nregistered tools no restricted persona can use (only an unrestricted one can):")
    print("  " + (", ".join(data["registered_but_no_named_persona_grants_it"]) or "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
