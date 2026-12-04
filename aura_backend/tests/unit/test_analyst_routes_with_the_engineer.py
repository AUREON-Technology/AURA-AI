"""The analyst's project turns are Engineer work, so they reach the Engineer's model (2026-12-01).

Production fences its Claude slot to the ``engineer`` workload at the ``sensitive`` ceiling
(``AURA_PROVIDER_CLAUDE1_WORKLOADS=engineer``, ``..._MAX_DATA_CLASSIFICATION=sensitive``). The
analyst -- who plans every project, reading its attached files -- ran as ``interactive``, so the
fence kept it off Claude. An attached file makes its turn ``sensitive``, the only other providers
stop at ``internal``, and the self-hosted Space was paused: the analyst task failed with
``capability_unavailable`` before the Engineer was ever reached.

Now an analyst turn is ``engineer`` work. It is admitted by the fence, starts ``sensitive`` as an
Engineer turn does, and needs the same consent: that consent exists because these turns can reach
Anthropic (D-03), and now the analyst's can. Ordinary chat stays ``interactive``.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.errors import ConsentRequiredError
from aura_core.domain.identifiers import UserId
from aura_core.domain.llm import DataClassification, ModelPool, WorkloadClass
from aura_core.kernel import TurnRequest
from aura_core.llm.workload import workload_class_for_turn, workload_for_turn


def test_the_analyst_is_engineer_work_and_chat_is_not() -> None:
    assert workload_class_for_turn("chat", "analyst") is WorkloadClass.ENGINEER
    assert workload_class_for_turn("chat", "engineer") is WorkloadClass.ENGINEER
    assert workload_class_for_turn("chat", "orchestrator") is WorkloadClass.INTERACTIVE
    assert workload_class_for_turn("chat", None) is WorkloadClass.INTERACTIVE


def test_an_analyst_turn_asks_for_the_coder_pool_the_claude_slot_declares() -> None:
    hint = workload_for_turn(route="chat", agent="analyst", user_key="u")
    assert hint.workload is WorkloadClass.ENGINEER and hint.pool is ModelPool.CODER


def test_an_analyst_turn_starts_sensitive(container) -> None:
    level, reason = container.kernel._baseline_classification(
        TurnRequest(message="Plan it", user_id=UserId("an1"), agent="analyst"))
    assert level is DataClassification.SENSITIVE and reason == "engineer_workspace"


async def test_an_analyst_turn_needs_the_engineer_consent(container) -> None:
    request = TurnRequest(message="Plan it", user_id=UserId("an2"), agent="analyst")
    with pytest.raises(ConsentRequiredError):
        await container.kernel._require_engineer_consent(request)
    await container.engineer_consent.accept(
        UserId("an2"), ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    await container.kernel._require_engineer_consent(request)  # consented: no refusal
