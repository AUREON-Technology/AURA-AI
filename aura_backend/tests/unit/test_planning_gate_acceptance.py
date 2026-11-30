"""Audit A2 acceptance (2026-11-21): the planning gate reaches the right tool.

Decision (ADR-057): deterministic bilingual patterns, not a classifier call. The gate runs on every
turn that offers tools, and the self-hosted provider decodes at 5-10 tokens/s, so an LLM
classification would add seconds to turns that need no plan; patterns cost nothing, are
testable offline, and only fire when the matching tool is actually offered.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.kernel import TurnRequest
from aura_core.tools.personal_os import matching_personal_os_tool, matching_record_tool

# Five natural Arabic imperatives per propose_* tool (Egyptian and standard Arabic).
ARABIC_IMPERATIVES = {
    "propose_task": [
        "ذكّرني بموعد الطبيب غدًا", "أضف مهمة شراء الحليب", "أنشئ مهمة لمراجعة التقرير",
        "سجّل مهمة اتصال بالعميل", "ضيف مهمة تسليم المشروع يوم الخميس",
    ],
    "propose_event": [
        "حدد موعد اجتماع غدًا الساعة 3", "أضف حدثًا في التقويم يوم الجمعة",
        "احجز موعدًا مع الطبيب الأسبوع القادم", "جدول اجتماعًا مع الفريق",
        "أنشئ حدثًا لعيد ميلاد أحمد",
    ],
    "propose_expense": [
        "صرفت 50 جنيه على الغداء", "سجّل مصروف 200 جنيه للبنزين",
        "أضف مصروفًا بقيمة 30 دولارًا", "دفعت 1000 جنيه إيجار الشقة",
        "اشتريت قهوة بـ 40 جنيه سجلها",
    ],
    "propose_income": [
        "استلمت راتبي 8000 جنيه", "سجّل دخل 500 دولار من العمل الحر",
        "أضف دخلاً بقيمة 1200 جنيه", "قبضت 300 جنيه مكافأة",
        "حصلت على 2000 جنيه سجلها كدخل",
    ],
    "propose_health_log": [
        "سجّل أنني نمت 7 ساعات", "أضف تمرين جري 30 دقيقة", "سجّل وزني 82 كيلو",
        "شربت 2 لتر ماء سجلها", "سجّل ضغط الدم 120/80",
    ],
}

# Short direct reads, each answered by the persona's own list_* tool.
PERSONA_READS = {
    "finance_advisor": ("list_finance_records", [
        "How much did I spend on food this month?", "what did I spend last week",
        "show my expenses", "كم صرفت على الطعام هذا الشهر؟", "اعرض مصروفاتي",
    ]),
    "health_companion": ("list_health_records", [
        "show my health records", "what did I log for sleep this week?",
        "how many steps did I log today", "اعرض سجلاتي الصحية", "كم ساعة نمت هذا الأسبوع؟",
    ]),
    "task_planner": ("list_tasks", [
        "list my tasks", "what tasks do I have today?", "what's on my to-do list",
        "اعرض مهامي", "ما هي مهامي اليوم؟",
    ]),
}


def _persona_tools(container, agent: str) -> list[str]:
    registered = set(container.tools.names())
    spec = container.agents.get(agent)
    return [t for t in (spec.allowed_tools or registered) if t in registered]


class TestArabicImperatives:
    @pytest.mark.parametrize("tool", sorted(ARABIC_IMPERATIVES))
    def test_five_arabic_imperatives_reach_each_propose_tool(self, tool: str) -> None:
        assert len(ARABIC_IMPERATIVES[tool]) >= 5
        missed = [
            m for m in ARABIC_IMPERATIVES[tool] if matching_personal_os_tool(m, [tool]) != tool
        ]
        assert not missed, f"{tool} not reached by: {missed}"

    def test_a_purchase_without_an_amount_is_not_an_expense(self) -> None:
        assert matching_personal_os_tool("اشتريت كتابا جديدا", ["propose_expense"]) is None

    def test_cooking_language_is_not_a_health_log(self) -> None:
        assert matching_personal_os_tool("أضف ماء للوصفة", ["propose_health_log"]) is None


class TestDirectReadsPlan:
    @pytest.mark.parametrize("agent", sorted(PERSONA_READS))
    def test_the_persona_is_granted_its_list_tool(self, container, agent: str) -> None:
        assert PERSONA_READS[agent][0] in _persona_tools(container, agent)

    @pytest.mark.parametrize("agent", sorted(PERSONA_READS))
    def test_short_read_requests_plan_with_the_personas_own_tools(self, container, agent) -> None:
        tool, messages = PERSONA_READS[agent]
        tools = _persona_tools(container, agent)
        not_planned = [m for m in messages if not container.planner.needs_plan(m, available_tools=tools)]
        assert not not_planned, f"{agent} would not plan: {not_planned}"
        assert all(matching_record_tool(m, [tool]) == tool for m in messages)

    @pytest.mark.parametrize("message", [
        "what is my leave balance?", "what is the capital of France?", "ما عاصمة فرنسا؟",
        "how do I save money?", "explain what a to-do list is",
    ])
    def test_ordinary_questions_do_not_pay_for_a_plan(self, container, message: str) -> None:
        tools = ["list_finance_records", "list_health_records", "list_tasks"]
        assert not container.planner.needs_plan(message, available_tools=tools)


class TestFollowUps:
    @pytest.mark.parametrize(("message", "offer"), [
        ("Yes, add it", "I can add that for you. Shall I add a task to buy milk tomorrow?"),
        ("نعم أضفها", "هل تريد أن أضيف مهمة لشراء الحليب غدًا؟"),
        ("نعم أضفها", "هل تريدني أن أضيف هذا إلى مهامك؟"),
        ("أيوه ضيفها", "تحب أضيف المهمة دي؟"),
    ])
    def test_agreeing_to_an_offer_continues_it(self, container, message, offer) -> None:
        assert container.planner.needs_plan(
            message, available_tools=["propose_task"], previous_reply=offer
        )

    def test_agreeing_to_nothing_does_not_plan(self, container) -> None:
        assert not container.planner.needs_plan(
            "نعم أضفها", available_tools=["propose_task"],
            previous_reply="عاصمة فرنسا هي باريس.",
        )


class TestPersonaCallsItsListTool:
    """Gate + grant + dispatch, through the kernel, for the three acceptance questions."""

    @pytest.mark.parametrize(("agent", "message", "tool"), [
        ("finance_advisor", "How much did I spend on food this month?", "list_finance_records"),
        ("health_companion", "show my health records", "list_health_records"),
        ("task_planner", "list my tasks", "list_tasks"),
    ])
    async def test_the_tool_runs_for_the_persona(self, container, agent, message, tool) -> None:
        await container.startup()
        seen: dict[str, list[str]] = {}

        async def plan(goal, *, available_tools=(), **_kw):
            seen["offered"] = [t["name"] for t in available_tools]
            step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool=tool,
                            description=f"call {tool}", arguments={})
            return Plan(id=PlanId.new(), goal=goal, steps=(step,))

        container.kernel._deps.planner.plan = plan
        result = await container.kernel.run(
            TurnRequest(message=message, user_id=UserId("gate-user"), agent=agent)
        )
        assert tool in seen["offered"], f"{agent} was not offered {tool}"
        assert [t.name for t in result.telemetry.tools] == [tool]
        assert result.telemetry.tools[0].ok
