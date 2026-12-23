"""Routes for a person's permission mode, saved rules and what ran because of them (ADR-085).

* ``GET    /permissions``                 the default mode, the modes this plan allows, every active rule,
                                            the scheduled-run pre-approvals (ADR-077), the always-asks list
                                            and the limits.
* ``PUT    /permissions/default-mode``    ``{mode}``: the mode a new chat starts in.
* ``POST   /permissions/rules``           ``{effect, tool, pattern?, scope, session_id?, agent?}``: a rule made
                                            on the Settings page.
* ``DELETE /permissions/rules/{id}``      revoke; effective on the next call.
* ``GET    /permissions/activity``        calls that ran because of a rule, the mode or the plan, and rule
                                            changes, newest first.

Owner-only: the owner is always the caller, never a parameter, and another person's rule answers 404. A
service key has no rules. A rule never comes from anything but this person's own request: the chat's
``remember`` field (an approval card) or these routes (the Settings page).

No ``from __future__ import annotations``, like ``approvals.py``: FastAPI resolves the ``Request``
annotation from the enclosing function's scope.
"""

from datetime import timedelta
from typing import Any, Callable, Optional

from ..domain.errors import NotFoundError, ValidationError
from ..domain.permissions import (
    ALWAYS_RULE_TTL_DAYS,
    CHAT_RULE_TTL_HOURS,
    EFFECTS,
    KINDS,
    MAX_CHAT_RULES_FREE,
    MAX_RULES_PER_SCOPE,
    PERMISSION_MODES,
    SCOPES,
    PermissionRule,
    new_rule_id,
    pattern_refusal,
    rule_label,
)
from ..ports.runtime import AuditEvent
from ..tools.permissions import RUN_LIMIT_ACTIONS, RUN_LIMIT_SECONDS

__all__ = ["register_permission_routes", "ALWAYS_ASKS"]

#: A chat id or agent ref on a rule: what the stores can hold (no NUL, no line breaks, bounded).
_MAX_REF = 200


def _clean_ref(value: Optional[str], field: str) -> Optional[str]:
    if value is None:
        return None
    if any(ch in value for ch in "\x00\r\n"):
        raise ValidationError(f"{field} is one line of text", details={"field": field})
    return value


#: The always-asks list the apps show (owner design 2026-12-21). Keys match ``tools.permissions.lock_reason``.
ALWAYS_ASKS = ("private_content", "money", "delete", "outside", "deploy", "remote_device", "secret", "operator_rule")


