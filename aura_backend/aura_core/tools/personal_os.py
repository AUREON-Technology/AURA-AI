"""Personal-OS propose tools.

These tools do not write Postgres or any other server store. They return a canonical
``{type, params}`` payload that the Flutter ``PendingActionsExecutor`` applies locally
after the user approves the card. Server-side they are side-effecting so a tainted
turn cannot emit them without a bound confirmation (``approval_ids``, ADR-006).
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from ..domain.errors import ToolExecutionError
from ..domain.reminders import REPEATS
from ..domain.text import fold_arabic
from ..domain.tools import ToolCategory, ToolSensitivity
from .base import param, tool

__all__ = [
    "PERSONAL_OS_TOOL_NAMES",
    "personal_os_tools",
    "parse_proposed_action",
    "actions_from_tool_results",
    "matching_personal_os_tool",
    "matching_record_tool",
    "CREATION_TOOLS_BY_KIND",
    "creation_tools_for",
]

PERSONAL_OS_TOOL_NAMES = frozenset({
    "propose_task",
    "propose_event",
    "propose_expense",
    "propose_income",
    "propose_health_log",
})

#: The tools that create a *new* record of each kind: the client-applied ``propose_*`` and the
#: stored ``create_*`` (``tools/records.py``). ``ToolSettings.personal_os_hidden_kinds`` withholds
#: these for kinds whose screen the app hides (Life Hub was hidden on 2026-11-17), so Copilot never
#: saves something the person cannot see. Listing, updating and deleting stay, so records already
#: saved remain reachable through Copilot; nothing is deleted.
CREATION_TOOLS_BY_KIND: Mapping[str, tuple[str, ...]] = {
    "task": ("propose_task", "create_task"),
    "calendar_event": ("propose_event", "create_calendar_event"),
    "finance_record": ("propose_expense", "propose_income", "create_finance_record"),
    "health_record": ("propose_health_log", "create_health_record"),
}


def creation_tools_for(kinds: Iterable[str]) -> frozenset[str]:
    """The names of the tools that create records of ``kinds``.

    Raises ``ValueError`` on a kind that is not a personal-OS record kind, so a typo in
    ``AURA_PERSONAL_OS_HIDDEN_KINDS`` stops start-up instead of silently hiding nothing.
    """
    names: set[str] = set()
    for kind in kinds:
        tools = CREATION_TOOLS_BY_KIND.get(kind)
        if tools is None:
            known = ", ".join(sorted(CREATION_TOOLS_BY_KIND))
            raise ValueError(f"unknown personal-OS record kind {kind!r} (known: {known})")
        names.update(tools)
    return frozenset(names)


#: Tools that take a day or a time the person may have said in words ("tomorrow at 9"): a planner offered one is
#: told the person's date and time, which it otherwise has no way to know (``text/timezone.py``'s ``clock_note``).
DATED_TOOLS = frozenset({
    "propose_task", "propose_event", "propose_expense", "propose_income", "propose_health_log",
    "create_task", "update_task", "create_calendar_event", "update_calendar_event",
    "create_finance_record", "update_finance_record", "create_health_record", "update_health_record",
})

_ACTION_TYPES = frozenset({
    "add_task",
    "add_event",
    "add_expense",
    "add_income",
    "log_health",
})

# Imperative CRUD, not questions. Gated on the matching propose_* tool being offered so a
# short "what's my leave balance?" never pays for a planning generation just because the
# default install registers personal-OS tools.
_INTENT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:add|create|make|set|new)\b.{0,48}"
            r"\b(?:a |an |my )?(?:task|to-?do|todo|reminder)s?\b",
            re.I,
        ),
        "propose_task",
    ),
    (re.compile(r"\bremind me\b", re.I), "propose_task"),
    (
        re.compile(
            r"\b(?:schedule|book)\b.{0,48}"
            r"\b(?:an? |my )?(?:event|meeting|appointment|call|lunch|dinner)\b",
            re.I,
        ),
        "propose_event",
    ),
    (
        re.compile(
            r"\b(?:add|create)\b.{0,48}\b(?:an? |my )?(?:event|appointment|meeting)\b",
            re.I,
        ),
        "propose_event",
    ),
    (re.compile(r"\b(?:on my calendar|to my calendar)\b", re.I), "propose_event"),
    (
        re.compile(
            r"\b(?:log|record|add|track)\b.{0,48}\b(?:an? )?(?:expense|purchase)\b",
            re.I,
        ),
        "propose_expense",
    ),
    (
        re.compile(r"\bi (?:spent|paid)\b.{0,32}(?:\d|\$|€|£|usd|egp|dollars?)", re.I),
        "propose_expense",
    ),
    (
        re.compile(r"\b(?:log|record|add)\b.{0,48}\b(?:an? )?income\b", re.I),
        "propose_income",
    ),
    (
        re.compile(
            r"\b(?:log|record|track)\b.{0,48}"
            r"\b(?:water|sleep|weight|calories|exercise|workout|health)\b",
            re.I,
        ),
        "propose_health_log",
    ),
    (
        re.compile(
            r"\b(?:i (?:drank|slept)|water intake|log (?:my )?weight)\b",
            re.I,
        ),
        "propose_health_log",
    ),
    # Arabic (audit A2): matched on folded text -- no diacritics, bare alefs, final ة as ه --
    # so "ذكّرني" and "ذكرني", "أضف" and "اضف" are the same request.
    (re.compile(r"ذكرني|نبهني"), "propose_task"),
    (
        re.compile(r"(?:اضف|ضيف|اضيف|انشئ|اعمل|سجل)\S*\s.{0,40}(?:مهمه|مهام|تذكير)"),
        "propose_task",
    ),
    (re.compile(r"مهمه\s+جديده"), "propose_task"),
    (
        re.compile(
            r"(?:احجز|حدد|اضف|ضيف|جدول|سجل|انشئ|اعمل)\S*\s.{0,40}(?:موعد|اجتماع|مقابله|حدث|مناسبه)"
        ),
        "propose_event",
    ),
    (
        re.compile(r"(?:صرفت|دفعت|انفقت)\s.{0,32}(?:\d|[٠-٩]|جنيه|دولار|ريال|درهم|يورو)"),
        "propose_expense",
    ),
    (
        re.compile(r"(?:سجل|اضف|ضيف)\S*\s.{0,40}(?:مصروف|مصاريف|نفقه|مشتريات)"),
        "propose_expense",
    ),
    # "اشتريت قهوة بـ 40 جنيه": a purchase only counts with an amount and a currency, so a plain
    # "اشتريت كتابا" (no amount) is not read as a request to log an expense.
    (
        re.compile(r"اشتريت\s.{0,40}(?:\d|[٠-٩])\s*(?:جنيه|دولار|ريال|درهم|يورو)"),
        "propose_expense",
    ),
    (re.compile(r"(?:سجل|اضف|ضيف)\S*\s.{0,40}(?:دخل|راتب|ايراد)"), "propose_income"),
    # "استلمت راتبي 8000 جنيه" / "قبضت 300 جنيه": received money, with an amount.
    (
        re.compile(
            r"(?:استلمت|قبضت|حصلت\s+على|كسبت|ربحت)\s.{0,32}"
            r"(?:\d|[٠-٩]|جنيه|دولار|ريال|درهم|يورو)"
        ),
        "propose_income",
    ),
    (
        re.compile(
            r"(?:سجل|تتبع)\S*\s.{0,40}"
            r"(?:ماء|مياه|نوم|وزن|سعرات|تمرين|رياضه|ضغط|خطوات|جري|مشي|سكر|نبض)"
        ),
        "propose_health_log",
    ),
    # "أضف" is also cooking and shopping language, so it only counts with the unambiguous nouns.
    (
        re.compile(
            r"(?:اضف|ضيف)\S*\s.{0,40}(?:تمرين|ضغط|خطوات|جري|مشي|وزن|نوم|سعرات)"
        ),
        "propose_health_log",
    ),
    (re.compile(r"(?:^|\s)(?:شربت|نمت)(?=\s|$)"), "propose_health_log"),
)

#: The stored-record tools (``tools/records.py``) that serve the same request as each propose
#: tool: a persona granted ``create_task`` but not ``propose_task`` still needs the plan.
_WRITE_EQUIVALENTS: Mapping[str, tuple[str, ...]] = {
    "propose_task": ("create_task",),
    "propose_event": ("create_calendar_event",),
    "propose_expense": ("create_finance_record",),
    "propose_income": ("create_finance_record",),
    "propose_health_log": ("create_health_record",),
}

#: Questions about the person's own records (audit A2): "how much did I spend on food this
#: month?" never reached ``list_finance_records``, because the gate knew only imperatives. Each
#: fires only when its ``list_*`` tool is offered, so a persona without records pays nothing.
_READ_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bhow much (?:did|have|do) i (?:spend|spent|pay|paid|earn|earned|make|made)\b"
            r"|\bwhat (?:did|have) i (?:spend|spent|pay|paid|buy|bought)\b"
            r"|\b(?:my|show|list)\b.{0,24}\b(?:expenses|spending|transactions|income|earnings)\b",
            re.I,
        ),
        "list_finance_records",
    ),
    (re.compile(r"كم\s+(?:صرفت|دفعت|انفقت|كسبت)|مصاريفي|مصروفاتي|نفقاتي|دخلي"), "list_finance_records"),
    (
        re.compile(
            r"\b(?:show|list|what are|what's|whats|do i have|any)\b.{0,24}"
            r"\b(?:tasks|to-?dos|reminders)\b"
            # "what tasks do I have today?", "what's on my to-do list?"
            r"|\bwhat\b.{0,12}\b(?:tasks|to-?dos|reminders)\b.{0,12}\b(?:do )?i have\b"
            r"|\b(?:on|in) my (?:to-?do|task|todo)(?: list)?\b"
            r"|\bmy (?:to-?do|task|todo) list\b",
            re.I,
        ),
        "list_tasks",
    ),
    (re.compile(r"مهامي|مهماتي|تذكيراتي|(?:اعرض|ما هي|ماهي|عندي)\s.{0,16}مهام"), "list_tasks"),
    (
        re.compile(
            r"\b(?:on my calendar|my schedule|my meetings|my events|my appointments)\b"
            r"|\bdo i have (?:any )?(?:meetings|events|appointments)\b",
            re.I,
        ),
        "list_calendar_events",
    ),
    (re.compile(r"مواعيدي|اجتماعاتي|جدولي|تقويمي"), "list_calendar_events"),
    (
        re.compile(
            r"\bhow (?:much|long|many hours) did i (?:sleep|drink)\b"
            r"|\bmy (?:health|sleep|weight|water) (?:log|logs|records|history)\b"
            # "how many steps did I log today?", "what did I log for sleep?"
            r"|\bhow many (?:steps|calories|glasses|litres|liters|hours|workouts)\b.{0,24}"
            r"\b(?:did i|have i|i)\b.{0,12}\b(?:log|logged|record|recorded|walk|walked|burn|burned|"
            r"sleep|slept|drink|drank)\b"
            r"|\bwhat (?:did|have) i (?:log|logged|record|recorded)\b",
            re.I,
        ),
        "list_health_records",
    ),
    (
        re.compile(
            r"كم\s+(?:نمت|شربت)"
            # "اعرض سجلاتي الصحية", "كم خطوة مشيت"
            r"|سجلاتي|سجلي\s+الصحي|بياناتي\s+الصحيه"
            r"|كم\s+(?:خطوه|سعره|كوب|ساعه)\s.{0,16}(?:مشيت|حرقت|شربت|نمت|سجلت)"
        ),
        "list_health_records",
    ),
)


def matching_personal_os_tool(
    message: str, available_tools: Sequence[str]
) -> str | None:
    """Return the propose_* tool a short imperative should run, or ``None``.

    Used by :meth:`PlanningEngine.needs_plan` so "add a task to buy milk" still
    reaches execution after the v1 ``[ACTIONS]`` path was locked. Returns ``None``
    when none of the matching tools are in ``available_tools``.
    """
    names = set(available_tools)
    text = fold_arabic(message.strip())
    if not text:
        return None
    for pattern, candidate in _INTENT_PATTERNS:
        serves = candidate in names or any(
            e in names for e in _WRITE_EQUIVALENTS.get(candidate, ())
        )
        if serves and pattern.search(text):
            return candidate
    return None


def matching_record_tool(message: str, available_tools: Sequence[str]) -> str | None:
    """The ``list_*`` record tool a question about the person's own records needs, or ``None``.

    Gated like :func:`matching_personal_os_tool`: only a tool actually offered can match, so
    ordinary questions on a persona without record tools never pay for a planning generation.
    """
    names = set(available_tools)
    text = fold_arabic(message.strip())
    if not text:
        return None
    for pattern, candidate in _READ_PATTERNS:
        if candidate in names and pattern.search(text):
            return candidate
    return None


_TOOL_FOR_ACTION = {
    "add_task": "propose_task", "add_event": "propose_event", "add_expense": "propose_expense",
    "add_income": "propose_income", "log_health": "propose_health_log",
}


def _clean_text(value: str) -> str:
    """No NUL bytes and no lone surrogates: either one makes the payload unstorable or unencodable
    somewhere between here and the user's device."""
    return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def _payload(action_type: str, params: Mapping[str, Any]) -> str:
    cleaned: dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, str):
            value = _clean_text(value)
        elif isinstance(value, float) and not math.isfinite(value):
            # json.dumps writes NaN/Infinity, which is not JSON: the app's decoder would refuse
            # the whole approval card.
            raise ToolExecutionError(f"{key} must be a finite number", tool=_TOOL_FOR_ACTION[action_type])
        cleaned[key] = value
    return json.dumps({"type": action_type, "params": cleaned}, ensure_ascii=False)


