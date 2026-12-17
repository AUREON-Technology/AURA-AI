"""A person's standing approval of one named tool for one of their agents (WP-TL-03, ADR-077). Stdlib only.

An unattended run has nobody to confirm a side effect. ADR-077 (owner decision R9c, Accepted 2026-12-17) lets the
owner approve specific tools per agent at setup, and R9c-taint lets that approval hold even on a tainted run. This
module is the record and the rule for which tools may be approved; ``ToolRegistry`` reads it (live, so a revoke is
effective on the next call) and ``ToolPolicy`` lifts the one rule, the hold on a tainted side effect, and only on a
run a runner marked ``unattended``.

A pre-approval is exactly (owner, agent, tool): no wildcards, no groups, no inheritance. Revoking keeps the
row (``revoked_at``) so the audit trail stays readable; approving again after a revoke is a new row.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from .errors import ValidationError
from .tools import ToolSensitivity, ToolSpec

__all__ = [
    "MAX_PREAPPROVALS_PER_AGENT",
    "ToolPreapproval",
    "new_preapproval_id",
    "preapproval_refusal",
]

#: Most tools one agent may have approved at once. A bound, not a policy: ADR-077 wants a short, named list.
MAX_PREAPPROVALS_PER_AGENT = 50

_ID = re.compile(r"^tpa_[0-9a-f]{24}$")
_REF = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
_TOOL = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")


def new_preapproval_id() -> str:
    return "tpa_" + secrets.token_hex(12)


@dataclass(frozen=True, slots=True)
class ToolPreapproval:
    id: str
    owner_id: str
    #: A built-in persona id, or the id of one of the owner's own agents.
    agent_ref: str
    tool: str
    #: Who approved. Today always the owner; a team agent's approval is a team admin's (R13a, WP-TL-09).
    approved_by: str
    approved_at: datetime
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if not _ID.match(self.id):
            raise ValidationError("a pre-approval id is tpa_ and 24 hex characters")
        if not self.owner_id or not self.approved_by:
            raise ValidationError("a pre-approval needs an owner and an approver")
        if not _REF.match(self.agent_ref):
            raise ValidationError("an agent reference is 1 to 80 letters, digits or _ . : -")
        if not _TOOL.match(self.tool):
            raise ValidationError("a tool name is 1 to 120 letters, digits or _ . : -")

    @property
    def active(self) -> bool:
        return self.revoked_at is None


def preapproval_refusal(spec: ToolSpec) -> str | None:
    """Why this tool may not be pre-approved, or ``None`` when it may.

    The rule is ADR-077 section 5. Its first line is the owner's own decision (only a side-effecting tool
    needs approving at all); **the rest is the section's proposal, not yet decided by the owner**, and is
    deliberately the narrow choice: widening it later is one edit, while having admitted a delete or a
    deploy on a tainted run cannot be taken back. Declined, the lines below are removed and the tools
    become pre-approvable on the owner's accepted risk.
    """
    if not spec.side_effecting:
        return "it only reads, so it never needs approving"
    if spec.workspace_local:
        return "it runs inside the task's own workspace and already needs no confirmation"
    if spec.requires_confirmation or spec.sensitivity >= ToolSensitivity.CONFIDENTIAL:
        return "it is declared to always ask the person (confidential or confirmation-gated)"
    if spec.name.startswith("delete_") or spec.name.startswith("remove_"):
        return "a delete cannot be undone, so it is always confirmed by a person"
    if spec.required_capability == "engineer_agent":
        return ("it acts on a repository, a workspace, a deployment or the person's own computer, "
                "which keep their per-call approval")
    return None
