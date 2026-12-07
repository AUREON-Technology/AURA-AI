"""A persona's per-call deadline must not undercut a tool it is allowed to call (audit AG-017).

``ToolRegistry.call_timeout`` is ``min(tool.timeout_s, context.deadline_s)``. ``research_topic``
declares 175 s (its own ``time_budget_s`` runs up to 150 s) but a persona that is not agentic and
cannot delegate got the flat 60 s, so the Research persona's one tool was cut off mid-report.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import UserId
from aura_core.kernel import TurnRequest


@pytest.mark.parametrize("agent", ["research_agent", "engineer", "orchestrator"])
async def test_a_persona_that_may_call_research_topic_gets_its_full_budget(container, agent) -> None:
    await container.startup()
    declared = container.tools.spec("research_topic").timeout_s
    caps = ("engineer_agent",) if agent == "engineer" else ()
    request = TurnRequest(message="x", user_id=UserId("u"), agent=agent, capabilities=caps)
    context = container.kernel._tool_context(request, False)
    spec = container.kernel._resolve_agent(request)
    assert spec is not None and spec.permits_tool("research_topic"), "premise: the persona has the tool"
    timeout = container.tools.call_timeout(container.tools.spec("research_topic"), context, host_routed=False)
    assert timeout == declared, f"{agent}: research_topic was given {timeout}s of its declared {declared}s"


async def test_a_persona_without_it_keeps_the_short_default(container) -> None:
    await container.startup()
    request = TurnRequest(message="x", user_id=UserId("u"), agent="finance_advisor")
    assert container.kernel._tool_context(request, False).deadline_s == 60.0
