"""Decide one call against the person's permission mode and saved rules (ADR-085).

``ToolRegistry`` asks :meth:`PermissionDecider.decide` before ``ToolPolicy.evaluate`` on every interactive
call. The answer only ever does one of four things:

* ``deny``  -- the person's own deny rule: the call is refused, named by the rule.
* ``ask``   -- the person's own ask rule, or the run limit: the call is held even where policy would run it.
* ``allow`` -- a rule, the chat's mode, or a read-only command covers it: policy is told the call is
  *permitted*, which stands in for the person's per-call confirmation on the base rules (taint, a tool that
  asks, a confidential side effect) but never for an operator rule that says confirm.
* nothing   -- today's decision, unchanged.

Separately it reports a **lock**: the call is on the always-asks list (owner design, 2026-12-21), so no
mode or rule can permit it and the card offers only "Allow once" and "Deny". Hard refusals (deny lists,
grants, capabilities, sensitivity ceilings) are not this module's: they run inside the policy before
anything here can matter, and a permitted call still meets every one of them.

Unattended runs are not decided here: ADR-077 pre-approvals keep that path.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from ..domain.permissions import (
    DEFAULT_PERMISSION_MODE,
    PERMISSION_MODES,
    KINDS,
    is_read_only_command,
    kind_of,
    rule_matches,
    split_command,
    suggest_pattern,
    target_of,
)
from ..domain.tools import NETWORK_TAG, ToolSensitivity, ToolSpec
from ..observability.logging import get_logger

__all__ = ["PermissionDecider", "PermissionVerdict", "lock_reason", "RUN_LIMIT_ACTIONS", "RUN_LIMIT_SECONDS"]

logger = get_logger("permissions")

#: Owner pick 8 (placeholders the console may change later): a run that has gone this far without asking
#: pauses and asks to continue.
RUN_LIMIT_ACTIONS = 100
RUN_LIMIT_SECONDS = 30 * 60

_SECRET = re.compile(
    r"(^|[/\s'\"=])(\.env(\.[\w.-]+)?|[\w.-]*\.pem|[\w.-]*\.key|id_(rsa|ed25519|ecdsa)[\w.-]*|"
    r"\.netrc|\.npmrc|\.pypirc|credentials(\.json)?|\.aws/|\.ssh/|secrets?\.(json|ya?ml|toml))($|[/\s'\"])",
    re.IGNORECASE,
)
_MONEY = re.compile(r"(^|_)(pay|payment|purchase|buy|checkout|subscribe|subscription|billing|invoice|refund)(_|$)")
_DEPLOY = re.compile(r"(^|_)(deploy|release|railway|docker|compose|migrate|rollback|scale)(_|$)")
_SEND = re.compile(r"(^|_)(send|email|mail|post|publish|tweet|message|notify|share|invite)(_|$)")
#: Tools that leave AURA but the owner let a rule cover (pick 5: push to the chat's own branch; clone).
_RULE_OK_OUTSIDE = frozenset({"git_push", "clone_repository"})


def lock_reason(spec: ToolSpec, arguments: Mapping[str, Any], context: Any, *, host_routed: bool) -> str | None:
    """Why this call is on the always-asks list, or ``None``. A short key the apps translate."""
    name = spec.name
    if not spec.side_effecting and spec.confirm_when is None:
        return None
    if spec.confirm_when is not None:
        try:
            if spec.confirm_when(arguments or {}, context):
                return "private_content"
        except Exception:  # noqa: BLE001 -- a broken predicate must ask, never let a call slip through
            return "private_content"
    if not spec.side_effecting:
        return None
    origin = (getattr(context, "metadata", None) or {}).get("origin")
    if host_routed and origin == "remote":
        return "remote_device"  # pick 10: one change at a time on your computer from a phone or the web
    if _MONEY.search(name) or "payment" in spec.tags or "billing" in spec.tags:
        return "money"
    deleting = name.startswith(("delete_", "remove_", "destroy_", "drop_", "purge_")) or name == "workspace_restore"
    if deleting and not (name == "delete_file" and spec.workspace_local and not host_routed):
        return "delete"
    if _DEPLOY.search(name):
        return "deploy"
    if name not in _RULE_OK_OUTSIDE and (_SEND.search(name) or name.startswith("github_")):
        return "outside"
    if (name not in _RULE_OK_OUTSIDE and not spec.workspace_local
            and (NETWORK_TAG in spec.tags or spec.sensitivity >= ToolSensitivity.CONFIDENTIAL)):
        return "outside"
    targets = target_of(name, arguments or {})
    if targets and kind_of(name) in ("command", "edit") and any(_SECRET.search(" " + t + " ") for t in targets):
        return "secret"
    return None


@dataclass(frozen=True, slots=True)
class PermissionVerdict:
    effect: str | None = None  # "allow" | "ask" | "deny" | None
    reason: str = ""
    rule_id: str | None = None
    lock: str | None = None
    #: What the card offers to save for this call: {"tool": kind, "pattern": ..., "label": ...}.
    suggestion: Mapping[str, Any] | None = None


@dataclass
class _RunTally:
    started: float
    allowed: int = 0
    keys: set = field(default_factory=set)


class PermissionDecider:
    def __init__(self, store: Any, *, clock: Callable[[], Any], monotonic: Callable[[], float] = time.monotonic,
                 run_limit_actions: int = RUN_LIMIT_ACTIONS, run_limit_seconds: float = RUN_LIMIT_SECONDS) -> None:
        self._store = store
        self._clock = clock
        self._mono = monotonic
        self._limit_actions = int(run_limit_actions)
        self._limit_seconds = float(run_limit_seconds)
        #: correlation id -> tally of calls this decider let run without asking, in this process.
        self._runs: dict[str, _RunTally] = {}

    @staticmethod
    def mode_of(context: Any) -> str:
        mode = (getattr(context, "metadata", None) or {}).get("permission_mode")
        return mode if mode in PERMISSION_MODES else DEFAULT_PERMISSION_MODE

    def continue_run(self, correlation_id: str | None) -> None:
        """The person said "keep going" after the run limit: start the count again."""
        if correlation_id:
            self._runs.pop(correlation_id, None)

    def end_run(self, correlation_id: str | None) -> None:
        if correlation_id:
            self._runs.pop(correlation_id, None)

    def allowed_count(self, correlation_id: str | None) -> int:
        tally = self._runs.get(correlation_id or "")
        return tally.allowed if tally else 0

    async def decide(
        self, spec: ToolSpec, arguments: Mapping[str, Any], context: Any, *, host_routed: bool,
        plan_step: bool = False,
    ) -> PermissionVerdict:
        if getattr(context, "unattended", False):
            return PermissionVerdict()
        lock = lock_reason(spec, arguments, context, host_routed=host_routed)
        suggestion = None if lock else self._suggestion(spec, arguments)
        owner = getattr(getattr(context, "user_id", None), "value", None) or str(getattr(context, "user_id", "") or "")
        rules: list = []
        if owner and self._store is not None:
            try:
                rules = await self._store.active_for(owner, session_id=getattr(context, "session_id", None),
                                                     at=self._clock())
            except Exception:  # noqa: BLE001 -- a store outage means "no rules": the call asks as today
                logger.warning("permission rules could not be read; asking as usual", exc_info=True)
                rules = []
        agent = getattr(context, "agent_id", None)
        rules = [r for r in rules if r.runs in ("interactive", "all") and (r.agent_ref in (None, agent))]

        for rule in rules:
            if rule.effect == "deny" and rule_matches(rule, spec.name, arguments):
                return PermissionVerdict("deny", f"permission_rule_deny:{rule.id}", rule.id, lock, suggestion)
        if lock is not None:
            return PermissionVerdict(None, "", None, lock, None)
        for rule in rules:
            if rule.effect == "ask" and rule_matches(rule, spec.name, arguments):
                return PermissionVerdict("ask", f"permission_rule_ask:{rule.id}", rule.id, None, suggestion)
        if not spec.side_effecting:
            return PermissionVerdict(None, "", None, None, suggestion)

        if kind_of(spec.name) == "command" and split_command(str((arguments or {}).get("command") or "")) is None:
            # A command the parser cannot read (a substitution, a stray quote, a line continuation) is one
            # nothing can promise about: no read-only list, allow rule, approved plan or mode covers it.
            # It asks, whatever the mode (KAN-364); a deny rule above has already had its say.
            return PermissionVerdict("ask", "permission_unreadable_command", None, None, suggestion)

        why: str | None = None
        rule_id: str | None = None
        if kind_of(spec.name) == "command" and is_read_only_command(str((arguments or {}).get("command") or "")):
            why = "read_only_command"
        if why is None:
            for rule in rules:
                if rule.effect == "allow" and rule_matches(rule, spec.name, arguments):
                    why, rule_id = f"permission_rule_allow:{rule.id}", rule.id
                    break
        if why is None and plan_step:
            why = "permission_plan_approved"
        if why is None:
            mode = self.mode_of(context)
            if mode == "auto":
                why = "permission_mode_auto"
            elif mode == "edits" and kind_of(spec.name) == "edit":
                why = "permission_mode_edits"
        if why is None:
            return PermissionVerdict(None, "", None, None, suggestion)
        if getattr(context, "tainted", False) and not self._stays_inside(spec, host_routed, context):
            # Pick 4: after a run reads outside content, rules and modes cover only what stays in the
            # workspace or AURA's own records. Anything that reaches further asks as it does today.
            return PermissionVerdict(None, "", None, None, suggestion)
        if why != "read_only_command" and self._over_limit(getattr(context, "correlation_id", None)):
            return PermissionVerdict("ask", "permission_run_limit", None, None, suggestion)
        return PermissionVerdict("allow", why, rule_id, None, suggestion)

    def note_allowed(self, correlation_id: str | None) -> None:
        """Count one call that ran because of a rule or the mode (read-only commands are not counted)."""
        if not correlation_id:
            return
        tally = self._runs.get(correlation_id)
        if tally is None:
            if len(self._runs) > 10_000:  # a bound, not a policy: old turns that never said they ended
                self._runs.clear()
            tally = self._runs[correlation_id] = _RunTally(started=self._mono())
        tally.allowed += 1

    def _over_limit(self, correlation_id: str | None) -> bool:
        tally = self._runs.get(correlation_id or "")
        if tally is None:
            return False
        return tally.allowed >= self._limit_actions or (self._mono() - tally.started) >= self._limit_seconds

    @staticmethod
    def _stays_inside(spec: ToolSpec, host_routed: bool, context: Any) -> bool:
        if spec.workspace_local:
            origin = (getattr(context, "metadata", None) or {}).get("origin")
            return not (host_routed and origin == "remote")
        # AURA's own records (tasks, notes, goals): personal data that never leaves AURA.
        return (spec.sensitivity <= ToolSensitivity.PERSONAL and NETWORK_TAG not in spec.tags
                and not spec.required_capability)

    @staticmethod
    def _suggestion(spec: ToolSpec, arguments: Mapping[str, Any]) -> Mapping[str, Any] | None:
        if not spec.side_effecting:
            return None
        from ..domain.permissions import pattern_refusal, rule_label

        kind = kind_of(spec.name)
        pattern = suggest_pattern(spec.name, arguments) if kind in KINDS else None
        if pattern is not None and pattern_refusal(spec.name, pattern, "allow") is not None:
            pattern = None
        if kind in KINDS and kind != "push" and pattern is None:
            # A command or path we cannot narrow safely: the card offers "Allow once" only.
            return None
        return {"tool": kind, "pattern": pattern, "label": rule_label(kind, pattern)}


async def remember_rule(
    store: Any, *, spec: ToolSpec, arguments: Mapping[str, Any], owner_id: str, session_id: str | None,
    agent_ref: str | None, scope: str, pattern: Any, paid: bool, remote: bool, now: Any,
    audit: Any = None, correlation_id: str | None = None, source: str = "card",
) -> Any:
    """Save the allow rule a person asked for when approving this exact call; ``None`` when it may not be
    saved. The call is the one the server held (its tool and arguments come from the stored turn, never
    from the request), so a rule can only ever cover what the person was shown, and the pattern they saw
    must still cover that call."""
    from datetime import timedelta

    from ..domain.permissions import (
        ALWAYS_RULE_TTL_DAYS,
        CHAT_RULE_TTL_HOURS,
        MAX_CHAT_RULES_FREE,
        MAX_RULES_PER_SCOPE,
        PermissionRule,
        new_rule_id,
        pattern_refusal,
        rule_matches,
    )

    if scope not in ("chat", "always") or not spec.side_effecting:
        return None
    if scope == "always" and not paid:
        return None  # owner pick 6: Always rules are Pro and Team
    if scope == "chat" and not session_id:
        return None
    if spec.confirm_when is not None or lock_reason(spec, arguments, None, host_routed=False) is not None:
        return None  # the always-asks list is never remembered
    if remote and spec.workspace_local:
        return None  # pick 10: a change on the person's computer from a phone is approved one at a time
    kind = kind_of(spec.name)
    if isinstance(pattern, str):
        pattern = pattern.strip() or None
    elif pattern is not None:
        return None
    if kind in KINDS and pattern is None:
        return None  # a command, edit, clone or push rule always names what it covers
    if kind not in KINDS and pattern is not None:
        return None
    if pattern_refusal(spec.name, pattern, "allow") is not None:
        return None
    rule = PermissionRule(
        id=new_rule_id(), owner_id=owner_id, effect="allow", tool=kind, pattern=pattern, scope=scope,
        created_at=now, session_id=session_id if scope == "chat" else None,
        agent_ref=agent_ref if scope == "always" else None, runs="interactive", source=source,
        expires_at=now + (timedelta(hours=CHAT_RULE_TTL_HOURS) if scope == "chat"
                          else timedelta(days=ALWAYS_RULE_TTL_DAYS)),
    )
    if not rule_matches(rule, spec.name, arguments):
        return None
    limit = MAX_CHAT_RULES_FREE if (scope == "chat" and not paid) else MAX_RULES_PER_SCOPE
    saved, created = await store.add(rule, limit=limit)
    if created and audit is not None:
        try:
            from ..ports.runtime import AuditEvent

            await audit.record(AuditEvent(
                action="permission_rule.add", actor=owner_id, resource=f"{kind}:{pattern or ''}"[:200],
                outcome="ok", correlation_id=correlation_id,
                detail={"rule_id": saved.id, "scope": scope, "effect": "allow", "source": source}))
        except Exception:  # noqa: BLE001 -- the audit sink failing must not undo the person's choice
            pass
    return saved
