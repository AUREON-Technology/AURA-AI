"""Helper turns of a routed team turn (ADR-079).

When the router (``agents/routing.py``) gives a turn helpers, each one runs before the lead as a
kernel sub-turn of its own, built here much as ``delegate_to_agent`` builds a delegated child:

* **stateless** -- no session, so a helper sees only its one-line sub-task, never the chat;
* **read-only** -- only tools that change nothing, no prefix grants, and no further delegation. Only
  the lead may change anything, and it does so under the usual confirmations;
* **the same person** -- user, workspace, device, clock, connector sign-ins, routing policy, the
  data classification reached so far and the token meter all carry over, so a helper is never less
  strict than its parent and its tokens count against the same plan;
* **one hop** -- ``delegation_depth=1``, so a helper is never routed or given a skill itself.

What a helper answers reaches the lead as caller evidence: DATA, guarded, fenced with the lead
turn's nonce, and tainting the lead turn, since a helper may have read the open web.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ..agents.routing import RouteHelper
from ..domain.caller_context import MAX_UNTRUSTED_CHARS, CallerContext, safe_context_source
from ..domain.identifiers import CorrelationId
from ..llm.sensitivity import current_data_scope

if TYPE_CHECKING:  # pragma: no cover
    from .kernel import TurnRequest

__all__ = ["HELPER_MAX_OUTPUT_TOKENS", "helper_entry", "helper_request"]

#: A helper's answer is evidence for the lead, not the reply: kept short so it fits one entry.
HELPER_MAX_OUTPUT_TOKENS = 600
#: Never offered to a helper, read-only or not: a helper does not hand work on again.
_NEVER_FOR_HELPERS = frozenset({"delegate_to_agent"})


def helper_request(
    parent: "TurnRequest", helper: RouteHelper, *, read_only_tools: frozenset[str]
) -> "TurnRequest":
    """The sub-turn one helper runs, from the lead turn's request after its input guards."""
    granted = read_only_tools - _NEVER_FOR_HELPERS
    if parent.delegated_tool_grant is not None:
        granted &= parent.delegated_tool_grant
    scope = current_data_scope()
    correlation = parent.correlation_id.value if parent.correlation_id else CorrelationId.new().value
    return replace(
        parent,
        message=helper.subtask,
        session_id=None,
        agent=helper.agent.base_id,
        custom_agent=helper.agent.custom_agent,
        retry_of=None,
        correlation_id=CorrelationId(f"{correlation}:{uuid4().hex[:8]}"),
        plan=None,
        plan_mode=None,
        complexity=None,
        delivery=None,
        # The build's place outlives its delivery, which stays with the lead.
        place=parent.place or (parent.delivery or {}).get("target"),
        workspace_files=(),
        success_criteria=(),
        strategy=None,
        pinned_model=None,
        confirm_model_override=False,
        approval_ids=(),
        max_output_tokens=min(parent.max_output_tokens, HELPER_MAX_OUTPUT_TOKENS),
        delegation_depth=parent.delegation_depth + 1,
        delegated_tool_grant=frozenset(granted),
        delegated_tool_prefixes=frozenset(),
        # Images and caller evidence stay with the lead; a helper that never sees them is still
        # as strict as a turn that did.
        inherited_taint=parent.inherited_taint or bool(parent.caller_context),
        inherited_classification=scope.level if scope is not None else parent.inherited_classification,
        caller_context=(),
        skill=None,
        handoff_context=(),
        images=(),
        response_schema=None,
        task_id=None,
        # One message per turn: a helper is charged tokens, not another message.
        admit_child=None,
        previous_agent=None,
        route_custom_agents=(),
        research_query=None,
    )


def helper_entry(helper: RouteHelper, index: int, answer: str) -> CallerContext | None:
    """A helper's answer as one caller-evidence entry for the lead, or ``None`` when it is empty."""
    header = f"{helper.agent.name} was asked: {helper.subtask}\n\nIts answer:\n"
    body = answer.strip()
    if not body:
        return None
    room = MAX_UNTRUSTED_CHARS - len(header)
    if len(body) > room:
        body = body[: max(room - 1, 0)].rstrip() + "…"
    return CallerContext.of(
        id=f"agent.helper.{index}",
        text=header + body,
        source=safe_context_source(f"agent {helper.agent.name}"),
    )


def helper_failed(result: Any) -> bool:
    """Whether a helper's result is not an answer the lead can use."""
    telemetry = getattr(result, "telemetry", None)
    outcome = str(getattr(telemetry, "outcome", "success"))
    return outcome not in {"success"} or not (getattr(result, "text", "") or "").strip()
