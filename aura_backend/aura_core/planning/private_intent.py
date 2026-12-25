"""Whether a message asks for something private, so an answer written without it should say so.

A turn whose model may not read private content leaves out the person's documents, memories, goals and
private tools (KAN-112). Saying so under every answer was wrong twice: under "the integral of tanh(x)"
nothing was missing (2026-12-24, the first DeepSeek test). This decides when it is worth a line.

The same kind of rule as ``matching_personal_os_tool`` and its siblings, which it uses for the tools: a few
patterns on the words, in English and in Arabic (after :func:`fold_arabic`). It leans towards ``True``,
because a line too many costs a glance and a line too few lets an answer pass for one that read the file.
Nothing here decides what a model may see.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from ..domain.text import fold_arabic
from ..tools.coding import matching_repository_tool
from ..tools.media_intent import matching_media_tool
from ..tools.personal_os import matching_personal_os_tool, matching_record_tool

__all__ = ["asks_for_private"]

#: "my ..." and "our ..." name something of the person's, except the words people use for what they have
#: just typed ("solve my equation") or for no thing at all ("in my opinion").
_NOT_THINGS = (
    r"question|equation|problem|integral|sum|homework|text|sentence|paragraph|grammar|spelling|english|"
    r"arabic|message|prompt|opinion|view|mind|bad|mistake|god|dear|friend|own"
)
_ENGLISH = re.compile(
    rf"\b(?:my|our)\s+(?!(?:{_NOT_THINGS})\b)\w"
    r"|\b(?:the|this|that|these|those|attached|uploaded)\s+(?:\w+\s+){0,2}?"
    r"(?:files?|documents?|docs?|pdfs?|attachments?|spreadsheets?|contract|handbook|policy)\b"
    r"|\b[\w-]+\.(?:pdf|docx?|xlsx?|csv|pptx?|md|txt)\b"
    r"|(?<!\bhow )\bdo\s+(?:i|we)\s+(?:have|get|owe)\b"
    r"|\b(?:did|have)\s+(?:i|we)\s+(?:say|said|tell|told|write|wrote|ask|asked|save|saved|mention|upload)\w*\b"
    r"|\bi\s+(?:told|uploaded|saved|sent)\s+(?:you|to\s+you|it|a|the)\b"
    r"|\b(?:do\s+you\s+)?remember\s+(?:that|what|when|me|i|we|the|this)\b"
    r"|\b(?:know|remember)\s+about\s+me\b|\bwho\s+am\s+i\b",
    re.IGNORECASE,
)

_AR_PREFIX = r"(?:^|(?<=[^\w]))(?:و|ف|ب|ل|ك)?(?:ال)?"
_AR_THING = (
    r"(?:ملف|ملفات|مستند|مستندات|وثيقه|وثائق|عقد|عقود|تقرير|تقارير|كتاب|سيره|مشروع|كود|ايميل|بريد|جدول|حساب|"
    r"فاتوره|فواتير|ملاحظه|ملاحظات|مذكره|مذكرات|صوره|صور|pdf|بي\s*دي\s*اف)"
)
_ARABIC = re.compile(
    # "ملفاتي", "عقدي", "مشروعي": the possessive on a noun that is a thing of the person's.
    _AR_PREFIX + r"(?:ملفي|ملفاتي|مستندي|مستنداتي|وثيقتي|وثائقي|عقدي|عقودي|تقريري|تقاريري|سيرتي|مشروعي|"
    r"مشاريعي|كودي|ايميلي|ايميلاتي|بريدي|جدولي|حسابي|حساباتي|فاتورتي|فواتيري|ملاحظاتي|مذكراتي|ذكرياتي|"
    r"اهدافي|خطتي|اسبوعي|يومي|شغلي|شركتي|راتبي|مرتبي|اجازتي|اجازاتي|صوري|اسمي)(?=$|[^\w])"
    # "ملف العقد بتاعي", "المستند اللي رفعته", "الملف ده".
    r"|" + _AR_PREFIX + _AR_THING + r"(?=$|[^\w])[^\n]{0,30}?(?:^|(?<=[^\w]))"
    r"(?:بتاعي|بتاعتي|بتوعي|بتاعنا|الخاص|الخاصه|المرفق|المرفقه|المرفوع|المرفوعه|رفعته|رفعتها|رفعت|بعته|بعتها|"
    r"ارسلته|ارسلتها|ده|دي|هذا|هذه|عندي)(?=$|[^\w])"
    r"|(?:^|(?<=[^\w]))(?:هذا|هذه|في|من)\s+(?:ال)" + _AR_THING + r"(?=$|[^\w])"
    # "فاكر", "قلتلك", "تعرف ايه عني".
    r"|(?:^|(?<=[^\w]))(?:فاكر|فاكره|تفتكر|افتكر|تتذكر|تذكر|قلتلك|قلت\s+لك|قلتلكم|حكيتلك)(?=$|[^\w])"
    r"|(?:تعرف|عارف|عارفه)\s[^\n]{0,12}عني(?=$|[^\w])"
    r"|(?:^|(?<=[^\w]))(?:ليا|لي)\s+(?:كام|كم)(?=$|[^\w])",
    re.IGNORECASE,
)


def asks_for_private(message: str, tools: Sequence[str] = ()) -> bool:
    """Whether ``message`` asks for the person's own things: their files, documents, memories, records or
    repository, or for a file or picture to be made with one of ``tools`` (the names this deployment has)."""
    text = (message or "").strip()
    if not text:
        return False
    if _ENGLISH.search(text) or _ARABIC.search(fold_arabic(text)):
        return True
    return any(
        match(text, tools) is not None
        for match in (
            matching_personal_os_tool, matching_record_tool, matching_repository_tool, matching_media_tool,
        )
    )