def parse_iso(value: str, field: str, tool_name: str) -> datetime:
    """``value`` as a datetime, or a :class:`ToolExecutionError` the model can correct itself from.

    A proposal carries its dates as the string the model wrote, and the app's executor parses it
    only after the user taps Approve -- a typo should fail here, where the model can retry, not there.
    """
    text = value.strip() if isinstance(value, str) else ""
    if text[-1:] in ("Z", "z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise ToolExecutionError(
            f"{field} must be an ISO 8601 date or datetime such as '2026-09-01T14:30:00'; "
            f"got {str(value)[:60]!r}", tool=tool_name,
        ) from None


def require_title(value: str, tool_name: str) -> str:
    title = value.replace("\x00", "").strip() if isinstance(value, str) else ""
    if not title:
        raise ToolExecutionError("title must not be empty", tool=tool_name)
    return title


def _later(start: datetime, end: datetime) -> bool:
    """Whether ``end`` is not before ``start`` (comparing a naive and an aware one is not possible,
    and not an error worth raising: they are then taken as unordered)."""
    try:
        return end >= start
    except TypeError:
        return True


def parse_proposed_action(text: str) -> dict[str, Any] | None:
    """Extract ``{type, params}`` from a propose_* tool result string."""
    try:
        data = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    action_type = data.get("type")
    params = data.get("params")
    if action_type not in _ACTION_TYPES or not isinstance(params, dict):
        return None
    return {"type": action_type, "params": params}


