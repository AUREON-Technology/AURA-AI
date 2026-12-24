"""One audit record per change to an agent or its runs (DATA-AG-02).

Ids and field names only: never an instruction, a description or a prompt. A failure to write is
logged and never undoes or blocks the action, as for every other audited route.
"""

from __future__ import annotations

from typing import Any

from ..observability.logging import get_logger
from ..ports.runtime import AuditEvent
from ..security.rate_limit import extract_client_ip

__all__ = ["audit_agent_action"]

logger = get_logger("api.agent_audit")


async def audit_agent_action(
    container: Any, request: Any, caller: Any, action: str, *, resource: str, detail: dict[str, Any],
) -> None:
    try:
        await container.audit.record(AuditEvent(
            action=f"agents.{action}", actor=caller.email or caller.user_id.value,
            actor_role=getattr(caller, "role", ""), resource=resource, outcome="ok",
            correlation_id=request.headers.get("x-correlation-id") or "",
            source_ip=extract_client_ip(
                request.headers, peer=request.client.host if request.client else None,
                trusted_proxies=container.settings.security.trusted_proxy_count),
            detail=detail,
        ))
    except Exception:
        logger.warning("agent audit write failed", exc_info=False)
