"""``Container.persona_grant_status`` and its place on ``/health/ready`` (TB-02).

A persona grant can name a tool this deployment never registered; the report says so without
gating readiness, and without naming tools on the unauthenticated route.
"""

from __future__ import annotations

import asyncio


def test_detail_names_the_missing_grants_and_counts_agree(container):
    detail = container.persona_grant_status(detail=True)
    registered = set(container.tools.names())
    missing = detail["missing"]
    # Every name reported is really absent, and the counts are the sum of what is listed.
    for names in missing.values():
        assert names and not set(names) & registered
    assert detail["personas_affected"] == len(missing)
    assert detail["unregistered_grants"] == sum(len(v) for v in missing.values())
    # The unrestricted orchestrator names nothing, so it can never appear.
    assert "orchestrator" not in missing


def test_a_persona_with_every_tool_registered_is_not_listed(container):
    detail = container.persona_grant_status(detail=True)
    for spec in container.agents:
        if spec.allowed_tools is not None and spec.id not in detail["missing"]:
            assert set(spec.allowed_tools) <= set(container.tools.names())


def test_readiness_carries_counts_only(container):
    health = asyncio.run(container.health())
    block = health["persona_grants"]
    assert set(block) == {"personas_affected", "unregistered_grants"}
    assert block == container.persona_grant_status(detail=False)