def actions_from_tool_results(pairs: Sequence[tuple[str, str]]) -> list[dict[str, Any]]:
    """Map successful personal-OS tool results into SSE ``actions`` payloads."""
    actions: list[dict[str, Any]] = []
    for name, text in pairs:
        if name not in PERSONAL_OS_TOOL_NAMES:
            continue
        parsed = parse_proposed_action(text)
        if parsed is not None:
            actions.append(parsed)
    return actions


def personal_os_tools() -> list:
    """Task / calendar / finance / health proposals for the client executor."""

    @tool(
        "propose_task",
        "Propose creating a task on the user's device. Does not create it until the user "
        "approves. Use when the user asks to remember, track, or do something later, or to be reminded.",
        param("title", "string", "Short task title.", max_length=200),
        param("priority", "string", "Priority: low, medium, or high.", required=False,
              enum=["low", "medium", "high"], default="medium"),
        param("category", "string", "Task category, e.g. personal or work.", required=False,
              max_length=64, default="personal"),
        param("due_date", "string", "Due date as an ISO-8601 date or datetime, if known.",
              required=False, max_length=40),
        param("remind_at", "string", "When to alert the user's phone, as an ISO-8601 datetime. Set it when they "
              "ask to be reminded or alerted at a time; it is usually the due date.",
              required=False, max_length=40),
        param("repeat", "string", "How often the task and its reminder come round again.", required=False,
              enum=["never", *REPEATS]),
        param("description", "string", "Optional longer description.", required=False,
              max_length=500),
        category=ToolCategory.PRODUCTIVITY,
        sensitivity=ToolSensitivity.PERSONAL,
        side_effecting=True,
        timeout_s=2.0,
    )
    async def propose_task(
        title: str,
        priority: str = "medium",
        category: str = "personal",
        due_date: str | None = None,
        remind_at: str | None = None,
        repeat: str | None = None,
        description: str | None = None,
    ) -> str:
        title = require_title(title, "propose_task")
        if remind_at:
            parse_iso(remind_at, "remind_at", "propose_task")
            due_date = due_date or remind_at  # a reminder is for a task on that day
        if due_date:
            parse_iso(due_date, "due_date", "propose_task")
        if repeat in REPEATS and not due_date:
            raise ToolExecutionError("a repeating task needs a due_date to start from", tool="propose_task")
        # The model-facing arguments are snake_case like create_task's (audit T-18); the payload
        # keys are the app's wire contract and stay camelCase, so shipped clients keep working.
        return _payload("add_task", {
            "title": title,
            "priority": priority,
            "category": category,
            "dueDate": due_date,
            "remindAt": remind_at,
            "repeat": repeat if repeat in REPEATS else None,
            "description": description,
        })

    @tool(
        "propose_event",
        "Propose scheduling a calendar event on the user's device. Does not create it until "
        "the user approves.",
        param("title", "string", "Event title.", max_length=200),
        param("start_time", "string", "Start time as an ISO-8601 datetime.", max_length=40),
        param("end_time", "string", "End time as an ISO-8601 datetime. Omit to default to one hour.",
              required=False, max_length=40),
        param("description", "string", "Optional event notes.", required=False, max_length=500),
        category=ToolCategory.PRODUCTIVITY,
        sensitivity=ToolSensitivity.PERSONAL,
        side_effecting=True,
        timeout_s=2.0,
    )
    async def propose_event(
        title: str,
        start_time: str,
        end_time: str | None = None,
        description: str | None = None,
    ) -> str:
        title = require_title(title, "propose_event")
        start = parse_iso(start_time, "start_time", "propose_event")
        if end_time and not _later(start, parse_iso(end_time, "end_time", "propose_event")):
            raise ToolExecutionError("end_time must not be before start_time", tool="propose_event")
        return _payload("add_event", {
            "title": title,
            "startTime": start_time,
            "endTime": end_time,
            "description": description,
        })

    @tool(
        "propose_expense",
        "Propose logging an expense on the user's device. Does not record it until the user "
        "approves.",
        param("amount", "number", "Expense amount.", minimum=0),
        param("category", "string", "Expense category, e.g. Food or Transport.", required=False,
              max_length=64, default="Other"),
        param("description", "string", "What the expense was for.", required=False, max_length=300),
        category=ToolCategory.PRODUCTIVITY,
        sensitivity=ToolSensitivity.PERSONAL,
        side_effecting=True,
        timeout_s=2.0,
    )
    async def propose_expense(
        amount: float,
        category: str = "Other",
        description: str | None = None,
    ) -> str:
        return _payload("add_expense", {
            "amount": amount,
            "category": category,
            "description": description,
        })

    @tool(
        "propose_income",
        "Propose logging income on the user's device. Does not record it until the user "
        "approves.",
        param("amount", "number", "Income amount.", minimum=0),
        param("category", "string", "Income category, e.g. Salary.", required=False,
              max_length=64, default="Other"),
        param("description", "string", "What the income was for.", required=False, max_length=300),
        category=ToolCategory.PRODUCTIVITY,
        sensitivity=ToolSensitivity.PERSONAL,
        side_effecting=True,
        timeout_s=2.0,
    )
    async def propose_income(
        amount: float,
        category: str = "Other",
        description: str | None = None,
    ) -> str:
        return _payload("add_income", {
            "amount": amount,
            "category": category,
            "description": description,
        })

    @tool(
        "propose_health_log",
        "Propose logging a health metric on the user's device. Does not record it until the "
        "user approves. Include only the metrics the user stated.",
        param("water_ml", "integer", "Water intake in millilitres.", required=False,
              minimum=0),
        param("sleep_minutes", "integer", "Sleep duration in minutes.", required=False, minimum=0),
        param("calories", "integer", "Calories consumed.", required=False, minimum=0),
        param("exercise_minutes", "integer", "Exercise duration in minutes.", required=False,
              minimum=0),
        param("weight_kg", "number", "Body weight in kg.", required=False, minimum=0),
        category=ToolCategory.PRODUCTIVITY,
        sensitivity=ToolSensitivity.PERSONAL,
        side_effecting=True,
        timeout_s=2.0,
    )
    async def propose_health_log(
        water_ml: int | None = None,
        sleep_minutes: int | None = None,
        calories: int | None = None,
        exercise_minutes: int | None = None,
        weight_kg: float | None = None,
    ) -> str:
        if all(v is None for v in (water_ml, sleep_minutes, calories, exercise_minutes, weight_kg)):
            raise ToolExecutionError(
                "give at least one metric (water_ml, sleep_minutes, calories, "
                "exercise_minutes or weight_kg)", tool="propose_health_log",
            )
        return _payload("log_health", {
            "waterIntakeMl": water_ml,
            "sleepMinutes": sleep_minutes,
            "caloriesConsumed": calories,
            "exerciseMinutes": exercise_minutes,
            "weight": weight_kg,
        })

    return [propose_task, propose_event, propose_expense, propose_income, propose_health_log]
