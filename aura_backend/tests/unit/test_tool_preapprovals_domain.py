"""Which tools may be pre-approved, and what a record accepts (WP-TL-03, ADR-077 section 5).

The rule runs over the real container's tool set, so a tool added later cannot silently become
pre-approvable: the pinned set below fails and the change is a deliberate edit.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain.errors import ValidationError
from aura_core.domain.tool_preapprovals import ToolPreapproval, new_preapproval_id, preapproval_refusal

#: What the rule admits today (a side effect that is neither confirmed by declaration, nor a delete, nor
#: an Engineer tool). Widening this is a decision on ADR-077 section 5, not a drive-by.
PREAPPROVABLE = {
    "create_task", "propose_task", "record_model_metric", "remember_fact", "save_session_checkpoint",
    "update_calendar_event", "update_finance_record", "update_health_record", "update_task",
}


def _specs(container):
    return {n: container.tools.get(n).spec for n in sorted(container.tools.names())}


def test_exactly_the_pinned_set_of_registered_tools_may_be_preapproved(container) -> None:
    allowed = {n for n, s in _specs(container).items() if preapproval_refusal(s) is None}
    assert allowed == PREAPPROVABLE, (
        f"the pre-approvable set changed: added {sorted(allowed - PREAPPROVABLE)}, "
        f"removed {sorted(PREAPPROVABLE - allowed)}. Decide it against ADR-077 section 5, then update this pin.")


@pytest.mark.parametrize("name, fragment", [
    ("calculator", "only reads"),
    ("search_knowledge", "only reads"),
    ("delete_task", "delete"),
    ("delete_finance_record", "delete"),
    ("git_push", "always ask"),
    ("workspace_restore", "always ask"),
    ("write_file", "already needs no confirmation"),
    ("run_command", "already needs no confirmation"),
])
def test_each_refusal_says_why(container, name, fragment) -> None:
    reason = preapproval_refusal(_specs(container)[name])
    assert reason and fragment in reason, (name, reason)


def test_every_side_effecting_tool_is_either_admitted_or_refused_with_a_reason(container) -> None:
    for name, spec in _specs(container).items():
        reason = preapproval_refusal(spec)
        assert (reason is None) == (name in PREAPPROVABLE), name
        assert reason is None or len(reason) > 10, name


def test_the_engineer_deploy_and_repository_tools_are_never_admitted(container) -> None:
    engineer_gated = [n for n, s in _specs(container).items() if s.required_capability == "engineer_agent"]
    assert engineer_gated, "the default container registers Engineer tools"
    assert not [n for n in engineer_gated if n in PREAPPROVABLE]
    assert all(preapproval_refusal(container.tools.get(n).spec) for n in engineer_gated)


class TestRecord:
    NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)

    def make(self, **kw):
        base = dict(id=new_preapproval_id(), owner_id="u1", agent_ref="task_planner", tool="create_task",
                    approved_by="u1", approved_at=self.NOW)
        base.update(kw)
        return ToolPreapproval(**base)

    def test_a_valid_record_is_active_until_revoked(self) -> None:
        assert self.make().active
        assert not self.make(revoked_at=self.NOW).active

    @pytest.mark.parametrize("bad", [
        {"id": "nope"}, {"owner_id": ""}, {"approved_by": ""},
        {"agent_ref": "has space"}, {"agent_ref": "x" * 81}, {"tool": ""}, {"tool": "a/b"}, {"tool": "*"},
    ])
    def test_a_malformed_record_is_refused(self, bad) -> None:
        with pytest.raises(ValidationError):
            self.make(**bad)
