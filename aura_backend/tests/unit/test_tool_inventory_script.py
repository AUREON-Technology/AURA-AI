"""scripts/tool_inventory.py: the read-only report of registered tools vs persona grants."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "tool_inventory.py"


def _load():
    spec = importlib.util.spec_from_file_location("tool_inventory", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_inventory_reports_registered_tools_and_missing_grants():
    data = _load().inventory()
    names = {t["name"] for t in data["registered"]}
    assert {"calculator", "search_knowledge"} <= names
    by_agent = {p["agent"]: p for p in data["personas"]}
    assert "orchestrator" in by_agent and by_agent["orchestrator"]["unrestricted"]
    # Every name reported missing really is absent from the registry.
    for persona in data["personas"]:
        assert not set(persona["granted_but_not_registered"]) & names
    # In the default profile nothing configures the file root, so the Engineer's grant names
    # tools this deployment does not register: the exact condition the report exists to show.
    assert "read_file" in by_agent["engineer"]["granted_but_not_registered"]
