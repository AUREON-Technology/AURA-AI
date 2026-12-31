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


# Grants that still name an unregistered tool when every opt-in flag is on, and what each one needs
# beyond a flag. Anything else missing is a dead grant (a typo, or a tool that was renamed or removed).
NEEDS_MORE_THAN_A_FLAG = {
    "ocr_image": "an OCR engine (tesseract)",
    "analyze_image_requirements": "a vision engine",
    "open_workspace": "a durable workspace manager (AURA_SANDBOX_ENABLED + Docker)",
    "list_workspaces": "a durable workspace manager",
    "destroy_workspace": "a durable workspace manager",
    "query_telemetry": "a Loki, Prometheus or Tempo URL (AURA_OPS_*_URL)",
    "create_image": "a Cloudflare account id and token (AURA_IMAGE_*, ADR-084)",
}
# Registered with every flag on, yet granted to no restricted persona: reachable only by the
# unrestricted orchestrator-style grant. Listed so a new one is noticed, not because it is wrong.
# ``look_in_folder`` is the kernel's own (``kernel/folder_turns.py``) and is offered to nobody.
KNOWN_UNGRANTED = {"delegate_to_agent", "get_weather", "look_in_folder", "look_in_repository"}


def test_every_persona_grant_names_a_real_tool_when_everything_is_switched_on(monkeypatch, tmp_path):
    for key, value in {
        "AURA_TOOLS_FILES_ROOT": str(tmp_path),
        "AURA_TOOLS_HTTP_ALLOWED_HOSTS": "example.com",
        "AURA_TOOLS_WEATHER_ENABLED": "true",
        "AURA_WEB_SEARCH_URL": "https://search.example.test",
        "AURA_GITHUB_ENABLED": "true",
        "AURA_GITHUB_TOKEN": "x",
        "AURA_GITHUB_DEFAULT_OWNER": "o",
        "AURA_GITHUB_DEFAULT_REPO": "r",
        "AURA_OPS_PLATFORM_ORIGINS": "https://a.example.test",
        "AURA_OPS_DEPLOY_WORKFLOWS": "deploy.yml",
        "AURA_OPEN_EXEC_TOOLS_ENABLED": "true",
        "AURA_PERSONAL_OS_HIDDEN_KINDS": "none",
        "AURA_GENERATED_MEDIA_SANDBOX_ENABLED": "true",
    }.items():
        monkeypatch.setenv(key, value)
    # The open-exec tools register only with a server-side sandbox (KAN-201); stand one in.
    from aura_core.adapters.coding_fakes import InMemorySandboxRunner
    from aura_core.container import Container

    monkeypatch.setattr(Container, "server_sandbox_runner", property(lambda self: InMemorySandboxRunner()))
    data = _load().inventory()

    dead = {
        agent: sorted(set(p["granted_but_not_registered"]) - set(NEEDS_MORE_THAN_A_FLAG))
        for p in data["personas"] for agent in [p["agent"]]
    }
    assert {a: names for a, names in dead.items() if names} == {}, (
        "a persona grant names a tool that no configuration registers"
    )
    assert set(data["registered_but_no_named_persona_grants_it"]) <= KNOWN_UNGRANTED
