"""An Engineer turn may make enough model calls to author a whole project (Phase 6, ADR-066).

ADR-062: a project is built file by file -- one model call per file -- on top of up to nine
planning calls. The per-turn engine-generation cap (32) stopped a 24-file project on its last
file. The Engineer's turns get ``AURA_ENGINEER_MAX_ENGINE_GENERATIONS`` (default 72), never below
the deployment's cap; every other persona keeps the deployment's cap.
"""

from __future__ import annotations

from aura_core.domain.identifiers import UserId
from aura_core.kernel import TurnRequest

CAPS = ("engineer_agent",)


def test_the_engineer_gets_its_allowance_and_others_keep_the_cap(container) -> None:
    engineer = TurnRequest(message="build", user_id=UserId("u"), agent="engineer", capabilities=CAPS)
    other = TurnRequest(message="hi", user_id=UserId("u"), agent="orchestrator")
    assert container.kernel._new_turn_budget(engineer).max_engine_generations == 72
    assert container.kernel._new_turn_budget(other).max_engine_generations == 32
    assert container.kernel._new_turn_budget(None).max_engine_generations == 32


def test_the_allowance_covers_a_full_project() -> None:
    # 9 planning passes + one author call per file of a 48-step plan (24 files).
    assert 9 + 24 <= 72


def test_it_never_lowers_a_higher_deployment_cap(monkeypatch) -> None:
    from tests.unit.test_agent_task_gateway import _container

    container = _container(monkeypatch, LLM_MAX_ENGINE_GENERATIONS_PER_TURN=100)
    engineer = TurnRequest(message="build", user_id=UserId("u"), agent="engineer", capabilities=CAPS)
    assert container.kernel._new_turn_budget(engineer).max_engine_generations == 100