def register_permission_routes(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    granted: Callable,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    paid: Callable,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field, StrictStr  # lazily, like every vendor SDK (ADR-001)

    class DefaultModeBody(BaseModel):
        """``PUT /permissions/default-mode``. A body that is not this shape is a 422, never a server error."""

        model_config = ConfigDict(extra="ignore")
        mode: StrictStr = Field(max_length=16, description="ask, plan, edits or auto")

    class RuleBody(BaseModel):
        """``POST /permissions/rules``. Types and lengths are checked here; the meaning (effect, scope, kind,
        pattern breadth, plan) by the route, so the refusals stay the ones the Settings page shows."""

        model_config = ConfigDict(extra="ignore")
        effect: StrictStr = Field(max_length=16, description="allow, ask or deny")
        tool: StrictStr = Field(max_length=120, description="a kind (command, edit, clone, push) or a tool's name")
        scope: StrictStr = Field(max_length=16, description="chat or always")
        pattern: Optional[StrictStr] = Field(default=None, max_length=1_000)
        session_id: Optional[StrictStr] = Field(default=None, max_length=_MAX_REF)
        agent: Optional[StrictStr] = Field(default=None, max_length=_MAX_REF)

    def store() -> Any:
        found = getattr(container, "permission_rules", None)
        if found is None:
            raise NotFoundError("permissions are not available on this deployment")
        return found

    def person(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("not found")
        return caller.user_id.value

    def now() -> Any:
        return container.clock.now()

    def shown(rule: PermissionRule) -> dict[str, Any]:
        return {
            "id": rule.id, "effect": rule.effect, "tool": rule.tool, "pattern": rule.pattern,
            "label": rule_label(rule.tool, rule.pattern), "scope": rule.scope, "session_id": rule.session_id,
            "agent": rule.agent_ref, "runs": rule.runs, "source": rule.source,
            "created_at": rule.created_at.isoformat(),
            "expires_at": rule.expires_at.isoformat() if rule.expires_at else None,
        }

    async def audit(caller: Any, request: Any, action: str, resource: str, detail: dict) -> None:
        try:
            await container.audit.record(AuditEvent(
                action=action, actor=caller.user_id.value, resource=resource[:200], outcome="ok",
                correlation_id=getattr(getattr(request, "state", None), "correlation_id", None), detail=detail))
        except Exception:  # noqa: BLE001 -- the audit sink failing must not undo the person's change
            pass

    @router.get("/permissions")
    async def get_permissions(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        is_paid = await paid(caller)
        rules = await store().list_for_owner(owner)
        at = now()
        live = [shown(r) for r in rules if r.active_at(at)]
        scheduled: list[dict[str, Any]] = []
        pre = getattr(container, "tool_preapprovals", None)
        if pre is not None:
            try:
                for p in await pre.list_for_owner(owner):
                    if p.active:
                        scheduled.append({"id": p.id, "effect": "allow", "tool": p.tool, "pattern": None,
                                          "label": rule_label(p.tool, None), "scope": "always", "agent": p.agent_ref,
                                          "runs": "scheduled", "source": "preapproval",
                                          "created_at": p.approved_at.isoformat(), "expires_at": None})
            except Exception:  # noqa: BLE001 -- the page still shows the chat rules
                pass
        default = await store().default_mode(owner) or "ask"
        modes = [m for m in PERMISSION_MODES if is_paid or m != "auto"]
        return JSONResponse(content={
            "default_mode": default if default in modes else "ask",
            "modes": modes,
            "scopes": ["once", "chat", "always"] if is_paid else ["once", "chat"],
            "paid": is_paid,
            "rules": live,
            "scheduled": scheduled,
            "always_asks": list(ALWAYS_ASKS),
            "kinds": sorted(KINDS),
            "limits": {
                "chat_rules": MAX_RULES_PER_SCOPE if is_paid else MAX_CHAT_RULES_FREE,
                "always_rules": MAX_RULES_PER_SCOPE if is_paid else 0,
                "run_actions": RUN_LIMIT_ACTIONS,
                "run_minutes": int(RUN_LIMIT_SECONDS // 60),
                "chat_rule_hours": CHAT_RULE_TTL_HOURS,
                "always_rule_days": ALWAYS_RULE_TTL_DAYS,
            },
        })

    @router.put("/permissions/default-mode", dependencies=idempotent)
    async def put_default_mode(request: Request, body: DefaultModeBody, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = person(caller)
        mode = body.mode
        if mode not in PERMISSION_MODES:
            raise ValidationError("mode must be ask, plan, edits or auto", details={"field": "mode"})
        if mode == "auto" and not await paid(caller):
            raise ValidationError("Auto is part of Pro and Team", details={"field": "mode", "reason": "plan_required"})
        await store().set_default_mode(owner, mode, at=now())
        await audit(caller, request, "permission_mode.default", mode, {"mode": mode})
        return JSONResponse(content={"default_mode": mode})

    @router.post("/permissions/rules", dependencies=idempotent)
    async def add_rule(request: Request, body: RuleBody, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = person(caller)
        effect, tool, scope, pattern = body.effect, body.tool, body.scope, body.pattern
        session_id = _clean_ref(body.session_id, "session_id")
        agent = _clean_ref(body.agent, "agent")
        if effect not in EFFECTS:
            raise ValidationError("effect must be allow, ask or deny", details={"field": "effect"})
        if scope not in SCOPES:
            raise ValidationError("scope must be chat or always", details={"field": "scope"})
        if not isinstance(tool, str) or not tool:
            raise ValidationError("name a kind (command, edit, clone, push) or a tool", details={"field": "tool"})
        if tool not in KINDS:
            from ..adaptation.runtime import visible_tool_names

            tools = getattr(container, "tools", None)
            if tools is None or tool not in visible_tool_names(tools, granted(caller)):
                raise NotFoundError("tool not found", details={"tool": tool})
        if pattern is not None and not isinstance(pattern, str):
            raise ValidationError("pattern is text", details={"field": "pattern"})
        pattern = (pattern or "").strip() or None
        why = pattern_refusal(next(iter(KINDS.get(tool, (tool,)))), pattern, effect)
        if why is not None:
            raise ValidationError(why, details={"field": "pattern", "reason": "pattern_too_broad"})
        if effect == "allow" and tool in KINDS and tool != "push" and pattern is None:
            raise ValidationError("an allow rule for this kind must say what it covers", details={"field": "pattern"})
        is_paid = await paid(caller)
        if scope == "always" and not is_paid:
            raise ValidationError("Always rules are part of Pro and Team",
                                  details={"field": "scope", "reason": "plan_required"})
        if scope == "chat" and not (isinstance(session_id, str) and session_id):
            raise ValidationError("a chat rule names its chat", details={"field": "session_id"})
        at = now()
        rule = PermissionRule(
            id=new_rule_id(), owner_id=owner, effect=effect, tool=tool, pattern=pattern, scope=scope,
            created_at=at, session_id=session_id if scope == "chat" else None,
            agent_ref=agent if (scope == "always" and isinstance(agent, str) and agent) else None,
            source="settings",
            expires_at=at + (timedelta(hours=CHAT_RULE_TTL_HOURS) if scope == "chat"
                             else timedelta(days=ALWAYS_RULE_TTL_DAYS)),
        )
        limit = MAX_CHAT_RULES_FREE if (scope == "chat" and not is_paid) else MAX_RULES_PER_SCOPE
        saved, created = await store().add(rule, limit=limit)
        if created:
            await audit(caller, request, "permission_rule.add", f"{tool}:{pattern or ''}",
                        {"rule_id": saved.id, "scope": scope, "effect": effect, "source": "settings"})
        return JSONResponse(content={**shown(saved), "created": created}, status_code=201 if created else 200)

    @router.delete("/permissions/rules/{rule_id}", dependencies=idempotent)
    async def revoke_rule(request: Request, rule_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "write")
        owner = person(caller)
        revoked = await store().revoke(owner, rule_id, at=now())
        if revoked is None:
            raise NotFoundError("rule not found", details={"rule_id": rule_id})
        await audit(caller, request, "permission_rule.revoke", f"{revoked.tool}:{revoked.pattern or ''}",
                    {"rule_id": rule_id})
        return JSONResponse(content={"id": rule_id, "revoked": True})

    @router.get("/permissions/activity")
    async def activity(request: Request, limit: int = 50, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        limit = max(1, min(int(limit), 200))
        events = []
        try:
            rows = await container.audit.query(actor=owner, limit=1000)
        except Exception:  # noqa: BLE001
            rows = []
        for e in rows:
            action = str(getattr(e, "action", ""))
            if not (action.endswith(".permitted") or action.startswith("permission_rule.")
                    or action == "permission_mode.default"):
                continue
            detail = dict(getattr(e, "detail", None) or {})
            events.append({
                "at": e.at.isoformat() if getattr(e, "at", None) else None,
                "action": action,
                "tool": action[5:-10] if action.startswith("tool.") and action.endswith(".permitted") else None,
                "reason": detail.get("reason") or detail.get("policy_reason"),
                "rule_id": detail.get("rule_id"),
            })
            if len(events) >= limit:
                break
        return JSONResponse(content={"events": events})
